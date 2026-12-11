"""sichten: Clip-Daten, Proxys, Szenenwechsel, Bilder fuer Claude."""
from __future__ import annotations

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .projekt import Fehler, Projekt, ffmpeg, ffprobe

PROXY_BREITE = 540          # Vorschau hochkant 540x960
FPS = 30
BILD_ABSTAND = 2.0          # Sekunden zwischen Einzelbildern
BILD_BREITE = 512


def _zahl(x, vorgabe=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return vorgabe


def metadaten(pfad: Path) -> dict:
    d = ffprobe(pfad)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    if v is None:
        raise Fehler(f"{pfad.name}: keine Videospur")
    rot = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rot = int(sd["rotation"])
    b, h = v["width"], v["height"]
    if abs(rot) % 180 == 90:
        b, h = h, b
    n, dd = (int(x) for x in v.get("avg_frame_rate", "0/1").split("/"))
    tags = d["format"].get("tags", {})
    return {
        "dauer": round(_zahl(d["format"].get("duration")), 3),
        "breite": b, "hoehe": h,
        "ausrichtung": "hoch" if h > b else ("quer" if b > h else "quadratisch"),
        "fps": round(n / dd, 3) if dd else None,
        "codec": v["codec_name"],
        "hdr": v.get("color_transfer") in ("smpte2084", "arib-std-b67"),
        "ton": a is not None,
        # Startzeiten in Dateizeit: Tonanalyse misst ab erstem Tonsample, geschnitten
        # wird relativ zum Dateistart -> render rechnet mit (ton_start - datei_start).
        "datei_start": _zahl(d["format"].get("start_time")),
        "ton_start": _zahl(a.get("start_time")) if a else None,
        "bild_start": _zahl(v.get("start_time")),
        "aufnahme": tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time"),
    }


def proxy(clip: Path, ziel: Path, meta: dict) -> None:
    if ziel.exists() and ziel.stat().st_mtime > clip.stat().st_mtime:
        return
    # Hochkant: Breite 540; quer: Hoehe 540 -- kleinste Seite 540, gerade Werte
    skal = f"scale={PROXY_BREITE}:-2" if meta["hoehe"] >= meta["breite"] else f"scale=-2:{PROXY_BREITE}"
    tmp = ziel.with_suffix(".tmp.mp4")
    farbe = ",zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable,zscale=t=bt709:m=bt709:r=tv" if meta["hdr"] else ""
    ffmpeg(["-i", str(clip), "-vf", f"fps={FPS}{farbe},{skal},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-g", str(FPS),
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)], f"Proxy {clip.name}")
    tmp.rename(ziel)


def szenen(datei: Path, schwelle: float = 0.3) -> list[float]:
    r = subprocess.run(["ffmpeg", "-nostdin", "-i", str(datei), "-vf",
                        f"select='gt(scene,{schwelle})',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    return [round(float(t), 2) for t in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def dunkel_oder_ruhig(datei: Path) -> list[dict]:
    """Schwarze Stellen (z. B. Daumen vor der Linse)."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-i", str(datei), "-vf", "blackdetect=d=0.3:pix_th=0.12",
                        "-an", "-f", "null", "-"], capture_output=True, text=True)
    return [{"von": round(float(a), 2), "bis": round(float(b), 2), "art": "dunkel"}
            for a, b in re.findall(r"black_start:([0-9.]+) black_end:([0-9.]+)", r.stderr)]


def bilder(datei: Path, ordner: Path, dauer: float) -> list[dict]:
    ordner.mkdir(parents=True, exist_ok=True)
    for alt in ordner.glob("*.jpg"):
        alt.unlink()
    ffmpeg(["-i", str(datei), "-vf", f"fps=1/{BILD_ABSTAND},scale={BILD_BREITE}:-2", "-q:v", "4",
            str(ordner / "b%03d.jpg")], f"Bilder {datei.name}")
    # Uebersicht: alle Bilder klein auf einem Blatt (ein Blick fuer Claude)
    n = max(1, len(list(ordner.glob("b*.jpg"))))
    spalten = 6
    zeilen = (n + spalten - 1) // spalten
    ffmpeg(["-i", str(datei), "-frames:v", "1", "-vf",
            f"fps=1/{BILD_ABSTAND},scale=200:-2,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize=18:"
            f"fontcolor=white:box=1:boxcolor=black@0.6,tile={spalten}x{zeilen}:padding=4:margin=4",
            "-q:v", "4", str(ordner / "uebersicht.jpg")], f"Übersicht {datei.name}")
    return [{"t": round(i * BILD_ABSTAND, 2), "bild": f.name}
            for i, f in enumerate(sorted(ordner.glob("b*.jpg")))]


def sichten(pr: Projekt, parallel: int = 3, nur: list[str] | None = None) -> dict:
    """Alle Clips (roh/ und gen/) sichten. nur=[Namen]: nur diese neu, Rest aus clips.json."""
    clips = pr.alle_clips()
    if not pr.clips():
        raise Fehler(f"Keine Clips in {pr.roh}")
    alt: dict[str, dict] = {}
    if nur is not None and (pr.analyse / "clips.json").exists():
        alt = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    neu_zu = [(n, p) for n, p in clips if nur is None or n in nur or n not in alt]
    proxy_ordner = pr.analyse / "proxy"
    proxy_ordner.mkdir(exist_ok=True)

    def arbeite(np_: tuple[str, Path]) -> dict:
        name, c = np_
        m = metadaten(c)
        stamm = ("gen-" if name.startswith("gen/") else "") + c.stem
        p = proxy_ordner / (stamm + ".mp4")
        proxy(c, p, m)
        pm = metadaten(p)
        return {
            "clip": name, **m,
            "proxy": pr.relativ(p),
            "proxy_datei_start": pm["datei_start"], "proxy_ton_start": pm["ton_start"],
            "szenenwechsel": szenen(p),
            "dunkel": dunkel_oder_ruhig(p),
            "bilder_ordner": pr.relativ(pr.analyse / "bilder" / stamm),
            "bilder": bilder(p, pr.analyse / "bilder" / stamm, m["dauer"]),
            "uebersicht": pr.relativ(pr.analyse / "bilder" / stamm / "uebersicht.jpg"),
        }

    with ThreadPoolExecutor(max_workers=parallel) as ex:
        frisch = {e["clip"]: e for e in ex.map(arbeite, neu_zu)}
    eintraege = [frisch.get(n) or alt[n] for n, _ in clips]
    musik = pr.musik()
    daten = {
        "clips": eintraege,
        "musik": pr.relativ(musik) if musik else None,
        "musik_meta": metadaten_audio(musik) if musik else None,
        "hinweis": "Bilder alle %.0f s aus dem Proxy; 'uebersicht' zeigt einen Clip auf einem Blatt. "
                   "Clips 'gen/…' sind mit schnitt-cli generieren erzeugt (nur frei verwendbar)." % BILD_ABSTAND,
    }
    pr.schreib("clips.json", daten)
    return daten


def metadaten_audio(pfad: Path) -> dict:
    d = ffprobe(pfad)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    if a is None:
        raise Fehler(f"{pfad.name}: keine Tonspur")
    tags = d["format"].get("tags", {})
    return {"dauer": round(float(d["format"]["duration"]), 3), "codec": a["codec_name"],
            "titel": tags.get("title"), "kuenstler": tags.get("artist")}
