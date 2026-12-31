"""Schritt 4: HyperFrames-Komposition erzeugen (Basisvideo + animierte Untertitel + Hervorhebungen).

Dieselbe HTML-Datei dient für den Render (hf/index.html) und für die Live-Vorschau im Design Board
(mode="preview": zusätzliches Skript, das die Timeline an das abspielende Video koppelt).

Gestaltung pro Projekt in edit.json -> "design":
  {"style": "<id>", "font": "<font-id>|null",
   "caption":  {<Untertitel-Werte, die die Vorlage überschreiben>},
   "emphasis": {<Schlüsselwörter in den Untertiteln>},
   "bullet":   {<Textkarten für Aufzählungen>},
   "zoom":     {<Punch-ins / Jump-Cut-Kaschierung>},
   "broll":    {<B-Roll-Darstellung>},
   "sound":    {<Effekte je Ereignis, Musik, Pegel>}}

Welche Stellen hervorgehoben werden (auch B-Roll), steht in projects/<name>/highlights.json (siehe highlights.py),
die Clips und Sounds selbst liegen in der Medienbibliothek (siehe media.py).
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
from pathlib import Path

from .common import ASSETS, OUT_FPS, OUT_H, OUT_W, ROOT, STYLES, Project, read_json, write_json
from . import grade
from . import highlights as hl
from . import animationen, bausteine, cinema, cutout, media

GSAP_LOCAL = ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js"
HF_RUNTIME = ROOT / "node_modules" / "hyperframes" / "dist" / "hyperframe.runtime.iife.js"  # Farbkorrektur in der Vorschau

# Gemeinsamer sicherer Bereich von TikTok, Reels und Shorts auf 1080x1920 (laut HyperFrames-Leitfaden):
# y 288..1248, x 120..888 (unterhalb y 840 nur bis 780, dort liegt die Button-Leiste).
SAFE = {"top": 288, "bottom": 1248, "left": 120, "right": 888, "right_low": 780}

CAPTION_DEFAULTS = {
    "size": 80, "uppercase": True, "letter_spacing": 0.01, "line_height": 1.05,
    "color": "#FFFFFF", "active_color": "#FFE14D", "active_bg": None, "inactive_opacity": 1.0,
    "stroke_width": 0, "stroke_color": "#000000", "shadow": "0 6px 18px rgba(0,0,0,0.5)",
    "y": 0.60, "x": 0.5, "max_width": 0.72, "strict_safe_zone": False, "word_gap": 0.30,
    "max_words": 3, "max_gap": 0.25, "strip_punct": True,
    "animation": "pop", "active_scale": 1.05,
    "effect": None,  # HyperFrames-Baustein (pipeline/fx/<id>), übernimmt die Einblendung
}

# Schlüsselwörter: bleiben in ihrer Einblendung farbig, größer, optional andere Schrift oder eigener Kasten.
# mode "inline": im Satz, "solo": das Wort bekommt eine eigene, große Einblendung.
EMPHASIS_DEFAULTS = {
    "enabled": True, "mode": "inline", "color": "#3DF57A", "bg": None, "scale": 1.2, "font": None,
    "solo_scale": 1.45, "animation": "pop",
}

# Bullet Points: Textkarte. look: box (Karte) | plain (freier Text) | marker (Textmarker).
# position: top (bei y) | center (an Stelle der Untertitel, die solange ausblenden)
#           | auto (oben, außer die Karte würde die Augen verdecken -> center)
BULLET_DEFAULTS = {
    "enabled": True, "look": "box", "position": "auto", "font": None, "size": 62, "uppercase": False,
    "color": "#111111", "bg": "#FFFFFF", "accent": "#FFE14D", "accent_text": "#111111", "number": True,
    "y": 0.16, "max_width": 0.74, "min_hold": 2.5, "max_hold": 6.0, "linger": 0.8,
    "hide_captions": False, "animation": "slide",
}

# Zooms: Punch-in = schneller Sprung ins Bild, push = weicher Zoom. Drehpunkt ist das Gesicht.
# jumpcut: jedes zweite Segment leicht vergrößert, damit Schnitte im Satz nicht springen.
ZOOM_DEFAULTS = {
    "enabled": True, "strength": 1.18, "push_strength": 1.1, "speed": 0.12,
    "jumpcut": False, "jumpcut_strength": 1.07,
}

# B-Roll: Vollbild-Zwischenschnitt (full) oder Bild-im-Bild-Karte (card).
# entry: zoom (harter Schnitt, Bild setzt leicht vergrößert ein) | cut | fade
# card_position: auto (oben, wenn das Gesicht frei bleibt, sonst unter dem Kinn) | top (Höhe card_y) | bottom
BROLL_DEFAULTS = {
    "enabled": True, "mode": "full", "entry": "zoom", "min_len": 2.0, "max_len": 4.0,
    "card_y": 0.16, "card_width": 0.84, "card_position": "auto",
}

# Hook-Titel: großer Titel (optional mit Untertitel) ab Sekunde 0. Text steht in highlights.json → "hook".
# look: plain (Text mit Schatten) | box (eine Karte) | lines (jede Zeile auf eigenem Balken)
# position: top (bei y) | center (an Stelle der Untertitel, die solange ausblenden)
#           | auto (oben, außer der Titel würde die Augen verdecken -> center)
# accent: Farbe der *markierten* Wörter (None = Farbe des gesprochenen Worts der Untertitel)
# animation: pop | slide | fade | words (Titel Wort für Wort) | none (sofort da, auch im ersten Bild)
HOOK_DEFAULTS = {
    "enabled": True, "look": "plain", "position": "auto", "y": 0.17, "max_width": 0.86,
    "font": None, "size": 100, "uppercase": False, "color": "#FFFFFF", "bg": "#111111", "accent": None,
    "sub_font": None, "sub_size": 50, "sub_color": "#FFFFFF",
    "animation": "pop", "min_hold": 2.0, "max_hold": 4.5, "hide_captions": False,
}

# Bildrahmen: das Video als abgerundete Karte auf einfarbigem Grund (z. B. Schwarz) statt im Vollbild.
# width/height = Anteil an Bildbreite/-höhe, y = Mitte der Karte; der Ausschnitt folgt dem Gesicht.
FRAME_DEFAULTS = {"enabled": False, "width": 0.89, "height": 0.62, "y": 0.49, "radius": 36, "bg": "#000000",
                  "bg_image": None}  # bg_image: ID eines Hintergrundbilds aus der Bibliothek (media "background")

# Ton: Effekt-Gruppe je Ereignis ("none" = still), Pegel in dB relativ zur Stimme, Musik aus der Bibliothek.
SOUND_DEFAULTS = {
    "enabled": True, "sfx_level": -4.0,
    "sfx_broll": "whoosh", "sfx_bullet": "pop", "sfx_zoom": "none", "sfx_keyword": "none", "sfx_hook": "none",
    "sfx_animation": "auto",  # auto = Töne, die die Animation vorsieht (z. B. Tippen + Pop); sonst eine Gruppe beim Höhepunkt
    "music": None, "music_level": -18.0, "music_fade_out": 1.5,
}

SECTIONS = {"caption": CAPTION_DEFAULTS, "emphasis": EMPHASIS_DEFAULTS, "bullet": BULLET_DEFAULTS,
            "zoom": ZOOM_DEFAULTS, "broll": BROLL_DEFAULTS, "hook": HOOK_DEFAULTS, "frame": FRAME_DEFAULTS,
            "sound": SOUND_DEFAULTS, "grade": grade.GRADE_DEFAULTS, "cinema": cinema.CINEMA_DEFAULTS}
# bleiben beim Wechsel der Vorlage erhalten (gehören zum Video, nicht zur Untertitel-Vorlage)
KEEP_ON_STYLE_CHANGE = ("sound", "grade", "cinema")


# ---------------------------------------------------------------- Vorlagen, Schriften, Gestaltung

def _fill(style: dict) -> dict:
    for key, defaults in SECTIONS.items():
        style[key] = {**defaults, **(style.get(key) or {})}
    return style


def list_styles() -> list[dict]:
    out = [_fill(read_json(p)) for p in sorted(STYLES.glob("*.json"))]
    out.sort(key=lambda s: (s.get("order", 99), s["name"]))
    return out


def load_style(style_id: str) -> dict:
    style = read_json(STYLES / f"{style_id}.json")
    if style is None:
        raise SystemExit(f"Stil '{style_id}' nicht gefunden (styles/{style_id}.json).")
    return _fill(style)


def list_fonts() -> list[dict]:
    return read_json(ASSETS / "manifest.json")["fonts"]


def font_by_id(font_id: str) -> dict:
    for f in list_fonts():
        if f["id"] == font_id:
            return f
    raise SystemExit(f"Schrift '{font_id}' nicht in assets/manifest.json.")


def resolve_design(design: dict | None) -> dict:
    """Vorlage + Projekt-Overrides -> fertiger Stil
    {id, name, font{...}, caption{...}, emphasis{...}, bullet{...}, zoom{...}, fonts{cap, kw, bullet}}."""
    design = design or {}
    style = copy.deepcopy(load_style(design.get("style") or "default"))
    font = font_by_id(design["font"]) if design.get("font") else font_by_id(style["font"]["id"])
    weight = style["font"].get("weight", font["weight"]) if not design.get("font") else font["weight"]
    if not font.get("variable"):
        weight = font["weight"]  # statische Schrift: nie künstlich fett rechnen lassen
    style["font"] = {**font, "weight": weight}
    for key in SECTIONS:
        style[key].update(design.get(key) or {})

    def other(font_id):
        return font_by_id(font_id) if font_id else style["font"]

    hook = other(style["hook"].get("font"))
    style["fonts"] = {"cap": style["font"], "kw": other(style["emphasis"].get("font")),
                      "bullet": other(style["bullet"].get("font")), "hook": hook,
                      "hook_sub": font_by_id(style["hook"]["sub_font"]) if style["hook"].get("sub_font") else hook}
    return style


def caption_text(word: str, cap: dict) -> str:
    t = word
    if cap.get("strip_punct"):
        t = re.sub(r"[.,;:]+$", "", t)
    return t.upper() if cap.get("uppercase") else t


def caption_box(cap: dict) -> tuple[float, float]:
    """(Mitte x, maximale Breite) in px. Streng: im gemeinsamen sicheren Bereich aller Plattformen."""
    if cap.get("strict_safe_zone"):
        right = SAFE["right_low"] if cap["y"] * OUT_H > 840 else SAFE["right"]
        left = SAFE["left"]
    else:
        left, right = (OUT_W - OUT_W * cap["max_width"]) / 2, (OUT_W + OUT_W * cap["max_width"]) / 2
    x = cap.get("x", 0.5)
    if abs(x - 0.5) < 0.01:
        return (left + right) / 2, right - left
    # Seitlich (z. B. neben dem Gesicht): Mitte verschieben, Breite so weit kürzen, dass der Block im Bild bleibt
    lo, hi = (left, right) if cap.get("strict_safe_zone") else (60, OUT_W - 60)
    cx = min(max(x * OUT_W, lo + 80), hi - 80)
    half = min(cx - lo, hi - cx, (right - left) / 2)
    return cx, 2 * half


# ---------------------------------------------------------------- Textbreiten

_PIL_FONTS: dict = {}


def pil_axes(f, weight: float, opsz: float = 72) -> None:
    """Variable Schrift in Pillow so einstellen wie im Browser: Gewicht wie angegeben, optische Größe wie bei
    Einblendungsgrößen (Chrome setzt opsz = Schriftgröße in px; ab etwa 36 px ändert sich die Breite kaum noch).
    Ohne opsz misst Pillow z. B. Inter rund 8 % zu breit."""
    try:
        axes = f.get_variation_axes()
    except (OSError, AttributeError):
        return
    vals = []
    for a in axes:
        name = a["name"].decode("latin-1") if isinstance(a["name"], bytes) else str(a["name"])
        if name == "Weight":
            vals.append(max(a["minimum"], min(a["maximum"], weight)))
        elif name.lower().startswith("optical"):
            vals.append(max(a["minimum"], min(a["maximum"], opsz)))
        else:
            vals.append(a["default"])
    f.set_variation_by_axes(vals)


def _pil_font(font: dict):
    key = (font["file"], font["weight"])
    if key not in _PIL_FONTS:
        from PIL import ImageFont

        f = ImageFont.truetype(str(ASSETS / font["file"]), 100)
        if font.get("variable"):
            pil_axes(f, font["weight"])
        _PIL_FONTS[key] = f
    return _PIL_FONTS[key]


def text_width(font: dict, text: str, size: float, letter_spacing: float = 0.0) -> float:
    """Breite in px, gemessen mit der echten Schriftdatei."""
    return _pil_font(font).getlength(text) * size / 100 + len(text) * letter_spacing * size


class Measure:
    """Misst Einblendungen so, wie das HTML sie setzt, damit sie einzeilig passen."""

    def __init__(self, font: dict, cap: dict, kw_font: dict | None = None, kw_scale: float = 1.0):
        self.font, self.cap = font, cap
        self.kw_font, self.kw_scale = kw_font or font, kw_scale

    def width(self, items: list, size: float, solo: bool = False) -> float:
        """items: Texte oder (Text, ist_Schlüsselwort). Wörter + Abstände (word_gap, Standard 0.30em) + Innenabstand (0.16em je Wort)."""
        total = 0.0
        for it in items:
            t, kw = (it, False) if isinstance(it, str) else it
            s = size * (self.kw_scale if kw and not solo else 1.0)
            total += text_width(self.kw_font if kw else self.font, t, s, self.cap["letter_spacing"]) + 0.16 * s
        return total + (len(items) - 1) * self.cap.get("word_gap", 0.30) * size + self.cap.get("stroke_width", 0)

    def max_width(self) -> float:
        return caption_box(self.cap)[1] / max(self.cap.get("active_scale", 1.0), 1.0)


# ---------------------------------------------------------------- Untertitel-Gruppen

def make_groups(words: list[dict], cap: dict, duration: float, measure: Measure,
                keywords: frozenset = frozenset(), solo: bool = False, solo_scale: float = 1.45) -> list[dict]:
    """Wörter zu Einblendungen bündeln: max. Wortzahl, muss in eine Zeile passen, Umbruch an Satzende/Pause.
    Schlüsselwörter werden markiert ("k"); im Solo-Modus bekommen sie eine eigene Einblendung."""
    groups, cur = [], []
    maxw = measure.max_width()

    def flush():
        if cur:
            groups.append(cur.copy())
            cur.clear()

    for w in words:
        text = caption_text(w["text"], cap)
        if not text:
            continue
        kw = w["i"] in keywords
        item = {"t": text, "start": w["start"], "end": w["end"], "i": w["i"], "k": kw}
        if kw and solo:
            flush()
            groups.append([item])
            continue
        if cur:
            too_wide = measure.width([(x["t"], x["k"]) for x in cur] + [(text, kw)], cap["size"]) > maxw
            gap = w["start"] - cur[-1]["end"]
            if len(cur) >= cap["max_words"] or too_wide or gap > cap["max_gap"]:
                flush()
        cur.append(item)
        if re.search(r"[.!?]$", w["text"]) or (re.search(r",$", w["text"]) and len(cur) >= 2):
            flush()
    flush()

    out = []
    for gi, g in enumerate(groups):
        nxt = groups[gi + 1][0]["start"] if gi + 1 < len(groups) else duration
        last_end = g[-1]["end"]
        back_to_back = nxt - last_end < 0.6
        end = min(nxt if back_to_back else last_end + 0.3, duration)
        is_solo = solo and len(g) == 1 and g[0]["k"]
        base = cap["size"] * (solo_scale if is_solo else 1.0)
        # einzelnes überlanges Wort ("Selbstständigkeit") wird verkleinert statt umgebrochen
        scale = min(1.0, maxw / measure.width([(x["t"], x["k"]) for x in g], base, solo=is_solo))
        words_out = []
        for k, x in enumerate(g):
            active_end = g[k + 1]["start"] if k + 1 < len(g) else end
            words_out.append({"t": x["t"], "i": x["i"], "k": int(x["k"]), "s": round(x["start"], 3),
                              "e": round(max(active_end, x["start"] + 0.05), 3)})
        out.append({"start": round(g[0]["start"], 3), "end": round(end, 3), "fade_out": not back_to_back,
                    "size": round(base * max(scale, 0.45)), "solo": int(is_solo), "words": words_out})
    return out


# ---------------------------------------------------------------- Bullet-Karten und Zooms

LOOK_PAD = {"box": 1.15, "marker": 0.55, "plain": 0.1}  # waagrechter Innenabstand in em
SEPS = {"·", "•", "|", "-", "–", "—", "/"}


def _split(words: list[str], k: int) -> tuple[str, str]:
    """Zeilenumbruch vor Wort k; Trennzeichen (·, –, |) wandern nicht ans Zeilenende oder -anfang."""
    a, b = words[:k], words[k:]
    while a and a[-1] in SEPS:
        a = a[:-1]
    while b and b[0] in SEPS:
        b = b[1:]
    return " ".join(a), " ".join(b)


def layout_bullet(text: str, number, B: dict, font: dict) -> tuple[list[str], int]:
    """Text in höchstens zwei ausgewogene Zeilen setzen; passt es nicht, wird die Schrift kleiner."""
    if B.get("uppercase"):
        text = text.upper()
    words = text.split()
    size = float(B["size"])
    while True:
        avail = OUT_W * B["max_width"] - size * (LOOK_PAD.get(B["look"], 1.0) + (1.6 if number else 0))
        width = lambda t: text_width(font, t, size)  # noqa: E731
        if width(text) <= avail:
            return [text], round(size)
        best = None
        for k in range(1, len(words)):
            a, b = _split(words, k)
            if not a or not b:
                continue
            m = max(width(a), width(b))
            if m <= avail and (best is None or m < best[0]):
                best = (m, [a, b])
        if best or size <= B["size"] * 0.6 or len(words) < 2:
            if best:
                return best[1], round(size)
            return list(_split(words, max(1, len(words) // 2))) if len(words) > 1 else [text], round(size)
        size *= 0.94


def segment_at(edit: dict, t: float) -> dict:
    segs = edit.get("segments") or []
    for s in segs:
        if s["out_start"] <= t < s["out_end"]:
            return s
    return segs[-1] if segs else {}


def bullet_height(n_lines: int, size: float, look: str) -> float:
    pad = {"box": 0.6, "marker": 0.14 * n_lines}.get(look, 0.0)
    return size * max(n_lines * 1.12 + pad, 1.17 + (0.6 if look == "box" else 0.0))


def place_bullet(B: dict, edit: dict, start: float, end: float, zooms: list[dict], height: float,
                 cap_y: float, geom: dict | None = None) -> tuple[float, bool]:
    """Obere Kante der Karte in px und ob die Untertitel solange ausgeblendet werden."""
    top, center = B["y"] * OUT_H, cap_y - height / 2
    if geom and geom["y"] > 0:  # Video als Karte: nicht über die Kante hängen, sondern ganz im Bild sitzen
        top = max(top, geom["y"] + 28)
    if B["position"] == "top":
        return top, False
    if B["position"] == "center":
        return center, True
    face = segment_at(edit, start).get("face") or {}
    if not face.get("h"):
        return top, False  # kein Gesicht bekannt
    brow = face["eye"] - 0.15 * face["h"]  # knapp über den Augenbrauen
    # Zooms während der Karte schieben alles oberhalb des Drehpunkts weiter nach oben
    for z in zooms:
        if z["start"] < end and z["end"] > start:
            oy = z["oy"] / 100
            brow = min(brow, oy + (brow - oy) * z["scale"])
    limit = (video_y(geom, brow) if geom else brow * OUT_H) - 16
    if top + height <= limit:
        return top, False
    if limit - height >= SAFE["top"]:  # etwas höher rücken, aber nicht aus dem sicheren Bereich heraus
        return limit - height, False
    return center, True


def hook_words(text: str) -> list[dict]:
    """'3 Fehler, die dich *Kunden* kosten | heute' -> [{t, a}] (a = Akzent); {"br": True} = Zeilenumbruch."""
    out, acc = [], False
    for tok in text.replace("|", " | ").split():  # „als|Pinterest“ bricht auch ohne Leerzeichen um
        if tok in ("|", "/"):
            out.append({"br": True})
            continue
        m = re.fullmatch(r"(\*?)(.*?)(\*?)([.,;:!?…“\")]*)", tok)
        opens, core, closes, tail = m.groups()
        if opens:
            acc = True
        word_acc = acc or bool(closes)
        if closes:
            acc = False
        if core or tail:
            out.append({"t": core + tail, "a": word_acc})
    return out


def fit_lines(words: list[dict], font: dict, size: float, avail: float, max_lines: int,
              min_scale: float = 0.55) -> tuple[list[list[dict]], int]:
    """Wörter in möglichst wenige, ausgewogene Zeilen setzen (höchstens max_lines); passt es nicht, wird die
    Schrift kleiner. Feste Umbrüche ({"br"}) werden eingehalten."""
    import itertools

    def width(ws, s):
        return text_width(font, " ".join(w["t"] for w in ws), s)

    forced = any(w.get("br") for w in words)
    paras, cur = [], []
    for w in words:
        if w.get("br"):
            if cur:
                paras.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        paras.append(cur)
    if not paras:
        return [], round(size)
    s = float(size)
    while True:
        if forced:
            lines = paras
            if max(width(ln, s) for ln in lines) <= avail or s <= size * min_scale:
                return lines, round(s)
        else:
            ws = paras[0]
            best = None
            for n in range(1, min(max_lines, len(ws)) + 1):
                for cuts in itertools.combinations(range(1, len(ws)), n - 1):
                    bounds = (0, *cuts, len(ws))
                    parts = [ws[a:b] for a, b in zip(bounds, bounds[1:])]
                    m = max(width(p, s) for p in parts)
                    if best is None or m < best[0]:
                        best = (m, parts)
                if best[0] <= avail:
                    return best[1], round(s)
            if s <= size * min_scale:
                return best[1], round(s)
        s *= 0.94


HOOK_PAD = {"box": 1.1, "lines": 0.56, "plain": 0.1}  # waagrechter Innenabstand in em (beide Seiten)


def _lum(c: str) -> float:
    """Relative Helligkeit nach WCAG aus #RRGGBB."""
    c = (c or "#000000").lstrip("#")
    if len(c) == 3:
        c = "".join(x * 2 for x in c)
    try:
        rgb = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    except ValueError:
        return 0.0
    r, g, b = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable(fg: str, bg: str | None, min_ratio: float = 3.0) -> str:
    """Textfarbe auf einer Fläche: bleibt, wenn sie sich genug abhebt, sonst Schwarz bzw. Weiß – damit z. B. eine
    aus einer Referenz übernommene weiße Schrift auf weißer Karte nicht unsichtbar wird."""
    if not bg or not fg or contrast(fg, bg) >= min_ratio:
        return fg
    return "#111111" if contrast("#111111", bg) >= contrast("#FFFFFF", bg) else "#FFFFFF"


