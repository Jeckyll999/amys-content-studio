"""Hervorhebungen: Bullet Points (Textkarten), Schlüsselwörter (in den Untertiteln) und Zooms (Punch-ins).

Gespeichert in projects/<name>/highlights.json, bezogen auf Wort-Indizes des Transkripts
(dadurch bleiben sie gültig, wenn der Schnitt sich ändert):

  {"source": "auto" | "claude" | "manual",
   "items": [
     {"id": "b1", "type": "bullet",  "from": 12, "to": 18, "text": "Mehr Reichweite durch Hooks", "number": 1},
     {"id": "k1", "type": "keyword", "from": 30, "to": 30},
     {"id": "z1", "type": "zoom",    "from": 41, "to": 46, "mode": "punch"},   # mode: punch | push
     {"id": "r1", "type": "broll",   "from": 50, "to": 55, "query": "Kaffee Büro", "lang": "de",
      "media": "pixabay-123456", "mode": "full"},                                # mode: full | card
     {"id": "a1", "type": "animation", "from": 60, "to": 62, "template": "hashtag-pille", "text": "hallo Amy?",
      "mode": "full", "length": null, "vars": {}}                               # siehe animationen.py
   ]}

Statt Wörtern geht auch eine Stelle nach Zeit (Sekunden im Rohvideo), z. B. ohne gesprochenen Text:
     {"id": "r2", "type": "broll", "at": 3.2, "until": 6.0, "query": "…"}       # nicht für keyword

Wer sie erzeugt:
  * auto_suggest(): einfache Regeln (Aufzählungen, Zahlen, Signalwörter) – läuft ohne KI im Board
  * Claude im Skill: liest transcript.txt und schreibt highlights.json mit "source": "claude"
  * Board: manuelles Hinzufügen/Löschen/Umbenennen
"""
from __future__ import annotations

import re

from .common import Project, read_json, write_json
from .transcribe import norm

