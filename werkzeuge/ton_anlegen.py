#!/usr/bin/env python3
"""Wo liegt das Musikstueck in jedem Clip? (Entwurf fuer das Werkzeug ton_anlegen)

Vergleicht die Einsatzhuellkurve (onset strength, librosa) des Stuecks mit der
jedes Clips per normierter Kreuzkorrelation. Ausgabe je Clip die besten
Fundstellen (mind. 10 s auseinander):
  versatz  = Sekunde im Clip, an der das Stueck beginnt (negativ: Clip setzt
             mitten im Stueck ein, bei -versatz Sekunden des Stuecks)
  guete    = Korrelation 0..1 ueber den ueberlappenden Teil
  deutlich = Abstand zur naechstbesten Fundstelle (Guete-Verhaeltnis)

Aufruf: ton_anlegen.py <musik> <clip> [<clip> ...]   (gibt JSON aus)
"""
import json
import subprocess
import sys

import numpy as np
import librosa
from scipy.signal import correlate

SR = 22050
HOP = 256                       # ~11,6 ms je Schritt
SCHRITT = HOP / SR


def ton(pfad: str) -> np.ndarray:
    roh = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", pfad, "-vn", "-ac", "1", "-ar", str(SR),
         "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(roh, dtype=np.float32)


def huelle(y: np.ndarray) -> np.ndarray:
    o = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    return (o - o.mean()) / (o.std() + 1e-9)


def fundstellen(m: np.ndarray, c: np.ndarray, anzahl: int = 3):
    roh = correlate(c, m, mode="full", method="fft")
    lags = np.arange(-(len(m) - 1), len(c))
    # Ueberlappung je Versatz, damit kurze Randueberlappungen nicht gewinnen
    ueber = np.minimum(len(c), lags + len(m)) - np.maximum(0, lags)
    ueber = np.maximum(ueber, 1)
    norm = roh / ueber
    norm[ueber < 0.5 * min(len(m), len(c))] = -np.inf
    funde, sperre = [], int(10 / SCHRITT)
    rest = norm.copy()
    for _ in range(anzahl):
        i = int(np.argmax(rest))
        if not np.isfinite(rest[i]):
            break
        funde.append((lags[i] * SCHRITT, float(norm[i]), int(ueber[i]) * SCHRITT))
        rest[max(0, i - sperre): i + sperre] = -np.inf
    return funde


def main() -> None:
    musik, clips = sys.argv[1], sys.argv[2:]
    m = huelle(ton(musik))
    aus = {"musik": musik, "musik_dauer": round(len(m) * SCHRITT, 2), "clips": []}
    for c_pfad in clips:
        c = huelle(ton(c_pfad))
        f = fundstellen(m, c)
        beste = f[0] if f else (0, 0, 0)
        zweite = f[1][1] if len(f) > 1 else 0
        aus["clips"].append({
            "clip": c_pfad.rsplit("/", 1)[-1],
            "dauer": round(len(c) * SCHRITT, 2),
            "fundstellen": [{"versatz": round(v, 3), "guete": round(g, 3),
                             "ueberlappung": round(u, 1)} for v, g, u in f],
            "deutlich": round(beste[1] / zweite, 2) if zweite > 0 else None,
        })
    json.dump(aus, sys.stdout, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
