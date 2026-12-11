#!/usr/bin/env python3
"""Video mit Real-ESRGAN hochskalieren (laeuft in der venv aus arsenal 46-hochskalieren.sh).

  esrgan_video.py EIN AUS --modell DATEI.pth --faktor 2 --fps 2193/36.566 --breite 1080 --hoehe 1920
      [--kachel 640] [--bis-bild N] [--kodierer hevc_nvenc|libx264]

Liest Bilder per ffmpeg (rgb24, Drehung angewandt), rechnet in fp16 auf der GPU in Kacheln
(4 GB VRAM), skaliert 4x-Modelle per Flaechenmittel auf den Zielfaktor herunter und schreibt mit
fester Bildrate --fps (= mittlere Rate des Originals; iPhone-Clips weichen davon <= 1 ms ab).
Fortschritt als JSON-Zeilen auf stdout.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from fractions import Fraction

import numpy as np
import torch
import torch.nn.functional as F
from spandrel import ModelLoader


def lade(pfad: str, geraet: str):
    m = ModelLoader().load_from_file(pfad)
    netz = m.model.eval().to(geraet)
    return (netz.half() if geraet == "cuda" else netz.float()), m.scale


@torch.inference_mode()
def hochrechnen(netz, skala: int, bild: torch.Tensor, kachel: int, rand: int = 16) -> torch.Tensor:
    """bild: 1x3xHxW float16 0..1 -> 1x3x(H*skala)x(W*skala), in ueberlappenden Kacheln."""
    _, _, h, w = bild.shape
    aus = torch.empty((1, 3, h * skala, w * skala), dtype=bild.dtype, device=bild.device)
    for y in range(0, h, kachel):
        for x in range(0, w, kachel):
            y0, x0 = max(0, y - rand), max(0, x - rand)
            y1, x1 = min(h, y + kachel + rand), min(w, x + kachel + rand)
            stueck = netz(bild[:, :, y0:y1, x0:x1])
            oy, ox = (y - y0) * skala, (x - x0) * skala
            th, tw = min(kachel, h - y) * skala, min(kachel, w - x) * skala
            aus[:, :, y * skala:y * skala + th, x * skala:x * skala + tw] = stueck[:, :, oy:oy + th, ox:ox + tw]
    return aus


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ein")
    ap.add_argument("aus")
    ap.add_argument("--modell", required=True)
    ap.add_argument("--faktor", type=int, default=2)
    ap.add_argument("--fps", required=True)
    ap.add_argument("--breite", type=int, required=True)
    ap.add_argument("--hoehe", type=int, required=True)
    ap.add_argument("--kachel", type=int, default=640)
    ap.add_argument("--bis-bild", type=int, default=0, help="nur die ersten N Bilder (Test)")
    ap.add_argument("--bereiche", default="", help="nur hier mit dem Modell rechnen, z. B. '3.2-7.9,12-15.5' "
                                                   "(Sekunden); sonst einfach bikubisch vergroessern")
    ap.add_argument("--kodierer", default="hevc_nvenc")
    ap.add_argument("--geraet", default="cuda", choices=["cuda", "cpu"], help="cpu nur zum Testen (sehr langsam)")
    a = ap.parse_args()
    if a.geraet == "cuda" and not torch.cuda.is_available():
        sys.exit("CUDA nicht verfügbar – dGPU einschalten: arsenal-cuda on")
    netz, skala = lade(a.modell, a.geraet)
    typ = torch.float16 if a.geraet == "cuda" else torch.float32
    B, H = a.breite, a.hoehe
    ZB, ZH = B * a.faktor, H * a.faktor
    dek = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", a.ein, "-map", "0:v:0",
                            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    kod_opt = (["-c:v", "hevc_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "16", "-b:v", "0", "-tag:v", "hvc1"]
               if a.kodierer == "hevc_nvenc" else ["-c:v", "libx264", "-preset", "medium", "-crf", "14"])
    kod = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{ZB}x{ZH}", "-r", a.fps, "-i", "-", *kod_opt, "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", a.aus], stdin=subprocess.PIPE)
    groesse = B * H * 3
    bereiche = [tuple(float(x) for x in b.split("-")) for b in a.bereiche.split(",") if b]
    rate = float(Fraction(a.fps))
    n, t0, modell_bilder = 0, time.time(), 0
    while True:
        roh = dek.stdout.read(groesse)
        if len(roh) < groesse:
            break
        x = torch.from_numpy(np.frombuffer(roh, np.uint8).reshape(H, B, 3).copy()).to(a.geraet)
        x = x.permute(2, 0, 1).unsqueeze(0).to(typ).div_(255)
        t = n / rate
        if not bereiche or any(v <= t <= b for v, b in bereiche):
            y = hochrechnen(netz, skala, x, a.kachel)
            modell_bilder += 1
            if skala != a.faktor:
                y = F.interpolate(y.float(), size=(ZH, ZB), mode="area")
        else:
            y = F.interpolate(x.float(), size=(ZH, ZB), mode="bicubic", align_corners=False)
        y = y.clamp(0, 1).mul(255).round().byte().squeeze(0).permute(1, 2, 0).contiguous().cpu().numpy()
        kod.stdin.write(y.tobytes())
        n += 1
        if n % 25 == 0:
            print(json.dumps({"bild": n, "modell_bilder": modell_bilder,
                              "s_pro_bild": round((time.time() - t0) / n, 3)}), flush=True)
        if a.bis_bild and n >= a.bis_bild:
            break
    dek.stdout.close()
    dek.wait()
    kod.stdin.close()
    if kod.wait() != 0:
        sys.exit("ffmpeg (Kodieren) fehlgeschlagen")
    print(json.dumps({"fertig": n, "modell_bilder": modell_bilder, "sekunden": round(time.time() - t0, 1)}),
          flush=True)


if __name__ == "__main__":
    main()
