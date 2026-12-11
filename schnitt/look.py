"""look: Farbe, Glow, Korn, Vignette, Uebergaenge, Einblendungen als ffmpeg-Filter.

Reihenfolge im Bild:  je Segment Clip-Angleichung (look.clips)  ->  concat  ->  Gesamtfarbe
-> Glow -> Punch-ins -> Blitze -> Vignette -> Korn  ->  Einblendungen (Titel bleiben ungefaerbt).
Alle Staerken 0..1 (bzw. kleine Faktoren um 1), damit pi in sinnvollen Bereichen bleibt.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

FARBE_BEREICHE = {"waerme": (-1, 1), "kontrast": (0.7, 1.5), "saettigung": (0, 2),
                  "lichter": (0, 1), "schatten": (-0.5, 0.5), "belichtung": (-0.3, 0.3),
                  "farbton": (-1, 1)}
CLIP_SCHLUESSEL = {"waerme", "belichtung", "saettigung", "kontrast", "farbton"}
EINZEL = {"glow": (0, 1), "korn": (0, 1), "vignette": (0, 1), "anamorph": (0, 1), "lut_staerke": (0, 1)}
UEBERGANGSARTEN = {"blitz", "punch", "strobo", "glitch"}
# Uebergang am eingehenden Segment (xfade): Name -> xfade-Transition; mit Richtung: Praefix + left/right/up/down
UEBERGANG_FEST = {"blende": "fade", "weiss": "fadewhite", "schwarz": "fadeblack", "zoom": "zoomin",
                  "kreis": "circleopen", "pixel": "pixelize"}
UEBERGANG_RICHTUNG = {"wischen": "wipe", "schieben": "slide", "whip": "slide"}
RICHTUNGEN = {"links": "left", "rechts": "right", "hoch": "up", "runter": "down"}
PULS_ARTEN = {"zoom", "hell"}
PULS_SCHLAEGE = {"alle", "eins", "akzente"}


def xfade_name(u: dict) -> str:
    art = u["art"]
    if art in UEBERGANG_FEST:
        return UEBERGANG_FEST[art]
    return UEBERGANG_RICHTUNG[art] + RICHTUNGEN[u.get("richtung", "links")]


def pruefe_uebergang(u, k: str) -> list[str]:
    if not isinstance(u, dict):
        return [f"{k}.uebergang: Objekt mit art, dauer"]
    f = []
    if u.get("art") not in {*UEBERGANG_FEST, *UEBERGANG_RICHTUNG}:
        f.append(f"{k}.uebergang.art: {sorted({*UEBERGANG_FEST, *UEBERGANG_RICHTUNG})}")
    if "richtung" in u and (u.get("art") not in UEBERGANG_RICHTUNG or u["richtung"] not in RICHTUNGEN):
        f.append(f"{k}.uebergang.richtung: {sorted(RICHTUNGEN)} (nur bei {sorted(UEBERGANG_RICHTUNG)})")
    dd = u.get("dauer", 0.3)
    if not isinstance(dd, (int, float)) or not 0.1 <= dd <= 1.0:
        f.append(f"{k}.uebergang.dauer: 0,1–1,0 s")
    return f


def pruefe_puls(d: dict) -> list[str]:
    f = []
    dauer = d.get("dauer", 0)
    for i, p in enumerate(d.get("puls") or []):
        k = f"puls[{i}]"
        if not isinstance(p, dict) or p.get("art") not in PULS_ARTEN:
            f.append(f"{k}.art: {sorted(PULS_ARTEN)}")
            continue
        if not isinstance(p.get("staerke", 0.5), (int, float)) or not 0 < p.get("staerke", 0.5) <= 1:
            f.append(f"{k}.staerke: 0–1")
        if p.get("schlaege", "alle") not in PULS_SCHLAEGE:
            f.append(f"{k}.schlaege: {sorted(PULS_SCHLAEGE)}")
        von, bis = p.get("von", 0), p.get("bis", dauer)
        if not isinstance(von, (int, float)) or not isinstance(bis, (int, float)) or not 0 <= von < bis <= dauer:
            f.append(f"{k}: 0 ≤ von < bis ≤ dauer")
    return f


def puls_zeiten(p: dict, takt: dict, dauer: float) -> list[float]:
    quelle = {"alle": "schlaege", "eins": "takte", "akzente": "akzente"}[p.get("schlaege", "alle")]
    von, bis = p.get("von", 0), p.get("bis", dauer)
    return [round(t, 3) for t in takt.get(quelle, []) if von <= t < bis]


def _abkling(zeiten: list[float], var: str, laenge: float, tempo: float) -> str:
    """Summe kurzer Abklingkurven (Spitze auf dem Schlag, ~laenge s) als ffmpeg-Ausdruck."""
    return "+".join(f"between({var},{t},{t + laenge})*exp(-({var}-{t})*{tempo})" for t in zeiten)


SEGMENT_EFFEKTE = {"shake", "kippen", "freeze", "lichtspur", "farbakzent", "farbversatz"}
EINBLEND_ENDUNGEN = {".png", ".webm", ".mov", ".mkv", ".apng", ".gif"}


def pruefe_look(d: dict, pr_ordner: Path) -> list[str]:
    f: list[str] = []
    dauer = d.get("dauer", 0)
    look = d.get("look") or {}
    if not isinstance(look, dict):
        return ["look: muss ein Objekt sein"]
    unbekannt = set(look) - {"farbe", "clips", "lut", *EINZEL}
    f += pruefe_puls(d)
    if unbekannt:
        f.append(f"look: unbekannte Schlüssel {sorted(unbekannt)}")
    for k, v in (look.get("farbe") or {}).items():
        lo, hi = FARBE_BEREICHE.get(k, (None, None))
        if lo is None:
            f.append(f"look.farbe.{k}: unbekannt (erlaubt: {sorted(FARBE_BEREICHE)})")
        elif not isinstance(v, (int, float)) or not lo <= v <= hi:
            f.append(f"look.farbe.{k}: {lo}–{hi}")
    for clip, werte in (look.get("clips") or {}).items():
        for k, v in werte.items():
            if k not in CLIP_SCHLUESSEL:
                f.append(f"look.clips.{clip}.{k}: unbekannt (erlaubt: {sorted(CLIP_SCHLUESSEL)})")
            elif not isinstance(v, (int, float)) or not FARBE_BEREICHE[k][0] <= v <= FARBE_BEREICHE[k][1]:
                f.append(f"look.clips.{clip}.{k}: {FARBE_BEREICHE[k][0]}–{FARBE_BEREICHE[k][1]}")
    for k, (lo, hi) in EINZEL.items():
        if k in look and (not isinstance(look[k], (int, float)) or not lo <= look[k] <= hi):
            f.append(f"look.{k}: {lo}–{hi}")
    if "lut" in look:
        p = pr_ordner / str(look["lut"])
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", str(look["lut"])) or ".." in str(look["lut"]):
            f.append("look.lut: Pfad relativ zum Projekt, nur A-Z a-z 0-9 _ . / - (z. B. luts/film.cube)")
        elif not p.exists() or p.suffix.lower() not in (".cube", ".3dl"):
            f.append(f"look.lut: .cube-Datei im Projekt fehlt: {look['lut']}")
    for i, u in enumerate(d.get("uebergaenge") or []):
        k = f"uebergaenge[{i}]"
        if u.get("art") not in UEBERGANGSARTEN:
            f.append(f"{k}.art: {sorted(UEBERGANGSARTEN)}")
        if not isinstance(u.get("zeit"), (int, float)) or not 0 <= u["zeit"] <= dauer:
            f.append(f"{k}.zeit: 0–{dauer}")
        hoechst = 3.0 if u.get("art") == "strobo" else 1.5
        if not 0.05 <= u.get("dauer", 0.25) <= hoechst:
            f.append(f"{k}.dauer: 0,05–{hoechst} s")
        if u.get("art") == "strobo" and not 2 <= u.get("frequenz", 10) <= 15:
            f.append(f"{k}.frequenz: 2–15 Blitze/s")
        if u.get("art") == "punch" and not 1.0 < u.get("staerke", 1.12) <= 1.5:
            f.append(f"{k}.staerke: 1,0–1,5")
    for i, e in enumerate(d.get("einblendungen") or []):
        k = f"einblendungen[{i}]"
        p = pr_ordner / str(e.get("datei", ""))
        if not e.get("datei") or not p.exists():
            f.append(f"{k}.datei fehlt: {e.get('datei')}")
        elif p.suffix.lower() not in EINBLEND_ENDUNGEN:
            f.append(f"{k}.datei: {sorted(EINBLEND_ENDUNGEN)} (mit Alphakanal)")
        von, bis = e.get("von"), e.get("bis")
        if not isinstance(von, (int, float)) or not isinstance(bis, (int, float)) or not 0 <= von < bis <= dauer:
            f.append(f"{k}: 0 ≤ von < bis ≤ dauer")
    return f


def _farbe(w: dict) -> list[str]:
    """Farbfilter aus waerme/kontrast/saettigung/belichtung/lichter/schatten."""
    teile = []
    waerme, farbton = w.get("waerme", 0.0), w.get("farbton", 0.0)
    if waerme or farbton:
        a = 0.18 * waerme
        g = -0.12 * farbton
        # waerme: Rot hoch/Blau runter (warm) bzw. umgekehrt; farbton > 0: weniger Gruen (= Richtung
        # Magenta, gegen Gruenstich), < 0: mehr Gruen. Mitten voll, Lichter 60 %, Schatten 30 %.
        teile.append(f"colorbalance=rm={a:.3f}:gm={g:.3f}:bm={-a:.3f}:rh={a * 0.6:.3f}:gh={g * 0.6:.3f}:"
                     f"bh={-a * 0.6:.3f}:rs={a * 0.3:.3f}:gs={g * 0.3:.3f}:bs={-a * 0.4:.3f}")
    eq = []
    if w.get("kontrast", 1.0) != 1.0:
        eq.append(f"contrast={w['kontrast']}")
    if w.get("saettigung", 1.0) != 1.0:
        eq.append(f"saturation={w['saettigung']}")
    if w.get("belichtung", 0.0):
        eq.append(f"brightness={w['belichtung']}")
    if eq:
        teile.append("eq=" + ":".join(eq))
    lichter, schatten = w.get("lichter", 0.0), w.get("schatten", 0.0)
    if lichter or schatten:
        # Kurve: Schatten anheben/absenken, Lichter sanft abrollen (Film-Schulter)
        s = 0.25 + 0.15 * schatten
        hi = 1.0 - 0.12 * lichter
        mid_hi = 0.75 - 0.05 * lichter
        teile.append(f"curves=master='0/0 0.25/{s:.3f} 0.75/{mid_hi:.3f} 1/{hi:.3f}'")
    return teile


def clip_filter(look: dict | None, clip: str) -> list[str]:
    return _farbe(((look or {}).get("clips") or {}).get(clip, {}))


def segment_filter(farbe: dict | None) -> list[str]:
    """effekt.farbe eines Segments: wirkt zusaetzlich zu look.clips (z. B. je Durchgang)."""
    return _farbe(farbe or {})


def pruefe_segment_effekte(eff: dict, k: str, laenge: float) -> list[str]:
    f = []
    zahl = lambda v, lo, hi: isinstance(v, (int, float)) and lo <= v <= hi
    if "shake" in eff and not zahl(eff["shake"], 0, 1):
        f.append(f"{k}.effekt.shake: 0–1")
    if "kippen" in eff:
        v = eff["kippen"]
        werte = v if isinstance(v, list) and len(v) == 2 else [v]
        if not all(zahl(x, -15, 15) for x in werte):
            f.append(f"{k}.effekt.kippen: Grad −15…15 oder [start, ende]")
    if "freeze" in eff and not zahl(eff["freeze"], 0, laenge - 1 / 60):
        f.append(f"{k}.effekt.freeze: Sekunde im Segment, 0–{laenge:.2f} (Bild steht ab da bis Segmentende)")
    for n in ("lichtspur", "farbversatz"):
        if n in eff and not zahl(eff[n], 0, 1):
            f.append(f"{k}.effekt.{n}: 0–1")
    if "farbakzent" in eff:
        a = eff["farbakzent"]
        if not (isinstance(a, dict) and isinstance(a.get("farbe"), str)
                and re.fullmatch(r"#[0-9a-fA-F]{6}", a["farbe"]) and zahl(a.get("toleranz", 0.3), 0.05, 0.8)):
            f.append(f"{k}.effekt.farbakzent: {{\"farbe\": \"#rrggbb\", \"toleranz\": 0,05–0,8}}")
    return f


def geometrie_filter(eff: dict, B: int, H: int, dauer: float) -> list[str]:
    """kippen (Schraeglage, ggf. waehrend des Segments) und shake (Handkamera) auf das BxH-Bild."""
    teile = []
    k = eff.get("kippen")
    if k:
        a0, a1 = (k if isinstance(k, list) else [k, k])
        amax = math.radians(max(abs(a0), abs(a1)))
        z = math.cos(amax) + max(B / H, H / B) * math.sin(amax) + 0.002
        teile += [f"scale={math.ceil(B * z / 2) * 2}:{math.ceil(H * z / 2) * 2}:flags=lanczos",
                  f"rotate=a='({a0}+({a1 - a0})*t/{dauer:.4f})*PI/180':ow={B}:oh={H}"]
    sh = eff.get("shake")
    if sh:
        m = 0.015 + 0.05 * sh                      # Rand je Seite (Anteil der Bildgroesse)
        f1, f2 = 1.3 + 3 * sh, 3.7 + 5 * sh        # zwei unharmonische Frequenzen, wirkt zufaellig
        bw, bh = math.ceil(B * (1 + 2 * m) / 2) * 2, math.ceil(H * (1 + 2 * m) / 2) * 2
        teile += [f"scale={bw}:{bh}:flags=lanczos",
                  f"crop={B}:{H}:x='(iw-ow)/2*(1+0.9*(0.6*sin(2*PI*{f1:.2f}*t)+0.4*sin(2*PI*{f2:.2f}*t+1.3)))'"
                  f":y='(ih-oh)/2*(1+0.9*(0.6*sin(2*PI*{f1 * 1.13:.2f}*t+2.1)+0.4*sin(2*PI*{f2 * 0.87:.2f}*t+0.4)))'"]
    return teile


def stil_filter(eff: dict, B: int) -> list[str]:
    """farbakzent (Schwarzweiss bis auf eine Farbe), lichtspur (Leuchtschweife), farbversatz (RGB)."""
    teile = []
    a = eff.get("farbakzent")
    if a:
        teile += ["format=rgb24", f"colorhold=color=0x{a['farbe'][1:]}:similarity={a.get('toleranz', 0.3)}:blend=0.15"]
    ls = eff.get("lichtspur")
    if ls:
        teile += ["format=gbrp", f"lagfun=decay={0.88 + 0.1 * ls:.3f}"]
    fv = eff.get("farbversatz")
    if fv:
        px = max(1, round((2 + 12 * fv) * B / 1080))
        teile.append(f"rgbashift=rh={-px}:bh={px}:gv={px // 2}:edge=smear")
    return teile


def pruefe_segment_farbe(farbe, k: str) -> list[str]:
    if not isinstance(farbe, dict):
        return [f"{k}.effekt.farbe: muss ein Objekt sein"]
    f = []
    for kk, v in farbe.items():
        if kk not in CLIP_SCHLUESSEL:
            f.append(f"{k}.effekt.farbe.{kk}: unbekannt (erlaubt: {sorted(CLIP_SCHLUESSEL)})")
        elif not isinstance(v, (int, float)) or not FARBE_BEREICHE[kk][0] <= v <= FARBE_BEREICHE[kk][1]:
            f.append(f"{k}.effekt.farbe.{kk}: {FARBE_BEREICHE[kk][0]}–{FARBE_BEREICHE[kk][1]}")
    return f


def gesamt_kette(d: dict, B: int, H: int, fps: int, eingang: str, ausgang: str,
                 erste_einblend_eingabe: int, takt: dict | None = None,
                 whip: list[tuple[float, float]] | None = None) -> list[str]:
    """Filterzeilen von [eingang] bis [ausgang] (inkl. Einblendungen)."""
    look = d.get("look") or {}
    teile: list[str] = []
    akt = eingang
    n = 0

    def neu() -> str:
        nonlocal n
        n += 1
        return f"lk{n}"

    kette = _farbe(look.get("farbe") or {})
    if kette:
        z = neu()
        teile.append(f"[{akt}]{','.join(kette)}[{z}]")
        akt = z
    if look.get("lut"):
        # relativer Pfad (pruefe_look erlaubt nur harmlose Zeichen); ffmpeg laeuft im Projektordner
        lut = f"lut3d=file={look['lut']}:interp=tetrahedral"
        st = look.get("lut_staerke", 1.0)
        if st >= 0.999:
            z = neu()
            teile.append(f"[{akt}]{lut}[{z}]")
        else:
            a, b, c, z = neu(), neu(), neu(), neu()
            teile += [f"[{akt}]split[{a}][{b}]", f"[{b}]{lut}[{c}]",
                      f"[{a}][{c}]blend=all_mode=normal:all_opacity={st:.2f}[{z}]"]
        akt = z
    glow = look.get("glow", 0)
    if glow:
        a, b, g, z = neu(), neu(), neu(), neu()
        sigma = max(4, round(H * 0.012))
        # Nur helle Stellen (ab ~60 %) weichzeichnen und per Screen aufhellen
        teile.append(f"[{akt}]split[{a}][{b}]")
        teile.append(f"[{b}]colorlevels=rimin=0.6:gimin=0.6:bimin=0.6,gblur=sigma={sigma}[{g}]")
        teile.append(f"[{a}][{g}]blend=all_mode=screen:all_opacity={0.25 + 0.6 * glow:.2f}[{z}]")
        akt = z
    ana = look.get("anamorph", 0)
    if ana:
        a, b, g, z = neu(), neu(), neu(), neu()
        # nur sehr helle Punkte, stark waagrecht verwischt, leicht blau: "Kino-Flare"
        teile.append(f"[{akt}]split[{a}][{b}]")
        teile.append(f"[{b}]colorlevels=rimin=0.78:gimin=0.78:bimin=0.78,gblur=sigma={max(8, round(B * 0.05))}:sigmaV=0.6,"
                     f"colorbalance=bs=0.2:bm=0.3:bh=0.3[{g}]")
        teile.append(f"[{a}][{g}]blend=all_mode=screen:all_opacity={0.3 + 0.6 * ana:.2f}[{z}]")
        akt = z
    if whip:
        # Whip-Pan: waehrend der Schiebe-Uebergaenge waagrecht stark verwischen
        an = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in whip)
        z = neu()
        teile.append(f"[{akt}]gblur=sigma={max(10, round(B * 0.06))}:sigmaV=0.5:enable='{an}'[{z}]")
        akt = z
    dauer = d.get("dauer", 0)
    pulse = d.get("puls") or []
    puls_zoom = [(_abkling(puls_zeiten(p, takt or {}, dauer), "it", 0.35, 9), 0.08 * p.get("staerke", 0.5))
                 for p in pulse if p["art"] == "zoom" and puls_zeiten(p, takt or {}, dauer)]
    puls_hell = [(_abkling(puls_zeiten(p, takt or {}, dauer), "t", 0.3, 10), 0.18 * p.get("staerke", 0.5))
                 for p in pulse if p["art"] == "hell" and puls_zeiten(p, takt or {}, dauer)]
    punches = [u for u in d.get("uebergaenge") or [] if u.get("art") == "punch"]
    if punches or puls_zoom:
        terme = [f"{a:.3f}*({ausdr})" for ausdr, a in puls_zoom]
        for u in punches:
            t, dd, st = u["zeit"], u.get("dauer", 0.35), u.get("staerke", 1.12)
            # schnell rein, langsam raus: Huellkurve 0..1 ueber dd Sekunden ab t
            terme.append(f"if(between(it,{t},{t + dd}),({st}-1)*(1-(it-{t})/{dd}),0)")
        z = neu()
        teile.append(f"[{akt}]zoompan=z='1+{'+'.join(terme)}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2'"
                     f":d=1:s={B}x{H}:fps={fps}[{z}]")
        akt = z
    blitze = [u for u in d.get("uebergaenge") or [] if u.get("art") == "blitz"]
    if blitze or puls_hell:
        terme = [f"{a:.3f}*({ausdr})" for ausdr, a in puls_hell]
        for u in blitze:
            t, dd = u["zeit"], u.get("dauer", 0.25)
            h = dd / 2
            terme.append(f"if(between(t,{t - h},{t + h}),0.55*(1-abs(t-{t})/{h}),0)")
        z = neu()
        teile.append(f"[{akt}]eq=eval=frame:brightness='{'+'.join(terme)}'[{z}]")
        akt = z
    strobos = [u for u in d.get("uebergaenge") or [] if u.get("art") == "strobo"]
    if strobos:
        terme = [f"between(t,{u['zeit']},{u['zeit'] + u.get('dauer', 1.0)})*"
                 f"lt(mod((t-{u['zeit']})*{u.get('frequenz', 10)},1),0.5)" for u in strobos]
        z = neu()
        teile.append(f"[{akt}]eq=eval=frame:brightness='0.5*gt({'+'.join(terme)},0)'[{z}]")
        akt = z
    glitches = [u for u in d.get("uebergaenge") or [] if u.get("art") == "glitch"]
    if glitches:
        px = max(2, round(14 * B / 1080))
        an = "+".join(f"between(t,{u['zeit']},{u['zeit'] + u.get('dauer', 0.2)})" for u in glitches)
        z = neu()
        teile.append(f"[{akt}]rgbashift=rh={-px}:bh={px}:rv={px // 2}:bv={-(px // 2)}:edge=smear:enable='{an}'[{z}]")
        akt = z
    vig = look.get("vignette", 0)
    if vig:
        z = neu()
        teile.append(f"[{akt}]vignette=angle={0.15 + 0.5 * vig:.3f}[{z}]")
        akt = z
    korn = look.get("korn", 0)
    if korn:
        z = neu()
        teile.append(f"[{akt}]noise=alls={round(4 + 16 * korn)}:allf=t+u[{z}]")
        akt = z
    for i, e in enumerate(d.get("einblendungen") or []):
        idx = erste_einblend_eingabe + i
        o, z = neu(), neu()
        teile.append(f"[{idx}:v]format=rgba,scale={B}:{H}:force_original_aspect_ratio=decrease,"
                     f"setpts=PTS-STARTPTS+{e['von']}/TB[{o}]")
        teile.append(f"[{akt}][{o}]overlay=(W-w)/2:(H-h)/2:enable='between(t,{e['von']},{e['bis']})'"
                     f":eof_action=pass:format=auto[{z}]")
        akt = z
    teile.append(f"[{akt}]format=yuv420p,setsar=1[{ausgang}]")
    return teile


def einblend_eingaben(d: dict, pr_ordner: Path) -> list[str]:
    args: list[str] = []
    for e in d.get("einblendungen") or []:
        p = pr_ordner / e["datei"]
        if p.suffix.lower() == ".png":
            args += ["-loop", "1", "-t", str(e["bis"] - e["von"]), "-i", str(p)]
        elif p.suffix.lower() == ".webm":
            # ffmpegs eingebauter VP9-Decoder verwirft den Alphakanal; libvpx liest ihn
            args += ["-c:v", "libvpx-vp9", "-i", str(p)]
        else:
            args += ["-i", str(p)]
    return args
