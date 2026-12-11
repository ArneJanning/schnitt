# FilmCraft als Ausgabe-Ziel: Machbarkeitstest (2026-12-11)

FilmCraft 0.21.1 (AUR filmcraft-private-bin), `filmcraft-cli` ohne Oberfläche, 748 Befehle, MCP über
`filmcraft-cli mcp`. Getestet mit `filmcraft-cli run <skript.jsonl>` (ein Prozess, Befehle der Reihe nach).

**Funktioniert:**
- `file.newProject` → `file.import` (IDs in neuem Projekt fortlaufend: 1, 2, 3 … in Importreihenfolge)
- `file.newSequence` {width, height, fps}
- `timeline.place` {item, track, **seconds** (Zielzeit), sourceIn {seconds}, duration {seconds}, insert:false,
  audio/video} – **bildgenau** geprüft (Quell-Zeitstempel im Bild)
- `file.saveAs` (.fcproj, 7 KB), `file.open`, `file.exportMedia` {path, format:h264, scale} – H.264, Ton dabei
- Echtes Material: iPhone-HEVC 4K 60 fps, Hochkant-Rotation richtig, Export 22 fps bei halber Größe

**Fallen:**
- Zielzeit als `"seconds": 3` (oder `frame`/`time` in Ticks) – `"time": {"seconds": 3}` wird **ohne
  Fehler** als 0 genommen und überschreibt den Anfang. `sourceIn`/`duration` dagegen als Objekt.
- `exportMedia` braucht `path`, nicht `output`.

**Noch nicht geprüft:** Zoom/Keyframes (`effects.*`, Bewegung), Übergänge per Skript, Öffnen in der
Oberfläche, Audiosync `clip.synchronize` {method: audio}.

**Folgerung:** Export `schnitt.json` → FilmCraft-Projekt ist machbar (Schnitte + Musik + Format);
Feinschliff dann von Hand in FilmCraft. ffmpeg-Rendern bleibt der Kern.