def hook_accent(H: dict, cap: dict, E: dict) -> str:
    """Farbe der *markierten* Hook-Wörter: eigene Wahl, sonst die erste Farbe der Vorlage, die sich vom Text abhebt
    (gesprochenes Wort, Schlüsselwort), notfalls Gelb."""
    if H.get("accent"):
        return H["accent"]
    text = (H["color"] if H["look"] == "plain" else H["color"]).lower()
    for c in (cap.get("active_color"), E.get("color"), "#FFE14D", "#111111"):
        if c and c.lower() != text and c.lower() != (H.get("bg") or "").lower():
            return c
    return "#FFE14D"


def plan_hook(hook: dict | None, H: dict, edit: dict, fonts: dict, zooms: list[dict], cap_y: float,
              geom: dict | None) -> dict | None:
    """Hook-Titel setzen: Zeilen, Größen, Lage und Dauer (immer ab Sekunde 0)."""
    if not H["enabled"] or not hook or not (hook.get("title") or hook.get("subtitle")):
        return None
    end = hl.hook_end(hook, edit["words"], edit["duration"], H["min_hold"], H["max_hold"])
    maxw = OUT_W * H["max_width"]
    title = hook.get("title") or ""
    t_lines, t_size = fit_lines(hook_words(title.upper() if H["uppercase"] else title), fonts["hook"],
                                H["size"], maxw - H["size"] * HOOK_PAD.get(H["look"], 0.1), 3)
    s_lines, s_size = fit_lines(hook_words(hook.get("subtitle") or ""), fonts["hook_sub"], H["sub_size"],
                                maxw - H["size"] * HOOK_PAD.get(H["look"], 0.1), 2)
    gap = round(0.3 * t_size) if t_lines and s_lines else 0
    per_line = 0.1 if H["look"] == "lines" else 0.0  # Balken: Innenabstand und Luft je Zeile
    height = (len(t_lines) * (1.08 + per_line) * t_size + len(s_lines) * (1.22 + per_line) * s_size + gap
              + (0.8 * t_size if H["look"] == "box" else 0))
    top, hide = place_bullet({"y": H["y"], "position": H["position"]}, edit, 0.0, end, zooms, height, cap_y, geom)
    return {"start": 0.0, "end": end, "top": round(top), "hide": hide or H["hide_captions"],
            "title": t_lines, "size": t_size, "sub": s_lines, "sub_size": s_size, "gap": gap}


