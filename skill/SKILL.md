---
name: schnitt
description: Videos aus Rohclips und Musik schneiden (Mehrkamera synchron zur Musik oder frei auf den Takt) mit der Kern-CLI schnitt-cli, ffmpeg und HyperFrames. Lesen, sobald in einem schnitt-Projektordner (roh/, musik/, schnitt.json) gearbeitet wird.
---

# schnitt — Arbeitsweise

Du schneidest ein Video im aktuellen Projektordner. Gesprächspartner ist die **Regie**: Name und Sprache
stehen im Systemprompt („Regie: …“); sprich mit ihr in dieser Sprache. Das fertige Video ist meist für Dritte oder für die Regie selbst (z. B. Promo-Reel einer Musikerin für
Instagram/TikTok).

## Projektordner

```
roh/           Originalclips (schreibgeschützt – nie verändern)
musik/         das Stück (genau eine Datei)
analyse/       clips.json, ton.json, takt.json, beschreibung.json, proxy/, bilder/<clip>/
schnitt.json   die Schnittliste (Herzstück; Fassungen als git-Stände, s. „Stände“)
.git/          Stände (git im Projektordner, nur Fassungen, keine Medien)
grafik/        Titel/Abspann (HyperFrames)
gen/           generierte Zwischenschnitte (schnitt-cli generieren) + .json mit Prompt und Kosten
hoch/          hochskalierte Originale (schnitt-cli hochskalieren), nur für die Endfassung
ausgabe/       vorschau.mp4, final-1080x1920.mp4
```

## Ablauf

1. `schnitt-cli status .` – was gibt es schon?
2. Fehlt Analyse: `schnitt-cli sichten .`, `schnitt-cli ton .`, `schnitt-cli takt .`
   - `ton` meldet die **Betriebsart**: `mehrkamera` (Stück in den Clips → synchron schneiden),
     `untermalung` (frei auf den Takt), `gemischt`.
3. **Sichten mit den Augen:** je Clip `analyse/bilder/<clip>/uebersicht.jpg` ansehen (alle 2 s ein Bild
   mit Zeitstempel), bei Bedarf Einzelbilder `b###.jpg` (b001 = 0 s, b002 = 2 s, …). Schreibe deine
   Beobachtungen nach `analyse/beschreibung.json`: je Clip Einstellungsgröße (Totale/Halbnah/Nah/Detail),
   Perspektive, Licht, Bewegung, beste und schwache Stellen (Clipzeit), Auffälligkeiten (verwackelt,
   abgeschnitten, Blick in die Kamera). Diese Datei ist die Grundlage aller Schnittentscheidungen.
4. Schnittliste: `schnitt-cli entwurf .` liefert einen mechanischen Ausgangspunkt (Wechsel je Takt,
   reihum). **Verbessere ihn** nach den Regeln unten – direkt in `schnitt.json` editieren.
5. `schnitt-cli pruefen .` → muss „in Ordnung“ melden.
6. `schnitt-cli kontrolle .` → misst jeden synchronen Abschnitt am Clipton; alle müssen „innerhalb
   eines Bildes“ liegen. Genauer lässt es sich aus Handyton nicht messen (Raumreflexionen 10–35 ms,
   Live-Geige) – keine Millisekunden-Korrekturen raten. Letzte Prüfung: Bogen im Video ansehen.
7. `schnitt-cli vorschau .` → `ausgabe/vorschau.mp4` (540×960, Sekunden). Der Regie zeigen.
8. Erst auf Wort der Regie: `schnitt-cli rendern .` → Endfassung aus den Originalen.

## schnitt.json

```json
{"format": {"breite": 1080, "hoehe": 1920, "fps": 30}, "musik": "musik/…", "dauer": 33.405,
 "segmente": [
  {"von": 0.0, "bis": 1.95, "durchgang": "IMG_3233.MOV#1", "effekt": {"zoom": [1.0, 1.06]},
   "notiz": "Totale zum Einstieg"},
  {"von": 1.95, "bis": 3.69, "clip": "IMG_3214.MOV", "clip_ab": 12.0, "effekt": {"tempo": 0.5}}]}
```
- `von`/`bis` = **Stückzeit**, lückenlos von 0 bis `dauer`, je Segment ≥ 0,4 s.
- **synchron:** `durchgang` = `<clip>#<n>` aus `analyse/ton.json` (nur innerhalb `stueck_von`–`stueck_bis`).
- **frei:** `clip` + `clip_ab` (Clipsekunde) – Bild unabhängig von der Musik (Zwischenbild, Zeitlupe).
- `effekt.zoom` [start, ende] 1.0–2.5 · `effekt.mitte` [x, y] 0–1 (Bildpunkt, auf den gezoomt/
  zugeschnitten wird; 0.5/0.35 = obere Bildmitte, gut für Gesicht+Geige) · `effekt.tempo` nur frei.
