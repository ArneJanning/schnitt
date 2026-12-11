# schnitt — Videoschnitt mit pi (Entwurf, 2026-12-11)

## Zweck

Aus Rohclips (Handy, beliebige Ausrichtung) und einem Musikstück ein geschnittenes Video machen:
Claude sichtet die Clips, plant den Schnitt, das System rendert. Erster Fall: Promo-Video für eine
Geigerin, neun iPhone-Clips, eigenes Stück (33,4 s).

Bedienung heute: **die Regie im Terminal** (`bin/schnitt <projekt>` startet pi). Später (B): eine Webseite
für Dritte auf demselben Kern.

## Architektur

```
Oberfläche:   pi (heute)  |  Webseite über pi-RPC (später)
                   │ ruft auf
Kern:         schnitt <befehl> <projekt>      (Python-CLI, ~/src/schnitt)
                   │ liest/schreibt
Projekt:      $SCHNITT_WURZEL/<projekt>/ (Vorgabe ~/Videos/schnitt)
                roh/        Originalclips, schreibgeschützt
                musik/      Musikstück
                analyse/    clips.json, ton.json, takt.json, proxy/, bilder/
                schnitt.json  Schnittliste (Herzstück, versioniert: schnitt.json.~N~)
                grafik/     Titel/Abspann (HyperFrames, später)
                ausgabe/    vorschau.mp4, final-9x16.mp4, …
```

- **Kern = CLI + Dateien.** Kein Zustand im Prozess. Alles, was pi tut, kann eine Webseite genauso.
- **pi hat volle Freiheit** (bash, Dateien), weil nur lokal und eine Person Regie führt. Die CLI ist das bequeme,
  geprüfte Werkzeug, nicht die einzige Möglichkeit. Wissen über Ablauf und Regeln: Skill `skill/SKILL.md`.
- **Rendern:** ffmpeg ist der Kern (Schnitt, Takt, Zoom). HyperFrames (aktuelle Version, Skills via
  `npx skills add heygen-com/hyperframes`, Telemetrie aus) nur für Grafik als durchsichtige Ebene.
  Der HyperFrames-MCP ist gehostet (HeyGen-Konto) und wird nicht benutzt.

## Befehle

| Befehl | macht |
|---|---|
| `sichten` | ffprobe (Dauer, Ausrichtung nach Rotation, fps, Codec, Ton), Proxy je Clip (1080×1920 bzw. passend, H.264, 30 fps konstant), Szenenwechsel, Bilder alle ~2 s (512 px) für Claude → `analyse/clips.json` |
| `ton` | Lage des Musikstücks in jedem Clip: grob per Einsatzhüllkurve (librosa), fein per Kreuzkorrelation der Wellenform um die grobe Stelle; mehrere Durchgänge je Clip → `analyse/ton.json` |
| `takt` | Tempo, Taktschläge, Betonungen, Abschnitte des Stücks → `analyse/takt.json` |
| `entwurf` | Grundentwurf ohne KI: Wechsel auf Taktschläge, Durchgänge reihum → `schnitt.json` (Ausgangspunkt für pi) |
| `pruefen` | Schnittliste gegen Schema und Analyse prüfen; Fehler mit genauer Stelle |
| `vorschau` | aus Proxys rendern, 540×960, schnell → `ausgabe/vorschau.mp4` |
| `rendern` | aus Originalen, 1080×1920, H.264 → `ausgabe/final-9x16.mp4` (in Speicherbox) |

## Betriebsarten (automatisch aus `ton` erkannt)

- **Mehrkamera** (erster Fall): Stück in den Clips gefunden (Güte deutlich über Rauschen ~0,15).
  Musik läuft unverändert; jedes Segment zeigt einen Durchgang an genau der Stückzeit → synchron.
- **Untermalung**: kein Stück in den Clips. Segmente frei, Schnitte auf Takt.
- **gemischt**: synchrone Durchgänge synchron, Rest frei.

## Schnittliste `schnitt.json`

```json
{
  "format": {"breite": 1080, "hoehe": 1920, "fps": 30},
  "musik": "musik/stueck.m4a", "dauer": 33.4,
  "segmente": [
    {"von": 0.0, "bis": 2.15, "durchgang": "IMG_3253.MOV#1",
     "effekt": {"zoom": [1.0, 1.08]}, "notiz": "Totale zum Einstieg"},
    {"von": 2.15, "bis": 4.3, "clip": "IMG_3214.MOV", "clip_ab": 12.0}
  ]
}
```

- `von`/`bis` in Stückzeit, lückenlos 0 … dauer.
- Synchrones Segment: `durchgang` = `<clip>#<n>` aus `ton.json`; Clipzeit = Start des Durchgangs + `von`.
- Freies Segment: `clip` + `clip_ab`.
- Effekte (Etappe 3): `zoom` [Start, Ende]; später: Ausschnitt-Mitte, Tempo, Blitz.
- `pruefen` weist ab: Lücken/Überlappungen, unbekannter Clip/Durchgang, Clipzeit außerhalb, Segment
  < 0,4 s, synchrones Segment mit Güte unter Schwelle.

## Fehlerbehandlung

Ungültige Schnittliste → nichts gerendert, Fehlermeldung an pi. Rendern in `systemd-run --user`-Box
(MemoryMax), unfertige Ausgaben gelöscht. Exotische Formate über die Proxys/Normalisierung abgefangen.

## Tests

pytest mit künstlichem Material (ffmpeg testsrc + Ton): Versatz-Erkennung ±20 ms, Takt-Erkennung
eines künstlichen Metronoms, Prüfung der Schnittliste, Vorschau hat richtige Dauer und Format.
Nie mit echtem Material im Repo.

## Etappen

1. CLI-Gerüst, `sichten` · 2. `ton` (fein), `takt` · 3. `entwurf`, `pruefen`, `vorschau`, `rendern`
· 4. Effekte, 16:9 · 5. HyperFrames-Grafik · 6. Webseite (B).

## Befund erster Fall (2026-12-11, grob)

Stück in allen 9 Clips (Güte 0,63–0,72; Rauschen 0,14): 6 kurze Clips je 1 Durchgang, 3 lange je 2 →
12 synchrone Durchgänge. Nachmittag 30 fps (1728×3072), Abend 60 fps (1080×1920 bzw. 2160×3840),
alle hochkant, HEVC. Nebenspitzen ~10–14 s neben der besten: vermutlich wiederholter Teil → Feinprüfung.
