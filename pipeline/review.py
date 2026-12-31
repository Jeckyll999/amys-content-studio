"""Versprecher-Liste (review.json) bearbeiten und lesbar anzeigen.

review.json: {"drop": [{"from": 12, "to": 15, "reason": "Neuanfang", "text": "...", "source": "claude"}],
              "keep": [Wort-Indizes, die trotz Füllwort/Markierung bleiben], "source": ...}
Füllwörter (äh, ähm, …) markiert schon das Transkript (filler=true); sie fallen ohne Eintrag heraus.
"""
from __future__ import annotations

import re

from .common import Project, read_json, write_json
from .cut import removed_words, time_cut


def parse_range(text: str, n_words: int) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d+)\s*(?:[-–]\s*(\d+))?\s*", str(text))
    if not m:
        raise ValueError(f"Wortbereich '{text}' nicht lesbar (Beispiel: 12-15 oder 40)")
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    a, b = min(a, b), max(a, b)
    if b >= n_words:
        raise ValueError(f"Wortbereich {a}-{b} liegt hinter dem letzten Wort ({n_words - 1})")
    return a, b


def parse_seconds(text: str, duration: float) -> tuple[float, float]:
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?|ende)\s*", str(text))
    if not m:
        raise ValueError(f"Zeitbereich '{text}' nicht lesbar (Beispiel: 3.2-5.8 oder 40-ende)")
    a = float(m.group(1).replace(",", "."))
    b = duration if m.group(2) == "ende" else min(float(m.group(2).replace(",", ".")), duration)
    if b - a < 0.05:
        raise ValueError(f"Zeitbereich '{text}' ist leer (Video: 0-{duration:.1f} s)")
    return a, b


def fix_words(proj: Project, fixes: list[tuple[str, str]]) -> list[str]:
    """Erkennungsfehler im Transkript korrigieren (Namen, Fachwörter): Wort-Index -> richtiger Text.
    Der erkannte Text bleibt als "orig" erhalten; Untertitel nutzen sofort den neuen Text (kein neuer Schnitt nötig)."""
    from .transcribe import write_transcript_txt

    tr = read_json(proj.transcript)
    words = tr["words"]
    done = []
    for idx, text in fixes:
        i = int(idx)
        text = text.strip()
        if not 0 <= i < len(words):
            raise ValueError(f"Wort {i} gibt es nicht (0–{len(words) - 1})")
        if not text:
            raise ValueError("Leerer Text – ein Wort entfernt man mit --drop")
        words[i].setdefault("orig", words[i]["text"])
        done.append(f"{i}: {words[i]['text']} -> {text}")
        words[i]["text"] = text
    write_json(proj.transcript, tr)
    write_transcript_txt(proj, tr)
    edit = read_json(proj.edit)
    if edit and edit.get("words"):  # Wortliste des Schnitts mitziehen
        by_i = {w["i"]: w["text"] for w in words}
        for w in edit["words"]:
            w["text"] = by_i[w["i"]]
        write_json(proj.edit, edit)
    return done


