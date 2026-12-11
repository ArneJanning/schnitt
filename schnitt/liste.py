"""Schnittliste schnitt.json: Pruefung, Grundentwurf, Status."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .projekt import Fehler, Projekt

MIN_SEGMENT = 0.4
FORMATE = {"9x16": (1080, 1920), "16x9": (1920, 1080), "1x1": (1080, 1080), "4x5": (1080, 1350)}
EFFEKT_SCHLUESSEL = {"zoom", "mitte", "tempo", "farbe", "shake", "kippen", "freeze", "lichtspur", "farbakzent", "farbversatz"}


def lade_liste(pr: Projekt, liste: str | None = None) -> dict:
    f = Path(liste) if liste else pr.schnitt_datei
    if not f.is_absolute():
        f = pr.ordner / f
    if not f.exists():
        raise Fehler(f"Schnittliste fehlt: {pr.relativ(f) if f.is_relative_to(pr.ordner) else f} – `schnitt-cli entwurf` legt eine an")
    try:
        return json.loads(f.read_text())
    except json.JSONDecodeError as e:
        raise Fehler(f"{f.name} ist kein gültiges JSON: {e}")


def speichere_liste(pr: Projekt, daten: dict) -> None:
    """Alte Fassung als schnitt.json.~N~ aufheben (wie cp --backup=numbered)."""
    f = pr.schnitt_datei
    if f.exists():
        n = 1
        while (f.parent / f"{f.name}.~{n}~").exists():
            n += 1
        shutil.copy2(f, f.parent / f"{f.name}.~{n}~")
    f.write_text(json.dumps(daten, ensure_ascii=False, indent=1))


def pruefen(pr: Projekt, daten: dict | None = None, liste: str | None = None) -> list[str]:
    d = daten if daten is not None else lade_liste(pr, liste)
    f: list[str] = []
    clips = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    ton = pr.lies("ton.json") if (pr.analyse / "ton.json").exists() else {"durchgaenge": []}
    dg = {x["id"]: x for x in ton["durchgaenge"]}
    fmt = d.get("format", {})
    if not isinstance(fmt.get("breite"), int) or not isinstance(fmt.get("hoehe"), int) or fmt["breite"] % 2 or fmt["hoehe"] % 2:
        f.append("format: breite/hoehe als gerade ganze Zahlen angeben, z. B. 1080x1920")
    if fmt.get("fps") not in (24, 25, 30, 50, 60):
        f.append("format.fps: 24, 25, 30, 50 oder 60")
    dauer = d.get("dauer")
    if not isinstance(dauer, (int, float)) or dauer <= 0:
        f.append("dauer fehlt oder ist nicht positiv")
        return f
    musik = d.get("musik")
    if musik and not (pr.ordner / musik).exists():
        f.append(f"musik: Datei fehlt: {musik}")
    seg = d.get("segmente") or []
    if not seg:
        f.append("segmente: leer")
        return f
    erwartet = 0.0
    for i, s in enumerate(seg):
        k = f"segmente[{i}]"
        von, bis = s.get("von"), s.get("bis")
        if not isinstance(von, (int, float)) or not isinstance(bis, (int, float)):
            f.append(f"{k}: von/bis fehlen")
            continue
        if abs(von - erwartet) > 0.001:
            f.append(f"{k}: beginnt bei {von}, erwartet {erwartet:.3f} (Lücke oder Überlappung)")
        if bis - von < MIN_SEGMENT:
            f.append(f"{k}: nur {bis - von:.2f}s lang (mindestens {MIN_SEGMENT}s)")
        erwartet = bis
        km = s.get("korrektur_ms", 0)
        if not isinstance(km, (int, float)) or abs(km) > 100 or (km and "durchgang" not in s):
            f.append(f"{k}: korrektur_ms nur bei synchronen Segmenten, höchstens ±100")
        unbekannt = set(s.get("effekt", {})) - EFFEKT_SCHLUESSEL
        if unbekannt:
            f.append(f"{k}: unbekannte Effekte {sorted(unbekannt)} (erlaubt: {sorted(EFFEKT_SCHLUESSEL)})")
        z = s.get("effekt", {}).get("zoom")
        if z is not None and not (isinstance(z, list) and len(z) == 2 and all(1.0 <= x <= 2.5 for x in z)):
            f.append(f"{k}: zoom als [start, ende] mit Werten 1.0–2.5")
        m = s.get("effekt", {}).get("mitte")
        if m is not None and not (isinstance(m, list) and len(m) == 2 and all(0.0 <= x <= 1.0 for x in m)):
            f.append(f"{k}: mitte als [x, y] relativ 0–1 (0.5,0.5 = Bildmitte)")
        if "farbe" in s.get("effekt", {}):
            from .look import pruefe_segment_farbe
            f += pruefe_segment_farbe(s["effekt"]["farbe"], k)
        from .look import pruefe_segment_effekte
        f += pruefe_segment_effekte(s.get("effekt", {}), k, bis - von)
        t = s.get("effekt", {}).get("tempo")
        if t is not None and (s.get("durchgang") or "split" in s or not (0.25 <= t <= 4)):
            f.append(f"{k}: tempo nur bei freien Segmenten, 0.25–4 (synchron würde der Bogen nicht mehr passen)")
        if "uebergang" in s:
            from .look import pruefe_uebergang
            if i == 0:
                f.append(f"{k}.uebergang: das erste Segment hat keinen Vorgänger")
            else:
                f += pruefe_uebergang(s["uebergang"], k)
                h = s["uebergang"].get("dauer", 0.3) / 2
                vorher = seg[i - 1]
                if isinstance(vorher.get("bis"), (int, float)) and (bis - von < h or vorher["bis"] - vorher["von"] < h):
                    f.append(f"{k}.uebergang: halbe Dauer ({h:.2f}s) länger als dieses oder das vorige Segment")
        # Raender: ein Uebergang liest von beiden Seiten die halbe Dauer mehr Material
        rv = s.get("uebergang", {}).get("dauer", 0.3) / 2 if "uebergang" in s and i > 0 else 0.0
        nach = seg[i + 1] if i + 1 < len(seg) else {}
        rn = nach.get("uebergang", {}).get("dauer", 0.3) / 2 if isinstance(nach, dict) and "uebergang" in nach else 0.0
        if "split" in s:
            sp = s["split"]
            if "durchgang" in s or "clip" in s:
                f.append(f"{k}: split ersetzt durchgang/clip – nur eins von beiden")
            if not isinstance(sp, dict) or sp.get("anordnung", "uebereinander") not in ("uebereinander", "nebeneinander"):
                f.append(f"{k}.split.anordnung: uebereinander oder nebeneinander")
                continue
            teile = sp.get("teile")
            if not isinstance(teile, list) or not 2 <= len(teile) <= 3:
                f.append(f"{k}.split.teile: 2–3 Teile")
                continue
            if not 0 <= sp.get("fuge", 6) <= 30:
                f.append(f"{k}.split.fuge: 0–30 px")
            for j, q in enumerate(teile):
                kk = f"{k}.split.teile[{j}]"
                if set(q) - {"durchgang", "clip", "clip_ab", "zoom", "mitte"}:
                    f.append(f"{kk}: nur durchgang|clip+clip_ab, zoom, mitte")
                z = q.get("zoom")
                if z is not None and not (isinstance(z, list) and len(z) == 2 and all(1.0 <= x <= 2.5 for x in z)):
                    f.append(f"{kk}: zoom als [start, ende] mit Werten 1.0–2.5")
                m = q.get("mitte")
                if m is not None and not (isinstance(m, list) and len(m) == 2 and all(0.0 <= x <= 1.0 for x in m)):
                    f.append(f"{kk}: mitte als [x, y] relativ 0–1")
                f += _quelle_pruefen(q, kk, von - rv, bis + rn, 1.0, clips, dg, ton, rv)
        else:
            f += _quelle_pruefen(s, k, von - rv, bis + rn, s.get("effekt", {}).get("tempo", 1.0), clips, dg, ton, rv)
    if abs(erwartet - dauer) > 0.001:
        f.append(f"letztes Segment endet bei {erwartet:.3f}, dauer ist {dauer}")
    from .look import pruefe_look
    f += pruefe_look(d, pr.ordner)
    return f


def quellen(d: dict) -> list[tuple[int, dict]]:
    """(Segmentnummer, Pseudo-Segment) je Bildquelle: normale Segmente und die Teile von Split-Segmenten
    (mit von/bis/korrektur_ms/effekt des Segments, Quelle und zoom/mitte des Teils)."""
    aus = []
    for i, s in enumerate(d.get("segmente") or []):
        if "split" in s:
            for q in s["split"].get("teile") or []:
                aus.append((i, {**{k: v for k, v in s.items() if k != "split"}, **q}))
        else:
            aus.append((i, s))
    return aus


def _quelle_pruefen(q: dict, k: str, von: float, bis: float, tempo: float, clips: dict, dg: dict,
                    ton: dict, rand_vor: float = 0.0) -> list[str]:
    """Deckt die Quelle (synchroner Durchgang oder freier Clip) Stueckzeit von..bis ab (inkl. Uebergangsraender)?"""
    f = []
    if "durchgang" in q:
        x = dg.get(q["durchgang"])
        if x is None:
            return [f"{k}: unbekannter Durchgang {q['durchgang']!r} (siehe analyse/ton.json)"]
        if von < x["stueck_von"] - 0.001 or bis > x["stueck_bis"] + 0.001:
            f.append(f"{k}: {q['durchgang']} deckt nur Stückzeit {x['stueck_von']}–{x['stueck_bis']} ab"
                     f" (gebraucht {von:.2f}–{bis:.2f}, mit Übergangsrand)")
        if x["guete"] < ton.get("schwelle", 0.35):
            f.append(f"{k}: {q['durchgang']} unter der Güteschwelle – nicht synchron verwenden")
    elif "clip" in q:
        c = clips.get(q["clip"])
        if c is None:
            return [f"{k}: unbekannter Clip {q['clip']!r}"]
        ab = q.get("clip_ab")
        # clip_ab gilt fuer den Segmentbeginn; der Uebergangsrand davor liegt rand_vor frueher
        if not isinstance(ab, (int, float)):
            return [f"{k}: clip_ab fehlt"]
        if ab - rand_vor * tempo < -0.001 or ab + (bis - von - rand_vor) * tempo > c["dauer"] + 0.001:
            f.append(f"{k}: Ausschnitt (mit Übergangsrand) reicht über Clipanfang oder -ende ({c['dauer']}s)")
    else:
        f.append(f"{k}: braucht 'durchgang' (synchron), 'clip' + 'clip_ab' (frei) oder 'split'")
    return f


def entwurf(pr: Projekt, takte: int = 1, ueberschreiben: bool = False) -> dict:
    """Grundentwurf ohne KI: Wechsel auf Takt-Einsen, Durchgaenge reihum, sanfte Zooms."""
    if pr.schnitt_datei.exists() and not ueberschreiben:
        raise Fehler("schnitt.json existiert schon – mit --ueberschreiben ersetzen (alte Fassung bleibt als .~N~)")
    ton = pr.lies("ton.json")
    tk = pr.lies("takt.json")
    dauer = ton["musik_dauer"]
    dgs = sorted(ton["durchgaenge"], key=lambda x: -x["guete"])
    if not dgs:
        raise Fehler("Keine synchronen Durchgänge – Grundentwurf gibt es bisher nur für Mehrkamera")
    grenzen = [0.0] + [t for t in tk["takte"][takte::takte] if MIN_SEGMENT <= t <= dauer - MIN_SEGMENT] + [dauer]
    grenzen = sorted(set(round(g, 3) for g in grenzen))
    segmente, benutzt, vorher = [], {}, None
    for i, (von, bis) in enumerate(zip(grenzen, grenzen[1:])):
        passend = [x for x in dgs if x["stueck_von"] <= von + 0.001 and x["stueck_bis"] >= bis - 0.001
                   and x["clip"] != vorher]
        if not passend:
            passend = [x for x in dgs if x["stueck_von"] <= von + 0.001 and x["stueck_bis"] >= bis - 0.001]
        if not passend:
            raise Fehler(f"Kein Durchgang deckt Stückzeit {von}–{bis} ab")
        wahl = min(passend, key=lambda x: (benutzt.get(x["id"], 0), -x["guete"]))
        benutzt[wahl["id"]] = benutzt.get(wahl["id"], 0) + 1
        vorher = wahl["clip"]
        zoom = [1.0, 1.06] if i % 2 == 0 else [1.06, 1.0]
        segmente.append({"von": von, "bis": bis, "durchgang": wahl["id"], "effekt": {"zoom": zoom},
                         "notiz": "Grundentwurf"})
    clips = {c["clip"]: c for c in pr.lies("clips.json")["clips"]}
    hoch = sum(1 for c in clips.values() if c["ausrichtung"] == "hoch") >= len(clips) / 2
    b, h = FORMATE["9x16" if hoch else "16x9"]
    daten = {"format": {"breite": b, "hoehe": h, "fps": 30}, "musik": ton["musik"], "dauer": dauer,
             "segmente": segmente,
             "erklaerung": "von/bis = Stückzeit. durchgang = <clip>#<n> aus analyse/ton.json (synchron). "
                           "Frei: clip + clip_ab. effekt: zoom [start, ende], mitte [x, y] 0–1, tempo (nur frei). "
                           "korrektur_ms: nur bei sichtbarem Versatz, von Hand."}
    fehler = pruefen(pr, daten)
    if fehler:
        raise Fehler("Grundentwurf ungültig (Programmfehler): " + "; ".join(fehler))
    speichere_liste(pr, daten)
    return daten


def status(pr: Projekt) -> dict:
    a = pr.analyse
    s = {"projekt": str(pr.ordner), "clips": [n for n, _ in pr.alle_clips()],
         "musik": pr.musik().name if pr.musik() else None,
         "analyse": {n: (a / n).exists() for n in ("clips.json", "ton.json", "takt.json")},
         "betriebsart": (pr.lies("ton.json")["betriebsart"] if (a / "ton.json").exists() else None),
         "schnitt.json": pr.schnitt_datei.exists(),
         "ausgabe": sorted(p.name for p in pr.ausgabe.glob("*.mp4"))}
    if pr.schnitt_datei.exists():
        try:
            s["pruefung"] = pruefen(pr) or "in Ordnung"
        except Fehler as e:
            s["pruefung"] = str(e)
    return s
