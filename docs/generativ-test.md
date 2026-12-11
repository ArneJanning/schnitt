# Generatives Video über OpenRouter – Testlauf 2026-12-11

Werkzeug damals: `werkzeuge/openrouter_video.py`, heute `schnitt-cli generieren` (`schnitt/generieren.py`) (Schlüssel aus `~/.pi/agent/auth.json`, prüft Restbudget,
schreibt neben jedes Ergebnis ein `.json` mit Anfrage, Antwort, Kosten). Ergebnisse liegen in
dem Projektordner unter `grafik/gen/` (nicht im Repo). Kosten gesamt: **1,80 $**.

## API (Stand 2026-12)
- `GET /api/v1/videos/models` (öffentlich): 33 Modelle mit Auflösungen, Formaten, Dauern, Preisen.
- `POST /api/v1/videos` → `{id, polling_url}`; `polling_url` abfragen bis `completed`, dann
  `unsigned_urls[0]` mit Schlüssel laden. 1,5–3 min pro Clip.
- Start-/Endbild: `frame_images: [{type: image_url, image_url: {url: data:…}, frame_type: first_frame}]`
  – Data-URI geht.
- Video als Eingabe (Upscale, Edit, Referenz): `input_references` nur als **HTTPS-URL**. Die Files-API
  von OpenRouter nimmt keine Videos. → Rohmaterial müsste öffentlich gehostet werden.
- **Seedance (ByteDance) lehnt Startbilder mit echten Personen ab** (HTTP 400).

## Proben
| Datei | Modell | Kosten | Befund |
|---|---|---|---|
| `atmo_veo.mp4` | veo-3.1-fast, Text, 6 s 1080p 9:16 | 0,60 $ | Weihnachtsbaum, Schleife, Kerzen-Bokeh: sauber, „Stockmaterial“-Qualität. Brauchbar als freier Zwischenschnitt; Kerzen sehen anders aus als am Drehort. |
| `belebt_veo.mp4` | veo-3.1-fast, Startbild 3266 @11 s, 6 s | 0,60 $ | Gesicht, Krone, Kleid bleiben erstaunlich treu. Aber: Bogen streicht teils über den Hals, Geigenform verändert sich, Bogenhand wandert. Für Laien glaubwürdig, für Geiger falsch. Spielt nicht zur Musik. |
| `finger_wan.mp4` | wan-3.0, Startbild Griffhand 3264 @22 s, 5 s | 0,60 $ | Untauglich: Gesicht driftet zu einer anderen Frau, Finger greifen nicht erkennbar, Bogen über dem Griffbrett. |
| Upscale | flux-video-upscale | – | nicht möglich ohne öffentliche URL (s. o.) |

## Schluss
- **Kein generiertes Spielen** (Finger, Bogen) im Promo-Video: physikalisch falsch und nicht zur Musik.
- **Atmosphäre ohne Person** taugt als Zwischenschnitt (Veo, ~0,10 $/s).
- Hochskalieren lokal: `schnitt-cli hochskalieren` (Real-ESRGAN, arsenal `46-hochskalieren.sh`).
  Vergleich am Gesicht (Bild nicht im Repo): general schärfer,
  aber Augen verändert; x2plus wachsartig.