def insert_words(proj: Project, after: int, text: str) -> list[dict]:
    """Verschluckte Wörter in die Lücke nach Wort `after` (-1 = vor dem ersten) eintragen. Die Zeiten kommen aus
    dem Nachhören der Lücke (passt die Wortzahl) oder werden über den hörbaren Teil der Lücke verteilt.
    Alle späteren Wort-Indizes rücken nach – Markierungen und Hervorhebungen werden mitverschoben.
    Danach ist ein neuer Schnitt nötig."""
    from . import highlights as hl
    from .transcribe import FILLERS, energy_db, listen, load_wav, norm, speech_threshold, write_transcript_txt

    tr = read_json(proj.transcript)
    words = tr["words"]
    if not -1 <= after < len(words):
        raise ValueError(f"Wort {after} gibt es nicht (-1 bis {len(words) - 1})")
    new = text.split()
    if not new:
        raise ValueError("Kein Text angegeben")
    audio, sr = load_wav(proj.audio)
    t0 = words[after]["end"] if after >= 0 else 0.0
    t1 = words[after + 1]["start"] if after + 1 < len(words) else len(audio) / sr
    if t1 - t0 < 0.15:
        raise ValueError(f"Nach Wort {after} ist keine Lücke ({t0:.2f}–{t1:.2f} s)")
    heard = listen(proj, t0, t1)
    if len(heard) == len(new):
        times = [(h["start"], h["end"]) for h in heard]
    else:  # über den hörbaren Teil verteilen, nach Wortlänge gewichtet
        db = energy_db(audio, sr)
        thr = speech_threshold(db)
        loud = [k for k in range(int(t0 / 0.01), int(t1 / 0.01)) if k < len(db) and db[k] > thr]
        v0, v1 = (loud[0] * 0.01, (loud[-1] + 1) * 0.01) if loud else (t0, t1)
        total = sum(len(w) for w in new)
        times, t = [], v0
        for w in new:
            d = (v1 - v0) * len(w) / total
            times.append((round(t, 3), round(t + d, 3)))
            t += d
    added = [{"text": w, "start": a, "end": b, "conf": None, "filler": norm(w) in FILLERS, "added": True}
             for w, (a, b) in zip(new, times)]
    words[after + 1:after + 1] = added
    for i, w in enumerate(words):
        w["i"] = i
    write_json(proj.transcript, tr)
    write_transcript_txt(proj, tr)

    n = len(added)

    def shift(k: int) -> int:
        return k + n if k > after else k

    review = read_json(proj.review, {"drop": []})
    for d in review["drop"]:
        d["from"], d["to"] = shift(d["from"]), shift(d["to"])
    review["keep"] = [shift(k) for k in review.get("keep", [])]
    write_json(proj.review, review)
    data = hl.load(proj)
    if data["items"]:
        for it in (x for x in data["items"] if "from" in x):  # Einträge nach Zeit bleiben, wo sie sind
            it["from"], it["to"] = shift(it["from"]), shift(it["to"])
        hl.save(proj, data)
    return added


def change(proj: Project, drop: list[tuple[str, str]] = (), undrop: list[str] = (),
           keep: list[str] = (), unkeep: list[str] = (), cut_time: list[str] = (), hold_time: list[str] = ()) -> dict:
    """drop: (Bereich, Grund) markieren · undrop: Markierungen in diesem Bereich aufheben ·
    keep: Wörter trotz Füllwort/Markierung behalten · unkeep: das wieder aufheben ·
    cut_time / hold_time: Bereiche in Sekunden (Rohvideo) herausschneiden / drinlassen, auch ohne gesprochenen Text."""
    tr = read_json(proj.transcript)
    words = tr["words"]
    n = len(words)
    review = read_json(proj.review, {"drop": []})
    review.setdefault("keep", [])
    for rng in undrop:
        a, b = parse_range(rng, n)
        review["drop"] = [d for d in review["drop"] if d["to"] < a or d["from"] > b]
    for rng, reason in drop:
        a, b = parse_range(rng, n)
        review["drop"] = [d for d in review["drop"] if d["to"] < a or d["from"] > b]  # Überlappendes ersetzen
        review["drop"].append({"from": a, "to": b, "reason": reason.strip() or "Versprecher", "source": "claude",
                               "text": " ".join(w["text"] for w in words[a:b + 1])})
        from .cut import ranges_sub
        review["holds"] = ranges_sub(review.get("holds", []), words[a]["start"], words[b]["end"])
    for rng in keep:
        a, b = parse_range(rng, n)
        from .cut import ranges_sub
        review["cuts"] = ranges_sub(review.get("cuts", []), words[a]["start"], words[b]["end"])
        review["keep"] = sorted(set(review["keep"]) | set(range(a, b + 1)))
    for rng in unkeep:
        a, b = parse_range(rng, n)
        review["keep"] = [k for k in review["keep"] if not a <= k <= b]
    for ranges, remove in ((cut_time, True), (hold_time, False)):
        for rng in ranges:
            time_cut(review, *parse_seconds(rng, tr["duration"]), remove)
    for key in ("cuts", "holds"):
        if not review.get(key):
            review.pop(key, None)
    review["drop"].sort(key=lambda d: d["from"])
    write_json(proj.review, review)
    return review


