<p align="right"><b>Deutsch</b> · <a href="README.ru.md">Русский</a> · <a href="README.en.md">English</a></p>

# schnitt

**Musikvideos schneiden mit einer KI als Cutter, und du führst Regie.**

Du legst die Rohclips und dein Stück in einen Ordner. Ein KI-Agent sichtet das Material, schlägt eine
Dramaturgie vor, schreibt die Schnittliste, rendert Vorschauen und begründet jeden Schnitt. Du schaust
und gibst Anweisungen wie bei einem Mix: „die Nahaufnahme bei 0:21 raus“, „die Halle farblich an den
Baum angleichen“. Gebaut für Performance-Videos: Jemand spielt dasselbe Stück mehrmals zum Playback,
aus mehreren Winkeln, und der Schnitt bleibt **auf das Bild genau synchron** zur Musik.

> **Die KI berührt kein einziges Pixel.** Sie trifft nur Entscheidungen und schreibt sie in eine
> Textdatei. Ausgeführt werden sie von gewöhnlichen Werkzeugen (ffmpeg, librosa), bildgenau und
> wiederholbar. Nichts wird erfunden; was man sieht, ist das echte Material.

---

## Inhalt

- [Die Idee in einem Bild](#die-idee-in-einem-bild)
- [Architektur](#architektur)
- [Wie eine Sitzung abläuft](#wie-eine-sitzung-abläuft)
- [Voraussetzungen](#voraussetzungen)
- [Einrichtung](#einrichtung)
- [Das erste Projekt](#das-erste-projekt)
- [Mit dem Agenten sprechen](#mit-dem-agenten-sprechen)
- [Welches Modell?](#welches-modell)
- [Befehle](#befehle)
- [Die Schnittliste `schnitt.json`](#die-schnittliste-schnittjson)
- [Effekte](#effekte)
- [Versionen](#versionen)
- [Synchronität: wie sie entsteht und geprüft wird](#synchronität-wie-sie-entsteht-und-geprüft-wird)
- [Drehen für den Schnitt](#drehen-für-den-schnitt)
- [Ehrliche Grenzen](#ehrliche-grenzen)
- [Aufbau des Repos](#aufbau-des-repos)
- [Lizenz](#lizenz)

---

## Die Idee in einem Bild

Wer in einer DAW Takes zusammenschneidet, kennt die Architektur schon. Es ist **Comping, nur mit Bild**:

| In der DAW | In schnitt |
|---|---|
| Takes an der Wellenform ausrichten | `ton` findet, wo das Stück in jedem Clip läuft, auf die Millisekunde |
| Tempo-Map | `takt`: Tempo, Schläge, Takt-Einsen, Akzente, Abschnitte |
| Projektdatei | `schnitt.json`: von Sekunde X bis Y welcher Take, welcher Zoom, welche Farbe |
| Bounce | `vorschau` (schnell, klein) und `rendern` (Endfassung) |
| Projektversionen | `stand`, `staende`, `zurueck` (git im Projektordner) |
| Toningenieur am Pult | der KI-Agent ([pi](https://github.com/earendil-works/pi) mit einem Sprachmodell) |
| Produzentin | du |

## Architektur

Drei Schichten, sauber getrennt: **Werkzeuge ohne KI** analysieren und rendern; die **Schnittliste**
ist die einzige Schnittstelle; der **Agent** liest, schaut, entscheidet und schreibt nur diese Liste.

```mermaid
flowchart TB
    subgraph Ordner["Projektordner"]
        roh["roh/<br/>Originalclips<br/>(schreibgeschützt)"]
        musik["musik/<br/>das Stück"]
    end

    subgraph Analyse["Analyse – ohne KI"]
        sichten["sichten<br/>Proxys, Metadaten,<br/>Übersichtsblätter"]
        ton["ton<br/>Stück in jedem Clip finden<br/>(Mehrkamera-Sync)"]
        takt["takt<br/>Tempo, Schläge,<br/>Akzente, Abschnitte"]
    end

    agent{{"KI-Agent<br/>sieht Bilder, liest Daten,<br/>plant und begründet"}}
    liste[("schnitt.json<br/>die Schnittliste")]

    subgraph Pruefung["Prüfung – ohne KI"]
        pruefen["pruefen<br/>jeder Wert, jeder Bereich"]
        kontrolle["kontrolle<br/>Sync gegen den<br/>Kamera-Originalton"]
    end

    subgraph Render["Render – ffmpeg"]
        vorschau["vorschau<br/>540×960, Sekunden"]
        final["rendern<br/>1080×1920, Minuten"]
    end

    regie(("Du<br/>Regie"))

    roh --> sichten & ton
    musik --> ton & takt
    sichten & ton & takt --> agent
    agent -- schreibt --> liste
    liste --> pruefen & kontrolle
    pruefen & kontrolle -- Befund --> agent
    liste --> vorschau
    vorschau --> regie
    regie -- Anweisungen --> agent
    regie -- „passt“ --> final
```

Warum so? Weil Sprachmodelle gut **entscheiden** und schlecht **rechnen**. Alles, was exakt sein muss
(Synchronität, Bildgrenzen, Farbwerte), macht deterministischer Code. Alles, was Geschmack braucht
(welche Einstellung wann, wo die Ruhe, wo der Höhepunkt), macht das Modell. Und weil die Entscheidungen
in einer Textdatei stehen, sind sie lesbar, prüfbar, versionierbar und von Hand änderbar.

## Wie eine Sitzung abläuft

```mermaid
sequenceDiagram
    autonumber
    actor R as Du (Regie)
    participant A as KI-Agent
    participant C as schnitt-cli
    participant F as ffmpeg

    R->>A: „Neues Projekt: Promo-Reel 9:16, schlag erst eine Dramaturgie vor.“
    A->>C: sichten, ton, takt
    C-->>A: Clips, Durchgänge, Tempo, Abschnitte, Übersichtsblätter
    A->>A: Bilder ansehen, beschreibung.json schreiben
    A->>R: Dramaturgie: Energiekurve, wo Nah, wo Totale, wo Ruhe
    R->>A: „Gut, aber am Schluss Zeitlupe.“
    A->>C: schnitt.json schreiben, pruefen, kontrolle
    C-->>A: in Ordnung · alle Schnitte innerhalb eines Bildes
    A->>F: vorschau
    F-->>R: ausgabe/vorschau.mp4
    R->>A: Notizen („Nahaufnahme bei 0:21 raus“)
    Note over A,C: jede Vorschau sichert automatisch einen Stand
    A->>F: neue vorschau
    R->>A: „Passt, Endfassung.“
    A->>F: rendern
    F-->>R: ausgabe/final-1080x1920.mp4
```

## Voraussetzungen

| | |
|---|---|
| **System** | Linux oder macOS. Unter Windows über WSL2. Entwickelt auf Arch Linux; macOS mit Homebrew sollte gehen, ist aber nicht getestet. |
| **Pflicht** | Python ≥ 3.12, ffmpeg (mit libx264 und libvpx), Node.js ≥ 22.19 mit npm, git |
| **Agent** | [pi](https://github.com/earendil-works/pi): `npm install -g --ignore-scripts @earendil-works/pi-coding-agent` |
| **Modell** | ein großes Modell mit Bildverständnis, siehe [Welches Modell?](#welches-modell) |
| **Optional** | Chromium/Chrome (Titel mit HyperFrames), [uv](https://docs.astral.sh/uv/) (schnellere Einrichtung), NVIDIA-GPU (KI-Hochskalieren), OpenRouter-Schlüssel (generierte Stimmungsbilder) |

## Einrichtung

```bash
git clone https://github.com/ArneJanning/schnitt.git ~/schnitt
~/schnitt/bin/einrichten --test
```

`einrichten` prüft die Werkzeuge (auch, ob ffmpeg alle nötigen Filter hat), legt die Python-Umgebung
`.venv` an, installiert HyperFrames und lässt mit `--test` die Tests laufen (etwa zwei Minuten, mit
künstlichem Material). Danach in `~/.bashrc` bzw. `~/.zshrc`:

```bash
export PATH="$HOME/schnitt/bin:$PATH"
export SCHNITT_WURZEL="$HOME/Videos/schnitt"   # hier liegen die Projekte (Vorgabe)
export SCHNITT_REGIE="Dein Name, Deutsch"      # wer Regie führt und in welcher Sprache
```

Einmal `pi` allein starten, mit `/login` beim Modellanbieter anmelden (Abo oder API-Schlüssel) und
mit `/model` das Modell wählen.

| Variable | Bedeutung | Vorgabe |
|---|---|---|
| `SCHNITT_WURZEL` | Ordner mit den Projekten | `~/Videos/schnitt` |
| `SCHNITT_REGIE` | Name und Sprache der Regie, wird dem Agenten mitgegeben | Sprache der ersten Nachricht |
| `SCHNITT_PI` | pi-Programm, falls nicht im `PATH` | `pi` |
| `CHROMIUM` | Browser für HyperFrames | gefundenes Chromium/Chrome |
| `OPENROUTER_API_KEY` | für `generieren` | sonst pis Anmeldung |
| `SCHNITT_GEN_BUDGET` | Höchstbetrag in $ je Projekt für generierte Clips | `5` |
| `SCHNITT_HOCH` | Ort der Hochskalier-Umgebung | `~/.local/share/schnitt/hochskalieren` |

**Hochskalieren** (optional, NVIDIA-GPU): `bin/hochskalieren-einrichten` legt eine eigene Umgebung mit
PyTorch und zwei Real-ESRGAN-Modellen an (etwa 6,5 GB; Modelle mit Prüfsumme).

## Das erste Projekt

```bash
mkdir -p ~/Videos/schnitt/mein-reel/{roh,musik}
cp ~/Aufnahmen/IMG_*.MOV ~/Videos/schnitt/mein-reel/roh/    # Clips (werden nie verändert)
cp ~/Mixe/stueck.m4a ~/Videos/schnitt/mein-reel/musik/     # genau eine Audiodatei
schnitt mein-reel
```

`schnitt` startet pi im Projektordner, mit der Arbeitsanweisung (`skill/SKILL.md`) und den
HyperFrames-Skills geladen. Dann einfach sprechen, zum Beispiel:

> Neues Projekt. Analysiere alles, sieh dir alle Clips selbst an und beschreib sie. Ziel: ein
> Promo-Reel 9:16 für Instagram, mit viel Energie, aber zwei, drei Atempausen. Schlag mir zuerst
> eine Dramaturgie vor, bevor du schneidest.

`/resume` in pi holt eine frühere Sitzung desselben Projekts zurück. Ein Projekt sieht danach so aus:

```
mein-reel/
├── roh/            Originalclips (schreibgeschützt)
├── musik/          das Stück
├── analyse/        clips.json, ton.json, takt.json, beschreibung.json, proxy/, bilder/
├── schnitt.json    die Schnittliste – das Herzstück
├── grafik/         Titel und Abspann (HyperFrames)
├── gen/            generierte Zwischenbilder (optional)
├── hoch/           hochskalierte Clips (optional)
├── ausgabe/        vorschau.mp4, final-1080x1920.mp4
└── .git/           Versionen (nur Schnittliste und Analyse, keine Medien)
```

## Mit dem Agenten sprechen

Du steuerst alles in normaler Sprache, so wie du einer Cutterin Notizen gibst. Der Agent übersetzt das in
Befehle und Einträge in `schnitt.json`, prüft das Ergebnis und rendert eine neue Vorschau. Beispiele aus
echten Sitzungen:

| Du sagst | Was passiert |
|---|---|
| **Auftrag** | |
| „Neues Projekt. Analysiere alles und sieh dir jeden Clip selbst an.“ | `sichten`, `ton`, `takt`; Agent liest die Übersichtsblätter und schreibt `beschreibung.json` |
| „Ziel: Promo-Reel 9:16 für Instagram, 30 Sekunden, festlich und elegant.“ | Format und Richtung für alle weiteren Entscheidungen |
| „Schlag mir zuerst eine Dramaturgie vor, bevor du schneidest.“ | Energiekurve, wo Nah, wo Totale, wo Ruhe, mit Begründung, noch kein Schnitt |
| **Schnitt** | |
| „Die Nahaufnahme bei 0:21 raus, da lächelt sie nicht.“ | Abschnitt bekommt einen anderen Durchgang; `pruefen`, `kontrolle`, neue Vorschau |
| „Mehr Nahaufnahmen auf den Akzenten.“ | Akzente aus `takt.json` → dort Nah-Takes |
| „Im ruhigen Teil länger stehen lassen, einen ganzen Takt.“ | weniger, längere Abschnitte zwischen den Zeiten des Abschnitts |
| „Gib dem Anfang mehr Druck: Schnitte auf jeden Schlag.“ | Abschnitte von 0,44 s statt 1,76 s (136 BPM) |
| „Bei 0:18 ist der Bogen leicht versetzt.“ | `kontrolle` misst nach; wenn > 1 Bild, anderer Durchgang statt geratener Korrektur |
| „Am Schluss nach dem letzten Ton die Geste mit dem Bogen in Zeitlupe.“ | freier Abschnitt aus einem 60-fps-Clip mit `tempo 0.5` |
| **Bild und Farbe** | |
| „In der Halle ist sie winzig, zoom da rein.“ | `zoom` und `mitte` auf die Hallen-Totalen (4K verträgt 2.0) |
| „Die Halle soll farblich zum Baum passen.“ | `look.clips` angleichen; Kleid oder anderes Neutrales als Referenz, mit Messwerten |
| „Wärmer, festlicher, etwas mehr Glanz auf den Lichtern.“ | `look.farbe.waerme`, `glow` |
| „Haut wird zu orange.“ | Wärme zurück, ggf. je Abschnitt mit `effekt.farbe` |
| **Effekte** | |
| „Auf den Wechsel in Teil B einen Reißschwenk.“ | `uebergang: whip` am ersten Abschnitt von Teil B |
| „Im Refrain soll das Bild auf jeden Schlag pumpen.“ | `puls` mit `zoom` von … bis … |
| „Auf dem Höhepunkt ein Strobo, aber kurz.“ | `uebergaenge: strobo` mit `dauer` ~0,8 s |
| „Weniger Effekte, das wird zu viel.“ | Agent streicht, was keinen musikalischen Grund hat, und sagt, was |
| **Titel** | |
| „Name groß am Anfang, Instagram-Handle auf der Schluss-Tafel, Schrift modern und fett.“ | HyperFrames-Titel nach `grafik/`, als `einblendungen` |
| **Versionen** | |
| „Speicher das so, das schicke ich raus.“ | `stand --name an-kundin-1` |
| „Die vorige Fassung war besser.“ / „Zeig mir die erste Fassung noch mal daneben.“ | `zurueck` / `vorschau --stand …` |
| **Fertig** | |
| „Passt. Endfassung.“ | `rendern` in voller Auflösung, vorher ggf. `hochskalieren` |

**Tipps**

- **Zeiten aus dem Player** angeben („bei 0:21“). Der Agent rechnet sie in Abschnitte um.
- **Eine Notiz pro Punkt**, mehrere in einer Nachricht sind in Ordnung, nummeriert ist besser.
- **Nach dem Warum fragen**: „Warum hast du bei 0:09 auf die Totale geschnitten?“ Jede Entscheidung
  steht mit Begründung in der Schnittliste (`notiz`).
- **Grenzen setzen**: „Nur harte Schnitte, keine Effekte.“ / „Frag mich, bevor du etwas generierst.“
- **Geschmack beschreiben, nicht Parameter**: „wie ein Rockvideo“, „ruhiger, mehr Kammermusik“. Werte
  findet der Agent selbst und zeigt dir das Ergebnis.
- Die Endfassung rendert der Agent nur auf dein ausdrückliches Wort.

## Welches Modell?

Grundsätzlich jedes, das pi unterstützt, und das sind sehr viele (Anthropic, OpenAI, Google,
OpenRouter mit Hunderten Modellen, lokale über Ollama …). **Praktisch taugen aber nur wenige**, weil die
Arbeit drei Dinge zugleich verlangt:

1. **Bildverständnis.** Der Agent muss die Übersichtsblätter *ansehen*: wo ist das Gesicht, wo ist sie
   abgewandt, wo ist es unscharf. Ein Modell ohne Bildeingang schneidet blind.
2. **Zuverlässige Werkzeugnutzung über lange Ketten.** Eine Sitzung sind Dutzende Befehle, Dateien,
   Prüfungen und Korrekturen hintereinander.
3. **Langer Kontext und Urteil.** Analyse, Dramaturgie, Schnittliste und Anweisungen müssen gleichzeitig
   im Blick bleiben.

| Klasse | Eignung |
|---|---|
| Große Spitzenmodelle mit Bildverständnis (Claude Opus/Sonnet, GPT, Gemini Pro) | geeignet. **Getestet ist bisher nur Claude Opus.** |
| Mittlere und schnelle Modelle | für einfache Schnitte vielleicht; mehr Fehler, flacherer Geschmack |
| Kleine und lokale Modelle (≤ 10 B) | nicht geeignet: scheitern an Bildern und an der Länge der Arbeit |

Am einfachsten ist ein OpenRouter-Schlüssel mit Ausgabegrenze: Er deckt das Sprachmodell und
`generieren` ab. Grob 5–20 $ je Video, je nachdem, wie viel Hin und Her es gibt. Ein bestehendes
Claude- oder ChatGPT-Abo lässt sich über pis `/login` ebenfalls nutzen, sofern der Anbieter das erlaubt.

## Befehle

Alle Befehle nehmen das Projekt (Name unter `$SCHNITT_WURZEL`, ein Pfad, oder `.` im Ordner). Meist
ruft sie der Agent auf; du kannst es genauso.

| Befehl | macht |
|---|---|
| `schnitt <projekt>` | startet den Agenten im Projekt |
| `schnitt-cli sichten .` | Proxys, Metadaten, Übersichtsblätter → `analyse/clips.json`, `analyse/bilder/` |
| `schnitt-cli ton .` | das Stück in jedem Clip finden → `analyse/ton.json` |
| `schnitt-cli takt .` | Tempo, Schläge, Akzente, Abschnitte → `analyse/takt.json` |
| `schnitt-cli entwurf .` | mechanischer Grundentwurf auf den Takt (Ausgangspunkt, kein Schnitt) |
| `schnitt-cli pruefen .` | Schnittliste prüfen |
| `schnitt-cli kontrolle .` | Synchronität jedes Abschnitts am Kamera-Originalton messen |
| `schnitt-cli vorschau .` | schnelle Vorschau → `ausgabe/vorschau.mp4` |
| `schnitt-cli rendern .` | Endfassung → `ausgabe/final-1080x1920.mp4` |
| `schnitt-cli stand . "warum"` `[--name v1]` | Version sichern |
| `schnitt-cli staende .` | Versionen auflisten |
| `schnitt-cli vorschau . --stand v1` | alte Version zum Vergleich rendern |
| `schnitt-cli zurueck . v1` | zu einer Version zurück (die aktuelle wird vorher gesichert) |
| `schnitt-cli hochskalieren .` | 1080er-Clips dort hochskalieren, wo der Schnitt hineinzoomt (lokal, NVIDIA) |
| `schnitt-cli generieren . name --prompt "…"` | generiertes Stimmungsbild über OpenRouter (kostet Geld, keine Personen) |
| `schnitt-cli status .` | Überblick |

## Die Schnittliste `schnitt.json`

Die vollständige Referenz ist die Arbeitsanweisung des Agenten, [`skill/SKILL.md`](skill/SKILL.md).
Ein kleines Beispiel:

```json
{
  "format": {"breite": 1080, "hoehe": 1920, "fps": 30},
  "musik": "musik/stueck.m4a",
  "dauer": 33.4,
  "segmente": [
    {"von": 0.0,  "bis": 1.07, "durchgang": "IMG_0266.MP4#1",
     "effekt": {"zoom": [1.0, 1.08], "mitte": [0.5, 0.3]}},
    {"von": 1.07, "bis": 3.69, "durchgang": "IMG_0253.MOV#2",
     "uebergang": {"art": "whip", "richtung": "links", "dauer": 0.3},
     "effekt": {"kippen": [-4, 2]}},
    {"von": 31.7, "bis": 33.4, "clip": "IMG_0253.MOV", "clip_ab": 98.2,
     "effekt": {"tempo": 0.5}}
  ],
  "look": {
    "clips": {"IMG_0253.MOV": {"waerme": -0.4, "belichtung": 0.04}},
    "farbe": {"kontrast": 1.1, "lichter": 0.4},
    "glow": 0.3, "korn": 0.15, "vignette": 0.25
  },
  "puls": [{"art": "zoom", "staerke": 0.6, "schlaege": "alle", "von": 15.9, "bis": 21.6}],
  "uebergaenge": [{"zeit": 21.6, "art": "blitz"}, {"zeit": 27.3, "art": "strobo", "dauer": 0.8}],
  "einblendungen": [{"datei": "grafik/titel.webm", "von": 0.0, "bis": 2.5}]
}
```

- **Synchron** (`durchgang`): ein Durchgang aus `ton.json`, also eine vollständige Aufführung in einem
  Clip. Die Bildzeit folgt der Stückzeit; Bogen und Ton passen.
- **Frei** (`clip` + `clip_ab`): beliebige Stelle eines Clips, z. B. Zeitlupe nach dem letzten Ton,
  Zwischenbilder.
- `von`/`bis` sind Sekunden im Stück; die Abschnitte schließen lückenlos aneinander an. (Im Beispiel
  ist die Mitte zwischen 3,69 und 31,7 s weggelassen; `pruefen` würde die Lücke melden.)

## Effekte

```mermaid
mindmap
  root((schnitt.json))
    Je Abschnitt
      zoom und mitte
      farbe
      kippen
      shake
      freeze
      lichtspur
      farbakzent
      farbversatz
      tempo, nur frei
    Übergang
      whip
      blende, weiss, schwarz
      wischen, schieben
      zoom, kreis, pixel
    Zeitpunkte
      blitz
      punch
      strobo
      glitch
    Takt-Puls
      zoom
      hell
    Look
      Angleichen je Clip
      Grundfarbe
      glow, korn, vignette
      anamorph
      LUT
    Einblendungen
      Titel mit Transparenz
```

| Effekt | Wirkung | Tipp |
|---|---|---|
| **Übergänge** (`uebergang`) | Reißschwenk (`whip`), Blende, Wischer … | beide Seiten bleiben synchron; harte Schnitte bleiben die Regel |
| **Takt-Puls** (`puls`) | Zoom oder Helligkeit pumpen auf Schläge, Takt-Einsen oder Akzente | nur auf treibenden Passagen |
| **Schräglage** (`kippen`) | gekipptes Bild, auch als Bewegung `[start, ende]` | für Spannung, nicht als Dauerzustand |
| **Strobo** | Blitzfolge, 2–15 je Sekunde | ein, zwei Höhepunkte |
| **Farbangleich** (`look.clips`, `effekt.farbe`) | Drehorte und einzelne Takes aneinander angleichen | etwas Neutrales als Referenz nehmen, das überall vorkommt |
| shake, freeze, lichtspur, farbakzent, farbversatz, glitch, anamorph, LUT, Split-Screen | siehe Skill | sparsam; jeder Effekt braucht einen musikalischen Grund |
| **Titel** (`einblendungen`) | Grafik mit Transparenz aus [HyperFrames](https://github.com/heygen-com/hyperframes) | wird nicht mitgefärbt |

## Versionen

Jeder Projektordner ist ein eigenes git-Repo, das nur die **Fassung** enthält (Schnittliste, Analyse,
Skripte, Titel), keine Medien. Jede Vorschau und jede Endfassung sichert automatisch einen Stand. Alles,
was du je gesehen hast, ist wiederherstellbar.

```mermaid
gitGraph
    commit id: "Sitzungsbeginn"
    commit id: "Analyse komplett"
    commit id: "Erster Schnitt"
    commit id: "Vorschau 1"
    commit id: "Farbangleich" tag: "an-kundin-1"
    commit id: "Rockstar-Variante"
    commit id: "Vorschau 2"
    commit id: "zurück zu an-kundin-1"
```

„Die vorige war besser“ ist ein Befehl: `schnitt-cli zurueck . an-kundin-1`. Zum Vergleich ohne die
Arbeit anzufassen: `schnitt-cli vorschau . --stand an-kundin-1`.

## Synchronität: wie sie entsteht und geprüft wird

Beim Dreh läuft das Playback, die Kamera nimmt es über den Raum mit auf. `ton` sucht das Stück in diesem
Kamera-Ton (grob per Kreuzkorrelation der Einsatz-Hüllkurven, fein per GCC-PHAT auf dem Signal) und findet so für jeden Durchgang
den Versatz zwischen Clip und Stück. Die Schnittliste rechnet in Stückzeit; beim Rendern wird daraus die
Clipzeit.

```mermaid
flowchart LR
    S["Stückzeit t<br/>aus schnitt.json"] --> P["+ Versatz des Durchgangs<br/>aus ton.json"]
    P --> B["Bild im Clip<br/>bei Clipzeit"]
    B --> V["Video"]
    K["Kamera-Originalton<br/>an derselben Stelle"] --> G{"kontrolle:<br/>gleich dem Stück?"}
    S --> G
    G -- "≤ 1 Bild (33 ms)" --> OK["synchron"]
    G -- "> 1 Bild" --> X["Durchgang wechseln"]
```

`kontrolle` misst jeden Abschnitt nach, genau an der Stelle, die der Renderer verwendet. Das Ergebnis
ist „innerhalb eines Bildes“ oder nicht; genauer geht es nicht, weil Raumreflexionen die Messung um
10–35 ms verwischen. Fürs Auge reicht das.

## Drehen für den Schnitt

Der Schnitt kann nur aus dem schneiden, was gedreht ist. Am meisten hilft:

1. **Ganze Durchgänge zum Playback**, mit derselben Choreografie. Das macht Mehrkamera-Schnitt erst
   möglich.
2. Pro Look mindestens **drei Einstellungen**: Totale, Halbnah, Nah (Gesicht und Instrument).
3. Ein, zwei Durchgänge nur für **Details**: Griffhand, Bogen, Gesicht im Profil.
4. 30 Sekunden **ohne Spielen**: Blick, Lächeln, Kostüm, Raum. Frei setzbare Zwischenbilder.
5. **4K, 60 fps**; pro Drehort eine Lichtfarbe; Playback laut genug, dass die Kamera es hört.

## Ehrliche Grenzen

- Das Modell hört Musik als Daten (Tempo, Energie, Abschnitte), nicht als Gefühl. Sein Geschmack ist
  solide, aber nicht deiner. **Es braucht eine Regie.**
- Tempoänderungen in synchronen Stellen sind absichtlich unmöglich, sonst passt der Bogen nicht mehr.
  Zeitlupe gibt es nur in freien Abschnitten.
- Generiertes Video von spielenden Menschen ist physikalisch falsch (Finger, Bogen) und passt nicht zur
  Musik. `generieren` ist darum nur für Stimmungsbilder ohne Personen gedacht. Testbericht:
  [`docs/generativ-test.md`](docs/generativ-test.md).
- KI-Hochskalieren erfindet Details und kann Augen verändern. Gezoomte Gesichter in der Endfassung
  immer ansehen.
- Die Arbeitsanweisung des Agenten und die Interna sind deutsch. Das Modell versteht das, und mit
  `SCHNITT_REGIE` spricht es mit dir in deiner Sprache.
- Entwickelt und getestet auf einem Linux-Rechner, für ein echtes Projekt. Erwarte Ecken.

## Aufbau des Repos

```
bin/          schnitt (Agent starten), schnitt-cli, einrichten, hochskalieren-einrichten
schnitt/      der Kern in Python: Analyse, Prüfung, Render, Versionen, Effekte
skill/        SKILL.md – die Arbeitsanweisung des Agenten
vendor/       HyperFrames-Skills (Apache-2.0, siehe HERKUNFT.txt und LICENSE)
werkzeuge/    Hilfsprogramme (Hochskalier-Arbeiter)
tests/        Ende-zu-Ende-Tests mit künstlichem Material (keine echten Clips im Repo)
docs/         Entwurf und Testberichte
```

| Modul | Aufgabe |
|---|---|
| `sichten.py` | Metadaten, Proxys, Szenenwechsel, Übersichtsblätter |
| `ton.py` | Mehrkamera-Sync: Stück in jedem Clip finden |
| `takt.py` | Tempo, Schläge, Akzente, Abschnitte (librosa) |
| `liste.py` | Schnittliste prüfen, Grundentwurf |
| `render.py` | ffmpeg-Filtergraph bauen, rendern, Sync-Kontrolle |
| `look.py` | Farbe, Effekte, Übergänge, Puls, Einblendungen |
| `stand.py` | Versionen (git im Projektordner) |
| `generieren.py` | Videomodelle über OpenRouter |
| `hochskalieren.py` | Real-ESRGAN lokal |

Tests: `.venv/bin/python -m pytest` (etwa zwei Minuten).

## Lizenz

[Apache-2.0](LICENSE), siehe auch [`NOTICE`](NOTICE). Die Dateien unter `vendor/hyperframes-skills/` stammen aus
[heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) und stehen unter Apache-2.0.
