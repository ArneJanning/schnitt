"""stand: Arbeitsstaende eines Projekts mit git im Projektordner.

Versioniert wird nur, was eine Fassung ausmacht: schnitt.json, analyse/*.json und pis Hilfsskripte,
grafik/ (Titel), gen/*.json (Prompts, Kosten). Nicht: Rohmaterial, Musik, Proxys, Bilder, Ausgabe,
hochskalierte und generierte Videos (gross; generierte bleiben im Ordner liegen).
Jede Vorschau und jede Endfassung sichert den Stand automatisch, damit alles, was die Regie gesehen hat,
wiederherstellbar ist. Benannte Staende (z. B. an-kundin-1) sind git-Tags.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .projekt import Fehler, Projekt

IGNORIEREN = """# schnitt: nur die Fassung versionieren, keine Medien
roh/
musik/
hoch/
ausgabe/
gen/*
!gen/*.json
analyse/proxy/
analyse/bilder/
analyse/sitzungen/
analyse/stand-*.json
analyse/letzter-render-*.txt
*.jpg
*.png
*.mp4
*.mov
*.MOV
*.MP4
*.webm
*.~*~
__pycache__/
!grafik/**
grafik/gen/
"""


def _git(pr: Projekt, *args: str, pruefen: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(pr.ordner), *args], capture_output=True, text=True)
    if pruefen and r.returncode != 0:
        raise Fehler(f"git {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def aktiv(pr: Projekt) -> bool:
    return shutil.which("git") is not None and (pr.ordner / ".git").is_dir()


def einrichten(pr: Projekt) -> bool:
    """git im Projektordner anlegen (idempotent). True, wenn neu angelegt."""
    if not shutil.which("git"):
        raise Fehler("git fehlt")
    gi = pr.ordner / ".gitignore"
    if not gi.exists():
        gi.write_text(IGNORIEREN)
    if (pr.ordner / ".git").is_dir():
        return False
    _git(pr, "init", "-q", "-b", "main")
    # lokale Identitaet: Staende sind Werkstattnotizen, kein Autorenwerk
    _git(pr, "config", "user.name", "schnitt")
    _git(pr, "config", "user.email", "schnitt@localhost")
    return True


def sichern(pr: Projekt, nachricht: str, name: str | None = None) -> str | None:
    """Aktuellen Stand festhalten; Kurz-Hash oder None, wenn sich nichts geaendert hat."""
    einrichten(pr)
    if name is not None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name):
            raise Fehler("Name nur aus a-z, 0-9, . _ - (z. B. an-kundin-1)")
        if _git(pr, "rev-parse", "-q", "--verify", f"refs/tags/{name}", pruefen=False).returncode == 0:
            raise Fehler(f"Stand {name!r} gibt es schon – anderen Namen wählen")
    _git(pr, "add", "-A")
    neu = _git(pr, "diff", "--cached", "--quiet", pruefen=False).returncode != 0
    if neu:
        _git(pr, "commit", "-q", "-m", nachricht)
    elif _git(pr, "rev-parse", "-q", "--verify", "HEAD", pruefen=False).returncode != 0:
        return None                                   # leeres Projekt, nichts zu sichern
    if name:
        _git(pr, "tag", "-a", name, "-m", nachricht)
    return _git(pr, "rev-parse", "--short", "HEAD").stdout.strip() if (neu or name) else None


def auto(pr: Projekt, nachricht: str) -> None:
    """Stillschweigend sichern (Vorschau/Endfassung); ohne git einfach nichts tun."""
    if shutil.which("git"):
        try:
            sichern(pr, nachricht)
        except Fehler:
            pass


def staende(pr: Projekt, anzahl: int = 30) -> list[dict]:
    if not aktiv(pr):
        return []
    r = _git(pr, "log", f"-{anzahl}", "--date=format:%d.%m. %H:%M", "--format=%h%x09%ad%x09%D%x09%s",
             pruefen=False)
    aus = []
    for z in r.stdout.splitlines():
        h, datum, refs, text = (z.split("\t") + ["", "", "", ""])[:4]
        namen = [x.strip()[5:] for x in refs.split(",") if x.strip().startswith("tag: ")]
        aus.append({"stand": h, "datum": datum, "namen": namen, "nachricht": text})
    return aus


def _aufloesen(pr: Projekt, stand: str) -> str:
    r = _git(pr, "rev-parse", "-q", "--verify", f"{stand}^{{commit}}", pruefen=False)
    if r.returncode != 0:
        raise Fehler(f"Stand {stand!r} unbekannt – `schnitt-cli staende .` zeigt alle")
    return r.stdout.strip()


def liste_aus_stand(pr: Projekt, stand: str) -> Path:
    """schnitt.json eines Stands nach analyse/stand-<stand>.json (zum Rendern mit --liste)."""
    if not aktiv(pr):
        raise Fehler("Projekt hat noch keine Stände – `schnitt-cli stand . \"…\"`")
    c = _aufloesen(pr, stand)
    r = _git(pr, "show", f"{c}:schnitt.json", pruefen=False)
    if r.returncode != 0:
        raise Fehler(f"Stand {stand!r} enthält keine schnitt.json")
    ziel = pr.analyse / f"stand-{re.sub(r'[^A-Za-z0-9._-]', '_', stand)}.json"
    ziel.write_text(r.stdout)
    return ziel


def zurueck(pr: Projekt, stand: str) -> str:
    """Arbeitsdateien auf einen Stand zuruecksetzen; der aktuelle wird vorher gesichert."""
    if not aktiv(pr):
        raise Fehler("Projekt hat noch keine Stände")
    c = _aufloesen(pr, stand)
    sichern(pr, f"vor Rückkehr zu {stand} (automatisch)")
    _git(pr, "restore", f"--source={c}", "--worktree", "--staged", "--", ".")
    sichern(pr, f"zurück zu {stand}")
    return c[:7]