def overview(proj: Project, width: int = 110) -> str:
    """Transkript satzweise mit Wort-Indizes; was herausfällt, steht in ⟦…⟧ mit Grund.
    Darunter die Liste der Markierungen und der Text, wie er nach dem Schnitt klingt."""
    from .transcribe import loud_gaps

    words = read_json(proj.transcript)["words"]
    review = read_json(proj.review, {"drop": []})
    drop = {k: d for d in review["drop"] for k in range(d["from"], d["to"] + 1)}
    keep = set(review.get("keep", []))
    gone_idx = removed_words(words, review)
    gaps = {g["after"]: g for g in loud_gaps(proj)} if proj.audio.exists() else {}
    lines, cur, clean, kept_sentence = [], [], [], []
    open_reason = None
    for w in words:
        gone = w["i"] in gone_idx
        reason = (drop[w["i"]].get("reason", "Versprecher") if w["i"] in drop
                  else "Füllwort" if w["filler"] else "nach Zeit geschnitten") if gone else None
        if reason != open_reason and open_reason is not None:
            cur[-1] += f"⟧({open_reason})"
        tok = f"[{w['i']}]{w['text']}" + ("⁺" if w.get("added") else "")
        if w["i"] == 0 and -1 in gaps:
            tok = f"⟪{gaps[-1]['end'] - gaps[-1]['start']:.2f} s Ton ohne Text⟫ " + tok
        if w["i"] in gaps:
            tok += f" ⟪{gaps[w['i']]['end'] - gaps[w['i']]['start']:.2f} s Ton ohne Text⟫"
        if reason and reason != open_reason:
            tok = "⟦" + tok
        cur.append(tok)
        open_reason = reason
        if not gone:
            kept_sentence.append(w["text"])
        if re.search(r"[.!?]$", w["text"]) or len(cur) >= 20:
            if open_reason:
                cur[-1] += f"⟧({open_reason})"
                open_reason = None
            start = words[w["i"] - len(cur) + 1]["start"]
            lines.append(f"{start:7.2f}s  " + " ".join(cur))
            if kept_sentence:
                clean.append(" ".join(kept_sentence))
            cur, kept_sentence = [], []
    if cur:
        if open_reason:
            cur[-1] += f"⟧({open_reason})"
        lines.append(f"{words[-len(cur)]['start']:7.2f}s  " + " ".join(cur))
        if kept_sentence:
            clean.append(" ".join(kept_sentence))
    out = ["Transkript (⟦…⟧ = fällt heraus):", *lines, ""]
    out.append(f"Markierungen ({len(review['drop'])}):")
    for d in review["drop"]:
        src = d.get("source") or ("manuell" if d.get("manual") else "auto")
        out.append(f"  {d['from']}-{d['to']}  {d.get('reason', '')}  [{src}]  „{d.get('text', '')[:70]}“")
    fillers = [w for w in words if w["filler"] and w["i"] not in keep]
    out.append(f"Füllwörter (fallen automatisch heraus): {len(fillers)}"
               + (" – " + ", ".join(f"{w['i']}:{w['text']}" for w in fillers[:30]) if fillers else ""))
    if keep:
        out.append(f"Behalten trotz Markierung: {sorted(keep)}")
    for key, label in (("cuts", "Nach Zeit herausgeschnitten"), ("holds", "Bleibt drin (auch ohne Text)")):
        if review.get(key):
            out.append(f"{label}: " + ", ".join(f"{a:.2f}–{b:.2f} s" for a, b in review[key]))
    if not words:
        out.append("Kein gesprochener Text erkannt: geschnitten wird nach Zeit (--raus / --zurueck VON-BIS in Sekunden).")
        return "\n".join(out)
    if gaps:
        out.append(f"Ton ohne Text ({len(gaps)}) – verschluckte Wörter? Nachhören mit --listen, eintragen mit "
                   f"--insert-after WORT \"Text\", sonst schneidet cut die Stelle als Pause heraus:")
        for g in gaps.values():
            where = "vor dem ersten Wort" if g["after"] < 0 else f"nach [{g['after']}]{words[g['after']]['text']}"
            out.append(f"  {g['start']:.2f}–{g['end']:.2f} s {where}: {g['share'] * 100:.0f} % hörbar"
                       f"  → --listen {g['start']:.2f}-{g['end']:.2f}")
    out += ["", "So klingt es nach dem Schnitt:", *("  " + s for s in clean)]
    return "\n".join(out)
