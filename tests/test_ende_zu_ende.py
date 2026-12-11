"""Ende-zu-Ende mit kuenstlichem Material (nie echte Clips im Repo).

Rauschen mit festem seed: am 2026-12-11 scheiterten in einem frischen Klon (Python 3.13, librosa 1.0.1)
einmal test_versaetze_gefunden und test_vorschau_und_synchron (c.mov -41 ms) -- danach in 8 Laeufen
mit festen und zufaelligen Rauschwerten nicht wieder. Vermutlich ein ungluecklicher Rauschwert.
"""
import json
import subprocess

import pytest

from schnitt.liste import entwurf, pruefen
from schnitt.projekt import Projekt
from schnitt.render import kontrolle, render
from schnitt.sichten import sichten
from schnitt.takt import takt
from schnitt.ton import ton

STUECK = 20.0
VERSAETZE = {"a.mp4": 2.0, "b.mp4": 3.37, "c.mov": 0.8}   # Sekunde im Clip, an der das Stueck beginnt
# 120 BPM: Klick alle 0,5 s; Tonhoehe je Takt aus einer nicht periodischen Folge
# (floor(t/2)^2 mod 7), damit sich das Stueck wie echte Musik nicht exakt wiederholt
KLANG = "0.6*sin(2*PI*(196+49*mod(floor(t/2)*floor(t/2)+floor(t/2),7))*t)*exp(-12*mod(t,0.5))"


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *args], check=True)


@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    o = tmp_path_factory.mktemp("projekt")
    (o / "roh").mkdir()
    (o / "musik").mkdir()
    ff("-f", "lavfi", "-i", f"aevalsrc='{KLANG}':s=44100:d={STUECK}", "-c:a", "aac", str(o / "musik" / "stueck.m4a"))
    for name, v in VERSAETZE.items():
        dauer = v + STUECK + 1.5
        ff("-f", "lavfi", "-i", f"testsrc2=s=360x640:r=30:d={dauer}",
           "-f", "lavfi", "-i", f"aevalsrc='{KLANG}':s=44100:d={STUECK}",
           "-f", "lavfi", "-i", f"anoisesrc=d={dauer}:c=pink:a=0.12:r=44100:seed=1",
           "-filter_complex", f"[1:a]volume=0.4,adelay={int(v * 1000)}:all=1,highpass=f=250[s];"
                              f"[2:a][s]amix=inputs=2:duration=first:normalize=0[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
           "-shortest", str(o / "roh" / name))
    ff("-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=12", "-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:a=0.2:seed=2",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(o / "roh" / "fremd.mp4"))
    pr = Projekt(str(o))
    sichten(pr, parallel=2)
    ton(pr)
    takt(pr)
    return pr


def test_versaetze_gefunden(projekt):
    d = projekt.lies("ton.json")
    gefunden = {x["clip"]: x["ab"] for x in d["durchgaenge"]}
    for name, v in VERSAETZE.items():
        assert abs(gefunden[name] - v) < 0.02, (name, gefunden.get(name), v)
    assert "fremd.mp4" not in gefunden
    assert d["betriebsart"] == "gemischt"


def test_tempo(projekt):
    assert abs(projekt.lies("takt.json")["tempo"] - 120) < 3


def test_pruefen_weist_fehler_ab(projekt):
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    assert pruefen(projekt, d) == []
    kaputt = json.loads(json.dumps(d))
    kaputt["segmente"][1]["von"] += 0.2
    kaputt["segmente"][2]["durchgang"] = "gibtsnicht#1"
    kaputt["segmente"][3]["bis"] = kaputt["segmente"][3]["von"] + 0.1
    fehler = " ".join(pruefen(projekt, kaputt))
    assert "Lücke" in fehler and "unbekannter Durchgang" in fehler and "mindestens" in fehler


