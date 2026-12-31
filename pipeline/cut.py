"""Schritt 3: Grobschnitt (Pausen, Füllwörter, Versprecher) + 9:16-Zuschnitt aufs Gesicht.

Ergebnis: edit.json (Bearbeitungsplan) und base.mp4 (1080x1920, 30 fps, ohne Grafik).
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np

from .common import ASSETS, OUT_FPS, OUT_H, OUT_W, Project, ffmpeg, read_json, write_json

YUNET = ASSETS / "models" / "face_detection_yunet_2023mar.onnx"  # MIT-Lizenz, opencv_zoo

CUT_DEFAULTS = {
    "max_gap": 0.30,     # Pausen länger als das werden herausgeschnitten
    "pad_before": 0.06,  # so viel Luft bleibt vor dem nächsten Wort
    "pad_after": 0.10,   # ... und nach dem letzten Wort vor einem Schnitt
    "min_keep": 0.20,    # kürzere Schnipsel werden verworfen bzw. zusammengelegt
    "fade": 0.012,       # Mini-Blende am Schnitt gegen Knackser
}


# ---------------------------------------------------------------- Schnittplan

def is_removed(w: dict, drop_idx: set[int], keep_idx: set[int]) -> bool:
    """Entfernt, wenn Füllwort oder markiert – außer es wurde im Board ausdrücklich zurückgeholt."""
    if w["i"] in keep_idx:
        return False
    return w["filler"] or w["i"] in drop_idx


# Schnitt nach Zeit (Bilderstreifen im Board), unabhängig vom Text. In review.json, Sekunden im Rohvideo:
#   "cuts":  [[a, b], …]  von Hand herausgeschnitten
#   "holds": [[a, b], …]  bleibt drin, auch wenn dort niemand spricht (oder ein Füllwort fällt)
# Beide Listen überschneiden sich nie; gesprochene Wörter folgen dem Bereich, in dem ihre Mitte liegt.

def ranges_add(ranges: list, a: float, b: float) -> list:
    out = []
    for x, y in sorted([*(list(r) for r in ranges), [a, b]]):
        if out and x <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], y)
        else:
            out.append([x, y])
    return [[round(x, 3), round(y, 3)] for x, y in out if y - x > 1e-3]


def ranges_sub(ranges: list, a: float, b: float) -> list:
    out = []
    for x, y in ranges:
        out += [[x, min(y, a)], [max(x, b), y]] if x < b and y > a else [[x, y]]
    return [[round(x, 3), round(y, 3)] for x, y in out if y - x > 1e-3]


def _inside(ranges: list, t: float) -> bool:
    return any(a <= t < b for a, b in ranges)


def time_cut(review: dict, a: float, b: float, remove: bool) -> None:
    """Bereich herausschneiden (remove) bzw. zurückholen; ändert `review`."""
    add, sub = ("cuts", "holds") if remove else ("holds", "cuts")
    review[add] = ranges_add(review.get(add, []), a, b)
    review[sub] = ranges_sub(review.get(sub, []), a, b)


def removed_words(words: list[dict], review: dict) -> set[int]:
    """Indizes aller Wörter, die herausfallen: Text-Markierungen und Schnitte nach Zeit zusammen."""
    drop = {k for d in review.get("drop", []) for k in range(d["from"], d["to"] + 1)}
    keep, cuts, holds = set(review.get("keep", [])), review.get("cuts", []), review.get("holds", [])
    out = set()
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        if _inside(cuts, mid) or (not _inside(holds, mid) and is_removed(w, drop, keep)):
            out.add(w["i"])
    return out


def plan(words: list[dict], duration: float, fps: float, review: dict, cfg: dict) -> tuple[list, list]:
    """Schnittplan aus Text und Zeit-Schnitten. Ohne gesprochenen Text bleibt erst einmal alles drin."""
    gone = removed_words(words, review)
    kept = [w for w in words if w["i"] not in gone]
    cuts, holds = review.get("cuts", []), review.get("holds", [])
    # Pausen nur nach dem Text kürzen; was von Hand markiert ist, fällt danach genau in den markierten Grenzen heraus
    text_gone = removed_words(words, {**review, "cuts": []})
    if len(text_gone) < len(words):
        segs, _ = plan_cuts(words, duration, fps, text_gone, cfg, {w["i"] for w in words} - text_gone)
    else:
        segs = [] if words else [{"start": 0.0, "end": round(duration, 4), "words": []}]
    if cuts or holds:
        snap = lambda t: round(min(max(round(t * fps) / fps, 0.0), duration), 4)  # noqa: E731
        rng = [[s["start"], s["end"]] for s in segs]
        for a, b in holds:
            rng = ranges_add(rng, snap(a), duration if b >= duration - 0.02 else snap(b))
        for a, b in cuts:
            rng = ranges_sub(rng, snap(a), duration if b >= duration - 0.02 else snap(b))
        segs = [{"start": round(a, 4), "end": round(b, 4), "words": []} for a, b in rng if b - a >= 2.5 / fps]
        for w in kept:
            mid = (w["start"] + w["end"]) / 2
            seg = next((s for s in segs if s["start"] <= mid < s["end"]), None)
            if seg:
                seg["words"].append(w["i"])
    if not segs:
        raise ValueError("Nach dem Schnitt bleibt nichts übrig.")
    removed, t = [], 0.0
    for s in [*segs, {"start": duration, "end": duration}]:
        if s["start"] - t > 0.01:
            removed.append({"start": round(t, 3), "end": round(s["start"], 3)})
        t = s["end"]
    for r in removed:
        r["reason"] = ("Herausgeschnitten" if any(a < r["end"] - 0.02 and b > r["start"] + 0.02 for a, b in cuts)
                       else _reason(r, words, review.get("drop", [])))
    return segs, removed


def plan_project(proj: Project, max_gap: float | None = None) -> tuple[list, list]:
    """Schnittplan zum aktuellen Stand von review.json, ohne etwas zu rechnen (Anzeige im Bilderstreifen)."""
    edit, tr = read_json(proj.edit, {}) or {}, read_json(proj.transcript)
    cfg = {**CUT_DEFAULTS, **edit.get("cut_settings", {}), **({"max_gap": max_gap} if max_gap else {})}
    return plan(tr["words"], tr["duration"], read_json(proj.source)["fps"], read_json(proj.review, {"drop": []}), cfg)


def plan_cuts(words: list[dict], duration: float, fps: float, drop_idx: set[int], cfg: dict,
              keep_idx: set[int] = frozenset()) -> tuple[list, list]:
    """Liefert behaltene Abschnitte [(start, end, [wortindizes])] in Rohvideo-Zeit und entfernte Bereiche."""
    keep_words = [w for w in words if not is_removed(w, drop_idx, keep_idx)]
    if not keep_words:
        raise ValueError("Nach dem Schnitt bleibt kein Wort übrig.")
    by_i = {w["i"]: w for w in words}

    segs = []
    first = keep_words[0]
    cur = {"start": max(0.0, first["start"] - cfg["pad_before"]), "words": [first["i"]]}
    prev = first
    for w in keep_words[1:]:
        skipped = [by_i[k] for k in range(prev["i"] + 1, w["i"])]  # entfernte Wörter dazwischen
        gap = w["start"] - prev["end"]
        if skipped or gap > cfg["max_gap"]:
            end = prev["end"] + cfg["pad_after"]
            start = w["start"] - cfg["pad_before"]
            if skipped:  # nie in ein entferntes Wort hineinschneiden
                end = min(end, skipped[0]["start"])
                start = max(start, skipped[-1]["end"])
            end = min(end, prev["end"] + (gap / 2 if not skipped else cfg["pad_after"]))
            start = max(start, end)
            cur["end"] = end
            segs.append(cur)
            cur = {"start": start, "words": [w["i"]]}
        else:
            cur["words"].append(w["i"])
        prev = w
    cur["end"] = min(duration, prev["end"] + cfg["pad_after"])
    segs.append(cur)

    # aufs Bildraster legen und Mini-Schnipsel aussortieren
    out = []
    for s in segs:
        a = math.floor(s["start"] * fps) / fps
        b = math.ceil(s["end"] * fps) / fps
        if out and a <= out[-1]["end"] + 1e-6:  # überlappt mit vorherigem -> zusammenlegen
            out[-1]["end"] = max(out[-1]["end"], b)
            out[-1]["words"] += s["words"]
        elif b - a >= cfg["min_keep"]:
            out.append({"start": round(a, 4), "end": round(min(b, duration), 4), "words": s["words"]})

    removed, t = [], 0.0
    for s in out:
        if s["start"] - t > 0.01:
            removed.append({"start": round(t, 3), "end": s["start"]})
        t = s["end"]
    if duration - t > 0.01:
        removed.append({"start": round(t, 3), "end": round(duration, 3)})
    return out, removed


def _reason(rem: dict, words: list[dict], drops: list[dict]) -> str:
    inside = [w for w in words if w["start"] >= rem["start"] - 0.02 and w["end"] <= rem["end"] + 0.02]
    for d in drops:
        if any(d["from"] <= w["i"] <= d["to"] for w in inside):
            return d.get("reason", "Versprecher")
    if any(w["filler"] for w in inside):
        return "Füllwort"
    return "Pause" if not inside else "entfernt"


# ---------------------------------------------------------------- Gesichtserkennung / Zuschnitt

def detect_faces(video: Path, fps: float, step: float = 0.25) -> list[tuple]:
    """(Zeit, Gesichtsmitte x, Gesichtsmitte y, Gesichtshöhe, Augenhöhe y) alle `step` Sekunden;
    größtes Gesicht im Bild (YuNet). Alle Werte in Pixeln des Rohvideos."""
    import cv2

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)  # YuNet warnt sonst bei jedem Aufruf (harmlos)

    detector = None
    cap = cv2.VideoCapture(str(video))
    every = max(1, round(fps * step))
    found, idx = [], 0
    while True:
        if not cap.grab():
            break
        if idx % every == 0:
            ok, frame = cap.retrieve()
            if ok:
                h, w = frame.shape[:2]
                s = 640 / max(w, h)
                small = cv2.resize(frame, (int(w * s), int(h * s)))
                if detector is None:
                    detector = cv2.FaceDetectorYN.create(str(YUNET), "", (small.shape[1], small.shape[0]), 0.7)
                _, faces = detector.detect(small)
                if faces is not None and len(faces):
                    f = max(faces, key=lambda f: f[2] * f[3])
                    x, y, fw, fh = f[:4]
                    eye_y = (f[5] + f[7]) / 2  # Landmarken 4..7: rechtes und linkes Auge (x, y)
                    found.append((idx / fps, float(x + fw / 2) / s, float(y + fh / 2) / s, float(fh) / s,
                                  float(eye_y) / s))
        idx += 1
    cap.release()
    return found


def plan_crops(segs: list[dict], src: dict, faces: list) -> None:
    """Pro Abschnitt einen 9:16-Ausschnitt mit dem Gesicht in der Mitte (bei Hochkant-Material: ganzes Bild)."""
    iw, ih = src["width"], src["height"]
    target = OUT_W / OUT_H
    def face_info(sel, x0, y0, cw, ch) -> dict:
        """Gesicht relativ zum Ausschnitt (0..1): Mitte (Drehpunkt für Zooms), Höhe, Augenlinie."""
        if not sel:
            return {"x": 0.5, "y": 0.38, "h": 0.0, "eye": 0.35}
        med = lambda k: float(np.median([f[k] for f in sel]))  # noqa: E731
        clamp = lambda v: round(min(max(v, 0.1), 0.9), 3)  # noqa: E731
        return {"x": clamp((med(1) - x0) / cw), "y": clamp((med(2) - y0) / ch),
                "h": round(med(3) / ch, 3), "eye": round((med(4) - y0) / ch, 3)}

    if abs(iw / ih - target) < 0.01:
        for s in segs:
            sel = [f for f in faces if s["start"] <= f[0] <= s["end"]] or faces
            s["crop"] = {"x": 0, "y": 0, "w": iw, "h": ih}
            s["face"] = face_info(sel, 0, 0, iw, ih)
        return
    if iw / ih > target:
        cw, ch = int(round(ih * target / 2) * 2), ih
    else:
        cw, ch = iw, int(round(iw / target / 2) * 2)
    fx = np.array([f[1] for f in faces]) if faces else None
    fy = np.array([f[2] for f in faces]) if faces else None
    gx = float(np.median(fx)) if faces else iw / 2
    gy = float(np.median(fy)) if faces else ih / 2
    prev_x = None
    for s in segs:
        sel = [f for f in faces if s["start"] <= f[0] <= s["end"]]
        cx = float(np.median([f[1] for f in sel])) if sel else gx
        cy = float(np.median([f[2] for f in sel])) if sel else gy
        x = int(min(max(cx - cw / 2, 0), iw - cw))
        y = int(min(max(cy - ch * 0.40, 0), ih - ch))  # Gesicht etwas über der Mitte
        if prev_x is not None and abs(x - prev_x) < 0.05 * iw:
            x = prev_x  # kleine Wackler ignorieren -> ruhiger Bildausschnitt
        prev_x = x
        s["crop"] = {"x": x, "y": y, "w": cw, "h": ch}
        s["face"] = face_info(sel or faces, x, y, cw, ch)


# ---------------------------------------------------------------- Basisvideo rendern

def render_base(proj: Project, src: dict, segs: list[dict], fade: float) -> None:
    n = len(segs)
    # ohne Tonspur: Stille, damit Musik, Effekte und Export wie gewohnt funktionieren
    sound = "[0:a]" if src.get("has_audio", True) else f"anullsrc=r=48000:cl=stereo,atrim=0:{segs[-1]['end'] + 1},"
    parts = [
        f"[0:v]split={n}" + "".join(f"[v{i}]" for i in range(n)),
        f"{sound}asplit={n}" + "".join(f"[a{i}]" for i in range(n)),
    ]
    for i, s in enumerate(segs):
        c = s["crop"]
        d = s["end"] - s["start"]
        parts.append(
            f"[v{i}]trim=start={s['start']}:end={s['end']},setpts=PTS-STARTPTS,"
            f"crop={c['w']}:{c['h']}:{c['x']}:{c['y']},scale={OUT_W}:{OUT_H}:flags=lanczos,setsar=1[cv{i}]"
        )
        parts.append(
            f"[a{i}]atrim=start={s['start']}:end={s['end']},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fade},afade=t=out:st={max(0, d - fade):.4f}:d={fade}[ca{i}]"
        )
    parts.append("".join(f"[cv{i}][ca{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    parts.append(f"[vc]fps={OUT_FPS},format=yuv420p[vout]")
    parts.append("[ac]aresample=48000[aout]")
    script = proj.path("cut_filter.txt")
    script.write_text(";\n".join(parts), encoding="utf-8")
    base, own = proj.base_video, proj.hf_dir / "assets" / "base.mp4"
    if base.exists():
        links = base.stat().st_nlink - (1 if own.exists() and os.path.samefile(base, own) else 0)
        if links > 1:  # Hardlink einer Testkopie: lösen statt überschreiben, sonst ändert sich das Original mit
            try:
                base.unlink()
            except PermissionError as e:
                raise RuntimeError(f"{base} ist geöffnet (Design Board?) – Board stoppen und erneut versuchen.") from e
    ffmpeg("-i", src["path"], "-/filter_complex", script, "-map", "[vout]", "-map", "[aout]",
           # -g: jede Sekunde ein Keyframe, sonst hakt das Springen in Vorschau und Render
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", str(OUT_FPS), "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", proj.base_video)


# ---------------------------------------------------------------- Gesamtschritt

def cut(proj: Project, cfg: dict | None = None) -> dict:
    edit = read_json(proj.edit, {}) or {}
    cfg = {**CUT_DEFAULTS, **edit.get("cut_settings", {}), **(cfg or {})}
    src = read_json(proj.source)
    tr = read_json(proj.transcript)
    review = read_json(proj.review, {"drop": []})
    words = tr["words"]
    try:
        segs, removed = plan(words, tr["duration"], src["fps"], review, cfg)
    except ValueError as e:
        raise SystemExit(str(e)) from e

    cache = proj.path("faces.json")  # Gesichtserkennung nur einmal pro Rohvideo
    cached = read_json(cache)
    # ältere Zwischenspeicher ohne Gesichtshöhe/Augenlinie neu erkennen
    if cached and cached.get("source") == src["path"] and all(len(f) >= 5 for f in cached["faces"]):
        faces = [tuple(f) for f in cached["faces"]]
    else:
        faces = detect_faces(Path(src["path"]), src["fps"])
        write_json(cache, {"source": src["path"], "faces": faces})
    plan_crops(segs, src, faces)

    # Wortzeiten auf die neue (geschnittene) Zeitachse umrechnen
    t, out_words = 0.0, []
    by_i = {w["i"]: w for w in words}
    for s in segs:
        s["out_start"] = round(t, 4)
        for k in s["words"]:
            w = by_i[k]
            out_words.append({"i": k, "text": w["text"],
                              "start": round(t + max(w["start"], s["start"]) - s["start"], 3),
                              "end": round(t + min(w["end"], s["end"]) - s["start"], 3)})
        t += s["end"] - s["start"]
        s["out_end"] = round(t, 4)

    edit.update({
        "cut_settings": cfg,
        "source_duration": tr["duration"],
        "duration": round(t, 3),
        "segments": [{"src_start": s["start"], "src_end": s["end"], "out_start": s["out_start"],
                      "out_end": s["out_end"], "crop": s["crop"], "face": s["face"],
                      "words": [s["words"][0], s["words"][-1]] if s["words"] else []}
                     for s in segs],
        "removed": removed,
        "words": out_words,
        "faces_found": len(faces),
    })
    edit.setdefault("design", {"style": "default"})
    write_json(proj.edit, edit)
    render_base(proj, src, segs, cfg["fade"])
    saved = tr["duration"] - t
    print(f"  {len(segs)} Abschnitte, {len(removed)} Schnitte, {saved:.1f} s entfernt "
          f"({tr['duration']:.1f} s -> {t:.1f} s), Gesicht in {len(faces)} Stichproben gefunden")
    return edit
