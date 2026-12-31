"""Bilderstreifen: kleine Bilder und Tonwelle des Rohvideos für den Schnitt nach Zeit im Board.

Die Bilder liegen als ein Bogen in projects/<name>/streifen/ (Kacheln nebeneinander, Bild k zeigt etwa Sekunde k*step).
Geschnitten wird in review.json ("cuts"/"holds", siehe cut.py); das Rohvideo bleibt unverändert.
"""
from __future__ import annotations

import math
import threading
from pathlib import Path

import numpy as np

from . import cut
from .common import Project, ffmpeg, read_json, write_json
from .transcribe import load_wav

HOEHE, SPALTEN, HOECHSTENS = 72, 20, 300  # Bildhöhe in px, Bilder je Zeile, Bilder je Video
RATE = 50                                 # Werte der Tonwelle je Sekunde
VERLAUF = 60                              # so viele Schritte lassen sich rückgängig machen
_sperre = threading.Lock()


def _bogen(proj: Project) -> dict:
    src = read_json(proj.source)
    dur = read_json(proj.transcript)["duration"]
    step = max(0.5, math.ceil(dur / HOECHSTENS * 10) / 10)
    n = max(1, math.ceil(dur / step))
    breite = max(2, round(HOEHE * src["width"] / src["height"] / 2) * 2)
    p = Path(src["path"])
    stand = int(p.stat().st_mtime) if p.exists() else 0
    return {"step": step, "n": n, "w": breite, "h": HOEHE, "cols": SPALTEN, "stand": stand}


def bilder(proj: Project) -> Path:
    """Bogen mit den kleinen Bildern; wird beim ersten Mal erzeugt (ein Durchlauf durch das Rohvideo)."""
    b, src = _bogen(proj), read_json(proj.source)
    ziel = proj.path("streifen") / f"bilder-{b['stand']}-{b['n']}.jpg"
    with _sperre:
        if not ziel.exists():
            if not Path(src["path"]).exists():
                raise FileNotFoundError(f"Das Rohvideo fehlt: {src['path']}")
            ziel.parent.mkdir(exist_ok=True)
            teil = ziel.with_name("teil.jpg")
            zeilen = math.ceil(b["n"] / SPALTEN)
            ffmpeg("-hwaccel", "auto", "-i", src["path"], "-an", "-sn", "-vf",
                   f"fps=1/{b['step']},scale={b['w']}:{b['h']},setsar=1,tile={SPALTEN}x{zeilen}",
                   "-frames:v", "1", "-q:v", "4", teil)
            teil.replace(ziel)
    return ziel


def einzelbild(proj: Project, t: float) -> bytes:
    """Ein Bild des Rohvideos (für genaues Schneiden)."""
    import subprocess

    src, dur = read_json(proj.source), read_json(proj.transcript)["duration"]
    t = min(max(t, 0.0), max(dur - 2 / src["fps"], 0.0))
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", src["path"], "-frames:v", "1", "-an",
                        "-vf", "scale=-2:360", "-q:v", "4", "-f", "mjpeg", "-"], capture_output=True)
    if not p.stdout:
        raise RuntimeError("Dieses Bild lässt sich nicht lesen")
    return p.stdout


def info(proj: Project) -> dict:
    src, tr = read_json(proj.source), read_json(proj.transcript)
    audio, sr = load_wav(proj.audio)
    hop = sr // RATE
    k = len(audio) // hop
    spitzen = np.abs(audio[:k * hop]).reshape(k, hop).max(axis=1) if k else np.zeros(1)
    voll = max(float(np.percentile(spitzen, 99.5)), 0.01)  # (fast) stumm bleibt flach
    return {"duration": tr["duration"], "fps": src["fps"], "rate": RATE, "bogen": _bogen(proj),
            "ton": bool(src.get("has_audio", True)),
            "welle": np.clip(np.round(spitzen / voll * 100), 0, 100).astype(int).tolist()}