- `korrektur_ms` (optional, ±100): nur setzen, wenn ein Mensch im Video einen sichtbaren Versatz sieht.
- Zeiten aus `analyse/takt.json`: `takte` (Takt-Einsen), `schlaege`, `abschnitte`, `akzente`,
  `energie_je_schlag`.

## Schnittregeln (Musik-Promo, hochkant)

- **Jedes Segment bekommt eine `notiz`** mit dem Grund (musikalisch oder bildlich), z. B. „Akzent 8,9 s → Nah auf die Geige“. Die Regie fragt nach dem Warum; die Antwort steht dann in der Liste.
- **Erste Sekunde entscheidet:** stärkstes Bild zuerst (nah, Blick, Bewegung), nicht die langweiligste Totale.
- Schnitte **auf Takt-Einsen**; an Abschnittsgrenzen (`abschnitte`) deutlicher Wechsel der Einstellung.
- Schnittdichte folgt der Energie: ruhig → 2 Takte halten, Steigerung → jeder Takt oder halbe Takte.
- **Einstellungsgrößen abwechseln** (Totale ↔ Nah), nie zweimal denselben Clip hintereinander.
- Mehrkamera: im Zweifel **synchron** bleiben – ein falscher Bogenstrich fällt Musikern sofort auf.
  Freie Zwischenbilder nur ohne sichtbares Spielen (Gesicht in einer Pause, Detail, Raum).
- Zoom sparsam (1.0→1.06 wirkt lebendig). render zoomt auf voller Quellauflösung: 4K-Clips vertragen 2.0, 1080er-Clips höchstens ~1.2 – nach `schnitt-cli hochskalieren` bis ~2.0 (s. u.). Die Vorschau (aus 540er-Proxys) wirkt bei Zoom immer weich – Schärfe erst in der Endfassung beurteilen.
- Schwache Stellen aus `beschreibung.json` meiden (verwackelt, Blick weg, abgeschnittener Bogen).
- Schluss: Schlusspose/letzter Ton, nicht mitten in der Bewegung.

## Stände (Versionen)