NUM_WORDS = {
    "eins": 1, "eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7,
    "acht": 8, "neun": 9, "zehn": 10,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
ORDINALS = {
    "erstens": 1, "zweitens": 2, "drittens": 3, "viertens": 4, "fünftens": 5,
    "firstly": 1, "secondly": 2, "thirdly": 3,
}
ORDINAL_ADJ = {
    "erste": 1, "erster": 1, "ersten": 1, "zweite": 2, "zweiter": 2, "zweiten": 2, "dritte": 3, "dritter": 3,
    "dritten": 3, "vierte": 4, "vierter": 4, "fünfte": 5, "fünfter": 5, "letzte": 0, "letzter": 0, "letzten": 0,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": 0, "final": 0,
}
LIST_NOUNS = {
    "tipp", "tip", "tipps", "punkt", "schritt", "fehler", "grund", "regel", "trick", "geheimnis", "faktor",
    "step", "point", "mistake", "reason", "rule", "secret", "lesson", "lektion", "frage", "question", "idee", "idea",
}
SIGNAL_WORDS = {
    # deutsch
    "nie", "niemals", "immer", "wichtig", "wichtigste", "wichtigsten", "größte", "größten", "beste", "besten",
    "kostenlos", "gratis", "geheimnis", "fehler", "sofort", "garantiert", "doppelt", "verdoppelt", "halbiert",
    "unglaublich", "extrem", "riesig", "einfach", "schnell", "geld", "umsatz", "erfolg", "erfolgreich", "problem",
    "lösung", "prozent", "euro", "millionen", "tausend",
    # englisch
    "never", "always", "important", "biggest", "best", "free", "secret", "mistake", "instantly", "guaranteed",
    "double", "doubled", "incredible", "huge", "simple", "fast", "money", "revenue", "success", "successful",
    "problem", "solution", "percent", "million", "thousand",
}
STOP = {
    "und", "oder", "aber", "dass", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "ich",
    "du", "wir", "ihr", "sie", "es", "er", "ist", "sind", "war", "hat", "haben", "nicht", "auch", "noch", "schon",
    "the", "and", "or", "but", "that", "this", "with", "you", "your", "are", "was", "have", "has", "not", "for",
}


def load(proj: Project) -> dict:
    return read_json(proj.path("highlights.json"), {"source": "none", "items": []})


TYPES = ("bullet", "keyword", "zoom", "broll", "animation")
PREFIX = {"bullet": "b", "keyword": "k", "zoom": "z", "broll": "r", "animation": "a"}


def save(proj: Project, data: dict) -> None:
    """Liste speichern. Der Hook-Titel bleibt erhalten, wenn data keinen eigenen mitbringt (None = löschen)."""
    if "hook" not in data:
        data["hook"] = load(proj).get("hook")
    if not data.get("hook"):
        data.pop("hook", None)
    used = {it["id"] for it in data["items"] if it.get("id")}
    for it in data["items"]:
        if not it.get("id"):
            n = 1
            pre = PREFIX[it["type"]]
            while f"{pre}{n}" in used:
                n += 1
            it["id"] = f"{pre}{n}"
            used.add(it["id"])
    data["items"].sort(key=lambda it: (it.get("from", 10**6), it.get("at", 0), TYPES.index(it["type"])))
    write_json(proj.path("highlights.json"), data)


def _length(ln) -> float | None:
    """Sekunden (0,5–30) oder None = automatisch."""
    try:
        return round(min(max(float(ln), 0.5), 30.0), 2) if ln not in (None, "", "auto") else None
    except (TypeError, ValueError):
        return None


def clean_items(items: list, n_words: int) -> list[dict]:
    """Eingaben aus dem Board prüfen: nur bekannte Typen und Felder, Wortbereich gültig."""
    out = []
    for it in items:
        if not isinstance(it, dict) or it.get("type") not in TYPES:  # der Hook steht nicht in der Liste
            continue
        if it.get("at") is not None:  # Stelle nach Zeit statt nach Wörtern
            try:
                a, b = float(it["at"]), float(it.get("until", it["at"]))
            except (TypeError, ValueError):
                continue
            a, b = max(0.0, min(a, b)), max(a, b)
            if it["type"] == "keyword" or not a < b < 1e5:
                continue
            c = {"type": it["type"], "at": round(a, 2), "until": round(b, 2)}
        else:
            a, b = int(it.get("from", -1)), int(it.get("to", -1))
            a, b = min(a, b), max(a, b)
            if a < 0 or b >= n_words:
                continue
            c = {"type": it["type"], "from": a, "to": b}
        if it.get("id"):
            c["id"] = re.sub(r"[^a-z0-9]", "", str(it["id"]))[:12] or None
        if it["type"] == "bullet":
            c["text"] = str(it.get("text") or "").strip()[:120]
            num = it.get("number")
            c["number"] = int(num) if isinstance(num, (int, float)) or (isinstance(num, str) and num.isdigit()) else None
        if it["type"] == "zoom":
            c["mode"] = "push" if it.get("mode") == "push" else "punch"
        if it["type"] == "broll":
            c["query"] = str(it.get("query") or "").strip()[:80]
            c["lang"] = "en" if it.get("lang") == "en" else "de"
            media = str(it.get("media") or "")
            c["media"] = media if re.fullmatch(r"[a-z0-9-]{3,60}", media) else None
            c["mode"] = it.get("mode") if it.get("mode") in ("full", "card") else None  # None = Vorgabe des Stils
            # Länge der Einblendung: None = automatisch (gesprochene Stelle, Grenzen der Gestaltung),
            # "clip" = ganzer Clip, Zahl = so viele Sekunden (höchstens so lang wie der Clip)
            ln = it.get("length")
            c["length"] = "clip" if ln == "clip" else _length(ln)
        if it["type"] == "animation":
            from . import animationen
            t = animationen.template(it.get("template")) or next(iter(animationen.templates()), None)
            if not t:
                continue
            c["template"] = t["id"]
            c["text"] = str(it.get("text") or "").replace(chr(10), " ").strip()[:60]
            c["mode"] = "overlay" if it.get("mode") == "overlay" else "full"
            c["length"] = _length(it.get("length"))
            c["vars"] = animationen.clean_vars(t, it.get("vars"))
            for ax, lim in (("x", 500), ("y", 900)):  # Verschiebung in px gegenüber der automatischen Lage
                try:
                    c[ax] = int(min(max(float(it.get(ax) or 0), -lim), lim))
                except (TypeError, ValueError):
                    c[ax] = 0
        out.append(c)
    return out


# ---------------------------------------------------------------- Hook-Titel
# Großer Titel (optional mit Untertitel) direkt ab Sekunde 0. In highlights.json → "hook":
#   {"title": "3 Fehler, die dich *Kunden* kosten", "subtitle": "Nr. 2 macht fast jeder", "duration": null}
# *Wort* = Akzentfarbe, " | " = Zeilenumbruch. duration: Sekunden oder null = bis zum Ende des ersten Satzes,
# der nach der Mindestdauer endet (Grenzen: hook.min_hold / hook.max_hold der Gestaltung).

HOOK_MIN, HOOK_MAX = 2.0, 4.5


def clean_hook(h) -> dict | None:
    """Eingabe prüfen; None, wenn weder Titel noch Untertitel da sind."""
    if not isinstance(h, dict):
        return None
    title = re.sub(r"\s+", " ", str(h.get("title") or "")).strip()[:120]
    sub = re.sub(r"\s+", " ", str(h.get("subtitle") or "")).strip()[:160]
    if not title and not sub:
        return None
    dur = h.get("duration")
    try:
        dur = None if dur in (None, "", "auto") else round(min(max(float(dur), 1.0), 15.0), 2)
    except (TypeError, ValueError):
        dur = None
    return {"title": title, "subtitle": sub, "duration": dur}


def set_hook(proj: Project, hook) -> dict | None:
    """Hook setzen (None/leer = entfernen). Die übrigen Hervorhebungen bleiben unverändert."""
    data = load(proj)
    data["hook"] = clean_hook(hook)
    save(proj, data)
    return data.get("hook")


def hook_end(hook: dict, out_words: list[dict], duration: float, lo: float = HOOK_MIN, hi: float = HOOK_MAX) -> float:
    """Ende der Einblendung im geschnittenen Video (Sekunden ab 0)."""
    if hook.get("duration"):
        end = float(hook["duration"])
    else:
        end = hi
        for w in out_words:
            if w["end"] >= lo and re.search(r"[.!?…]$", w["text"]):
                end = w["end"] + 0.25
                break
        end = min(max(end, lo), hi)
    return round(max(0.8, min(end, duration - 0.2)), 3)


def _spot(it: dict, pos: dict, segments: list[dict] | None) -> tuple[float | None, float | None, list[int]]:
    """Anfang, Ende (im geschnittenen Video) und Wort-Indizes eines Eintrags; (None, None, []) = herausgeschnitten."""
    if "at" in it:
        parts = [(s["out_start"] + max(it["at"], s["src_start"]) - s["src_start"],
                  s["out_start"] + min(it["until"], s["src_end"]) - s["src_start"])
                 for s in segments or [] if min(it["until"], s["src_end"]) - max(it["at"], s["src_start"]) > 0.03]
        return (round(parts[0][0], 3), round(parts[-1][1], 3), []) if parts else (None, None, [])
    kept = [pos[k] for k in range(it["from"], it["to"] + 1) if k in pos]
    return (kept[0]["start"], kept[-1]["end"], [w["i"] for w in kept]) if kept else (None, None, [])


def describe(items: list[dict], words: list[dict], out_words: list[dict], segments: list[dict] | None = None) -> list[dict]:
    """Für die Board-Liste: gesprochener Wortlaut und Zeitpunkt im Schnitt (None = komplett herausgeschnitten)."""
    pos = {w["i"]: w for w in out_words}
    res = []
    for it in items:
        t, t_end, _ = _spot(it, pos, segments)
        span = (f"Stelle ohne Text, {it['at']:.1f}–{it['until']:.1f} s im Original".replace(".", ",") if "at" in it
                else " ".join(w["text"] for w in words[it["from"]:it["to"] + 1]))
        res.append({**it, "spoken": span, "t": t, "t_end": t_end})
    return res


def _sentence_end(words: list[dict], i: int, limit: int) -> int:
    j = i
    while j < len(words) - 1 and j - i < limit and not re.search(r"[.!?]$", words[j]["text"]):
        j += 1
    return j


def _clean(text: str) -> str:
    return re.sub(r"[.,;:!?]+$", "", text).strip()


def find_bullets(words: list[dict]) -> list[dict]:
    """Aufzählungen erkennen: „Erstens …“, „Tipp Nummer zwei: …“, „Der dritte Fehler …“, „Step one …“."""
    toks = [norm(w["text"]) for w in words]
    out, i = [], 0
    while i < len(words):
        marker_end, number = None, None
        t = toks[i]
        if t in ORDINALS:
            marker_end, number = i, ORDINALS[t]
        elif t in LIST_NOUNS and i + 1 < len(toks):
            k = i + 1
            if toks[k] in ("nummer", "number", "nr") and k + 1 < len(toks):
                k += 1
            if toks[k] in NUM_WORDS or toks[k].isdigit():
                marker_end, number = k, NUM_WORDS.get(toks[k]) or int(toks[k])
        elif t in ORDINAL_ADJ and i + 1 < len(toks) and toks[i + 1] in LIST_NOUNS:
            marker_end, number = i + 1, ORDINAL_ADJ[t] or None
        elif t in ("nummer", "number") and i + 1 < len(toks) and toks[i + 1] in NUM_WORDS:
            marker_end, number = i + 1, NUM_WORDS[toks[i + 1]]
        if marker_end is None:
            i += 1
            continue
        # Inhalt beginnt nach dem Marker; endet der Marker mit „:“ oder „.“, steht er im nächsten Satz
        start = min(marker_end + 1, len(words) - 1)
        end = _sentence_end(words, start, 12)
        # „… ist ganz einfach: Antworte …“ -> nur der Teil nach dem Doppelpunkt
        for c in range(start, end):
            if words[c]["text"].endswith(":"):
                start = c + 1
                break
        # erster Satzteil bis zum Komma, wenn er aussagekräftig ist (mind. 2 Wörter)
        clause = []
        for w in words[start:end + 1]:
            clause.append(_clean(w["text"]))
            if w["text"].endswith(",") and len(clause) >= 2:
                break
        content = [c for c in clause if c]
        text = " ".join(content[:7]) + (" …" if len(content) > 7 else "")
        if text:
            out.append({"type": "bullet", "from": i, "to": end, "text": text[:1].upper() + text[1:], "number": number})
        i = end + 1
    return out


def find_keywords(words: list[dict], min_gap: float = 2.5) -> list[dict]:
    """Zahlen und Signalwörter, höchstens eins pro Satz und mit Abstand; sonst lange Wörter in ruhigen Passagen."""
    scored = []
    for pos, w in enumerate(words):
        w = {**w, "pos": pos}  # Position in der übergebenen (gefilterten) Liste, nicht der Transkript-Index "i"
        t = norm(w["text"])
        if not t or t in STOP:
            continue
        if re.search(r"\d", t) or t in ("prozent", "percent"):
            score = 3
        elif t in SIGNAL_WORDS:
            score = 2
        elif len(t) >= 11:
            score = 1
        else:
            continue
        scored.append((score, w))
    chosen: list[dict] = []
    for score, w in sorted(scored, key=lambda x: (-x[0], x[1]["start"])):
        near = min((abs(w["start"] - c["start"]) for c in chosen), default=99)
        if near >= (min_gap if score >= 2 else 5.0):
            chosen.append(w)
    return [{"type": "keyword", "from": w["pos"], "to": w["pos"]} for w in sorted(chosen, key=lambda w: w["pos"])]


def find_zooms(words: list[dict], bullets: list[dict], keywords: list[dict], min_gap: float = 3.5) -> list[dict]:
    """Punch-in zu Beginn jeder Aufzählung (immer) und bei starken Schlüsselwörtern (nur in Lücken).
    Ein Zoom hält bis Satzende, höchstens ~3 s."""
    def clip(s: int, e: int) -> tuple[int, int]:
        while e > s and words[e]["end"] - words[s]["start"] > 3.0:
            e -= 1
        return s, e

    spans = [clip(b["from"], b["to"]) for b in bullets]
    for k in keywords:
        t = norm(words[k["from"]]["text"])
        if not (re.search(r"\d", t) or t in SIGNAL_WORDS):
            continue
        s = k["from"]
        while s > 0 and not re.search(r"[.!?,]$", words[s - 1]["text"]) and k["from"] - s < 4:
            s -= 1
        s, e = clip(s, _sentence_end(words, k["from"], 6))
        too_close = any(words[s]["start"] < words[e2]["end"] + min_gap and words[s2]["start"] < words[e]["end"] + min_gap
                        for s2, e2 in spans)
        if not too_close:
            spans.append((s, e))
    return [{"type": "zoom", "from": s, "to": e, "mode": "punch"} for s, e in sorted(spans)]


DE_HINTS = {"und", "der", "die", "das", "ich", "ist", "nicht", "mit", "ein", "eine", "zu", "auf", "du", "wir", "auch"}
EN_HINTS = {"the", "and", "to", "of", "is", "you", "that", "in", "it", "with", "for", "this", "are", "be"}
BROLL_STOP = {  # abstrakte oder Füll-Substantive, die sich schlecht bebildern lassen
    "tipp", "tipps", "punkt", "schritt", "fehler", "grund", "regel", "trick", "frage", "sache", "dinge", "ding",
    "leute", "menschen", "zeit", "jahr", "jahre", "woche", "monat", "tag", "tage", "video", "videos", "beispiel",
    "nummer", "teil", "anfang", "ende", "moment", "prozent", "euro", "art", "weise", "fall", "problem", "idee",
    "people", "thing", "things", "time", "years", "video", "example", "number", "part", "something", "anything",
    "everything", "nothing", "really", "actually", "basically", "ultimately", "because", "either", "maybe",
}


def language(words: list[dict]) -> str:
    toks = [norm(w["text"]) for w in words]
    return "de" if sum(t in DE_HINTS for t in toks) >= sum(t in EN_HINTS for t in toks) else "en"


def find_broll(words: list[dict], busy: list[tuple[float, float]], lang: str, every: float = 7.0) -> list[dict]:
    """B-Roll-Vorschläge mit Suchbegriff: im Deutschen großgeschriebene Substantive (nicht am Satzanfang),
    im Englischen lange Inhaltswörter. Etwa alle `every` s eins, nicht in den ersten/letzten 2 s (Gesicht zeigen)
    und nicht während einer Bullet-Karte. Clips wählt danach der Nutzer oder media.pick_broll()."""
    if not words:
        return []
    total = words[-1]["end"]
    cands = []
    for i, w in enumerate(words):
        raw = re.sub(r"[^\wäöüÄÖÜß-]", "", w["text"])
        t = norm(w["text"])
        if len(t) < 5 or t in STOP or t in BROLL_STOP or t in LIST_NOUNS or t in SIGNAL_WORDS or t.isdigit():
            continue
        start_of_sentence = i == 0 or re.search(r"[.!?:]$", words[i - 1]["text"])
        if lang == "de" and not (raw[:1].isupper() and not start_of_sentence):
            continue
        if lang == "en" and len(t) < 7:
            continue
        if w["start"] < 2.0 or w["end"] > total - 2.0:
            continue
        if any(a - 0.5 < w["start"] < b + 0.5 for a, b in busy):
            continue
        cands.append((len(t), i))
    chosen: list[int] = []
    for _, i in sorted(cands, key=lambda c: -c[0]):
        if all(abs(words[i]["start"] - words[j]["start"]) >= every for j in chosen):
            chosen.append(i)
    out = []
    for i in sorted(chosen):
        e = i
        while e + 1 < len(words) and words[e + 1]["end"] - words[i]["start"] <= 3.0                 and not re.search(r"[.!?]$", words[e]["text"]):
            e += 1
        query = re.sub(r"[^\wäöüÄÖÜß-]", "", words[i]["text"])
        out.append({"type": "broll", "from": i, "to": e, "query": query, "lang": lang, "media": None, "mode": None})
    return out


def auto_suggest(proj: Project, save_file: bool = True) -> dict:
    words = read_json(proj.transcript)["words"]
    review = read_json(proj.review, {"drop": []})
    dropped = {k for d in review["drop"] for k in range(d["from"], d["to"] + 1)}
    usable = [w for w in words if not w["filler"] and w["i"] not in dropped]
    bullets = find_bullets(usable)
    keywords = find_keywords(usable)
    zooms = find_zooms(usable, bullets, keywords)
    busy = [(usable[b["from"]]["start"], usable[b["to"]]["end"] + 1.0) for b in bullets]
    brolls = find_broll(usable, busy, language(usable))
    # Positionen in der gefilterten Liste -> echte Wort-Indizes
    items = []
    for it in bullets + keywords + zooms + brolls:
        it = dict(it)
        it["from"], it["to"] = usable[it["from"]]["i"], usable[it["to"]]["i"]
        items.append(it)
    data = {"source": "auto", "items": items}
    if save_file:
        save(proj, data)
    return data


def warnings(items: list[dict], words: list[dict], out_words: list[dict], hook: dict | None = None,
             duration: float | None = None, segments: list[dict] | None = None) -> list[str]:
    """Hinweise zu einer Liste von Hervorhebungen (für Claude im Skill und die Kommandozeile)."""
    from . import media

    out = []
    tl = {it["id"]: it for it in describe(items, words, out_words, segments)}
    if hook:
        if len(hook.get("title", "").replace("*", "")) > 55:
            out.append(f"Hook: Titel {len(hook['title'])} Zeichen – kurze Titel (bis ~40) wirken stärker und bleiben groß")
        if len(hook.get("subtitle", "")) > 70:
            out.append(f"Hook: Untertitel {len(hook['subtitle'])} Zeichen – in 2–3 s kaum zu lesen")
        if hook.get("title", "").count("*") % 2:
            out.append("Hook: ungerade Zahl von * – Akzent-Wörter so markieren: *Wort*")
        end = hook_end(hook, out_words, duration or (out_words[-1]["end"] if out_words else 5.0))
        for it in items:
            d = tl[it["id"]]
            if it["type"] in ("bullet", "broll", "animation") and d["t"] is not None and d["t"] < end:
                out.append(f"{it['id']} beginnt bei {d['t']:.1f} s, während noch der Hook steht (bis {end:.1f} s)")
    for it in items:
        d = tl[it["id"]]
        if d["t"] is None:
            out.append(f"{it['id']}: liegt komplett in herausgeschnittenem Text – wird nicht gezeigt")
            continue
        span = d["t_end"] - d["t"]
        if it["type"] == "bullet":
            if not it.get("text"):
                out.append(f"{it['id']}: Bullet ohne Text")
            elif len(it["text"]) > 48:
                out.append(f"{it['id']}: Bullet-Text {len(it['text'])} Zeichen – unter ~40 bleibt er gut lesbar")
        if it["type"] == "broll":
            if not it.get("media") and not it.get("query"):
                out.append(f"{it['id']}: B-Roll ohne Clip und ohne Suchbegriff")
            elif it.get("media") and not media.find("broll", it["media"]) and not re.fullmatch(r"pixabay-\d+", it["media"]):
                out.append(f"{it['id']}: Clip {it['media']} ist nicht in der Bibliothek")
        if it["type"] == "animation":
            from . import animationen
            if not animationen.template(it.get("template")):
                out.append(f"{it['id']}: Animation '{it.get('template')}' gibt es nicht (pipeline/anim)")
            elif not (it.get("text") or "").strip():
                out.append(f"{it['id']}: Animation ohne eigenen Text – zeigt den Beispieltext der Vorlage")
            elif len(it["text"]) > 24:
                out.append(f"{it['id']}: Animations-Text {len(it['text'])} Zeichen – kurz (bis ~20) bleibt er groß")
        if it["type"] == "zoom" and span > 6:
            out.append(f"{it['id']}: Zoom über {span:.1f} s – Punch-ins wirken auf kurzen Stellen (1–4 s)")
    # Überschneidungen von Elementen, die das Bild belegen
    def shown_end(it):  # Animationen stehen so lange, wie sie dauern, nicht nur über die gesprochenen Wörter
        d = tl[it["id"]]
        if it["type"] != "animation":
            return d["t_end"]
        from . import animationen
        t = animationen.template(it.get("template")) or {}
        return max(d["t_end"], d["t"] + (it.get("length") or t.get("duration", 0)))

    busy = sorted((tl[it["id"]]["t"], shown_end(it), it["id"]) for it in items
                  if it["type"] in ("bullet", "broll", "animation") and tl[it["id"]]["t"] is not None)
    for (a0, a1, ida), (b0, b1, idb) in zip(busy, busy[1:]):
        if b0 < a1:
            out.append(f"{ida} und {idb} überschneiden sich ({b0:.1f}–{a1:.1f} s)")
    return out


def to_timeline(items: list[dict], out_words: list[dict], segments: list[dict] | None = None) -> list[dict]:
    """Wort-Indizes bzw. Rohvideo-Zeiten -> Zeiten im geschnittenen Video. Herausgeschnittenes wird übersprungen."""
    pos = {w["i"]: w for w in out_words}
    res = []
    for it in items:
        start, end, idx = _spot(it, pos, segments)
        if start is not None:
            res.append({**it, "start": start, "end": end, "words": idx})
    return res


def fill_broll(proj: Project, progress=None) -> list[tuple[dict, dict | None]]:
    """Für alle B-Roll-Stellen ohne Clip per Suchbegriff einen passenden Pixabay-Clip holen und eintragen.
    Gibt (Stelle, Clip oder None) zurück. `progress(i, n, stelle)` meldet den Fortschritt."""
    from . import media  # erst hier: Netz und OpenCV braucht nur dieser Befehl

    data = load(proj)
    words = read_json(proj.transcript)["words"]
    used = {it.get("media") for it in data["items"] if it.get("media")}
    # ohne Clip (nur Suchbegriff) oder mit ausgewähltem Pixabay-Clip, der noch nicht geladen ist
    todo = [it for it in data["items"] if it["type"] == "broll"
            and ((not it.get("media") and it.get("query")) or (it.get("media") and not media.find("broll", it["media"])))]
    out = []
    for k, it in enumerate(todo):
        if progress:
            progress(k, len(todo), it)
        if it.get("media"):  # Claude oder das Board hat den Clip schon ausgesucht -> nur herunterladen
            m = re.fullmatch(r"pixabay-(\d+)", it["media"])
            clip = media.pixabay_add(int(m.group(1)), it.get("query", "")) if m else None
        else:
            span = it["until"] - it["at"] if "at" in it else words[it["to"]]["end"] - words[it["from"]]["start"]
            need = max(2.0, span + 0.5)
            clip = media.pick_broll(it["query"], it.get("lang", "de"), need, used)
        if clip:
            it["media"] = clip["id"]
            used.add(clip["id"])
        out.append((it, clip))
    if todo:
        save(proj, data)
    return out