def stand(proj: Project, max_gap: float | None = None) -> dict:
    """Was nach dem nächsten „Schnitt anwenden“ drin ist (Rohvideo-Zeiten) und was die Vorschau gerade zeigt."""
    edit = read_json(proj.edit, {}) or {}
    jetzt = [[s["src_start"], s["src_end"], s["out_start"]] for s in edit.get("segments", [])]
    try:
        segs, removed = cut.plan_project(proj, max_gap)
        fehler = None
    except ValueError as e:
        segs, removed, fehler = [], [], str(e)
    neu = [[s["start"], s["end"]] for s in segs]
    offen = len(neu) != len(jetzt) or any(abs(a[0] - b[0]) > 0.02 or abs(a[1] - b[1]) > 0.02 for a, b in zip(neu, jetzt))
    return {"segs": neu, "removed": removed, "jetzt": jetzt, "offen": offen, "fehler": fehler,
            "duration": round(sum(b - a for a, b in neu), 2), "zurueck": len(_verlauf(proj)["schritte"])}


# ---------------------------------------------------------------- Änderungen und „Rückgängig“

def _verlauf(proj: Project) -> dict:
    """Frühere Stände von review.json. Hat jemand anderes (z. B. Claude) die Datei geändert, beginnt der Verlauf neu –
    „Rückgängig“ soll nie fremde Arbeit verwerfen."""
    v = read_json(proj.path("schnitt-verlauf.json"), None)
    if not v or v.get("stand") != read_json(proj.review, {"drop": []}):
        return {"stand": None, "schritte": []}
    return v


def speichern(proj: Project, review: dict) -> None:
    alt = read_json(proj.review, {"drop": []})
    if review == alt:
        return
    schritte = [*_verlauf(proj)["schritte"], alt][-VERLAUF:]
    write_json(proj.review, review)
    write_json(proj.path("schnitt-verlauf.json"), {"stand": review, "schritte": schritte})


def aendern(proj: Project, a: float, b: float, remove: bool, max_gap: float | None = None) -> dict:
    dur = read_json(proj.transcript)["duration"]
    a, b = max(0.0, min(a, b)), min(dur, max(a, b))
    if b - a < 0.02:
        raise ValueError("Der Bereich ist zu kurz.")
    review = read_json(proj.review, {"drop": []})
    cut.time_cut(review, a, b, remove)
    alt = read_json(proj.review, {"drop": []})
    speichern(proj, review)
    st = stand(proj, max_gap)
    if st["fehler"]:  # nie das ganze Video wegschneiden
        write_json(proj.review, alt)
        v = _verlauf_roh(proj)
        write_json(proj.path("schnitt-verlauf.json"), {"stand": alt, "schritte": v["schritte"][:-1]})
        raise ValueError("Dann bliebe vom Video nichts übrig.")
    return st


def _verlauf_roh(proj: Project) -> dict:
    return read_json(proj.path("schnitt-verlauf.json"), {"stand": None, "schritte": []})


def zurueck(proj: Project, max_gap: float | None = None) -> dict:
    v = _verlauf(proj)
    if not v["schritte"]:
        raise ValueError("Es gibt nichts rückgängig zu machen.")
    alt = v["schritte"].pop()
    write_json(proj.review, alt)
    write_json(proj.path("schnitt-verlauf.json"), {"stand": alt, "schritte": v["schritte"]})
    return stand(proj, max_gap)


def wort(proj: Project, words: list[dict], i: int) -> None:
    """Ein Wort entfernen bzw. zurückholen (Klick im Text)."""
    review = read_json(proj.review, {"drop": []})
    review.setdefault("keep", [])
    a, b = words[i]["start"] - 0.005, words[i]["end"] + 0.005
    if i in cut.removed_words(words, review):
        if review.get("cuts"):
            review["cuts"] = cut.ranges_sub(review["cuts"], a - 0.06, b + 0.06)  # Luft wie beim Schnitt nach Text
        if i in cut.removed_words(words, review):
            eigene = [d for d in review["drop"] if d.get("manual") and d["from"] == i == d["to"]]
            review["drop"] = [d for d in review["drop"] if d not in eigene]
            if i in cut.removed_words(words, review):
                review["keep"].append(i)
    else:
        if review.get("holds"):
            review["holds"] = cut.ranges_sub(review["holds"], a, b)
        if i in review["keep"]:
            review["keep"].remove(i)
        if i not in cut.removed_words(words, review):
            review["drop"].append({"from": i, "to": i, "reason": "Manuell entfernt", "manual": True,
                                   "text": words[i]["text"]})
    speichern(proj, review)
