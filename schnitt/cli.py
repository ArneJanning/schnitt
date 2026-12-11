"""schnitt <befehl> <projekt> — Kern-CLI (von pi, Tests und spaeter der Webseite benutzt)."""
from __future__ import annotations

import argparse
import json
import sys
import time

from .projekt import Fehler, Projekt, pruefe_werkzeuge


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="schnitt", description=__doc__)
    sub = ap.add_subparsers(dest="befehl", required=True)
    for name, hilfe in [
        ("sichten", "Clip-Daten, Proxys, Szenen, Bilder -> analyse/clips.json"),
        ("ton", "Lage des Musikstuecks in jedem Clip -> analyse/ton.json"),
        ("takt", "Tempo, Taktschlaege, Abschnitte -> analyse/takt.json"),
        ("entwurf", "Grundentwurf auf den Takt -> schnitt.json"),
        ("pruefen", "Schnittliste pruefen"),
        ("vorschau", "schnell aus Proxys rendern -> ausgabe/vorschau.mp4"),
        ("rendern", "Endfassung aus Originalen -> ausgabe/final-9x16.mp4"),
        ("kontrolle", "Synchronitaet der Schnittliste mit dem Clipton pruefen"),
        ("status", "Ueberblick ueber das Projekt"),
        ("stand", "Arbeitsstand sichern (git im Projektordner), optional mit Namen"),
        ("staende", "gesicherte Arbeitsstaende auflisten"),
        ("zurueck", "Arbeitsdateien auf einen Stand zuruecksetzen (aktueller wird vorher gesichert)"),
        ("generieren", "Zwischenschnitt per Videomodell (OpenRouter, kostet Geld) -> gen/<name>.mp4"),
        ("hochskalieren", "Originalclips lokal hochskalieren (Real-ESRGAN, dGPU) -> hoch/<clip>.mp4"),
    ]:
        p = sub.add_parser(name, help=hilfe)
        p.add_argument("projekt", help="Name unter $SCHNITT_WURZEL (~/Videos/schnitt) oder Pfad")
        if name == "entwurf":
            p.add_argument("--takte", type=int, default=1, help="Wechsel alle N Takte (Vorgabe 1)")
            p.add_argument("--ueberschreiben", action="store_true")
        if name == "generieren":
            p.add_argument("name", help="Dateiname ohne Endung, z. B. atmo-baum")
            p.add_argument("--prompt", required=True, help="Bildbeschreibung (englisch, ohne Personen)")
            p.add_argument("--start", help="Startbild: CLIP@sekunde oder Bilddatei im Projekt")
            p.add_argument("--dauer", type=int, default=6)
            p.add_argument("--modell", default="google/veo-3.1-fast")
            p.add_argument("--aufloesung", default="1080p")
        if name == "hochskalieren":
            p.add_argument("clips", nargs="*", help="Clipnamen; leer = alle 1080er-Clips, die die Schnittliste benutzt")
            p.add_argument("--faktor", type=int, default=2, choices=[2])
            p.add_argument("--modell", default="general", choices=["general", "x2plus"],
                           help="general: schaerfer, erfindet mehr (Augen!); x2plus: glatter")
            p.add_argument("--ganz", action="store_true", help="ganzen Clip mit dem Modell rechnen (langsam)")
        if name in ("vorschau", "rendern"):
            p.add_argument("--liste", help="andere Schnittliste als schnitt.json")
            p.add_argument("--stand", help="gesicherten Stand rendern (Name oder Hash) -> vorschau-<stand>.mp4")
        if name == "stand":
            p.add_argument("nachricht", help="was diese Fassung ausmacht, ein Satz")
            p.add_argument("--name", help="Namen vergeben, z. B. an-kundin-1")
        if name == "zurueck":
            p.add_argument("ziel", help="Name oder Hash des Stands")
    a = ap.parse_args(argv)
    t0 = time.time()
    try:
        pruefe_werkzeuge()
        pr = Projekt(a.projekt)
        if a.befehl == "sichten":
            from .sichten import sichten
            d = sichten(pr)
            for c in d["clips"]:
                print(f"{c['clip']:16s} {c['dauer']:6.1f}s {c['breite']}x{c['hoehe']} {c['ausrichtung']:5s} "
                      f"{c['fps']} fps  Szenen {len(c['szenenwechsel'])}  Bilder {len(c['bilder'])}")
            print(f"-> analyse/clips.json; Übersichtsblätter: analyse/bilder/<clip>/uebersicht.jpg")
        elif a.befehl == "ton":
            from .ton import ton
            d = ton(pr)
            print(f"Betriebsart: {d['betriebsart']}  ({d['begruendung']})")
            for dg in d["durchgaenge"]:
                print(f"  {dg['id']:18s} Stück ab Clipsekunde {dg['ab']:7.3f}  Güte {dg['guete']:.2f}"
                      f"  fein {dg['fein_guete']:.2f}{'  TEILWEISE' if dg.get('teilweise') else ''}")
            for w in d["warnungen"]:
                print("  Warnung:", w)
        elif a.befehl == "takt":
            from .takt import takt
            d = takt(pr)
            print(f"Tempo {d['tempo']:.1f} BPM, {len(d['schlaege'])} Schläge, Takt-Eins ab {d['takte'][0]:.2f}s, "
                  f"Abschnitte {d['abschnitte']}")
        elif a.befehl == "entwurf":
            from .liste import entwurf
            d = entwurf(pr, takte=a.takte, ueberschreiben=a.ueberschreiben)
            print(f"{len(d['segmente'])} Segmente -> schnitt.json")
        elif a.befehl == "pruefen":
            from .liste import pruefen
            fehler = pruefen(pr)
            print("in Ordnung" if not fehler else "\n".join(fehler))
            return 0 if not fehler else 2
        elif a.befehl in ("vorschau", "rendern"):
            from .render import render
            ziel = render(pr, endfassung=(a.befehl == "rendern"), liste=a.liste, stand=a.stand)
            print(f"-> {pr.relativ(ziel)}")
        elif a.befehl == "kontrolle":
            from .render import kontrolle
            erg = kontrolle(pr)
            grenze = 1000 / json.loads(pr.schnitt_datei.read_text())["format"]["fps"]
            schlecht = [e for e in erg if e["versatz_ms"] is not None and abs(e["versatz_ms"]) > grenze]
            offen = [e for e in erg if e["versatz_ms"] is None]
            for e in erg:
                v = "nicht messbar" if e["versatz_ms"] is None else f"{e['versatz_ms']:+6.1f} ms"
                print(f"  Segment {e['segment']:2d} {e['durchgang']:18s} {v}  Schärfe {e['schaerfe']}"
                      f"{'  > 1 Bild!' if e in schlecht else ''}")
            if offen:
                print(f"  {len(offen)} Segment(e) zu kurz/zu nah am Clipende zum Messen – im Video ansehen")
            print(f"synchron (alle innerhalb eines Bildes = {grenze:.0f} ms)" if not schlecht else
                  f"{len(schlecht)} Segmente mehr als ein Bild versetzt – Durchgang prüfen")
            return 0 if not schlecht else 3
        elif a.befehl == "stand":
            from .stand import sichern
            h = sichern(pr, a.nachricht, a.name)
            print(f"gesichert: {h}{' als ' + a.name if a.name else ''}" if h else "nichts geändert – kein neuer Stand")
        elif a.befehl == "staende":
            from .stand import staende
            for x in staende(pr):
                print(f"{x['stand']}  {x['datum']}  {(', '.join(x['namen']) + '  ') if x['namen'] else ''}{x['nachricht']}")
        elif a.befehl == "zurueck":
            from .stand import zurueck
            print(f"Arbeitsdateien jetzt auf Stand {zurueck(pr, a.ziel)} – vorher wurde gesichert")
        elif a.befehl == "generieren":
            from .generieren import generieren
            generieren(pr, a.name, a.prompt, start=a.start, dauer=a.dauer, modell=a.modell,
                       aufloesung=a.aufloesung)
            print(f"gesichtet: analyse/bilder/gen-{a.name}/uebersicht.jpg – erst ansehen, dann frei schneiden "
                  f"mit \"clip\": \"gen/{a.name}.mp4\"")
        elif a.befehl == "hochskalieren":
            from .hochskalieren import hochskalieren
            for z in hochskalieren(pr, a.clips or None, faktor=a.faktor, modell=a.modell, ganz=a.ganz):
                print(f"-> {pr.relativ(z)}")
        elif a.befehl == "status":
            from .liste import status
            print(json.dumps(status(pr), ensure_ascii=False, indent=1))
    except Fehler as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 1
    print(f"({time.time() - t0:.0f} s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
