"""Referenzvideos: laden (Link oder Datei), vermessen und als Stil-Vorlage übernehmen.

Übernommen wird nur der Look (Untertitel-Gestaltung, Farben, Tempo, Zooms, Musikpegel), nie Inhalte des
fremden Videos. Ablauf:
  fetch(url) / add_file(pfad)   -> references/<id>/source.<ext> + info.json
  analyze(ref)                  -> references/<id>/analysis.json + frames/ (Übersicht, Untertitel-Ausschnitte)
  save_style(ref)               -> styles/ref-<id>.json (im Board unter „Stil“ wählbar)
  apply(ref, projekt)           -> Vorlage + an das Projekt angepasster Filter + Musikpegel
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import grade
from .common import ASSETS, ROOT, STYLES, Project, ffmpeg, ffprobe, read_json, slugify, write_json

REFS = ROOT / "references"
CANVAS_W, CANVAS_H = 1080, 1920
SAMPLE_FPS = 4.0          # Bilder pro Sekunde für Texterkennung und Gesichter
MAX_SECONDS = 150.0       # längere Videos werden nur bis hierhin vermessen
WORD_GAP_OFFSET = 0.09     # Lücke der OCR-Wortrahmen minus eingestellter Abstand (em), an den Testvideos geeicht
MAX_DOWNLOAD_S = 600      # yt-dlp: längere Videos gar nicht erst laden
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}


@dataclass
class Reference(Project):
    """Arbeitsordner eines Referenzvideos unter references/<id>/ (gleiche Dateinamen wie ein Projekt)."""

    @property
    def dir(self) -> Path:
        return REFS / self.name

    info_path = property(lambda s: s.path("info.json"))
    analysis_path = property(lambda s: s.path("analysis.json"))
    frames_dir = property(lambda s: s.path("frames"))

    @property
    def video(self) -> Path | None:
        return next((p for p in sorted(self.dir.glob("source.*")) if p.suffix.lower() in VIDEO_EXT), None)

    def info(self) -> dict:
        return read_json(self.info_path, {}) or {}

    def analysis(self) -> dict | None:
        return read_json(self.analysis_path)


def list_refs() -> list[dict]:
    out = []
    for d in sorted(REFS.glob("*/")):
        if d.name.startswith((".", "_")) or not (d / "info.json").exists():
            continue
        ref = Reference(d.name)
        a = ref.analysis()
        out.append({**ref.info(), "id": d.name, "analyzed": a is not None,
                    "summary": (a or {}).get("summary", []), "style_id": style_id(d.name) if (STYLES / f"{style_id(d.name)}.json").exists() else None})
    out.sort(key=lambda r: r.get("added", 0), reverse=True)
    return out


def style_id(ref_id: str) -> str:
    return f"ref-{ref_id}"[:60]


def delete(ref_id: str) -> None:
    ref = Reference(ref_id)
    if ref.dir.exists():
        shutil.rmtree(ref.dir)
    st = STYLES / f"{style_id(ref_id)}.json"
    if st.exists():
        st.unlink()


# ---------------------------------------------------------------- Laden

PLATFORMS = {"tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube", "facebook": "Facebook"}


def _platform(extractor: str, url: str) -> str:
    key = (extractor or "").lower()
    for k, v in PLATFORMS.items():
        if k in key or k in url.lower():
            return v
    return extractor or "Web"


def _new_id(base: str) -> str:
    base = slugify(base)[:40] or "referenz"
    rid, n = base, 2
    while (REFS / rid).exists():
        rid, n = f"{base}-{n}", n + 1
    return rid


def fetch(url: str, progress=None) -> Reference:
    """Video über yt-dlp laden (TikTok, Instagram, YouTube Shorts …). Nur öffentliche Videos, keine Anmeldung."""
    if not re.match(r"^https?://", url.strip()):
        raise ValueError("Bitte einen vollständigen Link (https://…) angeben.")
    url = url.strip()
    if progress:
        progress(2, "Video-Infos abrufen")
    try:
        meta = json.loads(subprocess.run(["yt-dlp", "-J", "--no-playlist", "--no-warnings", url], check=True,
                                         capture_output=True, text=True, encoding="utf-8", timeout=90).stdout)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(_ytdlp_error(e.stderr or "")) from e
    if (meta.get("duration") or 0) > MAX_DOWNLOAD_S:
        raise RuntimeError(f"Das Video ist {meta['duration'] / 60:.0f} Minuten lang – bitte nur Kurzvideos (bis 10 Minuten).")
    platform = _platform(meta.get("extractor_key", ""), url)
    rid = _new_id(f"{platform}-{meta.get('uploader') or meta.get('channel') or ''}-{meta.get('id', '')}")
    ref = Reference(rid)
    ref.dir.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(5, "Video herunterladen")
    try:
        subprocess.run(["yt-dlp", "--no-playlist", "--no-warnings", "--no-progress", "--max-filesize", "400M",
                        "-f", "bv*[height<=1920][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
                        "--merge-output-format", "mp4", "-o", str(ref.dir / "source.%(ext)s"), url],
                       check=True, capture_output=True, text=True, encoding="utf-8", timeout=600)
    except subprocess.CalledProcessError as e:
        shutil.rmtree(ref.dir, ignore_errors=True)
        raise RuntimeError(_ytdlp_error(e.stderr or "")) from e
    if ref.video is None:
        shutil.rmtree(ref.dir, ignore_errors=True)
        raise RuntimeError("Download lieferte keine Videodatei.")
    write_json(ref.info_path, {
        "id": rid, "title": (meta.get("title") or meta.get("description") or "").strip()[:140] or rid,
        "uploader": meta.get("uploader") or meta.get("channel") or "", "platform": platform,
        "url": meta.get("webpage_url") or url, "duration": meta.get("duration"), "added": time.time(),
        "source": "link",
    })
    return ref


def _ytdlp_error(stderr: str) -> str:
    s = stderr.lower()
    if "login" in s or "cookies" in s or "rate-limit" in s or "private" in s:
        return ("Die Plattform gibt das Video ohne Anmeldung nicht heraus (häufig bei Instagram). "
                "Lade es dann bitte selbst herunter und füge die Datei hier hinzu.")
    if "unsupported url" in s:
        return "Dieser Link wird nicht unterstützt. Funktioniert z. B. mit TikTok-, Instagram- und YouTube-Shorts-Links."
    last = [ln for ln in stderr.strip().splitlines() if ln.strip()][-1:] or ["unbekannter Fehler"]
    return f"Download fehlgeschlagen: {last[0][:300]}"


def add_file(file: Path, title: str = "", keep_original: bool = True) -> Reference:
    """Eigene Datei (z. B. selbst gespeichertes Reel) als Referenz übernehmen."""
    file = Path(file)
    if file.suffix.lower() not in VIDEO_EXT:
        raise ValueError(f"Dateityp {file.suffix} wird nicht unterstützt ({', '.join(sorted(VIDEO_EXT))}).")
    info = ffprobe(file)
    if not info.get("width"):
        raise ValueError("Die Datei enthält kein Video.")
    rid = _new_id(title or file.stem)
    ref = Reference(rid)
    ref.dir.mkdir(parents=True, exist_ok=True)
    dst = ref.dir / f"source{file.suffix.lower()}"
    (shutil.copy2 if keep_original else shutil.move)(file, dst)
    write_json(ref.info_path, {"id": rid, "title": title or file.stem, "uploader": "", "platform": "Datei",
                               "url": "", "duration": info["duration"], "added": time.time(), "source": "file"})
    return ref


# ---------------------------------------------------------------- Abtasten: Bilder, Gesichter, Text

def _norm_word(w: str) -> str:
    w = unicodedata.normalize("NFKD", w.lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", w)


def _sample(video: Path, progress=None, p0: float = 10, p1: float = 55) -> dict:
    """Alle 1/SAMPLE_FPS s: Gesicht (YuNet), Texterkennung, Glyphen-Messung je Wort, kleines Farbbild."""
    import cv2

    from . import ocr
    from .cut import YUNET

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    every = max(1, round(fps / SAMPLE_FPS))
    n_expected = max(1, min(total / every, MAX_SECONDS * SAMPLE_FPS))
    det, samples, smalls, idx, frame_hw = None, [], [], 0, None
    engine_lang = "de-DE"
    while True:
        if not cap.grab():
            break
        if idx % every:
            idx += 1
            continue
        ok, frame = cap.retrieve()
        idx += 1
        if not ok:
            continue
        t = (cap.get(cv2.CAP_PROP_POS_MSEC) or 0) / 1000.0 or (idx - 1) / fps
        if t > MAX_SECONDS:
            break
        h0, w0 = frame.shape[:2]
        frame_hw = (h0, w0)
        s = CANVAS_W / w0
        img = cv2.resize(frame, (CANVAS_W, round(h0 * s)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        H = img.shape[0]
        # Gesicht
        fs = 640 / max(img.shape[:2])
        small_det = cv2.resize(img, (round(img.shape[1] * fs), round(H * fs)))
        if det is None:
            det = cv2.FaceDetectorYN.create(str(YUNET), "", (small_det.shape[1], small_det.shape[0]), 0.7)
        _, faces = det.detect(small_det)
        face, face_hist = None, None
        if faces is not None and len(faces):
            f = max(faces, key=lambda f: f[2] * f[3])
            face = [float(f[0] / fs), float(f[1] / fs), float(f[2] / fs), float(f[3] / fs)]
            fx, fy, fw, fh = face
            reg = img[max(0, int(fy + 0.2 * fh)):max(0, int(fy + 0.9 * fh)), max(0, int(fx + 0.15 * fw)):max(0, int(fx + 0.85 * fw))]
            if reg.size:
                hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
                hist = cv2.calcHist([hsv], [0, 1], None, [12, 6], [0, 180, 0, 256]).flatten()
                face_hist = (hist / max(hist.sum(), 1)).astype(np.float32).tolist()
        # Text
        lines = ocr.read(img, engine_lang)
        for ln in lines:
            for wd in ln["words"]:
                wd["g"] = _glyphs(img, (wd["x"], wd["y"], wd["w"], wd["h"]))
        samples.append({"t": round(t, 3), "face": face, "face_hist": face_hist, "lines": lines, "H": H})
        smalls.append(cv2.resize(img, (270, round(H * 270 / CANVAS_W)), interpolation=cv2.INTER_AREA))
        if progress and len(samples) % 8 == 0:
            progress(p0 + (p1 - p0) * min(1.0, len(samples) / n_expected), "Bilder und Texte auswerten")
    cap.release()
    return {"fps": fps, "frame_hw": frame_hw, "samples": samples, "smalls": smalls}


def _hex(bgr) -> str:
    b, g, r = (int(round(float(v))) for v in bgr)
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def _lab(bgr) -> np.ndarray:
    import cv2

    px = np.uint8([[[max(0, min(255, round(float(v)))) for v in bgr]]])
    lab = cv2.cvtColor(px.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)[0, 0]
    return lab  # L 0..100, a/b etwa -128..127


def _delta_e(c1, c2) -> float:
    return float(np.linalg.norm(_lab(c1) - _lab(c2)))


def _glyphs(img: np.ndarray, box) -> dict | None:
    """Buchstaben eines Worts vermessen: Füllfarbe, Höhe, Strichstärke, Kontur, Hintergrundkasten.

    Der Ausschnitt wird in 4 Farbgruppen zerlegt; die Füllung ist die Gruppe, die am meisten
    buchstabengroße Einzelteile bildet."""
    import cv2

    x, y, w, h = box
    if h < 14 or w < 8:
        return None
    H, W = img.shape[:2]
    pad = int(h * 0.45)
    X0, Y0, X1, Y1 = max(0, int(x - pad)), max(0, int(y - pad)), min(W, int(x + w + pad)), min(H, int(y + h + pad))
    crop = img[Y0:Y1, X0:X1]
    cx0, cy0 = int(x) - X0, int(y) - Y0
    cx1, cy1 = min(crop.shape[1], cx0 + int(w)), min(crop.shape[0], cy0 + int(h))
    lab = cv2.cvtColor(crop.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    core = lab[cy0:cy1, cx0:cx1].reshape(-1, 3)
    if len(core) < 50:
        return None
    k = 4
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    _, _, centers = cv2.kmeans(core.astype(np.float32), k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    dist = np.stack([np.linalg.norm(lab - c, axis=2) for c in centers], axis=0)
    labels = dist.argmin(axis=0)
    hh = cy1 - cy0
    best = None
    for ci in range(k):
        # Flächen im ganzen Ausschnitt suchen (nicht nur im engen Wortrahmen): ein Kasten oder der Hintergrund
        # bleibt so EINE große Fläche statt in buchstabengroße Streifen zwischen den Buchstaben zu zerfallen
        mc = (labels == ci).astype(np.uint8)
        n, cl, stats, cents = cv2.connectedComponentsWithStats(mc, connectivity=8)
        letters = [i for i in range(1, n)
                   if 0.3 * hh <= stats[i, cv2.CC_STAT_HEIGHT] <= 1.25 * hh
                   and stats[i, cv2.CC_STAT_WIDTH] <= 1.6 * hh and stats[i, cv2.CC_STAT_AREA] >= 0.015 * hh * hh
                   and cy0 <= cents[i][1] <= cy1 and cx0 <= cents[i][0] <= cx1
                   and stats[i, cv2.CC_STAT_TOP] > 0 and stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT] < mc.shape[0]
                   and stats[i, cv2.CC_STAT_LEFT] > 0 and stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH] < mc.shape[1]]
        if not letters:
            continue
        span = (max(stats[i, 0] + stats[i, 2] for i in letters) - min(stats[i, 0] for i in letters)) / max(1, cx1 - cx0)
        # Füllung ist ringsum von EINER Farbe umgeben (Kontur oder Kasten); Kontur und Kasten-Reste grenzen
        # innen an die Füllung und außen an das Video -> gemischte Nachbarschaft
        mf = np.isin(cl, letters).astype(np.uint8)
        ell = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        d1 = cv2.dilate(mf, ell)
        ring = (cv2.dilate(d1, ell, iterations=2) & ~d1).astype(bool)
        neigh = labels[ring]
        neigh = neigh[neigh != ci]
        if len(neigh):
            counts = np.bincount(neigh, minlength=k)
            purity = float(counts.max() / len(neigh))
            contrast = float(np.linalg.norm(centers[ci] - centers[int(counts.argmax())]))  # Schrift hebt sich ab
        else:
            purity, contrast = 0.0, 0.0
        score = len(letters) * (0.5 + span) * (0.3 + purity) * min(1.0, 0.25 + contrast / 50)
        if best is None or score > best[0]:
            best = (score, ci, cl, stats, letters)
    if best is None:
        return None
    _, ci, cl, stats, letters = best
    fill = np.isin(cl, letters).astype(np.uint8)
    heights = sorted(int(stats[i, cv2.CC_STAT_HEIGHT]) for i in letters)
    top = min(stats[i, cv2.CC_STAT_TOP] for i in letters)
    bottom = max(stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT] for i in letters)
    left = min(stats[i, cv2.CC_STAT_LEFT] for i in letters)
    right = max(stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH] for i in letters)
    inner = cv2.erode(fill, np.ones((3, 3), np.uint8)) if fill.sum() > 200 else fill
    fill_bgr = np.median(crop[inner.astype(bool)], axis=0) if inner.any() else np.median(crop[fill.astype(bool)], axis=0)
    # Strichstärke der Schrift: 2·Fläche/Umfang je Buchstabe; Kontrast dick/dünn über die Distanztransformation
    thick, ridge_cv = [], []
    for i in letters:
        m = (cl == i).astype(np.uint8)
        cnts, _ = cv2.findContours(m, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        per = sum(cv2.arcLength(c, True) for c in cnts)
        if per > 0:
            thick.append(2 * stats[i, cv2.CC_STAT_AREA] / per)
        dt = cv2.distanceTransform(m, cv2.DIST_L2, 3)
        ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8))) & (dt > 1.0)
        if ridge.sum() > 5:
            v = dt[ridge]
            ridge_cv.append(float(v.std() / max(v.mean(), 1e-6)))
    # Umgebung der Buchstaben: Ringe nach außen. Eine gleichfarbige Schicht direkt um die Buchstaben ist
    # entweder Kontur (dunkel, folgt der Buchstabenform) oder Kasten (reicht über und unter die Buchstaben).
    cap_h = float(np.percentile(heights, 85))
    ell = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    max_r = int(min(26, max(6, 0.6 * cap_h)))
    rings, prev = [], fill
    for _ in range(max_r):
        cur = cv2.dilate(prev, ell)
        ring = (cur & ~prev).astype(bool)
        prev = cur
        if ring.sum() < 10:
            break
        rings.append(ring)
    stroke_w, stroke_bgr, box_bgr, edge = 0, None, None, "none"
    diag = {}
    if len(rings) >= 4:
        # Ringe 0 und 1 sind Kantenglättung (Mischfarbe aus Schrift und Umgebung) -> Schicht ab Ring 2 messen
        layer_px = np.concatenate([lab[rings[2]], lab[rings[3]]])
        layer = np.median(layer_px, axis=0)
        if layer_px[:, 0].std() < 18 and np.abs(layer_px[:, 1:] - layer[1:]).mean() < 10:
            width = 2
            for j in range(2, len(rings)):
                close = np.linalg.norm(lab[rings[j]] - layer, axis=1) < 15
                if close.mean() >= 0.6:
                    width = j + 1
                else:
                    break
            layer_bgr = np.median(np.concatenate([crop[rings[2]], crop[rings[3]]]), axis=0)

            def band_close(y0, y1):
                y0, y1 = max(0, int(y0)), min(lab.shape[0], int(y1))
                if y1 - y0 < 1:
                    return 0.0
                b = lab[y0:y1, int(left):int(right)].reshape(-1, 3)
                return float((np.linalg.norm(b - layer, axis=1) < 15).mean()) if len(b) else 0.0

            # Ein Kasten reicht deutlich über oder unter die Buchstaben (Platz für Unterlängen), eine Kontur nicht
            above = band_close(top - 0.2 * cap_h, top - 0.1 * cap_h)
            below = band_close(bottom + 0.1 * cap_h, bottom + 0.2 * cap_h)
            far = max(above, below)
            colored = layer[0] >= 38 or math.hypot(layer[1], layer[2]) > 25
            diag = {"layer": _hex(layer_bgr), "layer_w": width, "above": round(above, 2), "below": round(below, 2)}
            if width >= len(rings) and not (colored and min(above, below) > 0.85):
                edge = "unknown"  # Schicht reicht bis zum Rand: dunkler Hintergrund oder sehr großer Kasten
            elif width >= 0.12 * cap_h and ((colored and far > 0.75) or min(above, below) > 0.93):
                box_bgr, edge = layer_bgr, "box"
            elif layer[0] < 38:
                stroke_w, stroke_bgr, edge = width, layer_bgr, "stroke"
    return {
        "fill": _hex(fill_bgr),
        "cap_h": cap_h,
        "ink_w": float(right - left), "ink_h": float(bottom - top), "n": len(letters),
        "thick": float(np.median(thick)) if thick else None,
        "ridge_cv": float(np.median(ridge_cv)) if ridge_cv else None,
        "edge": edge, "stroke_w": stroke_w, "stroke": _hex(stroke_bgr) if stroke_bgr is not None else None,
        "box": _hex(box_bgr) if box_bgr is not None else None,
        "ink_cy": float(Y0 + (top + bottom) / 2), **diag,
    }


# ---------------------------------------------------------------- Schriften vergleichen

_FONT_CACHE: dict = {}


def _font_metrics(font: dict, weight: int, text: str) -> dict | None:
    """Text mit einer Bibliotheksschrift rendern und wie im Video vermessen (Größe 200 px)."""
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    key = (font["id"], weight, text)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    from .compose import pil_axes

    try:
        f = ImageFont.truetype(str(ASSETS / font["file"]), 200)
        if font.get("variable"):
            pil_axes(f, weight)
    except OSError:
        return None
    l, t, r, b = f.getbbox(text)
    img = Image.new("L", (r - l + 40, b - t + 40), 0)
    ImageDraw.Draw(img).text((20 - l, 20 - t), text, font=f, fill=255)
    m = (np.asarray(img) > 127).astype(np.uint8)
    n, cl, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    comps = [i for i in range(1, n) if stats[i, cv2.CC_STAT_HEIGHT] >= 0.3 * (b - t)]
    if not comps:
        return None
    heights = [stats[i, cv2.CC_STAT_HEIGHT] for i in comps]
    thick, ridge_cv = [], []
    for i in comps:
        mm = (cl == i).astype(np.uint8)
        cnts, _ = cv2.findContours(mm, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        per = sum(cv2.arcLength(c, True) for c in cnts)
        if per > 0:
            thick.append(2 * stats[i, cv2.CC_STAT_AREA] / per)
        dt = cv2.distanceTransform(mm, cv2.DIST_L2, 3)
        ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8))) & (dt > 1.0)
        if ridge.sum() > 5:
            v = dt[ridge]
            ridge_cv.append(float(v.std() / max(v.mean(), 1e-6)))
    left = min(stats[i, 0] for i in comps)
    right = max(stats[i, 0] + stats[i, 2] for i in comps)
    cap = f.getbbox("H")
    out = {"cap_h": float(np.percentile(heights, 85)), "ink_w": float(right - left), "thick": float(np.median(thick)),
           "ridge_cv": float(np.median(ridge_cv)) if ridge_cv else 0.0, "cap_ratio": (cap[3] - cap[1]) / 200.0}
    _FONT_CACHE[key] = out
    return out


def match_font(words: list[dict]) -> dict | None:
    """Ähnlichste Schrift der Bibliothek: Breite und Strichstärke relativ zur Buchstabenhöhe vergleichen.
    Schriften mit "auto_match": false im Manifest (Kursive, Schreib- und dünne Handschriften) bleiben außen vor:
    Schräglage und Serifen misst dieser Vergleich nicht, sie gewinnen sonst gegen die richtige Schrift
    (an 3 Referenzen geprüft: Caveat schlug Instrument Serif, Poppins Italic fast Montserrat)."""
    fonts = [f for f in read_json(ASSETS / "manifest.json")["fonts"] if f.get("auto_match", True)]
    words = [w for w in words if w["g"] and w["g"].get("thick") and w["g"]["n"] >= 2 and len(w["shown"]) >= 2][:40]
    if len(words) < 3:
        return None
    scored = []
    for font in fonts:
        weights = [400, 600, 800] if font.get("variable") else [font["weight"]]
        for wt in weights:
            errs, ratios = [], []
            for w in words:
                fm = _font_metrics(font, wt, w["shown"])
                if not fm:
                    continue
                g = w["g"]
                e_w = math.log((g["ink_w"] / g["cap_h"]) / (fm["ink_w"] / fm["cap_h"]))
                e_t = math.log((g["thick"] / g["cap_h"]) / (fm["thick"] / fm["cap_h"]))
                e_c = (g.get("ridge_cv") or 0) - fm["ridge_cv"]
                errs.append(e_w ** 2 + 1.5 * e_t ** 2 + 0.8 * e_c ** 2)
                ratios.append(g["cap_h"] / (fm["cap_h"] / 200.0))  # gemessene Höhe -> Schriftgröße
            if errs:
                scored.append((float(np.median(errs)), font, wt, float(np.median(ratios))))
    if not scored:
        return None
    scored.sort(key=lambda s: s[0])
    err, font, wt, size = scored[0]
    return {"id": font["id"], "family": font["family"], "weight": wt, "size": round(size),
            "fit": round(err, 3), "next": [{"id": s[1]["id"], "weight": s[2], "fit": round(s[0], 3)} for s in scored[1:4]]}


# ---------------------------------------------------------------- Auswertung

def _color_groups(hexes: list[str], tol: float = 14.0) -> list[dict]:
    """Farben zu Gruppen zusammenfassen (Delta E < tol); sortiert nach Häufigkeit."""
    groups: list[dict] = []
    for h in hexes:
        bgr = [int(h[5:7], 16), int(h[3:5], 16), int(h[1:3], 16)]
        lab = _lab(bgr)
        for g in groups:
            if np.linalg.norm(g["lab"] - lab) < tol:
                g["items"].append(bgr)
                g["n"] += 1
                break
        else:
            groups.append({"lab": lab, "items": [bgr], "n": 1})
    for g in groups:
        g["hex"] = _hex(np.median(np.array(g["items"]), axis=0))
    return sorted(groups, key=lambda g: -g["n"])


def _snap(hexcol: str | None) -> str | None:
    """Fast-Schwarz/-Weiß auf reine Werte runden (Kompressionsrauschen)."""
    if not hexcol:
        return hexcol
    L = _lab([int(hexcol[5:7], 16), int(hexcol[3:5], 16), int(hexcol[1:3], 16)])
    if math.hypot(L[1], L[2]) < 6:
        if L[0] < 8:
            return "#000000"
        if L[0] > 94:
            return "#FFFFFF"
    return hexcol


def _spoken_near(words: list[dict], t: float, window: float = 2.5) -> set[str]:
    return {_norm_word(w["text"]) for w in words if w["start"] - window <= t <= w["end"] + window}


def _is_caption_line(line: dict, spoken: set[str]) -> bool:
    ws = [_norm_word(w["text"]) for w in line["words"]]
    ws = [w for w in ws if w]
    if not ws:
        return False
    hit = 0
    for w in ws:
        if w in spoken or (len(w) >= 4 and any(len(s) >= 4 and (w in s or s in w) for s in spoken)):
            hit += 1
    return hit / len(ws) >= 0.5


def _captions(samples: list[dict], words: list[dict], H: int) -> dict:
    """Untertitel finden (Text, der dem Gesprochenen entspricht) und ihre Gestaltung zusammenfassen."""
    # Wie lange steht derselbe Text an derselben Stelle? Untertitel wechseln schnell, Textkarten/Titel bleiben stehen
    runs: dict[int, float] = {}
    open_tracks: list[dict] = []
    for s in samples:
        for ln in s["lines"]:
            key, cy = _norm_word(ln["text"]), (ln["y"] + ln["h"] / 2) / H
            tr = next((tr for tr in open_tracks if tr["key"] == key and abs(tr["cy"] - cy) < 0.03 and s["t"] - tr["last"] < 0.6), None)
            if tr is None:
                tr = {"key": key, "cy": cy, "first": s["t"], "last": s["t"], "lines": []}
                open_tracks.append(tr)
            tr["last"] = s["t"]
            tr["lines"].append(id(ln))
    for tr in open_tracks:
        for lid in tr["lines"]:
            runs[lid] = tr["last"] - tr["first"]
    cap_frames, others = [], []
    for s in samples:
        spoken = _spoken_near(words, s["t"]) if words else set()
        cl = [ln for ln in s["lines"] if ln["h"] >= 14 and runs.get(id(ln), 0) < 1.6
              and (_is_caption_line(ln, spoken) if words else True)]
        rest = [ln for ln in s["lines"] if ln not in cl and ln["h"] >= 14]
        if cl:
            cap_frames.append({"t": s["t"], "lines": cl})
        others.extend({"t": s["t"], **ln} for ln in rest)
    n_samples = max(1, len(samples))
    out: dict = {"found": len(cap_frames) >= max(3, 0.15 * n_samples), "share": round(len(cap_frames) / n_samples, 2)}
    if not out["found"]:
        out["overlays"] = _overlays(others, samples, H)
        return out
    cw = [{"shown": w["text"], "g": w["g"], "t": f["t"]} for f in cap_frames for ln in f["lines"] for w in ln["words"] if w["g"]]
    # Position: Mitte des Untertitelblocks
    centers = []
    for f in cap_frames:
        ys = [w["g"]["ink_cy"] for ln in f["lines"] for w in ln["words"] if w["g"]]
        if ys:
            centers.append(float(np.mean(ys)) / H)
    out["y"] = round(float(np.median(centers)), 3) if centers else None
    # Waagerecht: Mitte jeder Zeile (Untertitel stehen meist mittig, manche Stile seitlich neben dem Gesicht)
    xs = [(min(w["x"] for w in ln["words"]) + max(w["x"] + w["w"] for w in ln["words"])) / 2 / CANVAS_W
          for f in cap_frames for ln in f["lines"]]
    out["x"] = round(float(np.median(xs)), 3) if xs else 0.5
    out["lines"] = int(np.median([len(f["lines"]) for f in cap_frames]))
    per_frame = [sum(len(ln["words"]) for ln in f["lines"]) for f in cap_frames]
    out["words_per_caption"] = round(float(np.median(per_frame)), 1)
    out["max_words"] = int(max(1, min(6, round(float(np.percentile(per_frame, 75))))))
    multi_letter = [re.sub(r"[^A-Za-zÄÖÜäöüß]", "", w["shown"]) for w in cw]
    multi_letter = [m for m in multi_letter if len(m) >= 2]
    out["uppercase"] = sum(m.isupper() for m in multi_letter) > 0.7 * max(1, len(multi_letter))
    # Satzzeichen sichtbar? (Punkt/Komma am Wortende in einem nennenswerten Teil der Wörter)
    shown = [w["shown"] for w in cw if len(w["shown"]) >= 2]
    out["punctuation"] = (sum(bool(re.search(r"[.,!?]$", t)) for t in shown) >= 0.06 * len(shown)) if len(shown) >= 15 else None
    # Erscheinen die Wörter einzeln (wachsende Einblendung) oder als ganze Gruppe?
    grow = repl = 0
    for a, b in zip(cap_frames, cap_frames[1:]):
        if b["t"] - a["t"] > 0.4:
            continue
        wa = [_norm_word(w["text"]) for ln in a["lines"] for w in ln["words"]]
        wb = [_norm_word(w["text"]) for ln in b["lines"] for w in ln["words"]]
        if wa == wb:
            continue
        if len(wb) > len(wa) and wb[:len(wa)] == wa:
            grow += 1
        else:
            repl += 1
    out["reveal"] = grow > 0.6 * max(1, repl) and grow >= 3
    # Farben: häufigste Füllfarbe = Text, zweite je Einblendung genau einmal = gesprochenes Wort
    fills = _color_groups([w["g"]["fill"] for w in cw])
    main = fills[0]
    out["color"] = _snap(main["hex"])
    main_c = math.hypot(main["lab"][1], main["lab"][2])

    def dimmed(w) -> bool:
        """Gleiche (unbunte) Farbe wie der Text, nur deutlich dunkler: noch nicht gesprochenes, gedimmtes Wort."""
        lab = _lab(_bgr(w["g"]["fill"]))
        return main_c < 12 and main["lab"][0] > 70 and math.hypot(lab[1], lab[2]) < 12 and main["lab"][0] - lab[0] > 15

    # Gedimmte Wörter: in Einblendungen mit mehreren Wörtern ist ein Teil hell, der Rest grau
    dim_est, multi_frames, dim_frames = [], 0, 0
    for f in cap_frames:
        ws = [w for ln in f["lines"] for w in ln["words"] if w["g"]]
        if len(ws) < 2:
            continue
        multi_frames += 1
        dims = [w for w in ws if dimmed(w)]
        if dims and len(dims) < len(ws):
            dim_frames += 1
            for w in dims:
                bg = _lab(_bgr(w["g"]["layer"]))[0] if w["g"].get("layer") else 25.0
                span = main["lab"][0] - bg
                if span > 25:
                    dim_est.append((_lab(_bgr(w["g"]["fill"]))[0] - bg) / span)
    has_dim = bool(dim_est) and dim_frames >= 4 and dim_frames >= 0.25 * max(1, multi_frames)
    out["inactive_opacity"] = round(_clampf(float(np.median(dim_est)), 0.25, 0.85), 2) if has_dim else None
    active_hits, accent = [], []
    boxes_one = []
    for f in cap_frames:
        ws = [w for ln in f["lines"] for w in ln["words"] if w["g"]]
        boxed = [w for w in ws if w["g"]["edge"] == "box"]
        if len(boxed) == 1 and len(ws) >= 2:
            boxes_one.append(boxed[0]["g"]["box"])
    box_lab = _color_groups(boxes_one)[0]["lab"] if boxes_one else None
    for f in cap_frames:
        ws = [w for ln in f["lines"] for w in ln["words"] if w["g"]]
        if len(ws) < 2:
            continue
        # Füllfarbe = Kastenfarbe heißt: Wort mitten in der Animation falsch gemessen -> nicht werten
        diff = [w for w in ws if np.linalg.norm(_lab(_bgr(w["g"]["fill"])) - main["lab"]) > 20
                and not (box_lab is not None and np.linalg.norm(_lab(_bgr(w["g"]["fill"])) - box_lab) < 30)
                and not (has_dim and dimmed(w))]
        boxed = [w for w in ws if w["g"]["edge"] == "box"]
        if len(diff) == 1:
            active_hits.append(("fill", diff[0]["g"]["fill"]))
        if len(boxed) == 1:
            active_hits.append(("box", boxed[0]["g"]["box"]))
        accent.extend((w["g"]["fill"], _norm_word(w["text"])) for w in diff)
    multi = sum(1 for f in cap_frames if sum(len(ln["words"]) for ln in f["lines"]) >= 2)
    fill_hits = [c for k, c in active_hits if k == "fill"]
    box_hits = [c for k, c in active_hits if k == "box"]
    out["active_color"], out["active_bg"], out["emphasis_color"] = out["color"], None, None
    # Kasten hinter dem gesprochenen Wort: oft genug und immer in derselben Farbe (sonst ist es z. B. Kleidung
    # oder Wand hinter hellem Text)
    if box_hits and len(box_hits) >= max(4, 0.25 * multi):
        grp = _color_groups(box_hits)[0]
        if grp["n"] >= 0.6 * len(box_hits):
            out["active_bg"] = _snap(grp["hex"])
    bg_lab = _lab(_bgr(out["active_bg"])) if out["active_bg"] else None
    # Kasten-Farbe als Schriftfarbe gemessen (Wort mitten in der Animation) nicht als Akzent werten
    accent = [(c, wd) for c, wd in accent if bg_lab is None or np.linalg.norm(_lab(_bgr(c)) - bg_lab) > 25]

    def hue(lab):
        return math.degrees(math.atan2(lab[2], lab[1])) % 360

    def accent_color(exclude=None):
        def ok(g):
            if math.hypot(g["lab"][1], g["lab"][2]) < 28:  # Akzente sind kräftige Farben
                return False
            if exclude is not None:
                if np.linalg.norm(g["lab"] - exclude) < 20:
                    return False
                if math.hypot(exclude[1], exclude[2]) >= 20:  # gleicher Farbton wie das gesprochene Wort = Mischfarbe
                    dh = abs(hue(g["lab"]) - hue(exclude)) % 360
                    if min(dh, 360 - dh) < 25:
                        return False
            return True

        best = None
        for g in [g for g in _color_groups([c for c, _ in accent]) if ok(g)]:
            hits = [wd for c, wd in accent if np.linalg.norm(_lab(_bgr(c)) - g["lab"]) < 14]
            if (len(set(hits)) >= 2 or len(hits) >= 2) and (best is None or len(hits) > best[0]):
                best = (len(hits), g)
        return best[1] if best else None

    if fill_hits and len(fill_hits) >= 0.25 * multi:
        groups = _color_groups(fill_hits)
        out["active_color"] = _snap(groups[0]["hex"])
        g = accent_color(groups[0]["lab"])
        if g:
            out["emphasis_color"] = _snap(g["hex"])
    else:
        g = accent_color()
        if g:
            out["emphasis_color"] = _snap(g["hex"])
    # Alle Wörter im Kasten (statt nur das gesprochene)?
    boxed_all = [w for w in cw if w["g"]["edge"] == "box"]
    out["box_all"] = len(boxed_all) > 0.7 * len(cw)
    # Kontur: nur Wörter mit klarer Umgebung zählen (nicht "unknown", nicht im Kasten)
    clear = [w for w in cw if w["g"]["edge"] in ("stroke", "none")]
    strokes = [w["g"] for w in clear if w["g"]["edge"] == "stroke"]
    out["stroke_known"] = len(clear)
    if clear and len(strokes) >= 0.4 * len(clear):
        widths = [g["stroke_w"] for g in strokes if g["stroke_w"] >= 2]
        out["stroke_width"] = int(min(18, max(2, round(2 * float(np.percentile(widths, 25)))))) if widths else 6
        out["stroke_color"] = _snap(_color_groups([g["stroke"] for g in strokes])[0]["hex"])
    else:
        out["stroke_width"] = 0 if len(clear) >= 4 else None  # None = nicht sicher erkennbar
        out["stroke_color"] = None
    # Schrift nur an normalen Untertitel-Wörtern messen (Textfarbe, übliche Größe, über das ganze Video verteilt):
    # große oder farbige Hervorhebungen in anderer Schrift verfälschen sonst Form und Größe
    regular = [w for w in cw if np.linalg.norm(_lab(_bgr(w["g"]["fill"])) - main["lab"]) < 20]
    if regular:
        med = float(np.median([w["g"]["cap_h"] for w in regular]))
        regular = [w for w in regular if 0.7 * med <= w["g"]["cap_h"] <= 1.45 * med]
    out["font"] = match_font(regular[:: max(1, len(regular) // 40)])
    # Wortabstand: Lücke zwischen benachbarten Wörtern einer Zeile, in em der Schriftgröße. Die Komposition setzt
    # zusätzlich Innenabstand je Wort, die OCR-Rahmen sind etwas enger als die Buchstaben -> WORD_GAP_OFFSET abziehen
    gaps = []
    for f in cap_frames:
        for ln in f["lines"]:
            ws = sorted(ln["words"], key=lambda w: w["x"])
            gaps += [b["x"] - (a["x"] + a["w"]) for a, b in zip(ws, ws[1:]) if b["x"] > a["x"] + a["w"]]
    out["word_gap"] = None
    if len(gaps) >= 6 and out["font"]:
        out["word_gap"] = round(_clampf(float(np.median(gaps)) / out["font"]["size"] - WORD_GAP_OFFSET, 0.0, 0.6), 2)
    out["emphasis_font"] = None
    if out.get("emphasis_color"):
        e_lab = _lab(_bgr(out["emphasis_color"]))
        emph = [w for w in cw if np.linalg.norm(_lab(_bgr(w["g"]["fill"])) - e_lab) < 20]
        ef = match_font(emph) if len(emph) >= 3 else None
        if ef and out["font"] and ef["id"] != out["font"]["id"]:
            ef["scale"] = round(_clampf(ef["size"] / max(1, out["font"]["size"]), 1.0, 1.8), 2)
            out["emphasis_font"] = ef
    out["examples"] = sorted({f["t"] for f in cap_frames})[:: max(1, len(cap_frames) // 6)][:6]
    out["overlays"] = _overlays(others, samples, H)
    return out


def _bgr(hexcol: str) -> list[int]:
    return [int(hexcol[5:7], 16), int(hexcol[3:5], 16), int(hexcol[1:3], 16)]


def _readable(text: str) -> bool:
    """Sieht der erkannte Text nach Wörtern aus (und nicht nach Zeichensalat halb eingeblendeter Schrift)?"""
    t = text.strip()
    letters = sum(ch.isalpha() or ch in " .,!?" for ch in t)
    return len(t) >= 4 and letters >= 0.9 * len(t) and any(sum(ch.isalpha() for ch in w) >= 4 for w in t.split())


def _overlays(lines: list[dict], samples: list[dict], H: int) -> dict:
    """Text, der nicht gesprochen wird: feste Einblendungen (Titel, Textkarten) und Wasserzeichen."""
    tracks: list[dict] = []
    for ln in sorted(lines, key=lambda l: l["t"]):
        key = _norm_word(ln["text"])
        if len(key) < 4:  # kurze OCR-Fetzen (z. B. halb getippte Wörter) sind keine Einblendung
            continue
        cy = (ln["y"] + ln["h"] / 2) / H
        for tr in tracks:
            if abs(tr["cy"] - cy) < 0.04 and (tr["key"] == key or key in tr["key"] or tr["key"] in key) and ln["t"] - tr["end"] < 0.6:
                tr["end"] = ln["t"]
                tr["n"] += 1
                tr["fills"] += [w["g"]["fill"] for w in ln["words"] if w["g"]]
                tr["boxes"] += [w["g"]["box"] for w in ln["words"] if w["g"] and w["g"]["edge"] == "box"]
                break
        else:
            tracks.append({"key": key, "text": ln["text"], "cy": cy, "start": ln["t"], "end": ln["t"], "n": 1,
                           "h": ln["h"], "fills": [w["g"]["fill"] for w in ln["words"] if w["g"]],
                           "boxes": [w["g"]["box"] for w in ln["words"] if w["g"] and w["g"]["edge"] == "box"]})
    n = max(1, len(samples))
    duration = samples[-1]["t"] if samples else 1
    marks, cards = [], []
    for tr in tracks:
        if tr["n"] >= 0.6 * n:
            marks.append(tr["text"])
        elif tr["n"] >= 4 and _readable(tr["text"]):
            cards.append({"text": tr["text"][:60], "start": tr["start"], "end": tr["end"], "y": round(tr["cy"], 3),
                          "height": round(tr["h"]), "n": tr["n"],
                          "color": _snap(_color_groups(tr["fills"])[0]["hex"]) if tr["fills"] else None,
                          "box": _snap(_color_groups(tr["boxes"])[0]["hex"]) if len(tr["boxes"]) >= 0.5 * max(1, len(tr["fills"])) else None})
    return {"watermarks": marks[:5], "cards": cards[:20],
            "cards_per_min": round(len(cards) / max(duration / 60, 0.25), 1)}


def _speaker_shots(samples: list[dict], shots: list[dict], H: int) -> list[dict]:
    """Jede Einstellung einordnen: Sprecher (dasselbe Gesicht wie in den meisten Einstellungen), anderes Gesicht
    (z. B. Personen in der B-Roll) oder kein Gesicht."""
    out = []
    for sh in shots:
        ss = [x for x in samples if sh["start"] <= x["t"] < sh["end"]]
        fs = [x for x in ss if x["face"]]
        info = {"start": sh["start"], "end": sh["end"], "n": len(ss)}
        if ss and len(fs) >= 0.5 * len(ss):
            info.update(h=float(np.median([x["face"][3] / H for x in fs])),
                        cx=float(np.median([(x["face"][0] + x["face"][2] / 2) / CANVAS_W for x in fs])),
                        hist=np.mean([x["face_hist"] for x in fs if x["face_hist"]], axis=0) if any(x["face_hist"] for x in fs) else None)
        out.append(info)
    faced = [o for o in out if "h" in o and o["hist"] is not None]
    if not faced:
        for o in out:
            o["kind"] = "noface" if "h" not in o else "other"
        return out
    # Sprecher = Einstellungen, deren Gesicht der zeitlich gewichteten Mehrheit ähnelt
    import cv2

    def sim(a, b):
        return float(cv2.compareHist(a.astype(np.float32), b.astype(np.float32), cv2.HISTCMP_BHATTACHARYYA))

    best = None
    for cand in faced:
        support = sum(o["end"] - o["start"] for o in faced if sim(o["hist"], cand["hist"]) < 0.35
                      and 0.55 < o["h"] / cand["h"] < 1.8)
        if best is None or support > best[0]:
            best = (support, cand)
    ref_hist = best[1]["hist"]
    same = [o for o in faced if sim(o["hist"], ref_hist) < 0.35]
    ref_h = float(np.median([o["h"] for o in same]))  # typische Gesichtsgröße des Sprechers
    for o in out:
        if "h" not in o:
            o["kind"] = "noface"
        elif o["hist"] is not None and sim(o["hist"], ref_hist) < 0.35 and 0.68 < o["h"] / ref_h < 1.5:
            o["kind"] = "speaker"
        else:
            o["kind"] = "other"
    for o in out:
        o.pop("hist", None)
    return out


def _zooms(samples: list[dict], sk: list[dict], H: int, duration: float) -> dict:
    """Sprünge der Gesichtsgröße an Schnitten zwischen zwei Sprecher-Einstellungen (Punch-in, Jumpcut-Zoom)
    und weiche Zoomfahrten innerhalb einer Einstellung."""
    def fh(t0, t1):
        v = [s["face"][3] / H for s in samples if s["face"] and t0 <= s["t"] <= t1]
        return float(np.median(v)) if v else None

    jumps = []
    for a, b in zip(sk, sk[1:]):
        if a["kind"] != "speaker" or b["kind"] != "speaker":
            continue
        c = b["start"]
        ha, hb = fh(max(a["start"], c - 0.6), c - 0.05), fh(c + 0.05, min(b["end"], c + 0.6))
        if ha and hb:
            r = hb / ha
            if abs(math.log(r)) >= 0.04:
                jumps.append({"t": round(c, 2), "ratio": round(r, 3)})
    for sh in sk:  # schnelle Zoom-Animation ohne Schnitt: Gesicht wächst/schrumpft binnen ~0,25 s um >= 10 %
        if sh["kind"] != "speaker":
            continue
        pts = [s for s in samples if s["face"] and sh["start"] + 0.05 <= s["t"] <= sh["end"] - 0.05]
        for a, b in zip(pts, pts[1:]):
            if b["t"] - a["t"] <= 0.3:
                r = b["face"][3] / a["face"][3]
                if abs(math.log(r)) >= math.log(1.1) and not any(abs(j["t"] - b["t"]) < 0.6 for j in jumps):
                    jumps.append({"t": round(b["t"], 2), "ratio": round(r, 3), "anim": True})
    jumps.sort(key=lambda j: j["t"])
    pushes = 0
    for sh in sk:
        if sh["kind"] != "speaker" or sh["end"] - sh["start"] < 1.5:
            continue
        pts = [(s["t"], math.log(s["face"][3])) for s in samples if s["face"] and sh["start"] + 0.1 <= s["t"] <= sh["end"] - 0.1]
        if len(pts) >= 5:
            tt, ll = np.array(pts).T
            slope = np.polyfit(tt, ll, 1)[0]
            if abs(slope * (tt[-1] - tt[0])) >= 0.05:
                pushes += 1
    mags = [max(j["ratio"], 1 / j["ratio"]) for j in jumps]
    dirs = [j["ratio"] > 1 for j in jumps]
    alt = sum(1 for a, b in zip(dirs, dirs[1:]) if a != b) / max(1, len(dirs) - 1) if len(dirs) >= 3 else 0.0
    small = [m for m in mags if m < 1.11]
    big = [m for m in mags if m >= 1.11]
    minutes = max(duration / 60, 0.25)
    return {"jumps": jumps, "per_min": round((len(big) + pushes) / minutes, 1), "pushes": pushes,
            "strength": round(float(np.percentile(big, 30)), 2) if big else 1.18,  # Zoomfahrten addieren sich oft dazu
            "jumpcut": len(small) >= 3 and alt >= 0.5,
            "jumpcut_strength": round(float(np.median(small)), 3) if small else None,
            "jumps_per_min": round(len(jumps) / minutes, 1)}


def _brolls(sk: list[dict], duration: float) -> dict:
    """Einstellungen ohne den Sprecher = Zwischenschnitte (B-Roll), sofern sonst ein Sprecher zu sehen ist."""
    speaker = sum(o["end"] - o["start"] for o in sk if o["kind"] == "speaker")
    if speaker < 0.3 * max(duration, 1e-6):
        return {"talking_head": False, "count": 0, "share": 0.0, "per_min": 0.0, "avg_len": None}
    segs = []
    for o in sk:
        if o["kind"] == "speaker":
            continue
        if segs and o["start"] - segs[-1][1] < 0.05:
            segs[-1][1] = o["end"]
        else:
            segs.append([o["start"], o["end"]])
    segs = [(a, b) for a, b in segs if b - a >= 0.5]
    total = sum(b - a for a, b in segs)
    minutes = max(duration / 60, 0.25)
    return {"talking_head": True, "count": len(segs), "share": round(total / max(duration, 1e-6), 2),
            "per_min": round(len(segs) / minutes, 1), "avg_len": round(total / len(segs), 2) if segs else None,
            "segments": [[round(a, 2), round(b, 2)] for a, b in segs[:40]]}


def _audio(ref: Reference, words: list[dict]) -> dict:
    """Sprechtempo, Pausen und Musik. Pegel wie in der Medienbibliothek gemessen (Stimme: Mittel der aktiven
    400-ms-Fenster), Musik: Energie in den Sprechpausen -> Musikpegel relativ zur Stimme in dB."""
    from .transcribe import load_wav

    if not words:
        return {"speech": False}
    x, sr = load_wav(ref.audio)
    hop, win = sr // 100, int(sr * 0.4)
    p10 = np.convolve(x ** 2, np.ones(hop) / hop, mode="valid")[::hop] + 1e-12       # Leistung je 10 ms
    p400 = np.convolve(x ** 2, np.ones(win) / win, mode="valid")[::hop] + 1e-12 if len(x) > win else p10
    db400 = 10 * np.log10(p400)
    active = db400[db400 > db400.max() - 30]
    voice = float(10 * np.log10(np.mean(10 ** (active / 10))))
    span = words[-1]["end"] - words[0]["start"]
    gaps = [b["start"] - a["end"] for a, b in zip(words, words[1:])]
    gap_p = [p10[int((a["end"] + 0.06) * 100):int((b["start"] - 0.06) * 100)] for a, b in zip(words, words[1:])
             if b["start"] - a["end"] >= 0.25]
    gap_p = np.concatenate(gap_p) if gap_p else np.array([])
    out = {"speech": True, "wpm": round(len(words) / max(span / 60, 0.1)),
           "gap_p90": round(float(np.percentile(gaps, 90)), 2) if gaps else None,
           "pauses_per_min": round(sum(1 for g in gaps if g >= 0.4) / max(span / 60, 0.1), 1), "voice_level": round(voice, 1)}
    if len(gap_p) >= 20:
        # unteres Drittel: Effekte und Ausklang der Stimme in den Pausen nicht mitzählen
        gap_db = float(10 * np.log10(np.percentile(gap_p, 30)))
        rel = gap_db - voice
        out["music"] = gap_db > -50 and rel > -35
        out["music_level"] = round(max(-30.0, min(-6.0, rel)), 1) if out["music"] else None
        out["gap_level"] = round(gap_db, 1)
    else:
        out["music"], out["music_level"] = None, None  # kaum Pausen: nicht messbar
    return out


def _frame(smalls: list) -> dict:
    """Liegt das Video als kleinere Karte auf einer einfarbigen Fläche (meist Schwarz)? Ränder je Seite in
    Bildanteilen und die Farbe der Fläche."""
    if not smalls:
        return {"inset": False}
    picks = smalls[:: max(1, len(smalls) // 60)]
    # Flächenfarbe: Median der vier Ecken über alle Bilder
    corners = np.array([img[y, x] for img in picks for y in (0, 1, -2, -1) for x in (0, 1, -2, -1)], np.float32)
    bg = np.median(corners, axis=0)
    margins = []
    for img in picks:
        diff = np.abs(img.astype(np.float32) - bg).mean(axis=2)  # Abstand jedes Pixels zur Flächenfarbe
        rows, cols = diff.mean(axis=1) < 12, diff.mean(axis=0) < 12

        def lead(a):
            n = 0
            for v in a:
                if not v:
                    break
                n += 1
            return n / len(a)

        margins.append([lead(rows), lead(rows[::-1]), lead(cols), lead(cols[::-1])])
    m = np.median(np.array(margins), axis=0)
    inset = bool(min(m[2], m[3]) >= 0.02 and min(m[0], m[1]) >= 0.03 and max(m) < 0.35)
    return {"inset": inset, "top": round(float(m[0]), 3), "bottom": round(float(m[1]), 3),
            "left": round(float(m[2]), 3), "right": round(float(m[3]), 3), "bg": _snap(_hex(bg))}


def _look(samples: list[dict], smalls: list, H: int, frame: dict | None = None) -> dict | None:
    """Farbstimmung aus Bildern mit Sprecher; Texte (und ein Rand um das Video) werden ausgeblendet."""
    ds = []
    for s, img in zip(samples, smalls):
        if not s["face"]:
            continue
        k = img.shape[1] / CANVAS_W
        mask = np.ones(img.shape[:2], bool)
        if frame and frame.get("inset"):
            h, w = mask.shape
            mask[:int(h * frame["top"]) + 2] = False
            mask[h - int(h * frame["bottom"]) - 2:] = False
            mask[:, :int(w * frame["left"]) + 2] = False
            mask[:, w - int(w * frame["right"]) - 2:] = False
        for ln in s["lines"]:
            x0, y0 = int((ln["x"] - 10) * k), int((ln["y"] - 10) * k)
            x1, y1 = int((ln["x"] + ln["w"] + 10) * k), int((ln["y"] + ln["h"] + 10) * k)
            mask[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
        face = tuple(v * k for v in s["face"])
        ds.append(grade.describe(img, face, mask))
    if not ds:
        return None
    return grade.merge_descriptions(ds[:: max(1, len(ds) // 40)])


def _hf_measure(args: list[str]) -> dict:
    from .common import HYPERFRAMES

    p = subprocess.run([str(HYPERFRAMES), "measure", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, cwd=ROOT)
    start = p.stdout.find("{")
    if p.returncode != 0 or start < 0:
        raise RuntimeError(f"hyperframes measure {args[0]} fehlgeschlagen: {(p.stderr or p.stdout).strip()[-300:]}")
    return json.loads(p.stdout[start:])


def _pictures(ref: Reference, samples: list[dict], smalls: list, examples: list[float]) -> None:
    """Übersicht (12 Bilder), Vorschaubild und Ausschnitte der Untertitel für das Board."""
    import cv2

    fd = ref.frames_dir
    fd.mkdir(parents=True, exist_ok=True)
    if not smalls:
        return
    pick = [smalls[i] for i in np.linspace(0, len(smalls) - 1, min(12, len(smalls))).astype(int)]
    times = [samples[i]["t"] for i in np.linspace(0, len(smalls) - 1, min(12, len(smalls))).astype(int)]
    h = max(p.shape[0] for p in pick)
    tiles = []
    for p, t in zip(pick, times):
        tile = np.zeros((h + 24, p.shape[1], 3), np.uint8)
        tile[:p.shape[0]] = p
        cv2.putText(tile, f"{t:.1f}s", (6, h + 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (220, 220, 220), 1, cv2.LINE_AA)
        tiles.append(tile)
    while len(tiles) % 6:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + 6]) for i in range(0, len(tiles), 6)]
    cv2.imwrite(str(fd / "overview.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
    mid = next((smalls[i] for i in range(len(samples) // 3, len(samples)) if samples[i]["face"]), smalls[len(smalls) // 2])
    cv2.imwrite(str(fd / "thumb.jpg"), mid, [cv2.IMWRITE_JPEG_QUALITY, 85])
    # Untertitel-Ausschnitte in voller Auflösung
    crops = []
    cap = cv2.VideoCapture(str(ref.video))
    for t in examples:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        fr = cv2.resize(fr, (CANVAS_W, round(fr.shape[0] * CANVAS_W / fr.shape[1])))
        s = next((s for s in samples if abs(s["t"] - t) < 0.01), None)
        if not s or not s["lines"]:
            continue
        y0 = int(min(ln["y"] for ln in s["lines"]) - 40)
        y1 = int(max(ln["y"] + ln["h"] for ln in s["lines"]) + 40)
        crops.append(fr[max(0, y0):min(fr.shape[0], y1)])
    cap.release()
    if crops:
        w = CANVAS_W
        sheet = np.vstack([np.vstack([c, np.full((8, w, 3), 30, np.uint8)]) for c in crops])
        sheet = cv2.resize(sheet, (540, round(sheet.shape[0] * 540 / w)))
        cv2.imwrite(str(fd / "captions.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])


def analyze(ref: Reference, progress=None) -> dict:
    """Referenz komplett vermessen; Ergebnis in analysis.json (mit Zusammenfassung und Gestaltungsvorschlag)."""
    from . import transcribe as tr

    def step(p, msg):
        if progress:
            progress(p, msg)

    video = ref.video
    if video is None:
        raise RuntimeError("Keine Videodatei in der Referenz.")
    info = ffprobe(video)
    duration = min(info["duration"], MAX_SECONDS)
    step(3, "Ton und Sprache auswerten")
    words = []
    if info.get("has_audio"):
        if not ref.audio.exists():
            ffmpeg("-i", video, "-t", f"{duration:.2f}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", ref.audio)
        if not ref.transcript.exists():
            tr.transcribe(ref)
        words = [w for w in read_json(ref.transcript)["words"] if w["start"] <= duration]
    step(10, "Bilder und Texte auswerten")
    sm = _sample(video, progress, 10, 70)
    samples, smalls = sm["samples"], sm["smalls"]
    H = samples[0]["H"] if samples else CANVAS_H
    step(72, "Schnitte messen")
    cuts = _hf_measure(["cuts", str(video), "--end", f"{duration:.2f}"])
    step(78, "Untertitel und Zooms auswerten")
    caps = _captions(samples, words, H)
    sk = _speaker_shots(samples, cuts["shots"], H)
    zooms = _zooms(samples, sk, H, duration)
    brolls = _brolls(sk, duration)
    audio = _audio(ref, words) if words else {"speech": False}
    frame = _frame(smalls)
    look = _look(samples, smalls, H, frame)
    step(90, "Übersicht erstellen")
    _pictures(ref, samples, smalls, caps.get("examples", []))
    minutes = max(duration / 60, 0.25)
    a = {
        "version": 1, "analyzed": time.time(), "duration": round(duration, 2),
        "width": info.get("width"), "height": info.get("height"), "vertical": (info.get("height") or 0) > (info.get("width") or 0),
        "cuts": {"count": len(cuts["cuts"]), "per_min": round(len(cuts["cuts"]) / minutes, 1),
                 "avg_shot": round(duration / max(1, len(cuts["shots"])), 2)},
        "captions": caps, "zooms": zooms, "broll": brolls, "audio": audio, "look": look, "frame": frame,
    }
    a["design"] = propose(a)
    a["summary"] = summarize(a)
    write_json(ref.analysis_path, a)
    step(100, "Fertig")
    return a


# ---------------------------------------------------------------- Übersetzen in die eigene Gestaltung

def _clampf(v, lo, hi):
    return max(lo, min(hi, v))


def propose(a: dict) -> dict:
    """Messwerte -> Einstellungen der Pipeline (Vorlage, Untertitel, Zooms, B-Roll, Ton, Tempo)."""
    c, z, b, au = a["captions"], a["zooms"], a["broll"], a["audio"]
    d: dict = {"base_style": "default", "caption": {}, "emphasis": {}, "bullet": {}, "zoom": {}, "broll": {},
               "sound": {}, "notes": []}
    if c.get("found"):
        if c.get("active_bg"):
            d["base_style"] = "karaoke-pille"
        elif not c["uppercase"] and not c.get("stroke_width"):
            d["base_style"] = "minimal"  # ruhige Untertitel: normale Schreibweise, ohne Kontur, weich einblenden
        elif c.get("max_words", 3) <= 1:
            d["base_style"] = "wort-fuer-wort"
        cap = d["caption"]
        f = c.get("font")
        if f:
            d["font"] = {"id": f["id"], "weight": f["weight"]}
            cap["size"] = int(_clampf(f["size"], 36, 180))
        cap["uppercase"] = c["uppercase"]
        cap["max_words"] = c["max_words"]
        cap["color"] = c["color"]
        cap["active_color"] = c["active_color"]
        cap["active_bg"] = c.get("active_bg")
        if c.get("stroke_width") is not None:
            cap["stroke_width"] = c["stroke_width"]
            if c.get("stroke_color"):
                cap["stroke_color"] = c["stroke_color"]
        if c.get("y") is not None:
            cap["y"] = round(_clampf(c["y"], 0.3, 0.66), 3)
            if c["y"] > 0.66:
                d["notes"].append("Untertitel stehen in der Referenz tiefer, als TikTok/Instagram frei lassen – auf die "
                                  "unterste sichere Position gesetzt.")
            elif c["y"] < 0.3:
                d["notes"].append("Untertitel stehen in der Referenz sehr weit oben – auf die oberste sichere Position gesetzt.")
        if abs(c.get("x", 0.5) - 0.5) >= 0.06:
            cap["x"] = round(_clampf(c["x"], 0.3, 0.7), 3)
            cap["max_width"] = 0.5
        # gedimmte Folgewörter nur, wenn gemessen (die Grundvorlage „Minimal“ dimmt sonst von sich aus)
        cap["inactive_opacity"] = c.get("inactive_opacity") or 1.0
        if c.get("punctuation") is not None:
            cap["strip_punct"] = not c["punctuation"]
        if c.get("word_gap") is not None:
            cap["word_gap"] = c["word_gap"]
        if c.get("reveal"):
            cap["animation"] = "reveal"
        if c.get("active_color") == c.get("color") and not c.get("active_bg"):
            cap["active_scale"] = 1.0
        if c.get("emphasis_color"):
            d["emphasis"]["color"] = c["emphasis_color"]
            if c.get("emphasis_font"):
                d["emphasis"].update(font=c["emphasis_font"]["id"], scale=c["emphasis_font"]["scale"])
        if c.get("box_all"):
            d["notes"].append("In der Referenz liegt jedes Wort auf einem Kasten – das gibt es als Vorlage noch nicht; "
                              "übernommen ist nur die Farbe für das gesprochene Wort.")
    else:
        d["notes"].append("Keine mitlaufenden Untertitel erkannt – Untertitel-Gestaltung bleibt wie in der Grundvorlage.")
    cards = (c.get("overlays") or {}).get("cards") or []
    if cards:
        ys = [k["y"] for k in cards]
        d["bullet"].update(y=round(_clampf(float(np.median(ys)), 0.12, 0.6), 3))
        boxes = [k["box"] for k in cards if k.get("box")]
        if boxes:
            color = next((k["color"] for k in cards if k.get("color")), "#111111")
            from .compose import readable  # gemessene Schriftfarbe kann der Kartenfarbe gleichen (Weiß auf Weiß)
            d["bullet"].update(look="box", bg=boxes[0], color=readable(color, boxes[0]))
        else:
            d["bullet"].update(look="plain", color=next((k["color"] for k in cards if k.get("color")), "#FFFFFF"))
    if z["per_min"] >= 0.5:
        d["zoom"].update(enabled=True, strength=round(_clampf(z["strength"], 1.05, 1.4), 2))
        if z["jumpcut"]:
            d["zoom"].update(jumpcut=True, jumpcut_strength=round(_clampf(z["jumpcut_strength"] or 1.07, 1.03, 1.15), 2))
    else:
        d["zoom"]["enabled"] = False
    if b.get("count"):
        avg = b["avg_len"] or 2.5
        d["broll"].update(enabled=True, mode="full", min_len=round(_clampf(avg * 0.7, 1.0, 4.0), 1),
                          max_len=round(_clampf(avg * 1.4, 1.8, 7.0), 1))
    elif b.get("talking_head"):
        d["broll"]["enabled"] = False
    if au.get("music") and au.get("music_level") is not None:
        d["sound"]["music_level"] = au["music_level"]
    d["pace"] = {
        "cuts_per_min": a["cuts"]["per_min"], "zooms_per_min": z["per_min"], "broll_per_min": b.get("per_min", 0),
        "cards_per_min": (c.get("overlays") or {}).get("cards_per_min", 0), "wpm": au.get("wpm"),
        "max_gap": round(_clampf((au.get("gap_p90") or 0.3) + 0.05, 0.12, 0.5), 2) if au.get("gap_p90") else None,
        "music": au.get("music"),
    }
    d["look"] = a.get("look")
    fr = a.get("frame") or {}
    if fr.get("inset"):
        h = 1 - fr["top"] - fr["bottom"]
        d["frame"] = {"enabled": True, "width": round(_clampf(1 - fr["left"] - fr["right"], 0.6, 1.0), 3),
                      "height": round(_clampf(h, 0.4, 1.0), 3), "y": round(_clampf(fr["top"] + h / 2, 0.3, 0.7), 3),
                      "bg": fr.get("bg") or "#000000"}
    else:
        d["frame"] = {"enabled": False}
    return d


def _de(v: float, nd: int = 1) -> str:
    return f"{v:.{nd}f}".replace(".", ",")


def _color_name(hexcol: str | None) -> str:
    if not hexcol:
        return "–"
    L, A, B = _lab(_bgr(hexcol))
    C = math.hypot(A, B)
    if C < 10:
        return "weiß" if L > 85 else "schwarz" if L < 20 else "grau"
    hue = (math.degrees(math.atan2(B, A)) + 360) % 360
    for limit, name in ((25, "rosa" if L > 65 else "rot"), (50, "rot"), (75, "orange"), (105, "gelb"),
                        (160, "grün"), (230, "türkis"), (300, "blau"), (345, "lila"), (360, "rosa")):
        if hue < limit:
            return name
    return "farbig"


def summarize(a: dict) -> list[str]:
    c, z, b, au, d = a["captions"], a["zooms"], a["broll"], a["audio"], a["design"]
    out = []
    cpm = a["cuts"]["per_min"]
    out.append(f"Schnitt: {_de(cpm, 0)} Schnitte pro Minute – im Schnitt alle {_de(a['cuts']['avg_shot'])} s ein neues Bild.")
    if c.get("found"):
        f = c.get("font") or {}
        wpc = c["words_per_caption"]
        parts = ["einzelne Wörter" if c["max_words"] <= 1 else
                 "meist einzelne Wörter, manchmal zwei" if wpc < 1.5 else f"{_de(wpc, 0)} Wörter je Einblendung",
                 "Großbuchstaben" if c["uppercase"] else "normale Schreibweise"]
        if f:
            parts.append(f"Schrift ähnlich {f['family']} (~{f['size']} px)")
        parts.append(f"Text {_color_name(c['color'])}")
        if c.get("active_bg"):
            parts.append(f"gesprochenes Wort mit {_color_name(c['active_bg'])}em Hintergrund")
        elif c["active_color"] != c["color"]:
            parts.append(f"gesprochenes Wort {_color_name(c['active_color'])}")
        if c.get("stroke_width"):
            parts.append(f"{_color_name(c.get('stroke_color'))}e Kontur")
        elif c.get("stroke_width") == 0:
            parts.append("ohne Kontur")
        if c.get("y") is not None:
            parts.append(f"Höhe {round(c['y'] * 100)} % des Bildes")
        if c.get("word_gap") is not None and c["word_gap"] < 0.12:
            parts.append("sehr enger Wortabstand")
        if abs(c.get("x", 0.5) - 0.5) >= 0.06:
            parts.append("seitlich " + ("rechts" if c["x"] > 0.5 else "links") + " neben dem Gesicht")
        if c.get("inactive_opacity"):
            parts.append(f"noch nicht gesprochene Wörter gedimmt (~{round(c['inactive_opacity'] * 100)} %)")
        if c.get("reveal"):
            parts.append("Wörter erscheinen beim Sprechen")
        out.append("Untertitel: " + ", ".join(parts) + ".")
        if c.get("emphasis_color"):
            ef = c.get("emphasis_font") or {}
            extra = f", Schrift ähnlich {ef['family']}" if ef and ef.get("id") != f.get("id") else ""
            out.append(f"Hervorgehobene Wörter: {_color_name(c['emphasis_color'])}{extra}.")
    else:
        out.append("Untertitel: keine mitlaufenden Untertitel erkannt.")
    cards = (c.get("overlays") or {}).get("cards") or []
    if cards:
        # Beispiel: am liebsten ein Text aus mehreren richtigen Wörtern, sonst der am längsten sichtbare
        ex = max(cards, key=lambda k: (sum(len(w) >= 3 for w in k["text"].split()) >= 2, k.get("n", 0), len(k["text"])))
        out.append(f"Texteinblendungen außerhalb der Untertitel: {len(cards)} (z. B. „{ex['text'][:40]}“).")
    if z["per_min"] >= 0.5:
        kind = "Jumpcut-Zooms (abwechselnd näher und weiter)" if z["jumpcut"] else "Punch-in-Zooms"
        out.append(f"Zooms: {_de(z['per_min'])} pro Minute, {kind}, Stärke {_de(z['strength'], 2)}×.")
    else:
        out.append("Zooms: kaum oder keine.")
    if b.get("talking_head"):
        if b["count"]:
            out.append(f"B-Roll: {b['count']} Zwischenschnitte ({_de(b['per_min'])} pro Minute), je etwa {_de(b['avg_len'])} s, "
                       f"{round(b['share'] * 100)} % der Zeit.")
        else:
            out.append("B-Roll: keine Zwischenschnitte, der Sprecher ist durchgehend zu sehen.")
    else:
        out.append("Kein durchgehender Sprecher im Bild – Zooms und B-Roll sind nur bedingt übertragbar.")
    if au.get("speech"):
        tempo = "schnell" if au["wpm"] >= 175 else "ruhig" if au["wpm"] < 135 else "mittel"
        gaps = "Pausen sehr eng geschnitten" if (au.get("gap_p90") or 1) < 0.25 else "mit natürlichen Pausen"
        out.append(f"Sprechtempo: {au['wpm']} Wörter pro Minute ({tempo}), {gaps}.")
        if au.get("music"):
            out.append(f"Musik: ja, etwa {_de(-au['music_level'], 0)} dB leiser als die Stimme.")
        elif au.get("music") is False:
            out.append("Musik: keine (oder kaum hörbar).")
    fr = a.get("frame") or {}
    if fr.get("inset"):
        out.append(f"Bildaufbau: Video als abgerundete Karte auf {_color_name(fr.get('bg') or '#000000')}em Grund "
                   f"(Rand oben {round(fr['top'] * 100)} %, seitlich {round(fr['left'] * 100)} %).")
    lk = a.get("look")
    if lk:
        warm = lk.get("skin_b", lk["b"]) - 0.6 * lk.get("skin_a", lk["a"])
        # Sättigung an der Haut messen: der Bildmittelwert hängt vor allem am (oft grauen) Hintergrund
        if "skin_a" in lk:
            sat = "kräftige Farben" if math.hypot(lk["skin_a"], lk["skin_b"]) > 30 else \
                "entsättigt" if math.hypot(lk["skin_a"], lk["skin_b"]) < 15 else "natürliche Sättigung"
        else:
            sat = "kräftige Farben" if lk["C"] > 22 else "entsättigt" if lk["C"] < 8 else "natürliche Sättigung"
        words = ["warm" if warm > 8 else "kühl" if warm < 1 else "neutral", sat,
                 "kontrastreich" if lk["hi"] - lk["lo"] > 88 else "weich/flach" if lk["hi"] - lk["lo"] < 62 else "normaler Kontrast"]
        if lk["lo"] > 12:
            words.append("angehobene Schwarztöne (Film-Look)")
        out.append("Farbe: " + ", ".join(words) + ".")
    out.extend(d.get("notes", []))
    return out


def save_style(ref: Reference, name: str | None = None) -> str:
    """Analyse als Stil-Vorlage speichern (styles/ref-<id>.json); Grundlage ist die passendste vorhandene Vorlage."""
    a = ref.analysis()
    if not a:
        raise RuntimeError("Referenz ist noch nicht analysiert.")
    d = a["design"]
    base = read_json(STYLES / f"{d['base_style']}.json") or read_json(STYLES / "default.json")
    sid = style_id(ref.name)
    info = ref.info()
    style = {k: v for k, v in base.items() if k not in ("id", "order", "name", "description")}
    for sec in ("caption", "emphasis", "bullet", "zoom", "broll", "frame"):
        merged = {**(style.get(sec) or {}), **{k: v for k, v in (d.get(sec) or {}).items()}}
        if merged:
            style[sec] = merged
    if d.get("font"):
        style["font"] = dict(d["font"])
    title = name or info.get("title") or ref.name
    style.update(id=sid, order=50, name=f"Referenz: {title[:44]}",
                 description=" ".join(a["summary"][1:3])[:220] or "Aus einem Referenzvideo übernommen.",
                 reference={"id": ref.name, "url": info.get("url", ""), "platform": info.get("platform", "")})
    write_json(STYLES / f"{sid}.json", style)
    return sid


def apply(ref: Reference, proj: Project, progress=None, colors: bool = True) -> dict:
    """Referenz-Stil auf ein Projekt anwenden: Vorlage, an das eigene Material angepasster Filter, Musikpegel."""
    from . import compose

    a = ref.analysis()
    if not a:
        raise RuntimeError("Referenz ist noch nicht analysiert.")
    sf = STYLES / f"{style_id(ref.name)}.json"
    # Vorlage fehlt oder stammt aus einer älteren Analyse -> neu speichern
    sid = save_style(ref) if not sf.exists() or sf.stat().st_mtime < ref.analysis_path.stat().st_mtime else style_id(ref.name)
    edit = read_json(proj.edit)
    old = edit.get("design") or {}
    design = {"style": sid, "sound": dict(old.get("sound") or {}), "grade": dict(old.get("grade") or {})}
    if a["design"]["sound"].get("music_level") is not None:
        design["sound"]["music_level"] = a["design"]["sound"]["music_level"]
    result = {"style": sid}
    if colors and a.get("look") and proj.base_video.exists():
        if progress:
            progress(20, "Farben an die Referenz angleichen")
        # fremdes Material: motivabhängige Werte kaum werten, Korrekturen vorsichtig begrenzen
        g = grade.match(proj, a["look"], grade.sample_time(edit), old.get("grade"),
                        progress=(lambda m: progress(50, m)) if progress else None, weights=grade.STYLE_W, limit=0.35)
        result["match"] = g.pop("match")
        design["grade"] = {k: v for k, v in g.items() if v is not None and (k == "look" or grade.GRADE_DEFAULTS.get(k) != v)}
        result["grade"] = design["grade"]
    edit["design"] = design
    from .common import write_json as _w
    _w(proj.edit, edit)
    if progress:
        progress(90, "Komposition aktualisieren")
    compose.compose(proj)
    return result
