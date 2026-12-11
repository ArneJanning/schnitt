"""hochskalieren: niedrig aufgeloeste Originalclips lokal mit Real-ESRGAN (dGPU) verdoppeln.

-> hoch/<stamm>.mp4 + hoch/<stamm>.json. Mit dem Modell gerechnet werden nur die Stellen, die die
Schnittliste benutzt (+/- RAND s), der Rest wird nur bikubisch vergroessert (Datei bleibt
vollstaendig, Zeitachse gleich). `rendern` (Endfassung) nimmt die hochskalierte Datei je Segment,
wenn das JSON zum unveraenderten Original passt UND das Segment in einem gerechneten Bereich
liegt -- sonst roh/<clip>. Dann vertragen auch 1080er-Clips Zooms bis ~2.0.
Achtung (Vergleich 2026-12-11): das Modell erfindet Details; bei Gesichtern (Augen!) hinsehen. Zeitachse: feste Bildrate = mittlere Rate des Originals; vorher
wird geprueft, dass kein Originalbild mehr als 2 ms davon abweicht (iPhone: <= 1 ms).
Einrichtung: bin/hochskalieren-einrichten (venv mit torch+spandrel, Modelle; NVIDIA-GPU noetig).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Callable

from .projekt import Fehler, Projekt, ffprobe

def _basis() -> Path:
    if os.environ.get("SCHNITT_HOCH"):
        return Path(os.environ["SCHNITT_HOCH"])
    alt = Path.home() / ".local/share/arsenal/hochskalieren"      # aeltere Einrichtung (arsenal)
    return alt if alt.exists() else Path.home() / ".local/share/schnitt/hochskalieren"


BASIS = _basis()
MODELLE = {"x2plus": "RealESRGAN_x2plus.pth", "general": "realesr-general-x4v3.pth"}
MODELL = "general"
WORKER = Path(__file__).resolve().parent.parent / "werkzeuge" / "esrgan_video.py"
GRENZE_PIXEL = 1440          # kuerzere Seite darunter -> lohnt sich


def zeitachse(datei: Path) -> tuple[str, int, float]:
    """(fps als Bruch, Bildzahl, max. Abweichung in s) aus den Paket-Zeitstempeln."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "packet=pts_time", "-of", "csv=p=0", str(datei)], capture_output=True, text=True)
    t = sorted(float(x) for x in r.stdout.split() if x.strip() and x != "N/A")
    if len(t) < 2:
        raise Fehler(f"{datei.name}: keine Zeitstempel")
    rate = Fraction(len(t) - 1) / Fraction(t[-1] - t[0]).limit_denominator(1_000_000)
    rate = rate.limit_denominator(100_000)
    abw = max(abs(ti - (t[0] + i / float(rate))) for i, ti in enumerate(t))
    if t[0] > 0.001:
        raise Fehler(f"{datei.name}: erstes Bild bei {t[0]:.3f} s – Zeitachse würde sich verschieben")
    return f"{rate.numerator}/{rate.denominator}", len(t), abw


RAND = 1.0                   # Sekunden Modell-Rechnung vor/nach jedem benutzten Stueck


def gueltig(pr: Projekt, clip: str, von: float | None = None, bis: float | None = None) -> Path | None:
    """hochskalierte Datei, falls zum aktuellen Original passend und (von/bis in Dateizeit
    angegeben) dieser Ausschnitt mit dem Modell gerechnet ist."""
    if clip.startswith("gen/"):
        return None
    stamm = Path(clip).stem
    z, j = pr.hoch / f"{stamm}.mp4", pr.hoch / f"{stamm}.json"
    if not (z.exists() and j.exists()):
        return None
    try:
        info = json.loads(j.read_text())
    except ValueError:
        return None
    o = pr.roh / clip
    if info.get("quelle") != clip or info.get("groesse") != o.stat().st_size:
        return None
    if von is not None and info.get("bereiche") is not None:
        if not any(a <= von + 0.001 and bis - 0.001 <= b for a, b in info["bereiche"]):
            return None
    return z


def bereiche_im_schnitt(pr: Projekt) -> dict[str, list[list[float]]]:
    """Je Rohclip die von der Schnittliste benutzten Stellen in Dateizeit (wie render sie liest)."""
    d = json.loads(pr.schnitt_datei.read_text())
    clips = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    dgs = {x["id"]: x for x in pr.lies("ton.json")["durchgaenge"]} if (pr.analyse / "ton.json").exists() else {}
    roh: dict[str, list[list[float]]] = {}
    from .liste import quellen
    for _, s in quellen(d):
        tempo = float(s.get("effekt", {}).get("tempo", 1.0))
        if "durchgang" in s:
            dg = dgs.get(s["durchgang"])
            if not dg:
                continue
            name = dg["clip"]
            c = clips[name]
            pos = (c["ton_start"] or 0.0) - c["datei_start"] + dg["ab"] + s["von"] + s.get("korrektur_ms", 0) / 1000
        else:
            name = s.get("clip", "")
            if name.startswith("gen/") or name not in clips:
                continue
            pos = float(s["clip_ab"])
        roh.setdefault(name, []).append([pos, pos + (s["bis"] - s["von"]) * tempo])
    aus = {}
    for name, liste in roh.items():
        liste.sort()
        zus: list[list[float]] = []
        for a, b in liste:
            a, b = max(0.0, a - RAND), b + RAND
            if zus and a <= zus[-1][1]:
                zus[-1][1] = max(zus[-1][1], b)
            else:
                zus.append([a, b])
        aus[name] = [[round(a, 3), round(b, 3)] for a, b in zus]
    return aus


