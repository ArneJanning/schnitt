"""takt: Tempo, Taktschlaege, Takt-Einsen, Energie, Abschnitte, starke Akzente."""
from __future__ import annotations

import numpy as np

from .projekt import Fehler, Projekt
from .ton import SR, lade_ton


def takt(pr: Projekt) -> dict:
    import librosa
    musik = pr.musik()
    if musik is None:
        raise Fehler("Kein Musikstück in musik/")
    y = lade_ton(musik)
    dauer = len(y) / SR
    hop = 512
    onset = librosa.onset.onset_strength(y=y, sr=SR, hop_length=hop)
    tempo, schlag_frames = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=hop, trim=False)
    tempo = float(np.atleast_1d(tempo)[0])
    schlaege = librosa.frames_to_time(schlag_frames, sr=SR, hop_length=hop)
    if len(schlaege) < 4:
        raise Fehler(f"Zu wenige Taktschläge erkannt ({len(schlaege)}) – Stück zu kurz oder ohne Puls")
    # Takt-Eins: von 4 moeglichen Phasen die mit der meisten Einsatzenergie
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    st = onset[np.minimum(schlag_frames, len(onset) - 1)] + 0.5 * rms[np.minimum(schlag_frames, len(rms) - 1)] / (rms.max() + 1e-9)
    phase = int(np.argmax([st[p::4].sum() for p in range(4)]))
    takte = schlaege[phase::4]
    # Energie je Schlag (0..1), z. B. fuer Schnittdichte
    e = rms[np.minimum(schlag_frames, len(rms) - 1)]
    energie = (e - e.min()) / (e.max() - e.min() + 1e-9)
    # Abschnitte: schlagsynchrone Chroma+MFCC, agglomerativ
    k = int(max(2, min(6, round(dauer / 8))))
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=hop)
    mfcc = librosa.feature.mfcc(y=y, sr=SR, hop_length=hop, n_mfcc=13)
    merk = np.vstack([librosa.util.normalize(chroma, axis=0), mfcc / (np.abs(mfcc).max() + 1e-9)])
    sync = librosa.util.sync(merk, schlag_frames)
    grenzen_idx = librosa.segment.agglomerative(sync, k)
    grenzen = sorted({0.0, *[round(float(schlaege[min(i, len(schlaege) - 1)]), 3) for i in grenzen_idx if i > 0]})
    # starke Akzente (fuer Blitz/Schnitt): groesste Einsatzspitzen, >= 1 s auseinander
    spitzen = librosa.util.peak_pick(onset, pre_max=10, post_max=10, pre_avg=20, post_avg=20, delta=0.5, wait=40)
    spitzen = sorted(spitzen, key=lambda i: -onset[i])[:8]
    akzente = sorted(round(float(librosa.frames_to_time(i, sr=SR, hop_length=hop)), 3) for i in spitzen)
    daten = {
        "musik": pr.relativ(musik), "dauer": round(dauer, 3), "tempo": round(tempo, 2),
        "schlaege": [round(float(t), 3) for t in schlaege],
        "takte": [round(float(t), 3) for t in takte],
        "energie_je_schlag": [round(float(x), 2) for x in energie],
        "abschnitte": grenzen, "akzente": akzente,
        "erklaerung": "Zeiten in Sekunden Stückzeit. takte = vermutete Takt-Einsen (4/4 angenommen). "
                      "abschnitte = Beginn musikalischer Abschnitte. akzente = stärkste Einsätze.",
    }
    pr.schreib("takt.json", daten)
    return daten
