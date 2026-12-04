"""Gestaltung eines Projekts ändern – gemeinsam für Board und Kommandozeile.

edit.json → "design": {"style": <Vorlage>, "font": <Schrift-ID oder null>, <Bereich>: {nur geänderte Werte}}
Bereiche: caption, emphasis, bullet, zoom, broll, hook, frame, sound, grade, cinema (siehe compose.SECTIONS).
"""
from __future__ import annotations

from . import bausteine, cinema, compose, grade, media
from .common import STYLES, Project, read_json, write_json


class DesignError(ValueError):
    """Ungültige Eingabe (unbekannte Vorlage, Schrift, Look, …)."""


def _check_font(font_id: str) -> None:
    if not any(f["id"] == font_id for f in compose.list_fonts()):
        raise DesignError(f"Unbekannte Schrift: {font_id}")


def clean_grade(patch: dict) -> dict:
    """Filter-Einstellungen prüfen und auf gültige Bereiche begrenzen."""
    out = {}
    for k, v in patch.items():
        if k == "look":
            if v not in grade.LOOK_BY_ID:
                raise DesignError(f"Unbekannter Look: {v}")
            out[k] = v
        elif k == "lut":
            if v and not media.find("lut", v):
                raise DesignError("LUT nicht in der Bibliothek")
            out[k] = v or None
        elif k == "auto":
            out[k] = None if not v else {a: max(-0.5, min(0.5, float(b))) for a, b in v.items() if a in grade.ADJUST_KEYS}
        elif k == "broll":
            out[k] = bool(v)
        elif k == "intensity" and v is None:
            out[k] = None
        else:
            lo = 0.0 if k in ("intensity", "vignette", "grain", "lut_intensity") else -1.0
            out[k] = round(max(lo, min(1.0, float(v))), 3)
    return out


def update(proj: Project, body: dict, strict: bool = False) -> dict:
    """{style} wählt eine Vorlage (setzt Anpassungen zurück, Ton und Filter bleiben), {font} eine Schrift
    (null = Schrift der Vorlage), {<bereich>: {...}} einzelne Werte, {reset_<bereich>: true} verwirft die
    Anpassungen eines Bereichs. strict: unbekannte Einstellungen melden statt still übergehen.
    Gibt das neue design zurück."""
    edit = read_json(proj.edit)
    design = edit.get("design") or {"style": edit.pop("style", "default")}
    if "style" in body:
        if not (STYLES / f"{body['style']}.json").exists():
            raise DesignError(f"Unbekannte Vorlage: {body['style']}")
        design = {"style": body["style"], **{k: design[k] for k in compose.KEEP_ON_STYLE_CHANGE if k in design}}
    if "font" in body:
        if body["font"]:
            _check_font(body["font"])
        design["font"] = body["font"]
    for section, defaults in compose.SECTIONS.items():
        if body.get(f"reset_{section}"):
            design.pop(section, None)
        if isinstance(body.get(section), dict):
            unknown = [k for k in body[section] if k not in defaults]
            if unknown and strict:
                raise DesignError(f"Unbekannte Einstellung in {section}: {', '.join(unknown)} "
                                  f"(möglich: {', '.join(defaults)})")
            patch = {k: v for k, v in body[section].items() if k in defaults}
            for key in ("font", "sub_font"):  # Schrift-IDs prüfen (Schlüsselwörter, Karten, Hook)
                if patch.get(key):
                    _check_font(patch[key])
            if section == "caption" and patch.get("effect"):
                fx = bausteine.effect(patch["effect"])
                if not fx or fx.get("kind") != "caption":
                    raise DesignError(f"Unbekannter Untertitel-Effekt: {patch['effect']} "
                                      f"(möglich: {', '.join(e['id'] for e in bausteine.effects('caption'))})")
                # Look des Bausteins übernehmen; ausdrücklich mitgeschickte Werte gehen vor
                pre = fx.get("preset") or {}
                patch = {**pre.get("caption", {}), **patch}
                if pre.get("font") and "font" not in body:
                    _check_font(pre["font"])
                    design["font"] = pre["font"]
                for other, vals in pre.items():  # z. B. Schlüsselwort-Schrift und -Größe
                    if other in compose.SECTIONS and other != "caption" and other not in body:
                        for key in ("font", "sub_font"):
                            if vals.get(key):
                                _check_font(vals[key])
                        design.setdefault(other, {}).update(
                            {k: v for k, v in vals.items() if k in compose.SECTIONS[other]})
            elif section == "caption" and "effect" in patch:
                patch["effect"] = None
            if section == "frame" and "bg_image" in patch:
                if patch["bg_image"] and not media.find("background", patch["bg_image"]):
                    raise DesignError("Hintergrundbild nicht in der Bibliothek")
                patch["bg_image"] = patch["bg_image"] or None
            if section == "grade":
                patch = clean_grade(patch)
                if "look" in patch and "intensity" not in patch:
                    patch["intensity"] = None  # neuer Look: dessen empfohlene Stärke
            if section == "cinema":
                patch = cinema.clean(patch)
            if section == "sound":
                if patch.get("music") and not media.find("music", patch["music"]):
                    raise DesignError("Musikstück nicht in der Bibliothek")
                for key in [k for k in patch if k.startswith("sfx_") and k != "sfx_level"]:
                    if patch[key] not in media.SFX_GROUPS and patch[key] != "none":
                        raise DesignError(f"Unbekannte Effekt-Gruppe: {patch[key]}")
            design.setdefault(section, {}).update(patch)
            if section == "grade" and design["grade"].get("intensity", 0) is None:
                design["grade"].pop("intensity")  # None = Empfehlung des Looks, nicht als Anpassung führen
    edit["design"] = design
    write_json(proj.edit, edit)
    return design


def describe(design: dict) -> list[str]:
    """Kurzbeschreibung für die Kommandozeile: Vorlage, Schrift und alle eigenen Anpassungen."""
    style = compose.resolve_design(design)
    out = [f"Vorlage: {style['name']} ({design.get('style') or 'default'})",
           f"Schrift: {style['font']['family']} {style['font']['weight']}"
           + (" (eigene Wahl)" if design.get("font") else " (aus der Vorlage)")]
    look = grade.LOOK_BY_ID.get(style["grade"]["look"], {}).get("name", style["grade"]["look"])
    out.append(f"Filter: {look}" + (f", Auto-Korrektur {style['grade']['auto']}" if style["grade"].get("auto") else ""))
    fx = bausteine.effect(style["caption"].get("effect"))
    if fx:
        out.append(f"Untertitel-Effekt: {fx['name']} ({fx['id']})")
    out.append(f"Rahmen: {'Video als Karte' if style['frame']['enabled'] else 'Vollbild'}")
    snd = style["sound"]
    out.append(f"Ton: Musik {snd['music'] or 'keine'} ({snd['music_level']} dB), Effekte {snd['sfx_level']} dB")
    for section in compose.SECTIONS:
        own = design.get(section)
        if own:
            out.append(f"  eigene Werte {section}: " + ", ".join(f"{k}={v}" for k, v in own.items()))
    return out