def test_vorschau_und_synchron(projekt):
    entwurf(projekt, ueberschreiben=True)
    ziel = render(projekt)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height",
                        "-of", "json", str(ziel)], capture_output=True, text=True, check=True)
    info = json.loads(r.stdout)
    assert abs(float(info["format"]["duration"]) - STUECK) < 0.1
    assert info["streams"][0]["width"] == 180 or info["streams"][0]["width"] == 540
    erg = kontrolle(projekt)
    assert all(abs(e["versatz_ms"]) < 34 for e in erg), erg     # innerhalb eines Bildes (30 fps)


def test_look(projekt):
    """Farbe, Glow, Korn, Vignette, Blitz, Punch, Titel-Einblendung rendern; Blitz hellt auf."""
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    titel = projekt.ordner / "grafik" / "titel.png"
    ff("-f", "lavfi", "-i", "color=c=black@0.0:s=600x200,format=rgba", "-frames:v", "1",
       "-vf", "drawbox=x=50:y=50:w=500:h=100:color=white@0.9:t=fill", str(titel))
    clip0 = d["segmente"][0]["durchgang"].split("#")[0]
    d["look"] = {"farbe": {"waerme": 0.3, "kontrast": 1.1, "lichter": 0.4}, "clips": {clip0: {"waerme": -0.2}},
                 "glow": 0.4, "korn": 0.2, "vignette": 0.3}
    d["uebergaenge"] = [{"zeit": 10.0, "art": "blitz", "dauer": 0.3},
                        {"zeit": 6.0, "art": "punch", "dauer": 0.4, "staerke": 1.15}]
    d["einblendungen"] = [{"datei": "grafik/titel.png", "von": 0.0, "bis": 2.0}]
    assert pruefen(projekt, d) == []
    kaputt = json.loads(json.dumps(d))
    kaputt["look"]["glow"] = 3
    kaputt["uebergaenge"][0]["art"] = "explosion"
    assert len(pruefen(projekt, kaputt)) == 2
    projekt.schnitt_datei.write_text(json.dumps(d))
    ziel = render(projekt)

    def hell(t):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(ziel), "-frames:v", "1",
                            "-vf", "scale=8:8,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True)
        return sum(r.stdout) / len(r.stdout)
    assert hell(10.0) > hell(9.0) + 30          # Blitz
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ziel)],
                       capture_output=True, text=True, check=True)
    assert abs(float(r.stdout) - STUECK) < 0.1


