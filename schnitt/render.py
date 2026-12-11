"""render: Schnittliste -> Video (Vorschau aus Proxys, Endfassung aus Originalen)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .liste import lade_liste, pruefen
from .look import (clip_filter, einblend_eingaben, geometrie_filter, gesamt_kette, segment_filter,
                   stil_filter, xfade_name)
from .projekt import Fehler, Projekt


def _quelle(pr: Projekt, clip: dict, endfassung: bool) -> tuple[Path, float]:
    """(Datei, Versatz Tonspur->Dateizeit) fuer Original bzw. Proxy."""
    if endfassung:
        return pr.quelle(clip["clip"]), (clip["ton_start"] or 0.0) - clip["datei_start"]
    return pr.ordner / clip["proxy"], (clip["proxy_ton_start"] or 0.0) - clip["proxy_datei_start"]


def render(pr: Projekt, endfassung: bool = False, liste: str | None = None, stand: str | None = None) -> Path:
    """stand: schnitt.json eines gesicherten Stands rendern (Ausgabe mit dessen Namen im Dateinamen)."""
    from . import stand as st
    if stand:
        liste = str(st.liste_aus_stand(pr, stand))
    elif liste is None:
        st.auto(pr, "Endfassung gerendert (automatisch)" if endfassung else "Vorschau (automatisch)")
    d = lade_liste(pr, liste)
    fehler = pruefen(pr, d)
    if fehler:
        raise Fehler("Schnittliste ungültig – nichts gerendert:\n  " + "\n  ".join(fehler))
    clips = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    dgs = {x["id"]: x for x in pr.lies("ton.json")["durchgaenge"]} if (pr.analyse / "ton.json").exists() else {}
    fps = d["format"]["fps"]
    B, H = d["format"]["breite"], d["format"]["hoehe"]
    if not endfassung:
        B, H = B // 2 // 2 * 2, H // 2 // 2 * 2
    takt = pr.lies("takt.json") if (pr.analyse / "takt.json").exists() else {}
    seg = d["segmente"]
    eingaben: list[str] = []
    filter_teile: list[str] = []

    def rand(i: int) -> int:
        """Bilder, die ein Uebergang am Beginn von Segment i auf jeder Seite braucht (halbe Dauer)."""
        if i <= 0 or i >= len(seg) or "uebergang" not in seg[i]:
            return 0
        return max(1, round(seg[i]["uebergang"].get("dauer", 0.3) / 2 * fps))

    def quelle(q: dict, s: dict) -> tuple[dict, Path, float]:
        """(clips.json-Eintrag, Datei, Dateizeit des Segmentbeginns) fuer Segment oder Split-Teil."""
        if "durchgang" in q:
            dg = dgs[q["durchgang"]]
            clip = clips[dg["clip"]]
            datei, ton_versatz = _quelle(pr, clip, endfassung)
            return clip, datei, ton_versatz + dg["ab"] + s["von"] + s.get("korrektur_ms", 0) / 1000
        clip = clips[q["clip"]]
        datei, _ = _quelle(pr, clip, endfassung)
        return clip, datei, float(q["clip_ab"])

    def bild(q: dict, s: dict, eff: dict, n_ges: int, e_in: int, BB: int, HH: int, name: str) -> str:
        """Eine Bildquelle -> Filterzeile [name] in BBxHH, n_ges Bilder ab e_in Bilder vor Segmentbeginn."""
        clip, datei, pos = quelle(q, s)
        tempo = float(eff.get("tempo", 1.0))
        start = pos - e_in / fps * tempo
        if endfassung:
            from .hochskalieren import gueltig
            # hochskalierte Fassung (gleiche Zeitachse), wenn dieser Ausschnitt gerechnet ist
            datei = gueltig(pr, clip["clip"], start, start + n_ges / fps * tempo) or datei
        vor = max(0.0, start - 1.0)
        rest = start - vor
        laenge = n_ges / fps * tempo + 1.5
        idx = len([a for a in eingaben if a == "-i"])
        eingaben.extend(["-ss", f"{vor:.4f}", "-t", f"{rest + laenge:.4f}", "-i", str(datei)])
        mx, my = q.get("mitte", eff.get("mitte", [0.5, 0.5]))
        kette = [f"[{idx}:v]trim=start={rest:.4f}", "setpts=PTS-STARTPTS"]
        if tempo != 1.0:
            kette.append(f"setpts=PTS/{tempo}")
        kette.append(f"fps={fps}")
        if "freeze" in eff:
            # ab Bild F steht das Bild bis zum Segmentende (danach geht es im naechsten Segment synchron weiter)
            kette += [f"loop=loop={n_ges}:size=1:start={round(eff['freeze'] * fps) + e_in}", f"setpts=N/({fps}*TB)"]
        kette.append(f"trim=end_frame={n_ges}")
        z = q.get("zoom", eff.get("zoom"))
        if z and z != [1.0, 1.0]:
            # Erst auf eine Leinwand von zmax x Ausgabegroesse skalieren, DANN zoomen: so
            # nutzt ein 2.0-Zoom auf 4K-Material die volle Aufloesung.
            z0, z1 = z
            zmax = max(z0, z1)
            LB, LH = int(BB * zmax) // 2 * 2, int(HH * zmax) // 2 * 2
            schritte = max(1, n_ges - 1)
            kette += [f"scale={LB}:{LH}:force_original_aspect_ratio=increase:flags=lanczos",
                      f"crop={LB}:{LH}:(in_w-{LB})*{mx}:(in_h-{LH})*{my}",
                      f"zoompan=z='{z0}+({z1}-{z0})*on/{schritte}':x='(iw-iw/zoom)*{mx}':"
                      f"y='(ih-ih/zoom)*{my}':d=1:s={BB}x{HH}:fps={fps}"]
        else:
            kette += [f"scale={BB}:{HH}:force_original_aspect_ratio=increase:flags=lanczos",
                      f"crop={BB}:{HH}:(in_w-{BB})*{mx}:(in_h-{HH})*{my}"]
        kette += clip_filter(d.get("look"), clip["clip"])
        kette += ["setsar=1", "format=yuv420p", f"setpts=PTS-STARTPTS[{name}]"]
        return ",".join(kette)

    laengen: list[int] = []
    for k, s in enumerate(seg):
        n = round(s["bis"] * fps) - round(s["von"] * fps)
        e_in, e_out = rand(k), rand(k + 1)
        n_ges = n + e_in + e_out
        laengen.append(n_ges)
        eff = s.get("effekt", {})
        if "split" in s:
            sp = s["split"]
            teile = sp["teile"]
            m = len(teile)
            senkrecht = sp.get("anordnung", "uebereinander") == "uebereinander"
            # Teilgroessen gerade, Rest an den letzten Teil
            if senkrecht:
                groessen = [(B, (H // m) // 2 * 2)] * (m - 1)
                groessen.append((B, H - sum(g[1] for g in groessen)))
            else:
                groessen = [((B // m) // 2 * 2, H)] * (m - 1)
                groessen.append((B - sum(g[0] for g in groessen), H))
            for j, (q, (bb, hh)) in enumerate(zip(teile, groessen)):
                filter_teile.append(bild(q, s, eff, n_ges, e_in, bb, hh, f"t{k}_{j}"))
            stapel = "vstack" if senkrecht else "hstack"
            kette = ["".join(f"[t{k}_{j}]" for j in range(m)) + f"{stapel}=inputs={m}"]
            fuge = round(sp.get("fuge", 6) * B / 1080)
            if fuge:
                pos = 0
                for bb, hh in groessen[:-1]:
                    pos += hh if senkrecht else bb
                    kette.append(f"drawbox=y={pos - fuge // 2}:x=0:w={B}:h={fuge}:color=black:t=fill" if senkrecht else
                                 f"drawbox=x={pos - fuge // 2}:y=0:w={fuge}:h={H}:color=black:t=fill")
        else:
            filter_teile.append(bild(s, s, eff, n_ges, e_in, B, H, f"q{k}"))
            kette = [f"[q{k}]null"]
        kette += geometrie_filter(eff, B, H, n_ges / fps)
        kette += segment_filter(eff.get("farbe"))
        kette += stil_filter(eff, B)
        kette += ["setsar=1", "format=yuv420p", f"setpts=PTS-STARTPTS[v{k}]"]
        filter_teile.append(",".join(kette))

    # Montage: Bloecke harter Schnitte (concat), dazwischen Uebergaenge (xfade, beidseitig synchron)
    bloecke: list[list[int]] = [[0]]
    for k in range(1, len(seg)):
        if "uebergang" in seg[k]:
            bloecke.append([k])
        else:
            bloecke[-1].append(k)
    whip: list[tuple[float, float]] = []
    akt, akt_bilder = None, 0
    for b, block in enumerate(bloecke):
        # einheitliche Zeitbasis: concat liefert 1/1000000, ein Einzelsegment 1/fps -- xfade verlangt
        # gleiche Zeitbasen (Fehler bei Uebergang in einen Einzelblock, gefunden von pi 2026-12-11)
        if len(block) > 1:
            filter_teile.append("".join(f"[v{k}]" for k in block) + f"concat=n={len(block)}:v=1:a=0,settb=AVTB[b{b}]")
        else:
            filter_teile.append(f"[v{block[0]}]settb=AVTB[b{b}]")
        bilder = sum(laengen[k] for k in block)
        if akt is None:
            akt, akt_bilder = f"b{b}", bilder
            continue
        k = block[0]
        u = seg[k]["uebergang"]
        e = rand(k)
        versatz = (akt_bilder - 2 * e) / fps
        filter_teile.append(f"[{akt}][b{b}]xfade=transition={xfade_name(u)}:duration={2 * e / fps:.4f}"
                            f":offset={versatz:.4f}[x{b}]")
        if u["art"] == "whip":
            whip.append((versatz, versatz + 2 * e / fps))
        akt, akt_bilder = f"x{b}", akt_bilder + bilder - 2 * e
    filter_teile.append(f"[{akt}]null[vroh]")
    musik_idx = None
    if d.get("musik"):
        musik_idx = len([a for a in eingaben if a == "-i"])
        eingaben += ["-i", str(pr.ordner / d["musik"])]
        filter_teile.append(f"[{musik_idx}:a]atrim=0:{d['dauer']},asetpts=PTS-STARTPTS[a]")
    erste = len([a for a in eingaben if a == "-i"])
    eingaben += einblend_eingaben(d, pr.ordner)
    filter_teile += gesamt_kette(d, B, H, fps, "vroh", "v", erste, takt, whip)
    name = f"final-{d['format']['breite']}x{d['format']['hoehe']}" if endfassung else "vorschau"
    name += (f"-{Path(liste).stem.removeprefix('stand-')}" if stand else "") + ".mp4"
    ziel = pr.ausgabe / name
    tmp = ziel.with_suffix(".tmp.mp4")
    kodierung = (["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high",
                  "-c:a", "aac", "-b:a", "256k"] if endfassung else
                 ["-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-c:a", "aac", "-b:a", "160k"])
    befehl = ["ffmpeg", "-v", "error", "-nostdin", "-y", *eingaben, "-filter_complex", ";".join(filter_teile),
              "-map", "[v]", *(["-map", "[a]"] if d.get("musik") else []), "-r", str(fps),
              *kodierung, "-t", str(d["dauer"]), "-movflags", "+faststart", str(tmp)]
    (pr.analyse / f"letzter-render-{'final' if endfassung else 'vorschau'}.txt").write_text(
        " ".join(f"'{a}'" if " " in a or ";" in a else a for a in befehl))
    r = subprocess.run(befehl, capture_output=True, text=True, cwd=pr.ordner)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise Fehler(f"ffmpeg beim Rendern: {r.stderr.strip()[-600:]}")
    tmp.rename(ziel)
    return ziel


def kontrolle(pr: Projekt, liste: str | None = None) -> list[dict]:
    """Synchronitaet pruefen: Clip-Originalton an den Schnittstellen gegen das Stueck.

    Fuer jedes synchrone Segment wird der Clipton genau dort ausgeschnitten, wo render das
    Bild hernimmt (gleiche Zeitrechnung), und per GCC-PHAT mit dem Stueck verglichen.
    Grenze der Messung (2026-12-11): Handy hoert das Playback ueber den Raum; Reflexionen
    (10-35 ms) und die Live-Geige erzeugen mehrere fast gleich hohe Gipfel. Aussagekraeftig ist
    daher nur "innerhalb eines Bildes" (|versatz| <= 1000/fps ms), keine ms-Korrektur je Segment.
    """
    import numpy as np
    from .ton import SR, gcc_phat, lade_ton
    d = lade_liste(pr, liste)
    clips = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    dgs = {x["id"]: x for x in pr.lies("ton.json")["durchgaenge"]}
    y_m = lade_ton(pr.ordner / d["musik"])
    cache: dict[str, np.ndarray] = {}
    ergebnis = []
    from .liste import quellen
    for i, s in quellen(d):
        if "durchgang" not in s:
            continue
        dg = dgs[s["durchgang"]]
        clip = clips[dg["clip"]]
        if clip["clip"] not in cache:
            cache[clip["clip"]] = lade_ton(pr.roh / clip["clip"])
        y_c = cache[clip["clip"]]
        # render nimmt Dateizeit ton_versatz + ab + von; im dekodierten Ton (ab erstem Sample)
        # entspricht das Sekunde ab + von -- genau das wird hier geprueft
        w = int(0.12 * SR)
        # Messfenster: mindestens 6 s um die Segmentmitte (Drift ist langsam; kurze Segmente
        # allein sind bei tonaler, rhythmischer Musik mehrdeutig), begrenzt auf den Durchgang
        mitte = (s["von"] + s["bis"]) / 2
        halb = max((s["bis"] - s["von"]) / 2, 3.0)
        rand = 0.12 + 0.05                      # Suchfenster + Reserve am Clipanfang/-ende
        von_m = max(dg["stueck_von"] + 0.1, -dg["ab"] + rand, mitte - halb)
        bis_m = min(dg["stueck_bis"] - 0.1, len(y_c) / SR - dg["ab"] - rand, mitte + halb)
        a, b = int(von_m * SR), int(bis_m * SR)
        ref = y_m[a:b]
        t_clip = dg["ab"] + von_m + s.get("korrektur_ms", 0) / 1000
        c0 = int(t_clip * SR) - w
        sig = y_c[max(0, c0): max(0, c0) + len(ref) + 2 * w]
        if c0 < 0 or len(sig) < len(ref) + 2 * w or len(ref) < SR // 4:
            ergebnis.append({"segment": i, "durchgang": s["durchgang"], "versatz_ms": None, "schaerfe": 0,
                             "korrektur_ms": s.get("korrektur_ms", 0)})
            continue
        versch, schaerfe = gcc_phat(sig, ref, 2 * w)
        ms = (versch - w) / SR * 1000
        ergebnis.append({"segment": i, "durchgang": s["durchgang"], "versatz_ms": round(ms, 1),
                         "schaerfe": round(schaerfe, 1), "korrektur_ms": s.get("korrektur_ms", 0)})
    return ergebnis

