"""ton: wo liegt das Musikstueck in jedem Clip? (Mehrkamera-Erkennung)

Grob: normierte Kreuzkorrelation der Einsatzhuellkurven (librosa onset strength).
Fein:  GCC-PHAT zwischen Stueck und Clip-Ton im Fenster +-0,15 s um die grobe Stelle.
Ergebnis je Durchgang: 'ab' = Sekunde nach dem ersten Tonsample des Clips, an der das
Stueck beginnt (negativ: Clip setzt mitten im Stueck ein).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from .projekt import Fehler, Projekt

SR = 22050
HOP = 256
SCHRITT = HOP / SR
SCHWELLE = 0.35          # Rauschen ~0,15, echte Durchgaenge ~0,6-0,7 (echtes Projekt, 2026-12-11)
FEIN_FENSTER = 0.15


def lade_ton(pfad: Path) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(pfad), "-vn", "-ac", "1",
                        "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise Fehler(f"Ton von {pfad.name} nicht lesbar: {r.stderr.decode()[-200:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def huelle(y: np.ndarray) -> np.ndarray:
    import librosa
    o = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    return (o - o.mean()) / (o.std() + 1e-9)


def grob(m: np.ndarray, c: np.ndarray, anzahl: int = 6, abstand: float = 8.0,
         bereich: tuple[float, float] | None = None) -> list[tuple[float, float, float]]:
    """Fundstellen (versatz s, guete, ueberlappung s). bereich = erlaubte Versaetze in s."""
    from scipy.signal import correlate
    roh = correlate(c, m, mode="full", method="fft")
    lags = np.arange(-(len(m) - 1), len(c))
    ueber = np.maximum(np.minimum(len(c), lags + len(m)) - np.maximum(0, lags), 1)
    norm = roh / ueber
    norm[ueber < 0.5 * min(len(m), len(c))] = -np.inf
    if bereich is not None:
        t = lags * SCHRITT
        norm[(t < bereich[0]) | (t > bereich[1])] = -np.inf
    funde, sperre, rest = [], int(abstand / SCHRITT), norm.copy()
    for _ in range(anzahl):
        i = int(np.argmax(rest))
        if not np.isfinite(rest[i]):
            break
        funde.append((lags[i] * SCHRITT, float(norm[i]), ueber[i] * SCHRITT))
        rest[max(0, i - sperre): i + sperre] = -np.inf
    return funde


def gcc_phat(signal: np.ndarray, referenz: np.ndarray, max_verschiebung: int) -> tuple[int, float]:
    """Verschiebung von referenz in signal (Samples) und Schaerfe des Gipfels."""
    n = len(signal) + len(referenz)
    nfft = 1 << (n - 1).bit_length()
    S = np.fft.rfft(signal, nfft)
    R = np.fft.rfft(referenz, nfft)
    X = S * np.conj(R)
    X /= np.abs(X) + 1e-12
    cc = np.fft.irfft(X, nfft)
    cc = np.concatenate((cc[-max_verschiebung:], cc[: max_verschiebung + 1]))
    i = int(np.argmax(cc))
    schaerfe = float(cc[i] / (np.median(np.abs(cc)) + 1e-12))
    return i - max_verschiebung, schaerfe


def fein(y_m: np.ndarray, y_c: np.ndarray, lag: float) -> tuple[float, float]:
    """Verfeinert den Versatz; gibt (lag, schaerfe) zurueck. Schaerfe ~1-3 = Rauschen, >8 = sicher."""
    a = max(0.0, -lag) + 0.5                      # Stueckzeit, ab der verglichen wird
    b = min(len(y_m) / SR, len(y_c) / SR - lag) - 0.5
    if b - a < 3:
        return lag, 0.0
    b = min(b, a + 20)                            # 20 s reichen
    ref = y_m[int(a * SR): int(b * SR)]
    w = int(FEIN_FENSTER * SR)
    s0 = int((a + lag) * SR) - w
    if s0 < 0:
        return lag, 0.0
    sig = y_c[s0: s0 + len(ref) + 2 * w]
    if len(sig) < len(ref) + 2 * w:
        return lag, 0.0
    versch, schaerfe = gcc_phat(sig, ref, 2 * w)
    # versch = Lage von ref in sig; erwartet w, Abweichung = Korrektur
    return lag + (versch - w) / SR, schaerfe


def ton(pr: Projekt) -> dict:
    musik = pr.musik()
    if musik is None:
        raise Fehler("Kein Musikstück in musik/ – Betriebsart 'Untermalung' braucht trotzdem eins; "
                     "ohne Musik den Ton eines Clips als musik/ ablegen")
    y_m = lade_ton(musik)
    m = huelle(y_m)
    m_dauer = len(y_m) / SR
    clips_meta = {c["clip"]: c for c in pr.lies("clips.json")["clips"]} if (pr.analyse / "clips.json").exists() else {}
    durchgaenge, warnungen, je_clip = [], [], []
    for clip in pr.clips():
        y_c = lade_ton(clip)
        c_dauer = len(y_c) / SR
        h_c = huelle(y_c)
        # Erst nur dort suchen, wo das ganze Stueck in den Clip passt: sonst kann eine
        # staerkere Teil-Ueberlappung bei wiederholten Passagen den echten Treffer
        # ausblenden (Test 2026-12-11).
        drin = grob(m, h_c, bereich=(-0.5, c_dauer - m_dauer + 0.5)) if c_dauer >= m_dauer - 0.5 else []
        funde = grob(m, h_c)
        beste = max([f[1] for f in funde + drin], default=0.0)
        gewaehlt: list[tuple[float, float, float]] = []
        for f in sorted(drin, key=lambda x: -x[1]):
            if f[1] >= max(SCHWELLE, 0.7 * beste) and all(abs(f[0] - g[0]) >= m_dauer - 1 for g in gewaehlt):
                gewaehlt.append(f)
        teilweise = False
        if not gewaehlt and funde and funde[0][1] >= SCHWELLE:
            gewaehlt, teilweise = [funde[0]], True
        gewaehlt.sort(key=lambda x: x[0])
        for n, (lag, g, _) in enumerate(gewaehlt, 1):
            lag_f, schaerfe = fein(y_m, y_c, lag)
            if abs(lag_f - lag) > 0.1:
                warnungen.append(f"{clip.name}#{n}: Feinabgleich weicht {lag_f - lag:+.3f}s ab – grober Wert behalten")
                lag_f = lag
            von = max(0.0, -lag_f)
            bis = min(m_dauer, c_dauer - lag_f)
            durchgaenge.append({
                "id": f"{clip.name}#{n}", "clip": clip.name, "nr": n,
                "ab": round(lag_f, 4), "guete": round(g, 3), "fein_guete": round(schaerfe, 1),
                "stueck_von": round(von, 3), "stueck_bis": round(bis, 3),
                "teilweise": bool(teilweise or von > 0.05 or bis < m_dauer - 0.05),
            })
        nebenspitze = max([f[1] for f in funde + drin if all(abs(f[0] - g[0]) > 1 for g in gewaehlt)], default=0.0)
        je_clip.append({"clip": clip.name, "dauer": round(c_dauer, 2), "beste_guete": round(beste, 3),
                        "naechste_spitze": round(nebenspitze, 3), "durchgaenge": len(gewaehlt)})
        if not gewaehlt:
            warnungen.append(f"{clip.name}: Stück nicht gefunden (beste Güte {beste:.2f}) – nur frei verwendbar")
        if meta := clips_meta.get(clip.name):
            if meta.get("ton_start") is None:
                warnungen.append(f"{clip.name}: ohne Tonspur")
    mit = sum(1 for c in je_clip if c["durchgaenge"])
    if mit == len(je_clip):
        art, grund = "mehrkamera", f"Stück in allen {mit} Clips"
    elif mit == 0:
        art, grund = "untermalung", "Stück in keinem Clip"
    else:
        art, grund = "gemischt", f"Stück in {mit} von {len(je_clip)} Clips"
    daten = {"musik": pr.relativ(musik), "musik_dauer": round(m_dauer, 3), "betriebsart": art,
             "begruendung": grund, "schwelle": SCHWELLE, "durchgaenge": durchgaenge,
             "clips": je_clip, "warnungen": warnungen,
             "erklaerung": "ab = Sekunde nach dem ersten Tonsample des Clips, an der das Stück beginnt; "
                           "Clipzeit fuer Stueckzeit t = ab + t. fein_guete: Schaerfe des GCC-PHAT-Gipfels "
                           "(~1-3 Rauschen, >8 sicher)."}
    pr.schreib("ton.json", daten)
    return daten
