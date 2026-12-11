<p align="right"><a href="README.md">Deutsch</a> · <a href="README.ru.md">Русский</a> · <b>English</b></p>

# schnitt

**Music-video editing with an AI as the editor, and you directing.**

You drop the raw clips and your track into a folder. An AI agent reviews the footage, proposes a
dramaturgy, writes the edit decision list, renders previews and explains every cut. You watch and give
notes like in a mix: "lose the close-up at 0:21", "match the hall's colours to the tree". Built for
performance videos: someone plays the same piece several times to playback, from several angles, and
the cut stays **in sync with the music to the frame**.

> **The AI never touches a pixel.** It only makes decisions and writes them into a text file. Ordinary
> tools (ffmpeg, librosa) carry them out, frame-accurately and reproducibly. Nothing is invented;
> everything you see is real footage.

> Command and field names are German (*schnitt* means "cut"). See the [glossary](#glossary).

---

## Contents

- [The idea in one picture](#the-idea-in-one-picture)
- [Architecture](#architecture)
- [How a session goes](#how-a-session-goes)
- [Requirements](#requirements)
- [Setup](#setup)
- [The first project](#the-first-project)
- [Talking to the agent](#talking-to-the-agent)
- [Which model?](#which-model)
- [Commands](#commands)
- [The edit list `schnitt.json`](#the-edit-list-schnittjson)
- [Effects](#effects)
- [Versions](#versions)
- [Sync: how it is made and checked](#sync-how-it-is-made-and-checked)
- [Shooting for the edit](#shooting-for-the-edit)
- [Honest limits](#honest-limits)
- [Repository layout](#repository-layout)
- [Glossary](#glossary)
- [License](#license)

---

## The idea in one picture

If you have comped takes in a DAW, you already know the architecture. It is **comping, with picture**:

| In a DAW | In schnitt |
|---|---|
| Aligning takes to the waveform | `ton` finds where the track plays in every clip, to the millisecond |
| Tempo map | `takt`: tempo, beats, downbeats, accents, sections |
| Project file | `schnitt.json`: from second X to Y which take, which zoom, which colour |
| Bounce | `vorschau` (fast, small) and `rendern` (master) |
| Project versions | `stand`, `staende`, `zurueck` (git inside the project folder) |
| Engineer at the desk | the AI agent ([pi](https://github.com/earendil-works/pi) with a language model) |
| Producer | you |

## Architecture

Three cleanly separated layers: **tools without AI** analyse and render; the **edit list** is the only
interface; the **agent** reads, looks, decides and writes nothing but that list.

```mermaid
flowchart TB
    subgraph Ordner["Project folder"]
        roh["roh/<br/>original clips<br/>(read-only)"]
        musik["musik/<br/>the track"]
    end

    subgraph Analyse["Analysis – no AI"]
        sichten["sichten<br/>proxies, metadata,<br/>contact sheets"]
        ton["ton<br/>find the track in each clip<br/>(multicam sync)"]
        takt["takt<br/>tempo, beats,<br/>accents, sections"]
    end

    agent{{"AI agent<br/>sees images, reads data,<br/>plans and explains"}}
    liste[("schnitt.json<br/>the edit list")]

    subgraph Pruefung["Checks – no AI"]
        pruefen["pruefen<br/>every value, every range"]
        kontrolle["kontrolle<br/>sync against the<br/>camera audio"]
    end

    subgraph Render["Render – ffmpeg"]
        vorschau["vorschau<br/>540×960, seconds"]
        final["rendern<br/>1080×1920, minutes"]
    end

    regie(("You<br/>director"))

    roh --> sichten & ton
    musik --> ton & takt
    sichten & ton & takt --> agent
    agent -- writes --> liste
    liste --> pruefen & kontrolle
    pruefen & kontrolle -- findings --> agent
    liste --> vorschau
    vorschau --> regie
    regie -- notes --> agent
    regie -- "approved" --> final
```

Why this way? Because language models are good at **deciding** and bad at **calculating**. Everything
that has to be exact (sync, frame boundaries, colour values) is done by deterministic code. Everything
that needs taste (which shot when, where to breathe, where the peak is) is done by the model. And
because the decisions live in a text file, they can be read, checked, versioned and edited by hand.

## How a session goes

```mermaid
sequenceDiagram
    autonumber
    actor R as You (director)
    participant A as AI agent
    participant C as schnitt-cli
    participant F as ffmpeg

    R->>A: "New project: 9:16 promo reel, propose a dramaturgy first."
    A->>C: sichten, ton, takt
    C-->>A: clips, takes, tempo, sections, contact sheets
    A->>A: look at the frames, write beschreibung.json
    A->>R: dramaturgy: energy curve, where close, where wide, where calm
    R->>A: "Good, but slow motion at the end."
    A->>C: write schnitt.json, pruefen, kontrolle
    C-->>A: valid · all cuts within one frame
    A->>F: vorschau
    F-->>R: ausgabe/vorschau.mp4
    R->>A: notes ("lose the close-up at 0:21")
    Note over A,C: every preview saves a version automatically
    A->>F: new vorschau
    R->>A: "Approved, master it."
    A->>F: rendern
    F-->>R: ausgabe/final-1080x1920.mp4
```

## Requirements

| | |
|---|---|
| **System** | Linux or macOS. On Windows via WSL2. Developed on Arch Linux; macOS with Homebrew should work but is untested. |
| **Required** | Python ≥ 3.12, ffmpeg (with libx264 and libvpx), Node.js ≥ 22.19 with npm, git |
| **Agent** | [pi](https://github.com/earendil-works/pi): `npm install -g --ignore-scripts @earendil-works/pi-coding-agent` |
| **Model** | a large model with vision, see [Which model?](#which-model) |
| **Optional** | Chromium/Chrome (titles with HyperFrames), [uv](https://docs.astral.sh/uv/) (faster setup), NVIDIA GPU (AI upscaling), OpenRouter key (generated mood shots) |

## Setup

```bash
git clone https://github.com/ArneJanning/schnitt.git ~/schnitt
~/schnitt/bin/einrichten --test
```

`einrichten` checks the tools (including whether ffmpeg has every filter needed), creates the Python
environment `.venv`, installs HyperFrames and, with `--test`, runs the tests (about two minutes, on
synthetic footage). Then add to `~/.bashrc` or `~/.zshrc`:

```bash
export PATH="$HOME/schnitt/bin:$PATH"
export SCHNITT_WURZEL="$HOME/Videos/schnitt"   # where projects live (default)
export SCHNITT_REGIE="Your Name, English"      # who directs, and in which language
```

Start `pi` once on its own, connect your model provider with `/login` (subscription or API key) and
pick the model with `/model`.

| Variable | Meaning | Default |
|---|---|---|
| `SCHNITT_WURZEL` | folder holding the projects | `~/Videos/schnitt` |
| `SCHNITT_REGIE` | name and language of the director, passed to the agent | language of the first message |
| `SCHNITT_PI` | pi executable if not on `PATH` | `pi` |
| `CHROMIUM` | browser for HyperFrames | detected Chromium/Chrome |
| `OPENROUTER_API_KEY` | for `generieren` | otherwise pi's login |
| `SCHNITT_GEN_BUDGET` | max $ per project for generated clips | `5` |
| `SCHNITT_HOCH` | location of the upscaling environment | `~/.local/share/schnitt/hochskalieren` |

**Upscaling** (optional, NVIDIA): `bin/hochskalieren-einrichten` creates a separate environment with
PyTorch and two Real-ESRGAN models (about 6.5 GB; models checksum-verified).

## The first project

```bash
mkdir -p ~/Videos/schnitt/my-reel/{roh,musik}
cp ~/Footage/IMG_*.MOV ~/Videos/schnitt/my-reel/roh/    # clips (never modified)
cp ~/Mixes/track.m4a ~/Videos/schnitt/my-reel/musik/    # exactly one audio file
schnitt my-reel
```

`schnitt` starts pi in the project folder with the working instructions (`skill/SKILL.md`) and the
HyperFrames skills loaded. Then just talk, for example:

> New project. Analyse everything, look at every clip yourself and describe it. Goal: a 9:16 promo reel
> for Instagram, lots of energy but two or three breathers. Propose a dramaturgy before you cut.

`/resume` in pi brings back an earlier session of the same project. Afterwards a project looks like this:

```
my-reel/
├── roh/            original clips (read-only)
├── musik/          the track
├── analyse/        clips.json, ton.json, takt.json, beschreibung.json, proxy/, bilder/
├── schnitt.json    the edit list – the heart of it
├── grafik/         titles and end card (HyperFrames)
├── gen/            generated cutaways (optional)
├── hoch/           upscaled clips (optional)
├── ausgabe/        vorschau.mp4, final-1080x1920.mp4
└── .git/           versions (edit list and analysis only, no media)
```

## Talking to the agent

You steer everything in plain language, the way you would give notes to an editor. The agent turns that
into commands and entries in `schnitt.json`, checks the result and renders a new preview. Examples from
real sessions:

| You say | What happens |
|---|---|
| **Brief** | |
| "New project. Analyse everything and look at every clip yourself." | `sichten`, `ton`, `takt`; the agent reads the contact sheets and writes `beschreibung.json` |
| "Goal: 9:16 promo reel for Instagram, 30 seconds, festive and elegant." | format and direction for every later decision |
| "Propose a dramaturgy before you cut." | energy curve, where close, where wide, where calm, with reasons, no cut yet |
| **Cutting** | |
| "Lose the close-up at 0:21, she isn't smiling there." | the segment gets another take; `pruefen`, `kontrolle`, new preview |
| "More close-ups on the accents." | accents from `takt.json` → close takes there |
| "Hold the shots longer in the quiet part, a whole bar." | fewer, longer segments in that section |
| "Give the opening more drive: cut on every beat." | segments of 0.44 s instead of 1.76 s (136 BPM) |
| "At 0:18 the bow looks slightly off." | `kontrolle` re-measures; if > 1 frame, another take instead of a guessed correction |
| "After the last note, the bow gesture in slow motion." | free segment from a 60 fps clip with `tempo 0.5` |
| **Picture and colour** | |
| "She's tiny in the hall, zoom in." | `zoom` and `mitte` on the hall wides (4K takes 2.0) |
| "The hall should match the tree in colour." | `look.clips` matching; the dress or something else neutral as reference, with measurements |
| "Warmer, more festive, a bit more sparkle on the lights." | `look.farbe.waerme`, `glow` |
| "Skin is getting orange." | less warmth, per segment via `effekt.farbe` if needed |
| **Effects** | |
| "A whip pan into part B." | `uebergang: whip` on the first segment of part B |
| "In the chorus the picture should pump on every beat." | `puls` with `zoom` from … to … |
| "A strobe on the peak, but short." | `uebergaenge: strobo` with `dauer` ~0.8 s |
| "Fewer effects, it's too much." | the agent removes everything without a musical reason and tells you what |
| **Titles** | |
| "Name big at the start, Instagram handle on the end card, bold modern type." | HyperFrames titles in `grafik/`, as `einblendungen` |
| **Versions** | |
| "Save this, I'm sending it out." | `stand --name sent-v1` |
| "The previous version was better." / "Show me the first version side by side." | `zurueck` / `vorschau --stand …` |
| **Done** | |
| "Approved. Master it." | `rendern` at full resolution, `hochskalieren` first if needed |

**Tips**

- **Give times from the player** ("at 0:21"). The agent maps them to segments.
- **One note per point**; several in one message are fine, numbered is better.
- **Ask why**: "Why did you cut to the wide at 0:09?" Every decision is stored with its reason in the
  edit list (`notiz`).
- **Set boundaries**: "Hard cuts only, no effects." / "Ask me before you generate anything."
- **Describe taste, not parameters**: "like a rock video", "calmer, more chamber music". The agent finds
  the values and shows you the result.
- The agent renders the master only on your explicit word.

## Which model?

In principle any model pi supports, and that is a lot (Anthropic, OpenAI, Google, OpenRouter with
hundreds of models, local ones via Ollama …). **In practice only a few are up to it**, because the work
demands three things at once:

1. **Vision.** The agent has to *look* at contact sheets: where is the face, where is she turned away,
   where is it soft. A model without image input cuts blind.
2. **Reliable tool use over long chains.** A session is dozens of commands, files, checks and fixes in
   a row.
3. **Long context and judgement.** Analysis, dramaturgy, edit list and notes all have to stay in view.

| Class | Suitability |
|---|---|
| Large frontier models with vision (Claude Opus/Sonnet, GPT, Gemini Pro) | suitable. **Only Claude Opus has been tested so far.** |
| Mid-size and fast models | maybe for simple cuts; more errors, flatter taste |
| Small and local models (≤ 10 B) | not suitable: fail at images and at the length of the work |

Easiest is one OpenRouter key with a spending limit: it covers the language model and `generieren`.
Roughly 5–20 $ per video, depending on the back-and-forth. An existing Claude or ChatGPT subscription can
also be connected via pi's `/login`, where the provider allows it.

## Commands

All commands take the project (name under `$SCHNITT_WURZEL`, a path, or `.` inside the folder). Usually
the agent runs them; you can too.

| Command | Does |
|---|---|
| `schnitt <project>` | start the agent in the project |
| `schnitt-cli sichten .` | proxies, metadata, contact sheets → `analyse/clips.json`, `analyse/bilder/` |
| `schnitt-cli ton .` | find the track in every clip → `analyse/ton.json` |
| `schnitt-cli takt .` | tempo, beats, accents, sections → `analyse/takt.json` |
| `schnitt-cli entwurf .` | mechanical first draft on the beat (a starting point, not a cut) |
| `schnitt-cli pruefen .` | validate the edit list |
| `schnitt-cli kontrolle .` | measure the sync of every segment against the camera audio |
| `schnitt-cli vorschau .` | fast preview → `ausgabe/vorschau.mp4` |
| `schnitt-cli rendern .` | master → `ausgabe/final-1080x1920.mp4` |
| `schnitt-cli stand . "why"` `[--name v1]` | save a version |
| `schnitt-cli staende .` | list versions |
| `schnitt-cli vorschau . --stand v1` | render an old version for comparison |
| `schnitt-cli zurueck . v1` | go back to a version (the current one is saved first) |
| `schnitt-cli hochskalieren .` | upscale 1080p clips where the cut zooms in (local, NVIDIA) |
| `schnitt-cli generieren . name --prompt "…"` | generated mood shot via OpenRouter (costs money, no people) |
| `schnitt-cli status .` | overview |

## The edit list `schnitt.json`

The complete reference is the agent's working instructions, [`skill/SKILL.md`](skill/SKILL.md) (German;
the agent reads it, you don't have to). A small example:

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

- **Synced** (`durchgang`): a take from `ton.json`, i.e. one complete performance inside a clip. Picture
  time follows track time; bow and sound match.
- **Free** (`clip` + `clip_ab`): any point of a clip, e.g. slow motion after the last note, cutaways.
- `von`/`bis` are seconds of the track; segments follow each other without gaps. (The example leaves out
  the middle between 3.69 and 31.7 s; `pruefen` would report the gap.)

## Effects

```mermaid
mindmap
  root((schnitt.json))
    Per segment
      zoom and mitte
      farbe
      kippen
      shake
      freeze
      lichtspur
      farbakzent
      farbversatz
      tempo, free only
    Transition
      whip
      blende, weiss, schwarz
      wischen, schieben
      zoom, kreis, pixel
    Moments
      blitz
      punch
      strobo
      glitch
    Beat pulse
      zoom
      hell
    Look
      match per clip
      base grade
      glow, korn, vignette
      anamorph
      LUT
    Overlays
      titles with alpha
```

| Effect | What it does | Tip |
|---|---|---|
| **Transitions** (`uebergang`) | whip pan, dissolve, wipes … | both sides stay synced; hard cuts remain the rule |
| **Beat pulse** (`puls`) | zoom or brightness pumping on beats, downbeats or accents | only on driving passages |
| **Dutch angle** (`kippen`) | tilted frame, also as a move `[start, end]` | for tension, not as a constant |
| **Strobe** | flash sequence, 2–15 per second | one or two peaks |
| **Colour matching** (`look.clips`, `effekt.farbe`) | match locations and individual takes | use something neutral that appears everywhere as reference |
| shake, freeze, lichtspur, farbakzent, farbversatz, glitch, anamorph, LUT, split screen | see the skill | sparingly; each effect needs a musical reason |
| **Titles** (`einblendungen`) | graphics with alpha from [HyperFrames](https://github.com/heygen-com/hyperframes) | not affected by the grade |

## Versions

Every project folder is its own git repo holding only the **cut** (edit list, analysis, scripts, titles),
no media. Every preview and every master saves a version automatically. Everything you have ever seen
can be restored.

```mermaid
gitGraph
    commit id: "Session start"
    commit id: "Analysis done"
    commit id: "First cut"
    commit id: "Preview 1"
    commit id: "Colour matched" tag: "sent-v1"
    commit id: "Rockstar variant"
    commit id: "Preview 2"
    commit id: "back to sent-v1"
```

"The previous one was better" is one command: `schnitt-cli zurueck . sent-v1`. To compare without
touching the current work: `schnitt-cli vorschau . --stand sent-v1`.

## Sync: how it is made and checked

During the shoot the playback runs and the camera records it through the room. `ton` searches the track
in that camera audio (coarse by cross-correlating onset envelopes, fine by GCC-PHAT on the signal) and
thus finds, for every take, the offset between clip and track. The edit list counts in track time; the
renderer converts it to clip time.

```mermaid
flowchart LR
    S["track time t<br/>from schnitt.json"] --> P["+ take offset<br/>from ton.json"]
    P --> B["frame in the clip"]
    B --> V["video"]
    K["camera audio<br/>at the same point"] --> G{"kontrolle:<br/>matches the track?"}
    S --> G
    G -- "≤ 1 frame (33 ms)" --> OK["in sync"]
    G -- "> 1 frame" --> X["switch take"]
```

`kontrolle` re-measures every segment exactly where the renderer reads it. The result is "within one
frame" or not; finer is impossible because room reflections smear the measurement by 10–35 ms. For the
eye that is enough.

## Shooting for the edit

The cut can only use what was shot. What helps most:

1. **Full takes to playback**, same choreography each time. That is what makes multicam possible.
2. Per look at least **three shots**: wide, medium, close (face and instrument).
3. One or two takes just for **details**: fingering hand, bow, face in profile.
4. 30 seconds **without playing**: looks, a smile, costume, the room – free cutaways.
5. **4K, 60 fps**; one colour temperature per location; playback loud enough for the camera to hear.

## Honest limits

- The model hears music as data (tempo, energy, sections), not as feeling. Its taste is solid, but not
  yours. **It needs a director.**
- Speed changes in synced parts are impossible by design, or the bow would no longer match. Slow motion
  only in free segments.
- Generated video of people playing is physically wrong (fingers, bow) and doesn't match the music. So
  `generieren` is only meant for mood shots without people. Test report (German):
  [`docs/generativ-test.md`](docs/generativ-test.md).
- AI upscaling invents detail and can change eyes. Always check zoomed faces in the master.
- The agent's instructions and the internals are German. The model understands them, and with
  `SCHNITT_REGIE` it talks to you in your language.
- Developed and tested on one Linux machine, on one real project. Expect rough edges.

## Repository layout

```
bin/          schnitt (start the agent), schnitt-cli, einrichten, hochskalieren-einrichten
schnitt/      the core in Python: analysis, checks, render, versions, effects
skill/        SKILL.md – the agent's working instructions
vendor/       HyperFrames skills (Apache-2.0, see HERKUNFT.txt and LICENSE)
werkzeuge/    helpers (upscaling worker)
tests/        end-to-end tests with synthetic footage (no real clips in the repo)
docs/         design and test reports (German)
```

| Module | Job |
|---|---|
| `sichten.py` | metadata, proxies, scene changes, contact sheets |
| `ton.py` | multicam sync: find the track in every clip |
| `takt.py` | tempo, beats, accents, sections (librosa) |
| `liste.py` | validate the edit list, first draft |
| `render.py` | build the ffmpeg filter graph, render, sync check |
| `look.py` | colour, effects, transitions, pulse, overlays |
| `stand.py` | versions (git in the project folder) |
| `generieren.py` | video models via OpenRouter |
| `hochskalieren.py` | Real-ESRGAN, locally |

Tests: `.venv/bin/python -m pytest` (about two minutes).

## Glossary

| German | English |
|---|---|
| schnitt | cut, edit |
| roh, musik, analyse, ausgabe | raw clips, music, analysis, output |
| sichten / ton / takt | review footage / sound (sync) / beat |
| entwurf, pruefen, kontrolle | draft, validate, check |
| vorschau, rendern | preview, render master |
| stand, staende, zurueck | version, versions, go back |
| durchgang | take (one complete performance inside a clip) |
| segment, von, bis | segment, from, to (seconds of the track) |
| effekt, uebergang, puls | effect, transition, pulse |
| kippen, blitz, glow, korn | tilt, flash, glow, grain |
| hochskalieren, generieren | upscale, generate |
| Regie | director (you) |

## License

[Apache-2.0](LICENSE), see also [`NOTICE`](NOTICE). The files under `vendor/hyperframes-skills/` come from
[heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) and are licensed under Apache-2.0.
