"""generieren: kurze Zwischenschnitte per Videomodell (OpenRouter /api/v1/videos) -> gen/<name>.mp4.

Gedacht fuer Atmosphaere ohne Personen (Testlauf 2026-12-11, docs/generativ-test.md): generiertes
Spielen (Finger, Bogen) ist physikalisch falsch und passt nicht zur Musik.
Kosten: Schluessel aus OPENROUTER_API_KEY oder ~/.pi/agent/auth.json; je Projekt hoechstens SCHNITT_GEN_BUDGET $ (Vorgabe 5),
gezaehlt aus gen/*.json. Neben jedem Clip liegt gen/<name>.json (Anfrage, Antwort, Kosten).
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .projekt import Fehler, Projekt, ffmpeg

API = "https://openrouter.ai/api/v1"
MODELL = "google/veo-3.1-fast"
ENDZUSTAENDE = ("completed", "failed", "cancelled", "expired")


def _schluessel() -> str:
    if os.environ.get("OPENROUTER_API_KEY"):
        return os.environ["OPENROUTER_API_KEY"]
    try:
        return json.loads((Path.home() / ".pi/agent/auth.json").read_text())["openrouter"]["key"]
    except (OSError, KeyError, ValueError) as e:
        raise Fehler(f"kein OpenRouter-Schlüssel (OPENROUTER_API_KEY oder ~/.pi/agent/auth.json): {e}")


def http(methode: str, url: str, daten: dict | None = None, roh: bool = False):
    req = urllib.request.Request(url, method=methode,
                                 data=json.dumps(daten).encode() if daten is not None else None,
                                 headers={"Authorization": f"Bearer {_schluessel()}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            b = r.read()
            return b if roh else json.loads(b)
    except urllib.error.HTTPError as e:
        raise Fehler(f"OpenRouter HTTP {e.code}: {e.read().decode(errors='replace')[:600]}")
    except urllib.error.URLError as e:
        raise Fehler(f"OpenRouter nicht erreichbar: {e.reason}")


def ausgegeben(pr: Projekt) -> float:
    summe = 0.0
    for j in pr.gen.glob("*.json") if pr.gen.is_dir() else []:
        try:
            summe += float((json.loads(j.read_text()).get("antwort", {}).get("usage") or {}).get("cost") or 0)
        except ValueError:
            pass
    return summe


def startbild(pr: Projekt, angabe: str, ziel: Path) -> Path:
    """'IMG_3266.MP4@11.0' (Bild aus Originalclip) oder Pfad relativ zum Projekt."""
    m = re.fullmatch(r"(.+)@([0-9.]+)", angabe)
    if m:
        quelle = pr.quelle(m.group(1))
        if not quelle.exists():
            raise Fehler(f"Clip für Startbild fehlt: {quelle}")
        ffmpeg(["-ss", m.group(2), "-i", str(quelle), "-frames:v", "1", "-q:v", "2", str(ziel)], "Startbild")
        return ziel
    p = pr.ordner / angabe
    if not p.exists():
        raise Fehler(f"Startbild fehlt: {p}")
    return p


def _modell_pruefen(modelle: list[dict], modell: str, format_: str, aufloesung: str, dauer: int) -> None:
    m = next((x for x in modelle if x["id"] == modell), None)
    if m is None:
        raise Fehler(f"unbekanntes Videomodell {modell}")
    for wert, feld in ((format_, "supported_aspect_ratios"), (aufloesung, "supported_resolutions"),
                       (dauer, "supported_durations")):
        erlaubt = m.get(feld)
        if erlaubt and wert not in erlaubt:
            raise Fehler(f"{modell}: {wert} nicht möglich, erlaubt {erlaubt}")


def generieren(pr: Projekt, name: str, prompt: str, start: str | None = None, dauer: int = 6,
               modell: str = MODELL, aufloesung: str = "1080p", budget: float | None = None,
               melde: Callable[[str], None] = print, warte: float = 15.0) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise Fehler("Name nur aus a-z, 0-9, _ und - (wird zu gen/<name>.mp4)")
    pr.gen.mkdir(exist_ok=True)
    ziel = pr.gen / f"{name}.mp4"
    if ziel.exists():
        raise Fehler(f"{pr.relativ(ziel)} gibt es schon – anderen Namen wählen")
    budget = float(os.environ.get("SCHNITT_GEN_BUDGET", 5.0)) if budget is None else budget
    schon = ausgegeben(pr)
    if schon >= budget:
        raise Fehler(f"Budget des Projekts erschöpft: {schon:.2f} von {budget:.2f} $ – Regie fragen")
    d = json.loads(pr.schnitt_datei.read_text()) if pr.schnitt_datei.exists() else {}
    f = d.get("format", {"breite": 1080, "hoehe": 1920})
    format_ = "9:16" if f["hoehe"] > f["breite"] else ("16:9" if f["breite"] > f["hoehe"] else "1:1")
    _modell_pruefen(http("GET", f"{API}/videos/models")["data"], modell, format_, aufloesung, dauer)
    rest = http("GET", f"{API}/key")["data"].get("limit_remaining")
    if rest is not None and rest < 1.0:
        raise Fehler(f"OpenRouter-Schlüssel fast leer ({rest:.2f} $) – Regie fragen")

    body: dict = {"model": modell, "prompt": prompt, "duration": dauer, "resolution": aufloesung,
                  "aspect_ratio": format_, "generate_audio": False}
    protokoll: dict = {"anfrage": dict(body), "start": start}
    if start:
        bild = startbild(pr, start, pr.gen / f"{name}.start.jpg")
        uri = "data:image/jpeg;base64," + base64.b64encode(bild.read_bytes()).decode()
        body["frame_images"] = [{"type": "image_url", "image_url": {"url": uri}, "frame_type": "first_frame"}]
    t0 = time.time()
    job = http("POST", f"{API}/videos", body)
    melde(f"Auftrag {job.get('id')} angenommen ({modell}, {dauer} s {aufloesung} {format_})")
    st = job
    while st.get("status") not in ENDZUSTAENDE:
        time.sleep(warte)
        st = http("GET", job["polling_url"])
        if time.time() - t0 > 1800:
            raise Fehler(f"nach 30 min nicht fertig; Auftrag läuft weiter: {job['polling_url']}")
    protokoll["antwort"] = {k: v for k, v in st.items() if k != "urls"}
    protokoll["sekunden"] = round(time.time() - t0)
    ziel.with_suffix(".json").write_text(json.dumps(protokoll, ensure_ascii=False, indent=1))
    if st["status"] != "completed":
        raise Fehler(f"Generierung {st['status']}: {st.get('error')}")
    tmp = ziel.with_suffix(".tmp.mp4")
    tmp.write_bytes(http("GET", st["unsigned_urls"][0], roh=True))
    tmp.rename(ziel)
    kosten = (st.get("usage") or {}).get("cost")
    melde(f"-> {pr.relativ(ziel)}  {kosten} $  ({protokoll['sekunden']} s); "
          f"Projekt gesamt {ausgegeben(pr):.2f} von {budget:.2f} $")
    from .sichten import sichten
    sichten(pr, nur=[f"gen/{ziel.name}"])
    return ziel
