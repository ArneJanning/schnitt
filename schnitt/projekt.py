"""Projektordner und gemeinsame Hilfen."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

WURZEL = Path(os.environ.get("SCHNITT_WURZEL", Path.home() / "Videos" / "schnitt"))
VIDEO_ENDUNGEN = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts"}
AUDIO_ENDUNGEN = {".m4a", ".mp3", ".wav", ".flac", ".aac", ".ogg", ".opus", ".aif", ".aiff"}


class Fehler(Exception):
    """Erwarteter Fehler mit verstaendlicher Meldung (kein Stacktrace an pi)."""


class Projekt:
    def __init__(self, name_oder_pfad: str):
        p = Path(name_oder_pfad)
        self.ordner = p if (p.is_absolute() or p.exists()) else WURZEL / name_oder_pfad
        if not self.ordner.is_dir():
            raise Fehler(f"Projekt nicht gefunden: {self.ordner}")
        self.roh = self.ordner / "roh"
        self.musik_ordner = self.ordner / "musik"
        self.analyse = self.ordner / "analyse"
        self.ausgabe = self.ordner / "ausgabe"
        self.schnitt_datei = self.ordner / "schnitt.json"
        self.gen = self.ordner / "gen"            # generierte Clips (schnitt-cli generieren)
        self.hoch = self.ordner / "hoch"          # hochskalierte Originale (schnitt-cli hochskalieren)
        for d in (self.analyse, self.ausgabe, self.ordner / "grafik"):
            d.mkdir(exist_ok=True)

    # -- Dateien ---------------------------------------------------------------
    def clips(self) -> list[Path]:
        return sorted(p for p in self.roh.iterdir() if p.suffix.lower() in VIDEO_ENDUNGEN)

    def gen_clips(self) -> list[Path]:
        if not self.gen.is_dir():
            return []
        return sorted(p for p in self.gen.iterdir()
                      if p.suffix.lower() in VIDEO_ENDUNGEN and not p.name.endswith(".tmp.mp4"))

    def alle_clips(self) -> list[tuple[str, Path]]:
        """(Name in clips.json, Datei): Rohclips heissen wie die Datei, generierte 'gen/<datei>'."""
        return [(p.name, p) for p in self.clips()] + [(f"gen/{p.name}", p) for p in self.gen_clips()]

    def quelle(self, name: str) -> Path:
        return self.ordner / name if name.startswith("gen/") else self.roh / name

    def musik(self) -> Path | None:
        if not self.musik_ordner.is_dir():
            return None
        m = sorted(p for p in self.musik_ordner.iterdir() if p.suffix.lower() in AUDIO_ENDUNGEN)
        if len(m) > 1:
            raise Fehler(f"Mehrere Musikdateien in {self.musik_ordner}: {[x.name for x in m]}")
        return m[0] if m else None

    def lies(self, name: str) -> dict:
        f = self.analyse / name
        if not f.exists():
            raise Fehler(f"{name} fehlt – zuerst den passenden Befehl ausführen")
        return json.loads(f.read_text())

    def schreib(self, name: str, daten: dict) -> Path:
        f = self.analyse / name
        f.write_text(json.dumps(daten, ensure_ascii=False, indent=1))
        return f

    def relativ(self, p: Path) -> str:
        return str(p.relative_to(self.ordner))


def ffprobe(pfad: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(pfad)],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise Fehler(f"ffprobe scheitert an {pfad.name}: {r.stderr.strip()[:200]}")
    return json.loads(r.stdout)


def ffmpeg(args: list[str], beschreibung: str) -> None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise Fehler(f"ffmpeg ({beschreibung}): {r.stderr.strip()[-400:]}")


def pruefe_werkzeuge() -> None:
    for w in ("ffmpeg", "ffprobe"):
        if not shutil.which(w):
            raise Fehler(f"{w} fehlt")