def benutzte_clips(pr: Projekt) -> list[str]:
    return list(bereiche_im_schnitt(pr))


def _gpu(an: bool) -> bool:
    """dGPU per arsenal-cuda schalten; gibt zurueck, ob sie vorher an war."""
    cuda = shutil.which("arsenal-cuda")
    if not cuda:
        return True
    vorher = "nicht geladen" not in subprocess.run([cuda, "status"], capture_output=True, text=True).stdout
    if an and not vorher:
        r = subprocess.run([cuda, "on"], capture_output=True, text=True, check=False)
        if r.returncode != 0:
            raise Fehler("dGPU lässt sich nicht einschalten (arsenal-cuda on): "
                         f"{(r.stderr or r.stdout).strip()[-300:]} – nach Kernel-Update neu starten?")
    return vorher


def hochskalieren(pr: Projekt, clips: list[str] | None = None, faktor: int = 2, modell: str = MODELL,
                  bis_bild: int = 0, melde: Callable[[str], None] = print, geraet: str = "cuda",
                  ganz: bool = False) -> list[Path]:
    py = BASIS / "venv" / "bin" / "python"
    gewicht = BASIS / "modelle" / MODELLE[modell]
    if not py.exists() or not gewicht.exists():
        raise Fehler(f"Hochskalieren nicht eingerichtet ({BASIS}) – bin/hochskalieren-einrichten ausführen")
    meta = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    if clips is None:
        clips = [c for c in benutzte_clips(pr) if min(meta[c]["breite"], meta[c]["hoehe"]) < GRENZE_PIXEL]
        if not clips:
            melde("kein benutzter Clip unter %d px – nichts zu tun" % GRENZE_PIXEL)
            return []
    noetig = {} if ganz else bereiche_im_schnitt(pr)
    pr.hoch.mkdir(exist_ok=True)
    war_an = _gpu(True) if geraet == "cuda" else True
    fertig = []
    try:
        for clip in clips:
            if clip not in meta or clip.startswith("gen/"):
                raise Fehler(f"unbekannter oder generierter Clip: {clip}")
            if meta[clip]["hdr"]:
                raise Fehler(f"{clip}: HDR wird nicht hochskaliert")
            bereiche = None if ganz else noetig.get(clip, [])
            if not ganz and not bereiche:
                melde(f"{clip}: wird im Schnitt nicht benutzt – übersprungen (sonst --ganz)")
                continue
            vorhanden = gueltig(pr, clip)
            if vorhanden and not bis_bild and (bereiche is None and json.loads(
                    vorhanden.with_suffix(".json").read_text()).get("bereiche") is None
                    or bereiche is not None and all(gueltig(pr, clip, a, b) for a, b in bereiche)):
                melde(f"{clip}: schon hochskaliert")
                fertig.append(vorhanden)
                continue
            o = pr.roh / clip
            rate, bilder, abw = zeitachse(o)
            if abw > 0.002:
                raise Fehler(f"{clip}: Bildrate schwankt um {abw * 1000:.1f} ms – feste Rate würde Sync kosten")
            stamm = o.stem
            ziel = pr.hoch / (f"{stamm}.test.mp4" if bis_bild else f"{stamm}.mp4")
            tmp = ziel.with_suffix(".tmp.mp4")
            dauer_m = sum(b - a for a, b in bereiche) if bereiche else bilder / float(Fraction(rate))
            melde(f"{clip}: {bilder} Bilder, {meta[clip]['breite']}x{meta[clip]['hoehe']} -> x{faktor} "
                  f"({modell}), Rate {rate} (Abweichung {abw * 1000:.1f} ms), Modell auf {dauer_m:.1f} s")
            befehl = [str(py), str(WORKER), str(o), str(tmp), "--modell", str(gewicht), "--faktor", str(faktor),
                      "--fps", rate, "--breite", str(meta[clip]["breite"]), "--hoehe", str(meta[clip]["hoehe"])]
            if bis_bild:
                befehl += ["--bis-bild", str(bis_bild)]
            if bereiche:
                befehl += ["--bereiche", ",".join(f"{a}-{b}" for a, b in bereiche)]
            if geraet != "cuda":
                befehl += ["--geraet", geraet, "--kodierer", "libx264"]
            p = subprocess.Popen(befehl, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for zeile in p.stdout:
                try:
                    j = json.loads(zeile)
                except ValueError:
                    continue
                if "bild" in j and j["bild"] % 250 == 0:
                    melde(f"  {j['bild']}/{bilder} Bilder ({j['modell_bilder']} mit Modell), "
                          f"{j['s_pro_bild']} s/Bild im Schnitt")
            if p.wait() != 0:
                tmp.unlink(missing_ok=True)
                raise Fehler(f"Hochskalieren {clip}: {p.stderr.read().strip()[-500:]}")
            tmp.rename(ziel)
            if not bis_bild:
                n_aus = int(ffprobe(ziel)["streams"][0].get("nb_frames") or 0)
                if n_aus and n_aus != bilder:
                    raise Fehler(f"{clip}: {n_aus} statt {bilder} Bilder geschrieben")
                ziel.with_suffix(".json").write_text(json.dumps(
                    {"quelle": clip, "groesse": o.stat().st_size, "modell": MODELLE[modell], "faktor": faktor,
                     "fps": rate, "bilder": bilder, "abweichung_ms": round(abw * 1000, 2),
                     "bereiche": bereiche}, indent=1))
            fertig.append(ziel)
    finally:
        if not war_an and shutil.which("arsenal-cuda"):
            subprocess.run(["arsenal-cuda", "off"], capture_output=True, check=False)
    return fertig