def frame_geom(F: dict, edit: dict) -> dict:
    """Lage der Videokarte (x, y, w, h, Eckenradius r) und des Videos darin (cx, cy, cw, ch; relativ zur Karte) in px.
    Ohne Rahmen: alles Vollbild. Das Video füllt die Karte; der Ausschnitt behält die Lage des Gesichts bei."""
    if not F.get("enabled"):
        return {"x": 0, "y": 0, "w": OUT_W, "h": OUT_H, "r": 0, "cx": 0, "cy": 0, "cw": OUT_W, "ch": OUT_H}
    w = round(OUT_W * min(max(F["width"], 0.4), 1.0))
    h = round(OUT_H * min(max(F["height"], 0.3), 1.0))
    y = round(min(max(F["y"] * OUT_H - h / 2, 0), OUT_H - h))
    s = max(w / OUT_W, h / OUT_H)  # wie object-fit: cover
    cw, ch = OUT_W * s, OUT_H * s
    faces = [seg["face"] for seg in edit.get("segments") or [] if seg.get("face")]

    def med(key: str, default: float) -> float:
        vals = sorted(f[key] for f in faces if f.get(key) is not None)
        return vals[len(vals) // 2] if vals else default

    # Ausschnitt so legen, dass Gesicht und Augen an derselben relativen Stelle bleiben wie im Vollbild …
    cx, cy = -(cw - w) * med("x", 0.5), -(ch - h) * med("eye", 0.35)
    # … aber über dem Kopf etwas Luft lassen (Haaransatz grob ein Viertel Gesichtshöhe über dem Gesichtsrahmen)
    if faces and med("h", 0.0) > 0:
        head_top = (med("y", 0.38) - 0.75 * med("h", 0.0)) * ch
        cy = min(max(cy, 0.04 * h - head_top), 0.0)
        cy = max(cy, -(ch - h))
    return {"x": round((OUT_W - w) / 2), "y": y, "w": w, "h": h, "r": round(F["radius"]),
            "cx": round(cx), "cy": round(cy), "cw": round(cw), "ch": round(ch)}


def video_y(geom: dict, v: float) -> float:
    """Höhe im Video (0..1, z. B. Augenlinie) -> Pixel im fertigen Bild (mit Rahmen verschoben/verkleinert)."""
    return geom["y"] + geom["cy"] + v * geom["ch"]


def _origin(seg: dict) -> tuple[float, float]:
    face = seg.get("face") or {"x": 0.5, "y": 0.4}
    return round(face["x"] * 100, 1), round(face["y"] * 100, 1)


def broll_box(R: dict, mode: str, geom: dict | None = None) -> tuple[float, float]:
    """Größe der B-Roll-Fläche in Pixeln: Vollbild (bzw. die Videokarte des Rahmens) oder 16:9-Karte."""
    if mode == "card":
        return OUT_W * R["card_width"], OUT_W * R["card_width"] * 9 / 16
    return (float(geom["w"]), float(geom["h"])) if geom else (float(OUT_W), float(OUT_H))


def place_broll_card(R: dict, edit: dict, start: float, geom: dict | None = None) -> float:
    """Obere Kante der B-Roll-Karte in px. Oben (card_y), wenn sie dort das Gesicht nicht verdeckt bzw. so
    eingestellt ist; sonst direkt unter dem Kinn (die Untertitel liegen darüber, wie bei Vollbild-B-Roll)."""
    h = OUT_W * R["card_width"] * 9 / 16
    top = R["card_y"] * OUT_H
    lo, hi = 24.0, OUT_H * 0.86  # unten nicht in die Bedienleiste der Plattformen
    if geom and geom["y"] > 0:  # Video als Karte: ganz im Rahmen bleiben
        lo, hi = geom["y"] + 28, min(hi, geom["y"] + geom["h"] - 28)
        top = max(top, lo)
    if R.get("card_position") == "top":
        return top
    face = segment_at(edit, start).get("face") or {}
    to_px = (lambda v: video_y(geom, v)) if geom else (lambda v: v * OUT_H)
    if R.get("card_position") != "bottom":
        if not face.get("h") or top + h <= to_px(face["eye"] - 0.15 * face["h"]) - 16:
            return top  # Gesicht bleibt frei (oder unbekannt)
    chin = to_px(face["y"] + face["h"] / 2) if face.get("h") else OUT_H * 0.5
    return max(lo, min(chin + 30, hi - h))


def object_position(clip: dict, box: tuple[float, float]) -> str:
    """CSS object-position, damit der Bildschwerpunkt (Gesicht) bei object-fit: cover so mittig wie möglich
    liegt, ohne dass ein Rand ins Bild rutscht."""
    w, h = clip.get("width") or 1920, clip.get("height") or 1080
    bw, bh = box
    s = max(bw / w, bh / h)

    def axis(size: float, b: float, f: float) -> float:
        if size - b < 1:
            return 50.0
        off = min(max(size * f - b / 2, 0.0), size - b)
        return round(off / (size - b) * 100, 1)

    return f"{axis(w * s, bw, clip.get('focus_x', 0.5))}% {axis(h * s, bh, clip.get('focus_y', 0.5))}%"


def plan_highlights(edit: dict, style: dict, items: list[dict] | None, hook: dict | None = None) -> dict:
    """highlights.json (Wort-Indizes) -> Zeiten im Schnitt: Schlüsselwörter, Karten, Zooms, Jump-Cut-Stufen,
    Hook-Titel am Anfang."""
    E, B, Z = style["emphasis"], style["bullet"], style["zoom"]
    dur = edit["duration"]
    geom = frame_geom(style["frame"], edit)
    tl = hl.to_timeline(items or [], edit["words"], edit.get("segments"))

    keywords = frozenset(i for it in tl if it["type"] == "keyword" for i in it["words"]) if E["enabled"] else frozenset()

    zooms = []
    if Z["enabled"]:
        for z in sorted((it for it in tl if it["type"] == "zoom"), key=lambda it: it["start"]):
            start, end = z["start"], min(z["end"] + 0.08, dur)
            if zooms and start < zooms[-1]["end"] + 0.25:
                continue  # überlappt den vorigen Zoom
            if end - start < 0.4:
                continue
            push = z.get("mode") == "push"
            ox, oy = _origin(segment_at(edit, start))
            zooms.append({"start": round(start, 3), "end": round(end, 3), "mode": "push" if push else "punch",
                          "scale": Z["push_strength"] if push else Z["strength"], "ox": ox, "oy": oy})

    bullets = []
    if B["enabled"]:
        bl = sorted((it for it in tl if it["type"] == "bullet" and (it.get("text") or "").strip()),
                    key=lambda it: it["start"])
        for k, b in enumerate(bl):
            start = b["start"]
            end = min(max(start + B["min_hold"], b["end"] + B["linger"]), start + B["max_hold"], dur)
            if k + 1 < len(bl):
                end = min(end, bl[k + 1]["start"] - 0.15)
            # vor dem nächsten Zoom abräumen: der Zoom gehört dem Gesicht und den Untertiteln
            later = [z["start"] for z in zooms if z["start"] >= b["end"] - 0.05]
            if later and min(later) - 0.1 > start + 1.2:
                end = min(end, min(later) - 0.1)
            if end - start < 0.8:
                continue
            number = b.get("number") if B["number"] else None
            lines, size = layout_bullet(b["text"].strip(), number, B, style["fonts"]["bullet"])
            top, hide = place_bullet(B, edit, start, end, zooms, bullet_height(len(lines), size, B["look"]),
                                     style["caption"]["y"] * OUT_H, geom)
            bullets.append({"id": b.get("id"), "start": round(start, 3), "end": round(end, 3),
                            "lines": lines, "size": size, "number": number, "top": round(top),
                            "hide": hide or B["hide_captions"], "_center": hide,
                            "_h": bullet_height(len(lines), size, B["look"])})
        # einheitlich: muss eine Karte dem Gesicht ausweichen, sitzen alle an der Untertitel-Position
        if B["position"] == "auto" and any(b["_center"] for b in bullets):
            for b in bullets:
                b["top"], b["hide"] = round(style["caption"]["y"] * OUT_H - b["_h"] / 2), True
        for b in bullets:
            b.pop("_center"), b.pop("_h")

    hook_plan = plan_hook(hook, style["hook"], edit, style["fonts"], zooms, style["caption"]["y"] * OUT_H, geom)

    jumps = []
    for k, s in enumerate(edit.get("segments") or []):
        ox, oy = _origin(s)
        jumps.append({"t": round(s["out_start"], 3), "s": Z["jumpcut_strength"] if Z["jumpcut"] and k % 2 else 1.0,
                      "ox": ox, "oy": oy})
    R = style["broll"]
    brolls = []
    if R["enabled"]:
        rl = sorted((it for it in tl if it["type"] == "broll"), key=lambda it: it["start"])
        for k, r in enumerate(rl):
            clip = media.find("broll", r.get("media"))
            if not clip or not (ASSETS / clip["file"]).exists():
                continue  # noch kein Clip gewählt
            start = max(0.0, r["start"] - 0.05)
            if brolls and start < brolls[-1]["end"] + 0.3:
                continue
            length = r.get("length")
            if length == "clip":  # ganzer Clip von Anfang an
                ms, end = 0.0, min(start + clip["duration"] - 0.05, dur)
            elif length:  # feste Sekundenzahl
                ms = 0.5 if clip["duration"] >= length + 0.6 else 0.0
                end = min(start + length, start + clip["duration"] - ms - 0.05, dur)
            else:
                end = min(max(r["end"] + 0.15, start + R["min_len"]), start + R["max_len"], dur)
                # nicht in den nächsten Zoom bzw. die nächste Karte hineinlaufen – die brauchen das Gesicht
                face_next = [x["start"] for x in zooms + bullets if x["start"] > start + 0.8]
                if face_next:
                    end = min(end, max(min(face_next) - 0.05, r["end"] + 0.15))
                ms = 0.5 if clip["duration"] >= (end - start) + 0.6 else 0.0  # Einblendung am Clipanfang überspringen
                end = min(end, start + clip["duration"] - ms - 0.05)
            later = [x["start"] for x in rl[k + 1:] if media.find("broll", x.get("media"))]
            if later:  # nicht in die nächste B-Roll hineinlaufen
                end = min(end, max(min(later) - 0.35, start + 0.6))
            if end - start < 0.6:
                continue
            mode = r.get("mode") or R["mode"]
            clip = media.ensure_focus(clip)
            brolls.append({"id": r.get("id"), "start": round(start, 3), "end": round(end, 3),
                           "mode": mode, "file": clip["file"], "thumb": clip.get("thumb"),
                           "media_start": ms, "pos": object_position(clip, broll_box(R, mode, geom)),
                           "top": round(place_broll_card(R, edit, start, geom)) if mode == "card" else None})

    anims = plan_animations(edit, tl, zooms, brolls, style["caption"]["y"] * OUT_H, geom)

    # Untertitel-Pausen während Karten, Animationen und Hook; dicht aufeinander folgende zusammenfassen (kein Flackern)
    hides = []
    for b in sorted(bullets + anims + ([hook_plan] if hook_plan else []), key=lambda x: x["start"]):
        if not b["hide"]:
            continue
        if hides and b["start"] - hides[-1][1] < 0.6:
            hides[-1][1] = max(hides[-1][1], b["end"])
        else:
            hides.append([b["start"], b["end"]])

    events = [(b["start"], "broll") for b in brolls] + [(b["start"] + 0.15, "bullet") for b in bullets]
    for a in anims:  # Töne der Animation (auto) oder eine gewählte Gruppe beim Höhepunkt
        for snd in a.pop("_sounds"):
            if style["sound"]["sfx_animation"] == "auto":
                events.append((a["start"] + snd["at"], "animation", snd["group"], snd.get("max")))
            elif snd.get("main"):
                events.append((a["start"] + snd["at"], "animation"))
    events += [(z["start"], "zoom") for z in zooms]
    if E["enabled"]:
        events += [(it["start"], "keyword") for it in tl if it["type"] == "keyword"]
    if hook_plan and style["hook"]["animation"] != "none":
        events.append((0.05, "hook"))
    sfx, music = plan_sound(edit, style["sound"], events)
    return {"keywords": keywords, "bullets": bullets, "zooms": zooms, "jumps": jumps, "hides": hides,
            "brolls": brolls, "anims": anims, "sfx": sfx, "music": music, "frame": geom, "hook": hook_plan}


def plan_animations(edit: dict, tl: list[dict], zooms: list[dict], brolls: list[dict], cap_y: float,
                    geom: dict | None) -> list[dict]:
    """Animationen (pipeline/anim): ab dem ersten gesprochenen Wort, so lange wie die Vorlage (oder eingestellt).
    Vollbild verdeckt die Person, „über dem Video“ weicht dem Gesicht aus wie die Bullet-Karten."""
    dur, out = edit["duration"], []
    for a in sorted((it for it in tl if it["type"] == "animation"), key=lambda it: it["start"]):
        t = animationen.template(a.get("template"))
        if not t:
            continue
        start = max(0.0, a["start"] - 0.05)
        end = min(start + (a.get("length") or t["duration"]), dur)
        if out and start < out[-1]["end"] + 0.2:
            continue  # überlappt die vorige Animation
        if any(b["start"] - 0.05 <= start < b["end"] for b in brolls):
            continue  # liegt in einer B-Roll
        later = [b["start"] for b in brolls if b["start"] > start]
        if later:
            end = min(end, min(later) - 0.1)
        if end - start < t.get("min_duration", 1.0):
            continue
        mode = "overlay" if a.get("mode") == "overlay" else "full"
        if mode == "full":
            cy, hide = OUT_H / 2, True
        else:
            top, hide = place_bullet({"y": 0.2, "position": "auto"}, edit, start, end, zooms, t["height"], cap_y, geom)
            cy = top + t["height"] / 2
        v = animationen.resolve_vars(t, a, mode)
        ph = animationen.phases(t, v, end - start)
        k = min(1.0, (end - start) / t["duration"])
        sounds = []
        for x in t.get("sounds", []):  # Zeitpunkte als Zahl (wird mitgestaucht) oder als Abschnitt des Ablaufs
            at = ph.get(x["at"]) if isinstance(x["at"], str) else x["at"] * k
            mx = ph["type1"] - ph["type0"] if x.get("max") == "type" and ph else x.get("max")
            if at is not None:
                sounds.append({**x, "at": at, "max": mx})
        out.append({"id": a.get("id"), "template": t["id"], "start": round(start, 3), "end": round(end, 3),
                    "mode": mode, "cy": round(cy + (a.get("y") or 0)), "x": a.get("x") or 0, "y": a.get("y") or 0, "hide": hide,
                    "v": v, "ph": ph, "_sounds": sounds})
    return out


def _gain(db: float) -> float:
    return round(min(10 ** (db / 20), 3.98), 4)  # HyperFrames: data-volume bis 3.98 (= +12 dB)


def plan_sound(edit: dict, S: dict, events: list[tuple[float, str]]) -> tuple[list[dict], list[dict]]:
    """Effekte auf sichtbare Ereignisse legen (Höhepunkt ein Bild nach dem Bild-Ereignis, Takes im Wechsel)
    und die Musik unter die Stimme. Pegel relativ zur gemessenen Stimme des Basisvideos."""
    if not S["enabled"]:
        return [], []
    dur, voice = edit["duration"], edit.get("voice_level", -24.0)
    lib = sorted(media.library("sfx"), key=lambda x: x["id"])
    sfx, turn, last = [], {}, -9.0
    for ev in sorted(events, key=lambda e: e[0]):
        t, kind = ev[0], ev[1]  # (Zeit, Ereignis[, Gruppe, Höchstlänge]) – Gruppe/Länge von Animationen
        group = (ev[2] if len(ev) > 2 else S.get(f"sfx_{kind}")) or "none"
        if group == "none" or t - last < 0.3:
            continue
        pool = [x for x in lib if x.get("group") == group] or [x for x in lib if x["id"] == group]
        pool = [x for x in pool if x["duration"] <= 2.0] or pool  # kurze Takes für schnelle Ereignisse
        pool = [x for x in pool if (ASSETS / x["file"]).exists()]
        if not pool:
            continue
        snd = pool[turn.get(group, 0) % len(pool)]
        turn[group] = turn.get(group, 0) + 1
        start = max(0.0, t + 1 / OUT_FPS - snd.get("peak_t", 0.0))
        length = min(snd["duration"], dur - start, ev[3] if len(ev) > 3 and ev[3] else 99.0)
        if length < 0.05:
            continue
        sfx.append({"start": round(start, 3), "dur": round(length, 3), "file": snd["file"], "kind": kind,
                    "volume": _gain(voice + S["sfx_level"] - snd.get("level", -12.0))})
        last = t

    music = []
    m = media.find("music", S.get("music"))
    if m and (ASSETS / m["file"]).exists():
        vorn = 0 if edit.get("words") else 12  # ohne Sprache steht die Musik vorn statt unter einer Stimme
        vol = _gain(voice + S["music_level"] + vorn - m.get("level", -14.0))
        ms = m.get("start_t", 0.0)  # beim kräftigen Teil einsteigen, nicht im leisen Intro
        if m["duration"] - ms < dur:
            ms = max(0.0, m["duration"] - dur)
        t, k = 0.0, 0
        while t < dur - 0.05 and k < 30:  # kürzere Stücke werden wiederholt
            length = min(m["duration"] - ms, dur - t)
            last_piece = t + length >= dur - 0.05
            music.append({"start": round(t, 3), "dur": round(length, 3), "media_start": round(ms, 3),
                          "file": m["file"], "volume": vol, "fade_in": 0.4 if k == 0 else 0,
                          "fade_out": S["music_fade_out"] if last_piece else 0})
            t, ms, k = t + length, 0.0, k + 1
    return sfx, music


# ---------------------------------------------------------------- HTML

HTML = """<!doctype html>
<html lang="de">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=__W__, height=__H__" />
<script src="assets/gsap.min.js"></script>
<style>
__FONT_FACES__
  * { margin: 0; padding: 0; box-sizing: border-box; }
  html, body { width: __W__px; height: __H__px; overflow: hidden; background: #000; }
  #root { position: relative; width: 100%; height: 100%; overflow: hidden; background: __FBG__; }
  #frame-bg { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  #frame, #frame2 { position: absolute; left: __FX__px; top: __FY__px; width: __FW__px; height: __FH__px;
           border-radius: __FR__px; overflow: hidden; }
  #cam, #cam2 { position: absolute; left: __CX__px; top: __CY__px; width: __CW__px; height: __CH__px; transform-origin: 50% 40%; }
  #jc, #jc2 { position: absolute; inset: 0; transform-origin: 50% 40%; }
  #base, #cutout { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  #behind { position: absolute; inset: 0; z-index: 8; pointer-events: none; overflow: visible; }
  #cutout-layer { position: absolute; inset: 0; z-index: 9; pointer-events: none; opacity: 0; visibility: hidden; }
  #captions { position: absolute; inset: 0; z-index: 10; pointer-events: none; overflow: visible; }
  .cap-slot { position: absolute; left: 0; width: __W__px; height: 0; display: flex; align-items: center;
              justify-content: center; overflow: visible; }
  .cap-group { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 0 __GAP__em;
               max-width: __MAXW__px; opacity: 0; visibility: hidden; transform-origin: 50% 55%; }
  .cap-word { position: relative; display: inline-block; font-family: "CapFont", sans-serif; font-weight: __WEIGHT__;
              line-height: __LH__; letter-spacing: __LS__em; color: __COLOR__; text-shadow: __SHADOW__;
              -webkit-text-stroke: __STROKE__px __STROKE_COLOR__; paint-order: stroke fill; transform-origin: 50% 60%;
              padding: 0.04em 0.08em; white-space: nowrap; }
  .cap-word .bg { position: absolute; inset: -0.02em -0.04em; border-radius: 0.14em; background: __ACTIVE_BG__;
                  opacity: 0; transform-origin: 0% 50%; }
  .cap-word .txt { position: relative; opacity: __INACTIVE__; }
  .cap-word .hl { position: absolute; inset: 0; padding: inherit; color: __ACTIVE_COLOR__; opacity: 0; text-shadow: none; }
  .cap-word.kw { font-family: "KwFont", "CapFont", sans-serif; font-weight: __KW_WEIGHT__; }
  .cap-group:not(.solo) .cap-word.kw { font-size: __KW_SCALE__em; }
  .cap-word.kw .txt, .cap-word.kw .hl { color: __KW_COLOR__; }
  .cap-group.on-card .cap-word { -webkit-text-stroke: __CARD_STROKE__px #000000;
                                 text-shadow: 0 3px 12px rgba(0,0,0,0.75); }
  .cap-group.on-card .cap-word .txt { opacity: 1; }
  .cap-word.kw.boxed { background: __KW_BG__; border-radius: 0.14em; -webkit-text-stroke: 0; text-shadow: none; }
  .br-wrap { position: absolute; z-index: 5; opacity: 0; visibility: hidden; overflow: hidden; }
  .br-full { inset: 0; }
  .br-card { left: __BR_X__px; top: __BR_Y__px; width: __BR_W__px; height: __BR_H__px; border-radius: 30px;
             box-shadow: 0 18px 50px rgba(0,0,0,0.45); }
  .br-wrap video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  #anims { position: absolute; inset: 0; z-index: 15; pointer-events: none; overflow: hidden; }
  .an-wrap { position: absolute; inset: 0; opacity: 0; visibility: hidden; }
  #bullets { position: absolute; inset: 0; z-index: 20; pointer-events: none; overflow: visible; }
  .b-slot { position: absolute; left: 0; width: __W__px; height: 0; display: flex; justify-content: center;
            align-items: flex-start; overflow: visible; }
  .b-card { display: flex; align-items: center; gap: 0.42em; font-family: "BulletFont", sans-serif;
            font-weight: __B_WEIGHT__; line-height: 1.12; color: __B_COLOR__; opacity: 0; visibility: hidden;
            transform-origin: 50% 0%; }
  .b-text { display: flex; flex-direction: column; align-items: flex-start; }
  .b-line { display: block; white-space: nowrap; }
  .b-num { flex: none; width: 1.3em; height: 1.3em; border-radius: 50%; display: flex; align-items: center;
           justify-content: center; font-size: 0.9em; background: __B_ACCENT__; color: __B_ACCENT_TEXT__; }
  .look-box { background: __B_BG__; padding: 0.3em 0.62em 0.3em 0.5em; border-radius: 0.36em;
              box-shadow: 0 14px 40px rgba(0,0,0,0.35); }
  .look-plain { text-shadow: 0 4px 18px rgba(0,0,0,0.65), 0 1px 3px rgba(0,0,0,0.5); }
  .look-plain .b-num { text-shadow: none; }
  .look-marker .b-line { background: __B_ACCENT__; padding: 0.02em 0.24em; margin: 0.05em 0; border-radius: 0.08em; }
  .look-marker .b-num { background: __B_BG__; color: __B_NUM_MARKER__; }
  #hook { position: absolute; inset: 0; z-index: 25; pointer-events: none; overflow: visible; }
  .h-slot { position: absolute; left: 0; width: __W__px; height: 0; display: flex; justify-content: center;
            align-items: flex-start; overflow: visible; }
  .h-block { display: flex; flex-direction: column; align-items: center; text-align: center; color: __HOOK_COLOR__;
             opacity: 0; visibility: hidden; transform-origin: 50% 30%; }
  .h-line { display: block; white-space: nowrap; }
  .h-title { font-family: "HookFont", sans-serif; font-weight: __HOOK_WEIGHT__; line-height: 1.08; }
  .h-sub { font-family: "HookSubFont", "HookFont", sans-serif; font-weight: __HOOK_SUB_WEIGHT__; line-height: 1.22;
           color: __HOOK_SUB_COLOR__; opacity: 0; }
  .h-w { display: inline-block; }
  .h-w.acc { color: __HOOK_ACCENT__; }
  .h-block.look-box { background: __HOOK_BG__; padding: 0.4em 0.55em; border-radius: 0.28em;
                      box-shadow: 0 14px 40px rgba(0,0,0,0.35); }
  .h-block.look-lines .h-line { background: __HOOK_BG__; padding: 0.02em 0.28em; border-radius: 0.14em; margin: 0.04em 0; }
  .h-block.look-plain { text-shadow: 0 4px 22px rgba(0,0,0,0.6), 0 2px 5px rgba(0,0,0,0.5); }
__FX_CSS__
__ANIM_CSS__
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="__DUR__" data-fps="__FPS__"
     data-width="__W__" data-height="__H__">
__FBG_IMG__  <div id="frame">
  <div id="cam"><div id="jc">
    <video id="base" class="clip" src="assets/base.mp4" data-start="0" data-duration="__DUR__"
           data-track-index="0" data-has-audio="true" preload="auto" playsinline__GRADE__></video>
  </div></div>
__MEDIA_FRAME__
  </div>
__MEDIA__
  <div id="behind"></div>
__CUTOUT__
  <div id="captions"></div>
  <div id="anims"></div>
  <div id="bullets"></div>
  <div id="hook"></div>
</div>
<script>
(function () {
  var DATA = __DATA__;
  var C = DATA.caption, E = DATA.emphasis, B = DATA.bullet, Z = DATA.zoom, R = DATA.broll;
  var capRoot = document.getElementById("captions");
  var tl = gsap.timeline({ paused: true });
  var FX = {};
  function covered(t) {  // Vollbild-B-Roll verdeckt die Person
    return DATA.brolls.some(function (b) { return b.mode !== "card" && b.start <= t && t < b.end; }) ||
           DATA.anims.some(function (a) { return a.mode === "full" && a.start <= t && t < a.end; });
  }
__FX_JS__
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  // ---- Kamera: Jump-Cut-Stufen (#jc) und Punch-ins (#cam), Drehpunkt am Gesicht
  // #cam2/#jc2: freigestellte Person (nur bei Effekten hinter der Person) bewegt sich exakt mit
  var cam = [document.getElementById("cam"), document.getElementById("cam2")].filter(Boolean);
  var jc = [document.getElementById("jc"), document.getElementById("jc2")].filter(Boolean);
  DATA.jumps.forEach(function (j) {
    tl.set(jc, { scale: j.s, transformOrigin: j.ox + "% " + j.oy + "%" }, j.t);
  });
  tl.set(cam, { scale: 1 }, 0);
  DATA.zooms.forEach(function (z) {
    var push = z.mode === "push";
    var dIn = push ? Math.min(0.6, (z.end - z.start) * 0.45) : Math.max(Z.speed, 0.001);
    tl.set(cam, { transformOrigin: z.ox + "% " + z.oy + "%" }, z.start);
    tl.fromTo(cam, { scale: 1 }, { scale: z.scale, duration: dIn, ease: push ? "power2.inOut" : "power3.out",
                                   immediateRender: false }, z.start);
    if (push) tl.fromTo(cam, { scale: z.scale }, { scale: 1, duration: 0.35, ease: "power2.inOut",
                                                   immediateRender: false }, z.end);
    else tl.set(cam, { scale: 1 }, z.end);
  });

  // ---- B-Roll: Vollbild (harter Schnitt) oder Karte
  DATA.brolls.forEach(function (b, i) {
    var w = document.getElementById("bw-" + i);
    if (!w) return;
    if (b.mode === "card") {
      tl.fromTo(w, { autoAlpha: 0, y: -40, scale: 0.96 }, { autoAlpha: 1, y: 0, scale: 1, duration: 0.35,
                                                            ease: "power2.out", immediateRender: false }, b.start);
      tl.fromTo(w, { autoAlpha: 1 }, { autoAlpha: 0, duration: 0.25, ease: "power2.in", immediateRender: false }, b.end - 0.25);
    } else {
      tl.set(w, { autoAlpha: 1 }, b.start);
      if (R.entry === "zoom") {
        tl.fromTo(w, { scale: 1.08 }, { scale: 1, duration: 0.45, ease: "power2.out", immediateRender: false }, b.start);
      } else if (R.entry === "fade") {
        tl.fromTo(w, { opacity: 0 }, { opacity: 1, duration: 0.2, ease: "power1.out", immediateRender: false }, b.start);
      }
      tl.set(w, { autoAlpha: 0 }, b.end);
    }
  });

  // ---- Animationen (pipeline/anim): je Einblendung eine eigene Ebene, die Vorlage zeichnet hinein
  var ANIM = {};
__ANIM_JS__
  var anRoot = document.getElementById("anims");
  DATA.anims.forEach(function (a, i) {
    var f = ANIM[a.template];
    if (!f) return;
    var w = el("div", "an-wrap an-" + a.mode);
    w.id = "an-" + i;
    w.dataset.item = a.id || "";
    w.dataset.cy0 = a.cy - (a.y || 0);  // Lage ohne Verschiebung (Board: Schieberegler zeigen sofort)
    anRoot.appendChild(w);
    tl.fromTo(w, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.001, immediateRender: false }, a.start);
    tl.fromTo(w, { autoAlpha: 1 }, { autoAlpha: 0, duration: 0.001, immediateRender: false }, a.end);
    f({ tl: tl, layer: w, t0: a.start, t1: a.end, v: a.v, mode: a.mode, cy: a.cy, x: a.x, ph: a.ph, el: el, W: __W__, H: __H__ });
  });

  // ---- Untertitel
  DATA.groups.forEach(function (g, gi) {
    var slot = el("div", "cap-slot");
    slot.style.top = DATA.box.y + "px";
    slot.style.left = (DATA.box.cx - __W__ / 2) + "px";
    var grp = el("div", (g.solo ? "cap-group solo" : "cap-group") + (g.card ? " on-card" : ""));
    grp.id = "cg-" + gi;
    grp.style.fontSize = g.size + "px";
    var spans = g.words.map(function (w) {
      var span = el("span", "cap-word" + (w.k ? " kw" + (E.bg ? " boxed" : "") : ""));
      if (C.active_bg) span.appendChild(el("span", "bg"));
      span.appendChild(el("span", "txt", w.t));
      span.appendChild(el("span", "hl", w.t));
      grp.appendChild(span);
      return span;
    });
    slot.appendChild(grp);
    capRoot.appendChild(slot);

    tl.set(grp, { visibility: "visible" }, g.start);
    var fx = FX.group ? (FX.group({ tl: tl, grp: grp, spans: spans, g: g, gi: gi, C: C, E: E, layer: capRoot, params: DATA.fxParams,
                                     behind: document.getElementById("behind"), cutout: document.getElementById("cutout-layer"),
                                     covered: covered }) || {}) : {};
    if (fx.entry) {
      // Einblendung übernimmt der Effekt
    } else if (C.animation === "pop") {
      tl.fromTo(grp, { opacity: 0, scale: 0.8 }, { opacity: 1, scale: 1, duration: 0.14, ease: "back.out(2.2)" }, g.start);
    } else if (C.animation === "reveal") {
      tl.set(grp, { opacity: 1 }, g.start);
      spans.forEach(function (span, k) {
        tl.fromTo(span, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.1, ease: "power2.out" }, g.words[k].s);
      });
    } else {
      tl.fromTo(grp, { opacity: 0 }, { opacity: 1, duration: 0.12, ease: "power1.out" }, g.start);
    }
    spans.forEach(function (span, k) {
      var w = g.words[k];
      var txt = span.querySelector(".txt"), hl = span.querySelector(".hl"), bg = span.querySelector(".bg");
      var S = C.active_scale;
      if (C.inactive_opacity < 1) tl.to(txt, { opacity: 1, duration: 0.05 }, w.s);
      tl.to(hl, { opacity: 1, duration: 0.03 }, w.s);
      if (w.k && E.animation === "pop") {
        tl.fromTo(span, { scale: 1 }, { scale: Math.max(S, 1) * 1.12, duration: 0.09, ease: "power2.out" }, w.s);
        tl.to(span, { scale: S, duration: 0.16, ease: "power2.inOut" }, w.s + 0.09);
      } else if (S !== 1) {
        tl.fromTo(span, { scale: 1 }, { scale: S, duration: 0.08, ease: "power2.out" }, w.s);
      }
      if (bg) tl.fromTo(bg, { opacity: 0, scaleX: 0.6 }, { opacity: 1, scaleX: 1, duration: 0.08, ease: "power2.out" }, w.s);
      if (w.e < g.end - 0.01) {
        tl.to(hl, { opacity: 0, duration: 0.03 }, w.e);
        if (S !== 1) tl.to(span, { scale: 1, duration: 0.1, ease: "power2.out" }, w.e);
        if (bg) tl.to(bg, { opacity: 0, duration: 0.06 }, w.e);
      }
    });
    if (g.fade_out) tl.to(grp, { opacity: 0, duration: 0.1, ease: "power2.in" }, g.end - 0.1);
    tl.set(grp, { opacity: 0, visibility: "hidden" }, g.end);
  });

  // ---- Bullet-Karten
  var bRoot = document.getElementById("bullets");
  DATA.bullets.forEach(function (b, bi) {
    var slot = el("div", "b-slot");
    slot.style.top = b.top + "px";
    var card = el("div", "b-card look-" + B.look);
    card.id = "bc-" + bi;
    card.style.fontSize = b.size + "px";
    var num = null;
    if (b.number != null) { num = el("div", "b-num", String(b.number)); card.appendChild(num); }
    var tx = el("div", "b-text");
    var lines = b.lines.map(function (line) { var s = el("span", "b-line", line); tx.appendChild(s); return s; });
    card.appendChild(tx);
    slot.appendChild(card);
    bRoot.appendChild(slot);

    var t0 = b.start, t1 = b.end;
    tl.set(card, { visibility: "visible" }, t0);
    if (B.animation === "pop") {
      tl.fromTo(card, { opacity: 0, scale: 0.85 }, { opacity: 1, scale: 1, duration: 0.4, ease: "back.out(1.8)",
                                                     immediateRender: false }, t0);
    } else if (B.animation === "fade") {
      tl.fromTo(card, { opacity: 0 }, { opacity: 1, duration: 0.4, ease: "power2.out", immediateRender: false }, t0);
    } else {
      tl.fromTo(card, { opacity: 0, y: -36 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out",
                                                immediateRender: false }, t0);
    }
    if (num) tl.fromTo(num, { scale: 0 }, { scale: 1, duration: 0.3, ease: "back.out(2.5)", immediateRender: false }, t0 + 0.12);
    lines.forEach(function (s, k) {
      tl.fromTo(s, { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out", immediateRender: false },
                t0 + 0.1 + k * 0.08);
    });
    tl.fromTo(card, { opacity: 1 }, { opacity: 0, duration: 0.35, ease: "power2.in", immediateRender: false }, t1 - 0.35);
    tl.set(card, { opacity: 0, visibility: "hidden" }, t1);
  });
  // ---- Hook-Titel (ab Sekunde 0): Titel, darunter optional ein Untertitel
  if (DATA.hook) {
    var hk = DATA.hook, HA = DATA.hookStyle.animation;
    var hSlot = el("div", "h-slot");
    hSlot.style.top = hk.top + "px";
    var block = el("div", "h-block look-" + DATA.hookStyle.look);
    block.style.fontSize = hk.size + "px";
    var addLines = function (lines, cls, size) {
      return lines.map(function (ln, k) {
        var line = el("div", "h-line " + cls);
        if (size) line.style.fontSize = size + "px";
        ln.forEach(function (w, i) {
          if (i) line.appendChild(document.createTextNode(" "));
          line.appendChild(el("span", w.a ? "h-w acc" : "h-w", w.t));
        });
        block.appendChild(line);
        return line;
      });
    };
    var tLines = addLines(hk.title, "h-title");
    var sLines = addLines(hk.sub, "h-sub", hk.sub_size);
    if (sLines.length && tLines.length) sLines[0].style.marginTop = hk.gap + "px";
    hSlot.appendChild(block);
    document.getElementById("hook").appendChild(hSlot);

    var h0 = hk.start, tSub = h0 + 0.3;
    tl.set(block, { visibility: "visible" }, h0);
    if (HA === "none") {
      tl.set(block, { opacity: 1 }, h0);
      sLines.forEach(function (s) { tl.set(s, { opacity: 1 }, h0); });
      tSub = null;
    } else if (HA === "words") {
      tl.set(block, { opacity: 1 }, h0);
      var hw = block.querySelectorAll(".h-title .h-w");
      for (var i = 0; i < hw.length; i++) {
        tl.fromTo(hw[i], { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.2, ease: "power2.out" }, h0 + 0.04 + i * 0.1);
      }
      tSub = h0 + 0.1 + hw.length * 0.1;
    } else if (HA === "slide") {
      tl.fromTo(block, { opacity: 0, y: -50 }, { opacity: 1, y: 0, duration: 0.45, ease: "power3.out", immediateRender: false }, h0);
    } else if (HA === "fade") {
      tl.fromTo(block, { opacity: 0 }, { opacity: 1, duration: 0.4, ease: "power1.out", immediateRender: false }, h0);
    } else {
      tl.fromTo(block, { opacity: 0, scale: 0.8 }, { opacity: 1, scale: 1, duration: 0.42, ease: "back.out(1.8)",
                                                     immediateRender: false }, h0);
    }
    if (tSub != null) sLines.forEach(function (s, k) {
      tl.fromTo(s, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out", immediateRender: false },
                tSub + k * 0.08);
    });
    tl.fromTo(block, { opacity: 1 }, { opacity: 0, duration: 0.3, ease: "power2.in", immediateRender: false }, hk.end - 0.3);
    tl.set(block, { opacity: 0, visibility: "hidden" }, hk.end);
  }

  // Untertitel sind weg, bevor die Karte kommt, und kehren erst zurück, wenn sie verschwunden ist (kein Überblenden)
  DATA.hides.forEach(function (h) {
    tl.fromTo(capRoot, { opacity: 1 }, { opacity: 0, duration: 0.15, immediateRender: false }, Math.max(0, h[0] - 0.15));
    tl.fromTo(capRoot, { opacity: 0 }, { opacity: 1, duration: 0.15, immediateRender: false }, h[1]);
  });

  tl.seek(0);
  window.__timelines = window.__timelines || {};
  window.__timelines["main"] = tl;
})();
</script>
__PREVIEW__
</body>
</html>
"""

# Nur im Design Board: Timeline folgt dem abspielenden Video. Beim Rendern steuert HyperFrames selbst.
STILL_JS = """<script>
(function () {  // Standbild (Stil-Karten): Poster zeigt das Bild, die Timeline steht an der Stelle
  var t0 = parseFloat(new URLSearchParams(location.search).get("still") || "0");
  window.__timelines.main.seek(t0);
})();
</script>"""

# Board-Vorschau: dieselbe HyperFrames-Laufzeit wie beim Rendern spielt Video, Ton, B-Roll und Farbkorrektur ab.
# Das Board steuert sie über window.__player (play, pause, seek, getTime, getDuration, isPlaying).
PREVIEW_JS = """<script src="assets/hf-runtime.js"></script>
<script>
(function () {
  var t0 = parseFloat(new URLSearchParams(location.search).get("t") || "0");
  (function start() {
    if (!window.__player) return setTimeout(start, 30);
    if (t0 > 0) window.__player.seek(t0);
  })();
})();
</script>"""


def media_html(plan: dict, mode: str, still: float | None, grading: str = "") -> tuple[str, str]:
    """B-Roll- und Audio-Clips als feste HTML-Elemente (HyperFrames findet Medien nur im Markup).
    Liefert (Vollbild-B-Roll für die Videokarte, alles andere)."""
    inner, out = [], []
    for i, b in enumerate(plan["brolls"]):
        if still is not None:
            src = f'poster="assets/{b["thumb"]}" preload="none"' if b.get("thumb") else 'preload="none"'
        else:
            src = f'src="assets/{b["file"]}" preload="{"none" if mode == "preview" else "auto"}"'
        (inner if b["mode"] == "full" else out).append(
            f'  <div class="br-wrap br-{b["mode"]}" id="bw-{i}"><video id="br-{i}" class="clip broll" {src} '
            f'data-start="{b["start"]}" data-duration="{round(b["end"] - b["start"], 3)}" '
            f'data-media-start="{b["media_start"]}" data-track-index="2" style="object-position: {b["pos"]}" '
            f'muted playsinline{grading}></video></div>')
        if b.get("top") is not None:  # Karte: Höhe je Einblendung (weicht dem Gesicht aus)
            out[-1] = out[-1].replace('class="br-wrap br-card"', f'class="br-wrap br-card" style="top: {b["top"]}px"', 1)
    if still is not None:  # Standbilder brauchen keinen Ton
        return "\n".join(inner), "\n".join(out)
    for i, m in enumerate(plan["music"]):
        out.append(f'  <audio id="music-{i}" class="clip" src="assets/{m["file"]}" data-start="{m["start"]}" '
                   f'data-duration="{m["dur"]}" data-media-start="{m["media_start"]}" data-track-index="5" '
                   f'data-volume="{m["volume"]}" data-fade-in="{m["fade_in"]}" data-fade-out="{m["fade_out"]}" '
                   f'preload="auto"></audio>')
    lanes: list[float] = []  # Effekte auf möglichst wenige Spuren (nur bei Überlappung eine neue)
    for i, x in enumerate(plan["sfx"]):
        lane = next((k for k, end in enumerate(lanes) if end <= x["start"]), None)
        if lane is None:
            lanes.append(0.0)
            lane = len(lanes) - 1
        lanes[lane] = x["start"] + x["dur"]
        out.append(f'  <audio id="sfx-{i}" class="clip" src="assets/{x["file"]}" data-start="{x["start"]}" '
                   f'data-duration="{x["dur"]}" data-track-index="{6 + lane}" data-volume="{x["volume"]}" '
                   f'preload="auto"></audio>')
    return "\n".join(inner), "\n".join(out)


def _font_face(name: str, font: dict) -> str:
    rng = "100 900" if font.get("variable") else font["weight"]
    return (f'  @font-face {{ font-family: "{name}"; src: url("assets/{font["file"]}"); '
            f'font-weight: {rng}; font-display: block; }}')


CUTOUT_HTML = """  <div id="cutout-layer"><div id="frame2"><div id="cam2"><div id="jc2">
    <video id="cutout" class="clip" src="assets/cutout.webm" data-start="0" data-duration="{dur}"
           data-track-index="1" muted preload="auto" playsinline{grade}></video>
  </div></div></div></div>"""


def build_html(edit: dict, style: dict, mode: str = "render", still: float | None = None,
               highlights: list[dict] | None = None, hook: dict | None = None, cutout=None) -> str:
    """mode: "render" (HyperFrames) oder "preview" (Board). still=Sekunde -> Standbild statt Video (Stil-Karten).
    highlights: Einträge aus highlights.json (Wort-Indizes), hook: deren Hook-Titel."""
    cap, E, B, Z, R = style["caption"], style["emphasis"], style["bullet"], style["zoom"], style["broll"]
    G, H = style["grade"], style["hook"]
    fonts = style["fonts"]
    plan = plan_highlights(edit, style, highlights, hook)
    measure = Measure(fonts["cap"], cap, fonts["kw"], E["scale"])
    groups = make_groups(edit["words"], cap, edit["duration"], measure, plan["keywords"],
                         solo=E["mode"] == "solo", solo_scale=E["solo_scale"])
    cx, maxw = caption_box(cap)
    fx = bausteine.effect(cap.get("effect"))
    if fx:  # Effekte dürfen das Gesicht meiden: Kinnhöhe (px) zu Beginn jeder Gruppe
        geom = plan["frame"]
        for g in groups:
            if cutout is not None and "cutout" in fx.get("needs", []):  # Hintergrund-Anteil je Zeile beim 1. Schlüsselwort
                kw = next((w for w in g["words"] if w.get("k")), None)
                if kw:
                    g["bg"] = cutout.bg_rows(kw["s"])
            face = segment_at(edit, g["start"]).get("face") or {}
            if face.get("h"):
                v = face["y"] + face["h"] / 2
                g["chin"] = round(video_y(geom, v) if geom and geom["y"] > 0 else v * OUT_H)
    # Untertitel, die über einer B-Roll-Karte liegen, bekommen solange eine dunkle Kontur (lesbar auf dem Bild)
    card_h = OUT_W * R["card_width"] * 9 / 16
    cards = [b for b in plan["brolls"] if b.get("top") is not None]
    for g in groups:
        y = cap["y"] * OUT_H
        if any(g["start"] < b["end"] and g["end"] > b["start"]
               and b["top"] - g["size"] < y < b["top"] + card_h + g["size"] for b in cards):
            g["card"] = 1
    data = {"caption": cap, "emphasis": E, "bullet": B, "zoom": Z, "broll": R, "groups": groups,
            "bullets": plan["bullets"], "zooms": plan["zooms"], "jumps": plan["jumps"], "hides": plan["hides"],
            "brolls": [{"start": b["start"], "end": b["end"], "mode": b["mode"]} for b in plan["brolls"]],
            "box": {"cx": round(cx), "y": round(cap["y"] * OUT_H)},
            "hook": plan["hook"], "hookStyle": {"look": H["look"], "animation": H["animation"]},
            "anims": [{k: a[k] for k in ("id", "template", "start", "end", "mode", "cy", "x", "y", "v", "ph")} for a in plan["anims"]],
            "fxParams": (fx or {}).get("params", {})}
    faces = "\n".join(_font_face(n, fonts[k]) for n, k in (("CapFont", "cap"), ("KwFont", "kw"), ("BulletFont", "bullet"),
                                                           ("HookFont", "hook"), ("HookSubFont", "hook_sub")))
    used_anims = {a["template"]: animationen.template(a["template"]) for a in plan["anims"]}
    for tid, t in used_anims.items():
        faces += "\n" + _font_face(f"Anim-{tid}", font_by_id(t["font"]))
    fg = plan["frame"]
    bg_img = background_image(style)
    media_frame, media_rest = media_html(plan, mode, still, grade.attr(G) if G["broll"] else "")
    repl = {
        "__FONT_FACES__": faces,
        "__W__": OUT_W, "__H__": OUT_H, "__FPS__": OUT_FPS, "__DUR__": edit["duration"],
        "__WEIGHT__": fonts["cap"]["weight"], "__MAXW__": round(maxw), "__LH__": cap["line_height"],
        "__LS__": cap["letter_spacing"], "__GAP__": cap.get("word_gap", 0.30), "__COLOR__": cap["color"], "__ACTIVE_COLOR__": cap["active_color"],
        "__ACTIVE_BG__": cap.get("active_bg") or "transparent", "__INACTIVE__": cap.get("inactive_opacity", 1),
        "__SHADOW__": cap.get("shadow") or "none", "__STROKE__": cap.get("stroke_width", 0),
        "__STROKE_COLOR__": cap.get("stroke_color", "#000"),
        "__CARD_STROKE__": max(cap.get("stroke_width", 0), round(cap["size"] * 0.11)),
        "__KW_WEIGHT__": fonts["kw"]["weight"], "__KW_SCALE__": E["scale"], "__KW_COLOR__": E["color"],
        "__KW_BG__": E.get("bg") or "transparent",
        "__B_WEIGHT__": fonts["bullet"]["weight"], "__B_BG__": B["bg"] or "transparent", "__B_ACCENT__": B["accent"],
        # Schrift muss sich von ihrer Fläche abheben (Karte, Textmarker, Nummernkreis)
        "__B_COLOR__": readable(B["color"], {"box": B["bg"], "marker": B["accent"]}.get(B["look"])),
        "__B_ACCENT_TEXT__": readable(B["accent_text"], B["accent"]),
        "__B_NUM_MARKER__": readable(B["color"], B["bg"]),
        "__HOOK_COLOR__": readable(H["color"], H["bg"] if H["look"] != "plain" else None),
        "__HOOK_SUB_COLOR__": readable(H["sub_color"], H["bg"] if H["look"] != "plain" else None),
        "__HOOK_BG__": H["bg"] or "transparent",
        "__HOOK_ACCENT__": hook_accent(H, cap, E),
        "__HOOK_WEIGHT__": fonts["hook"]["weight"], "__HOOK_SUB_WEIGHT__": fonts["hook_sub"]["weight"],
        "__PREVIEW__": (STILL_JS if still is not None else PREVIEW_JS) if mode == "preview" else "",
        "__MEDIA_FRAME__": media_frame, "__MEDIA__": media_rest,
        "__FBG__": style["frame"]["bg"] if style["frame"]["enabled"] else "#000",
        "__FBG_IMG__": (f'  <img id="frame-bg" src="assets/{bg_img["file"]}" alt="">\n' if bg_img else ""),
        "__FX__": fg["x"], "__FY__": fg["y"], "__FW__": fg["w"], "__FH__": fg["h"], "__FR__": fg["r"],
        "__CX__": fg["cx"], "__CY__": fg["cy"], "__CW__": fg["cw"], "__CH__": fg["ch"],
        "__GRADE__": grade.attr(G),
        "__BR_W__": round(OUT_W * R["card_width"]), "__BR_H__": round(OUT_W * R["card_width"] * 9 / 16),
        "__BR_X__": round(OUT_W * (1 - R["card_width"]) / 2), "__BR_Y__": round(R["card_y"] * OUT_H),
        "__DATA__": json.dumps(data, ensure_ascii=False),
        # freigestellte Person über der Ebene #behind (Effekte „hinter der Person“); nur wenn vorhanden und gebraucht
        "__CUTOUT__": CUTOUT_HTML.format(dur=edit["duration"], grade=grade.attr(G))
                      if cutout and fx and "cutout" in fx.get("needs", []) and still is None else "",
        "__FX_CSS__": f"  /* Effekt {fx['id']} */ {fx.get('css', '')}" if fx else "",
        "__FX_JS__": bausteine.effect_script(fx) if fx else "",
        "__ANIM_JS__": "\n".join(animationen.script(t) for t in used_anims.values()),
        "__ANIM_CSS__": "\n".join(f"  /* Animation {tid} */ {t.get('css', '')}" for tid, t in used_anims.items()),
    }
    html = HTML
    for k, v in repl.items():
        html = html.replace(k, str(v))
    if still is not None:  # kein Video-Stream je Karte: Browser erlauben nur ~6 Verbindungen pro Server
        html = html.replace('src="assets/base.mp4"', f'poster="frame.jpg?t={still:.2f}" preload="none"', 1)
    return html


def background_image(style: dict) -> dict | None:
    """Hintergrundbild hinter der Videokarte (nur mit Bildrahmen)."""
    F = style["frame"]
    return media.find("background", F.get("bg_image")) if F["enabled"] else None


def _link_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def ensure_voice_level(proj: Project, edit: dict) -> float:
    """Pegel der Stimme im Basisvideo (Bezug für Effekte und Musik); wird im Bearbeitungsplan gemerkt."""
    mtime = round(proj.base_video.stat().st_mtime, 1)
    if edit.get("voice_level") is None or edit.get("voice_level_of") != mtime:
        level = media.voice_level(proj.base_video)
        if not edit.get("words"):  # niemand spricht: Musik und Effekte dürfen nach vorn, statt unter einer Stimme zu liegen
            level = max(level, min(max(level, -24.0) + 10, -10.0))
        edit["voice_level"] = round(level, 2)
        edit["voice_level_of"] = mtime
    return edit["voice_level"]


def compose(proj: Project, style_id: str | None = None, progress=None) -> Path:
    """Schreibt das HyperFrames-Projekt nach projects/<name>/hf/ (für den Render)."""
    edit = read_json(proj.edit)
    design = edit.get("design") or {"style": edit.get("style", "default")}
    if style_id:
        design = {"style": style_id}  # neue Vorlage von der Kommandozeile: Overrides zurücksetzen
    style = resolve_design(design)
    data = hl.load(proj)
    items, hook = data["items"], data.get("hook")
    ensure_voice_level(proj, edit)

    hf = proj.hf_dir
    (hf / "assets").mkdir(parents=True, exist_ok=True)
    # Cinematic Effects: bearbeitetes Basisvideo (wird bei Bedarf jetzt gerechnet), Filter liegen darüber
    act = cinema.active(style["cinema"])
    if act and not cinema.ready_video(proj, style["cinema"]):
        print(f"  Cinematic Effects berechnen ({', '.join(cinema.NAMES[i] for i in act)}) …", flush=True)
    if progress is None and act:  # Kommandozeile: alle 10 % eine Zeile
        step = {"next": 0.1}

        def progress(frac, msg):
            if frac >= step["next"]:
                print(f"    {round(frac * 100)} % – {msg}", flush=True)
                step["next"] = frac + 0.1
    base_src = cinema.bake(proj, style["cinema"], progress=progress)
    _link_or_copy(base_src, hf / "assets" / "base.mp4")
    shutil.copy2(GSAP_LOCAL, hf / "assets" / "gsap.min.js")
    anim_fonts = [font_by_id(t["font"]) for t in (animationen.template(it.get("template")) for it in items
                                                   if it["type"] == "animation") if t]
    for font in {f["file"]: f for f in [*style["fonts"].values(), *anim_fonts]}.values():
        font_dst = hf / "assets" / font["file"]
        font_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ASSETS / font["file"], font_dst)

    plan = plan_highlights(edit, style, items, hook)
    used = {b["file"] for b in plan["brolls"]} | {x["file"] for x in plan["sfx"]} | {m["file"] for m in plan["music"]}
    lut = media.find("lut", style["grade"].get("lut"))
    if lut:
        used.add(lut["file"])
    bg_img = background_image(style)
    if bg_img:
        used.add(bg_img["file"])
    for rel in used:
        _link_or_copy(ASSETS / rel, hf / "assets" / rel)
    for folder in set(media.FOLDER.values()):  # nicht mehr verwendete Medien aus früheren Fassungen entfernen
        for old in (hf / "assets" / folder).glob("*") if (hf / "assets" / folder).is_dir() else ():
            if old.is_file() and old.relative_to(hf / "assets").as_posix() not in used:
                old.unlink()
    fx = bausteine.effect(style["caption"].get("effect"))
    use_cut = bool(fx and "cutout" in fx.get("needs", []) and cutout.ready(proj))
    masks = cutout.Masks(proj) if use_cut else None
    if use_cut:
        _link_or_copy(cutout.path(proj), hf / "assets" / "cutout.webm")
    elif (hf / "assets" / "cutout.webm").exists():
        (hf / "assets" / "cutout.webm").unlink()
    if fx and "cutout" in fx.get("needs", []) and not use_cut:
        print(f"  Hinweis: Effekt '{fx['name']}' wirkt erst mit freigestellter Person: python -m pipeline freistellen {proj.name}")
    (hf / "index.html").write_text(build_html(edit, style, "render", highlights=items, hook=hook, cutout=masks),
                                   encoding="utf-8")
    write_json(hf / "meta.json", {"id": proj.name, "name": proj.name})
    write_json(hf / "hyperframes.json", {"paths": {"assets": "assets"}, "media": {"autoProxy": True}})
    edit["design"] = design
    edit.pop("style", None)
    write_json(proj.edit, edit)
    kinds = {}
    for it in items:
        kinds[it["type"]] = kinds.get(it["type"], 0) + 1
    hk = plan["hook"]
    if hk:
        hook_txt = f"Hook bis {hk['end']:.1f} s ({len(hk['title'])}+{len(hk['sub'])} Zeilen)"
    else:
        hook_txt = "Hook: " + ("in der Gestaltung ausgeschaltet" if hook and not style["hook"]["enabled"] else "keiner")
    broll_txt = (f"{len(plan['brolls'])}/{kinds.get('broll', 0)} B-Rolls mit Clip" if style["broll"]["enabled"]
                 else f"B-Roll in der Gestaltung ausgeschaltet ({kinds.get('broll', 0)} Stellen werden nicht gezeigt)")
    print(f"  Komposition mit Stil '{style['name']}' und Schrift '{style['font']['family']}'"
          f" – {hook_txt}, {kinds.get('bullet', 0)} Bullet Points, {kinds.get('keyword', 0)} Schlüsselwörter,"
          f" {kinds.get('zoom', 0)} Zooms, {broll_txt}, {len(plan['anims'])}/{kinds.get('animation', 0)} Animationen,"
          f" {len(plan['sfx'])} Effekte, Musik: {'ja' if plan['music'] else 'nein'},"
          f" Filter: {grade.LOOK_BY_ID.get(style['grade']['look'], {}).get('name', '–')},"
          f" Cinematic Effects: {', '.join(f'{cinema.NAMES[i]} {round(v * 100)} %' for i, v in act.items()) or 'keine'}")
    return hf / "index.html"