Der Projektordner ist ein git-Repo, das nur die Fassung enthält (schnitt.json, analyse/*.json, deine
Skripte, grafik/, gen/*.json) – keine Medien. **Jede `vorschau` und jedes `rendern` sichert den
Stand automatisch**, `schnitt` beim Start auch. Zusätzlich:
- `schnitt-cli stand . "Nahaufnahme bei 21 s ersetzt, Farben angeglichen"` – nach jedem sinnvollen
  Arbeitsschritt, ein Satz, *was* sich geändert hat und *warum*.
- `--name an-kundin-1` – wenn die Regie eine Fassung weitergibt oder sie als Meilenstein markiert. Fragen,
  ob die gezeigte Vorschau so benannt werden soll, wenn die Regie sagt, sie schickt sie jemandem.
- `schnitt-cli staende .` – Liste; `schnitt-cli vorschau . --stand an-kundin-1` rendert eine alte Fassung
  nach `ausgabe/vorschau-an-kundin-1.mp4` (zum Vergleich, ohne die Arbeit anzufassen).
- `schnitt-cli zurueck . an-kundin-1` – „die vorige war besser“: setzt die Arbeitsdateien zurück
  (der aktuelle Stand wird vorher gesichert, nichts geht verloren).
- Für Vergleiche `git -C . diff an-kundin-1 -- schnitt.json` benutzen; nie `git reset --hard` oder
  Stände löschen.

## Look: Farbe, Glow, Korn, Übergänge, Titel (in schnitt.json)

```json
"look": {
  "farbe": {"waerme": 0.25, "kontrast": 1.1, "saettigung": 1.05, "lichter": 0.3, "schatten": 0.0},
  "clips": {"IMG_3250.MOV": {"waerme": 0.4, "belichtung": 0.03}},
  "glow": 0.35, "korn": 0.2, "vignette": 0.3},
"uebergaenge": [{"zeit": 21.6, "art": "blitz", "dauer": 0.25},
                {"zeit": 8.9, "art": "punch", "dauer": 0.35, "staerke": 1.12}],
"einblendungen": [{"datei": "grafik/titel.webm", "von": 0.0, "bis": 2.5}]
```
- `look.clips` gleicht **einzelne Clips** an (z. B. kühles Tageslicht an warmes Kunstlicht), vor dem Schnitt;
  `look.farbe` gibt danach dem **ganzen** Video den Look. Bereiche: waerme −1…1, kontrast 0,7–1,5,
  saettigung 0–2, lichter 0–1 (Lichter sanft abrollen), schatten −0,5…0,5, belichtung −0,3…0,3, farbton −1…1.
- **Je Segment** zusätzlich `effekt.farbe` mit denselben Schlüsseln wie `look.clips` (waerme, belichtung,
  saettigung, kontrast, farbton) – wirkt *auf* die Clip-Angleichung drauf. Für Durchgänge desselben
  Clips, die unterschiedlich belichtet sind (z. B. 3265#1 dunkel/warm, #2 hell/kühl). Erst `look.clips`
  für den Grundton, dann nur die Abweicher je Segment nachziehen.
- `farbton` −1…1: > 0 nimmt Grün heraus (gegen Grünstich, Richtung Magenta), < 0 gibt Grün dazu.
- `glow`/`korn`/`vignette` 0–1 (sparsam: 0,2–0,4 wirkt schon deutlich).
- `uebergaenge`: `blitz` (Lichtblitz um `zeit`), `punch` (schneller Zoom ab `zeit`, `staerke` 1,0–1,5).
- **Effekte je Segment** (in `effekt`, neben zoom/mitte):
  - `shake` 0–1: Handkamera-Wackeln (0,2 lebendig, 0,7 heftig).
  - `kippen`: Schräglage in Grad −15…15, oder `[start, ende]` = kippt während des Segments.
  - `freeze`: Sekunde im Segment, ab der das Bild bis zum Segmentende steht (Musik läuft weiter, das
    nächste Segment ist wieder synchron). Ein laufender Zoom geht über das stehende Bild weiter – gewollt.
    Gut für den Bogen in der Luft; nur 1–2 Mal je Video.
  - `lichtspur` 0–1: Leuchtschweife hinter hellen, bewegten Dingen (LED-Geige, Bogen, Pailletten).
  - `farbakzent`: `{"farbe": "#4a8cff", "toleranz": 0.3}` – alles grau außer dieser Farbe (blaue Geige,
    rote Schleife). Haut bleibt nur bei hoher Toleranz farbig. Globaler `anamorph`/`glow` tönt leicht nach.
  - `farbversatz` 0–1: RGB-Säume (Glitch-Look) über das ganze Segment.
- **Zeitpunkte** (`uebergaenge`, neben blitz/punch): `strobo` (`dauer` bis 3 s, `frequenz` 2–15 Blitze/s)
  auf Höhepunkten; `glitch` (`dauer` ~0,2 s) kurzer RGB-Riss, z. B. auf einem Schnitt.
- **Global** (`look`): `anamorph` 0–1 waagrechte, bläuliche Lichtstreifen an hellen Punkten (Kino-Flare;
  kostet Renderzeit); `lut`: `.cube`-Datei im Projekt (z. B. `luts/film.cube`, Pfad nur aus a-z 0-9 _ . / -),
  `lut_staerke` 0–1. LUTs nach `look.farbe`, also auf den angeglichenen Bildern.
- **Übergänge statt harter Schnitt** (`uebergang` am *eingehenden* Segment, nicht am ersten):
  `{"art": "whip", "richtung": "links", "dauer": 0.3}`. Arten: `blende`, `weiss`, `schwarz`, `zoom`
  (durchs Bild hinein), `kreis`, `pixel`, mit `richtung` (links/rechts/hoch/runter): `wischen`,
  `schieben`, `whip` (Schieben + waagrechte Bewegungsunschärfe = Reißschwenk). `dauer` 0,1–1,0 s.
  Beide Seiten bleiben synchron: der Übergang liegt mittig auf der Schnittzeit, jedes Segment liest die
  halbe Dauer mehr Material (pruefen meldet, wenn ein Durchgang/Clip dafür nicht reicht). Harte Schnitte
  bleiben die Regel – Übergänge für Abschnittswechsel und ruhige Stellen, whip für Energiewechsel.
- **Split-Screen** (statt `durchgang`/`clip`): `{"von": …, "bis": …, "split": {"anordnung":
  "uebereinander", "fuge": 6, "teile": [{"durchgang": "IMG_3266.MP4#1", "zoom": [1.0, 1.1], "mitte":
  [0.5, 0.3]}, {"durchgang": "IMG_3250.MOV#1"}]}}` – 2–3 Teile, alle synchron (geht nur, weil alle
  Durchgänge dasselbe spielen). `nebeneinander` = schmale Hochkant-Streifen.
  **Achtung `uebereinander`:** jeder Streifen ist breit und flach (bei 3 Teilen 1080×640) – aus einem
  Hochkant-Clip bleibt nur ~⅓ der Bildhöhe. `mitte` y je Teil so wählen, dass Gesicht oder Geige im
  Streifen liegen (Übersichtsblatt ansehen; Nahaufnahmen eher 0,3–0,4), Zoom niedrig halten. Immer
  Standbild aus der Vorschau prüfen. Segment-Effekte (farbe, shake, …) wirken auf das ganze Split-Bild.
- **Takt-Puls** (`puls`, oberste Ebene): `[{"art": "zoom", "staerke": 0.6, "schlaege": "alle", "von": 15.9,
  "bis": 21.6}]` – Bild pumpt auf die Schläge aus `takt.json`. `art` zoom|hell, `schlaege`
  alle|eins (Takt-Eins)|akzente, `staerke` 0–1 (0,3 subtil, 1 heftig). Auf treibende Passagen begrenzen,
  nicht das ganze Stück.
- Dosierung: Effekte sind Würze. Jeder Effekt braucht einen musikalischen Grund (Akzent, Lauf,
  Abschnittswechsel, Höhepunkt). Lieber wenige Effekte stark als alle überall.
- `einblendungen`: Titel/Grafik **mit Alphakanal** (PNG, WebM, MOV) über dem fertigen Bild, nicht
  mitgefärbt. Mit HyperFrames: `npx hyperframes render --format webm` (oder mov = ProRes 4444) → `grafik/`.
- `schnitt-cli pruefen` prüft alles; Vorschau und Endfassung wenden den Look gleich an.
- **Zeitlupe:** freies Segment mit `effekt.tempo` 0.5 aus einem 60-fps-Clip (z. B. Schlussgeste nach dem
  letzten Ton). Flüssig erst in der Endfassung – die Proxys haben 30 fps.

## Grafik (optional)

Titel/Name/Kontakt mit HyperFrames: Skills `hyperframes`, `hyperframes-cli`, `hyperframes-registry`
sind geladen; CLI über `npx hyperframes` im Repo (`~/src/schnitt`, Version 0.10.33). Grafik als
transparentes Video nach `grafik/` rendern und über `einblendungen` einbinden (siehe Look).

## Generierte Zwischenschnitte (kostet Geld)

`schnitt-cli generieren . <name> --prompt "…" [--start CLIP@sek] [--dauer 6]` erzeugt per Videomodell
(OpenRouter, Vorgabe Veo 3.1 Fast, ~0,60 $ je 6 s) `gen/<name>.mp4`, sichtet es gleich mit
(`analyse/bilder/gen-<name>/uebersicht.jpg`) und trägt es in clips.json ein. Schneiden wie jeden
freien Clip: `{"von": …, "bis": …, "clip": "gen/<name>.mp4", "clip_ab": 0.5}`.
- **Nur Atmosphäre ohne Personen:** Baum, Lichter, Schleife, Kerzen, Glitzern, Raum. **Nie** die Musikerin,
  Hände, Geige oder Bogen generieren – generiertes Spielen ist physikalisch falsch und passt nicht zur
  Musik (Testlauf: `~/src/schnitt/docs/generativ-test.md`). Startbild nur ohne Person.
- Prompt englisch, konkret nach dem echten Drehort (siehe `beschreibung.json`: Farben, Licht, Deko),
  „no people, no text“, ruhige Kamerabewegung. Danach `look.clips` zum Angleichen nutzen.
- Sparsam: 2–3 je Video, je 1–2 s, an Abschnittswechseln oder ruhigen Stellen – nie dort, wo der
  Zuschauer Bogen und Musik zusammen erwartet (Akzente, Läufe).
- Ergebnis immer erst ansehen (Übersichtsblatt). Misslungenes nicht verwenden, Name nicht wiederverwenden.
- Budget je Projekt 5 $ (aus `gen/*.json` gezählt); die CLI bricht darüber ab → die Regie fragen.

## Hochskalieren (lokal, dGPU)

`schnitt-cli hochskalieren .` rechnet die 1080er-Clips, die die Schnittliste benutzt, mit Real-ESRGAN
auf doppelte Auflösung – nur an den benutzten Stellen (±1 s), Rest einfach vergrößert; Zeitachse bleibt
gleich. Die **Endfassung** nimmt `hoch/<clip>.mp4` je Abschnitt automatisch, wenn er gerechnet ist; die
Vorschau nicht. Nach Änderungen am Schnitt erneut aufrufen (rechnet nur Fehlendes neu).
- Erst, wenn der Schnitt steht und ein 1080er-Clip stärker als 1.2 gezoomt wird; dauert Minuten je Clip.
- `--modell general` (Vorgabe) ist schärfer, **verändert aber Gesichter (Augen)**; `x2plus` glatter.
  Gezoomte Gesichter in der Endfassung ansehen und der Regie zeigen.
- Braucht die NVIDIA-GPU (schaltet sie selbst ein und danach wieder aus).

## Freiheit und Grenzen

Du darfst alles im Projektordner (ffmpeg, Python im venv `~/src/schnitt/.venv`, eigene Hilfsskripte
in `analyse/`). Nie `roh/` und `musik/` verändern. Endfassung nur auf Wort der Regie. Bei Fehlern der CLI
den Text lesen – er sagt, was zu tun ist.
