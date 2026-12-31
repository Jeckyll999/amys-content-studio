"""Animationen: bearbeitbare Text-Animationen als Hervorhebung (Typ "animation" in highlights.json).

Anders als B-Roll (fertige Clips von Pixabay) wird eine Animation in der Komposition selbst gezeichnet: Text,
Farben und Länge lassen sich je Stelle im Content Studio ändern, und sie ist in Vorschau und Render gleich.

Eine Vorlage = Dateipaar in pipeline/anim/:
  <id>.json  {"id", "name", "description", "license", "font": <Schrift-ID>, "duration": s, "min_duration": s,
              "height": px (Höhe des Motivs, für die Platzierung über dem Video),
              "sounds": [{"at": s, "group": <Effekt-Gruppe>, "max": s, "main": true}],
              "css": "...", "vars": [{"id", "label", "type": text|select|color|number, "default",
                                       "overlay": <Vorgabe, wenn die Animation über dem Video liegt>, ...}]}
  <id>.js    ANIM["<id>"] = function (c) { … }  – siehe anim/README.md

Eintrag in highlights.json:
  {"id": "a1", "type": "animation", "from": 12, "to": 14, "template": "hashtag-pille", "text": "hallo Amy?",
   "mode": "full" | "overlay", "length": null | Sekunden, "vars": {<nur geänderte Werte>}}
"""
from __future__ import annotations

import re
from pathlib import Path

from .common import read_json

ANIM_DIR = Path(__file__).parent / "anim"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
COLOR_RE = re.compile(r"^(#[0-9a-fA-F]{3,8}|transparent)$")


def templates() -> list[dict]:
    out = []
    for p in sorted(ANIM_DIR.glob("*.json")):
        t = read_json(p)
        if t and p.with_suffix(".js").exists():
            out.append(t)
    return out


def template(tid: str | None) -> dict | None:
    if not tid or not ID_RE.match(str(tid)):
        return None
    p = ANIM_DIR / f"{tid}.json"
    return read_json(p) if p.exists() and p.with_suffix(".js").exists() else None


def script(t: dict) -> str:
    return (ANIM_DIR / f"{t['id']}.js").read_text(encoding="utf-8")


def _clean_value(var: dict, value):
    kind = var.get("type", "text")
    if kind == "color":
        value = str(value or "").strip()
        return value if COLOR_RE.match(value) else None
    if kind == "select":
        ok = {o[0] for o in var.get("options", [])}
        return value if value in ok else None
    if kind == "number":
        try:
            n = float(value)
        except (TypeError, ValueError):
            return None
        return round(min(max(n, var.get("min", n)), var.get("max", n)), 2)
    return str(value if value is not None else "").replace("\n", " ")[: var.get("max", 60)]


def clean_vars(t: dict, raw) -> dict:
    """Nur bekannte Variablen mit gültigen Werten (der Text steht eigenständig im Eintrag)."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for var in t.get("vars", []):
        if var["id"] == "text" or var["id"] not in raw:
            continue
        v = _clean_value(var, raw[var["id"]])
        if v is not None and v != var.get("default"):
            out[var["id"]] = v
    return out


def phases(t: dict, v: dict, length: float) -> dict:
    """Ablauf einer Tipp-Animation in Sekunden ab Beginn: type0/type1 = Tippen, cut = Wechsel zum Endbild.
    Getippt wird immer in natürlichem Tempo; bei kurzer Länge wird zuerst das Stehen am Ende gekürzt."""
    tm = t.get("timing")
    if not tm:
        return {}
    chars = len(str(v.get("zeichen") or "") + str(v.get("text") or ""))
    start = tm["type_start"]
    td = min(max(chars * tm["per_char"], tm["type_min"]), tm["type_max"])
    room = length - tm["hold_min"] - tm["gap"]
    if start + td > room:
        start = min(start, max(0.08, room - td))
        td = max(tm["type_min"], room - start)
    return {"type0": round(start, 3), "type1": round(start + td, 3), "cut": round(start + td + tm["gap"], 3)}


def resolve_vars(t: dict, item: dict, mode: str) -> dict:
    """Vorgaben der Vorlage (über dem Video: deren overlay-Werte) + Werte des Eintrags."""
    v = {}
    for var in t.get("vars", []):
        v[var["id"]] = var.get("overlay", var.get("default")) if mode == "overlay" else var.get("default")
    v.update(clean_vars(t, item.get("vars")))
    text = (item.get("text") or "").strip()
    if text:
        v["text"] = text[:60]
    return v