def test_generieren_ohne_netz(projekt, monkeypatch):
    """generieren mit OpenRouter-Attrappe: Anfrage, Budget, Ablage in gen/, Sichtung, freier Schnitt."""
    from schnitt import generieren as g
    roh_video = projekt.ordner / "fake-gen.mp4"
    ff("-f", "lavfi", "-i", "color=c=orange:s=360x640:r=24:d=6", "-c:v", "libx264", "-preset", "ultrafast",
       str(roh_video))
    anfragen = []

    def http(methode, url, daten=None, roh=False):
        anfragen.append((methode, url, daten))
        if url.endswith("/videos/models"):
            return {"data": [{"id": g.MODELL, "supported_aspect_ratios": ["9:16", "16:9"],
                              "supported_resolutions": ["720p", "1080p"], "supported_durations": [4, 6, 8]}]}
        if url.endswith("/key"):
            return {"data": {"limit_remaining": 4.0}}
        if methode == "POST":
            return {"id": "gen-vid-1", "polling_url": "https://x/videos/gen-vid-1", "status": "pending"}
        if url.endswith("gen-vid-1"):
            return {"status": "completed", "unsigned_urls": ["https://x/content"], "usage": {"cost": 0.6}}
        if url.endswith("content"):
            return roh_video.read_bytes()
        raise AssertionError(url)

    monkeypatch.setattr(g, "http", http)
    clip0 = json.loads(projekt.schnitt_datei.read_text())["segmente"][0]["durchgang"].split("#")[0]
    z = g.generieren(projekt, "atmo", "warm lights, no people", start=f"{clip0}@1.0", warte=0, melde=lambda s: None,
                     budget=1.0)
    post = next(d for m, _, d in anfragen if m == "POST")
    assert post["aspect_ratio"] == "9:16" and post["generate_audio"] is False
    assert post["frame_images"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert z == projekt.gen / "atmo.mp4" and g.ausgegeben(projekt) == 0.6
    namen = [c["clip"] for c in projekt.lies("clips.json")["clips"]]
    assert "gen/atmo.mp4" in namen and "a.mp4" in namen
    # Budget: 0.6 ausgegeben, Grenze 0.5 -> abgelehnt
    with pytest.raises(Exception, match="Budget"):
        g.generieren(projekt, "atmo2", "x", warte=0, melde=lambda s: None, budget=0.5)
    # als freies Segment schneiden und rendern
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    s1 = d["segmente"][1]
    d["segmente"][1] = {"von": s1["von"], "bis": s1["bis"], "clip": "gen/atmo.mp4", "clip_ab": 0.5}
    assert pruefen(projekt, d) == []
    projekt.schnitt_datei.write_text(json.dumps(d))
    ziel = render(projekt)
    t = (s1["von"] + s1["bis"]) / 2
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(ziel), "-frames:v", "1",
                        "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    rr, gg, bb = r.stdout[:3]
    assert rr > 200 and 100 < gg < 200 and bb < 80, (rr, gg, bb)   # orange
    for f in projekt.gen.iterdir():
        f.unlink()
    sichten(projekt, nur=[])


def test_hochskaliert_in_endfassung(projekt):
    """Endfassung nimmt hoch/<clip>.mp4, wenn es zum Original passt; Zeitachse wird geprueft."""
    from schnitt.hochskalieren import gueltig, zeitachse
    rate, n, abw = zeitachse(projekt.roh / "a.mp4")
    assert rate == "30/1" and abw < 0.001
    entwurf(projekt, ueberschreiben=True)
    projekt.hoch.mkdir(exist_ok=True)
    # Attrappe: "hochskaliert" = verdoppelt und blau eingefaerbt, damit man es im Ergebnis erkennt
    ff("-i", str(projekt.roh / "a.mp4"), "-vf", "scale=720:1280,drawbox=c=blue:t=fill", "-r", rate,
       "-an", "-c:v", "libx264", "-preset", "ultrafast", str(projekt.hoch / "a.mp4"))
    info = {"quelle": "a.mp4", "groesse": (projekt.roh / "a.mp4").stat().st_size}
    (projekt.hoch / "a.json").write_text(json.dumps(info))
    assert gueltig(projekt, "a.mp4") == projekt.hoch / "a.mp4"
    assert gueltig(projekt, "b.mp4") is None
    d = json.loads(projekt.schnitt_datei.read_text())
    s = next(s for s in d["segmente"] if s["durchgang"].startswith("a.mp4"))
    ziel = render(projekt, endfassung=True)
    t = (s["von"] + s["bis"]) / 2
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(ziel), "-frames:v", "1",
                        "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    assert r.stdout[2] > 150 and r.stdout[0] < 80, tuple(r.stdout[:3])   # blau = hochskalierte Datei
    # Bereiche: nur gerechnete Stellen zaehlen; ausserhalb -> Original
    from schnitt.hochskalieren import bereiche_im_schnitt
    b = bereiche_im_schnitt(projekt)
    assert set(b) <= {"a.mp4", "b.mp4", "c.mov"} and all(x[0] < x[1] for v in b.values() for x in v)
    (projekt.hoch / "a.json").write_text(json.dumps({**info, "bereiche": [[0.0, 0.5]]}))
    ziel = render(projekt, endfassung=True)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(ziel), "-frames:v", "1",
                        "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    assert not (r.stdout[2] > 150 and r.stdout[0] < 80), tuple(r.stdout[:3])   # nicht blau = Original
    (projekt.hoch / "a.json").write_text(json.dumps({**info, "bereiche": b["a.mp4"]}))
    assert gueltig(projekt, "a.mp4", b["a.mp4"][0][0] + 1, b["a.mp4"][0][0] + 1.5) is not None
    # Original veraendert -> nicht mehr gueltig
    (projekt.hoch / "a.json").write_text(json.dumps({**info, "groesse": 1}))
    assert gueltig(projekt, "a.mp4") is None
    for f in projekt.hoch.iterdir():
        f.unlink()


def test_staende(projekt):
    """git im Projektordner: sichern, benennen, Vorschau sichert selbst, Stand rendern, zurueck."""
    from schnitt import stand as st
    entwurf(projekt, ueberschreiben=True)
    assert st.sichern(projekt, "Entwurf", name="erster") is not None
    assert st.sichern(projekt, "nichts neu") is None
    ignoriert = subprocess.run(["git", "-C", str(projekt.ordner), "ls-files"], capture_output=True, text=True).stdout
    assert "schnitt.json" in ignoriert and "roh/" not in ignoriert and "proxy" not in ignoriert
    d = json.loads(projekt.schnitt_datei.read_text())
    d["segmente"][0]["effekt"] = {"zoom": [1.0, 1.1]}
    projekt.schnitt_datei.write_text(json.dumps(d))
    render(projekt)                                   # sichert automatisch
    s = st.staende(projekt)
    assert s[0]["nachricht"].startswith("Vorschau") and "erster" in s[1]["namen"]
    ziel = render(projekt, stand="erster")
    assert ziel.name == "vorschau-erster.mp4" and ziel.exists()
    st.zurueck(projekt, "erster")
    assert "effekt" not in json.loads(projekt.schnitt_datei.read_text())["segmente"][0] or \
        json.loads(projekt.schnitt_datei.read_text())["segmente"][0]["effekt"].get("zoom") != [1.0, 1.1]
    with pytest.raises(Exception, match="gibt es schon"):
        st.sichern(projekt, "x", name="erster")


def test_segment_farbe(projekt):
    """effekt.farbe je Segment: pruefen, und die Waerme wirkt nur im eigenen Segment."""
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    d["segmente"][2].setdefault("effekt", {})["farbe"] = {"waerme": 1.0, "farbton": 0.5, "belichtung": 0.05}
    assert pruefen(projekt, d) == []
    kaputt = json.loads(json.dumps(d))
    kaputt["segmente"][2]["effekt"]["farbe"] = {"waerme": 3, "lichter": 0.2}
    assert len(pruefen(projekt, kaputt)) == 2
    projekt.schnitt_datei.write_text(json.dumps(d))
    ziel = render(projekt)

    def rb(t):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(ziel), "-frames:v", "1",
                            "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, check=True)
        return r.stdout[0] - r.stdout[2]
    s2, s3 = d["segmente"][2], d["segmente"][3]
    assert rb((s2["von"] + s2["bis"]) / 2) > rb((s3["von"] + s3["bis"]) / 2) + 15


def _bild(ziel, t, groesse="8:8"):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(ziel), "-frames:v", "1",
                        "-vf", f"scale={groesse}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return r.stdout


def test_effekte_paket_a(projekt):
    """shake, kippen, freeze, lichtspur, farbakzent, farbversatz, strobo, glitch, anamorph, LUT."""
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    seg = d["segmente"]
    eff = lambda i: seg[i].setdefault("effekt", {})
    eff(0)["shake"] = 0.8
    eff(1)["kippen"] = [-6, 6]
    eff(2)["freeze"] = 0.3
    eff(2)["zoom"] = [1.0, 1.0]           # sonst zoomt es (gewollt) ueber das stehende Bild
    eff(3)["lichtspur"] = 0.7
    eff(4)["farbakzent"] = {"farbe": "#ff0000", "toleranz": 0.2}
    eff(5)["farbversatz"] = 0.6
    z = seg[7]["von"] + 0.1
    d["uebergaenge"] = [{"zeit": z, "art": "strobo", "dauer": 1.0, "frequenz": 5},
                        {"zeit": seg[9]["von"], "art": "glitch", "dauer": 0.3}]
    (projekt.ordner / "luts").mkdir(exist_ok=True)
    # 2er-Wuerfel, der Rot und Blau vertauscht (R laeuft am schnellsten)
    zeilen = [f"{b} {g} {r}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]
    (projekt.ordner / "luts" / "tausch.cube").write_text("LUT_3D_SIZE 2\n" + "\n".join(zeilen) + "\n")
    d["look"] = {}
    assert pruefen(projekt, d) == []
    kaputt = json.loads(json.dumps(d))
    kaputt["segmente"][0]["effekt"]["shake"] = 2
    kaputt["segmente"][2]["effekt"]["freeze"] = 99
    kaputt["segmente"][4]["effekt"]["farbakzent"] = {"farbe": "rot"}
    kaputt["look"] = {"lut": "../x.cube"}
    kaputt["uebergaenge"][0]["frequenz"] = 50
    assert len(pruefen(projekt, kaputt)) == 5
    projekt.schnitt_datei.write_text(json.dumps(d))
    ziel = render(projekt)
    # freeze: ab 0,3 s steht das Bild (testsrc2 aendert sich in jedem Bild)
    s2 = seg[2]
    abst = lambda a, b: sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    assert abst(_bild(ziel, s2["von"] + 0.45, "64:64"), _bild(ziel, s2["bis"] - 0.1, "64:64")) < 0.5
    assert abst(_bild(ziel, s2["von"] + 0.02, "64:64"), _bild(ziel, s2["von"] + 0.25, "64:64")) > 3
    # farbakzent: fast grau (testsrc2 ist bunt)
    px = _bild(ziel, (seg[4]["von"] + seg[4]["bis"]) / 2, "16:16")
    bunt = lambda b: sum(max(b[i:i + 3]) - min(b[i:i + 3]) for i in range(0, len(b), 3)) / (len(b) / 3)
    assert bunt(px) < 0.5 * bunt(_bild(ziel, (seg[6]["von"] + seg[6]["bis"]) / 2, "16:16"))
    # strobo 5/s: erste Haelfte jeder 0,2 s hell
    hell = lambda b: sum(b) / len(b)
    assert hell(_bild(ziel, z + 0.05)) > hell(_bild(ziel, z + 0.15)) + 40
    # LUT vertauscht Rot und Blau
    t6 = (seg[6]["von"] + seg[6]["bis"]) / 2
    ohne = _bild(ziel, t6, "1:1")
    d["look"] = {"lut": "luts/tausch.cube"}
    projekt.schnitt_datei.write_text(json.dumps(d))
    mit = _bild(render(projekt), t6, "1:1")
    assert abs(mit[0] - ohne[2]) < 12 and abs(mit[2] - ohne[0]) < 12, (tuple(ohne), tuple(mit))
    # Anamorph und LUT halb: rendert, hellt auf
    d["look"] = {"anamorph": 0.8, "lut": "luts/tausch.cube", "lut_staerke": 0.5}
    projekt.schnitt_datei.write_text(json.dumps(d))
    assert pruefen(projekt, d) == []
    assert hell(_bild(render(projekt), t6)) >= hell(ohne) - 5


def test_paket_b(projekt):
    """Uebergaenge (xfade, beidseitig synchron), Split-Screen, Takt-Puls."""
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    for s in d["segmente"]:
        s["effekt"] = {"zoom": [1.0, 1.0]}
    projekt.schnitt_datei.write_text(json.dumps(d))
    ohne = render(projekt)
    ohne_kopie = projekt.ausgabe / "ohne.mp4"
    ohne.rename(ohne_kopie)
    seg = d["segmente"]
    seg[2]["uebergang"] = {"art": "blende", "dauer": 0.4}
    seg[5]["uebergang"] = {"art": "whip", "richtung": "rechts", "dauer": 0.3}
    dgs = [x["id"] for x in projekt.lies("ton.json")["durchgaenge"]]
    seg[7] = {"von": seg[7]["von"], "bis": seg[7]["bis"],
              "split": {"anordnung": "uebereinander", "fuge": 10,
                        "teile": [{"durchgang": dgs[0], "mitte": [0.5, 0.3]}, {"durchgang": dgs[1]}]}}
    d["puls"] = [{"art": "hell", "staerke": 1.0, "schlaege": "alle", "von": seg[3]["von"], "bis": seg[4]["bis"]}]
    assert pruefen(projekt, d) == []
    kaputt = json.loads(json.dumps(d))
    kaputt["segmente"][0]["uebergang"] = {"art": "blende"}
    kaputt["segmente"][2]["uebergang"]["art"] = "explosion"
    kaputt["segmente"][7]["split"]["teile"] *= 2
    kaputt["puls"][0]["art"] = "wackeln"
    assert len(pruefen(projekt, kaputt)) == 4
    projekt.schnitt_datei.write_text(json.dumps(d))
    ziel = render(projekt)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ziel)],
                       capture_output=True, text=True, check=True)
    assert abs(float(r.stdout) - STUECK) < 0.1
    abst = lambda a, b: sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    # nach den Uebergaengen identisch mit der Fassung ohne (= synchron, keine Verschiebung)
    for t in (seg[2]["von"] + 0.5, seg[6]["von"] + 0.5, seg[9]["von"] + 0.5):
        assert abst(_bild(ziel, t, "32:32"), _bild(ohne_kopie, t, "32:32")) < 4, t
    # mitten in der Blende: Mischung, weder das eine noch das andere
    tm = seg[2]["von"]
    mitte = _bild(ziel, tm, "32:32")
    assert abst(mitte, _bild(ohne_kopie, tm - 0.25, "32:32")) > 2 and abst(mitte, _bild(ohne_kopie, tm + 0.25, "32:32")) > 2
    # Split: Fuge schwarz in der Mitte, oben und unten verschieden
    ts = (seg[7]["von"] + seg[7]["bis"]) / 2
    voll = _bild(ziel, ts, "540:960")
    px = lambda x, y: voll[(y * 540 + x) * 3:(y * 540 + x) * 3 + 3]
    assert max(px(270, 480)) < 40, tuple(px(270, 480))
    assert abst(_bild(ziel, ts, "32:32")[:32 * 16 * 3], _bild(ziel, ts, "32:32")[32 * 16 * 3:]) > 5
    # Puls: kurz nach dem Schlag heller als kurz davor
    hell = lambda b: sum(b) / len(b)
    takt = projekt.lies("takt.json")["schlaege"]
    schlaege = [b for b in takt if seg[3]["von"] + 0.1 < b < seg[4]["bis"] - 0.4]
    diffs = [hell(_bild(ziel, b + 0.03)) - hell(_bild(ziel, b - 0.1)) for b in schlaege[:4]]
    assert sum(diffs) / len(diffs) > 15, diffs
    from schnitt.render import kontrolle
    erg = kontrolle(projekt)
    assert sum(1 for e in erg if e["segment"] == 7) == 2
    ohne_kopie.unlink()


def test_uebergang_einzelblock(projekt):
    """Uebergang in einen Block aus nur einem Segment (Zeitbasen von concat und Einzelsegment verschieden)."""
    entwurf(projekt, ueberschreiben=True)
    d = json.loads(projekt.schnitt_datei.read_text())
    for k in (2, 3, 5):                       # Bloecke: [0,1] [2] [3,4] [5..]
        d["segmente"][k]["uebergang"] = {"art": "whip", "dauer": 0.3}
    assert pruefen(projekt, d) == []
    projekt.schnitt_datei.write_text(json.dumps(d))
    ziel = render(projekt)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ziel)],
                       capture_output=True, text=True, check=True)
    assert abs(float(r.stdout) - STUECK) < 0.1
