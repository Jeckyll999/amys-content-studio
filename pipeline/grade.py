"""Filter und Farbkorrektur (Phase 5) über die Echtzeit-Farbkorrektur von HyperFrames.

Ein Look wird als `data-color-grading` an das Basisvideo (und auf Wunsch an die B-Roll-Clips) geschrieben.
HyperFrames rechnet ihn beim Rendern und – weil die Board-Vorschau dieselbe Laufzeit lädt – auch live in der
Vorschau. Am Video selbst wird nichts neu kodiert.

Gestaltung pro Projekt in edit.json → design.grade:
  look        Look-ID aus LOOKS ("none" = Original)
  intensity   Gesamtstärke 0..1 (None = Empfehlung des Looks). Wirkt auf alles, auch auf die Korrekturen.
  exposure, contrast, temperature, tint, saturation   eigene Korrekturen −1..1 (0 = unverändert)
  vignette, grain   Abdunkeln der Ränder, Filmkorn 0..1
  auto        Vorschlag der automatischen Korrektur ({exposure, contrast, …}) oder None
  broll       Look auch auf B-Roll-Clips anwenden
  lut, lut_intensity   eigene .cube-LUT aus der Bibliothek
"""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .common import ASSETS, HYPERFRAMES, Project, ffmpeg, read_json

GRADE_DEFAULTS = {
    "look": "none", "intensity": None, "exposure": 0.0, "contrast": 0.0, "temperature": 0.0, "tint": 0.0,
    "saturation": 0.0, "vignette": 0.0, "grain": 0.0, "auto": None, "broll": True, "lut": None, "lut_intensity": 0.8,
}
ADJUST_KEYS = ("exposure", "contrast", "highlights", "shadows", "whites", "blacks", "temperature", "tint",
               "vibrance", "saturation")

# Gruppe, Name, Beschreibung, Farbkorrektur. Die meisten sind getestete HyperFrames-Presets; Bleach Bypass,
# Film verblasst und Teal & Orange sind aus Reglern gebaut (dieselben Werte wie die LUT-Bibliothek von
# HyperFrames, aber ohne Download vom HeyGen-Server).
LOOKS = [
    ("Natürlich", "none", "Original", "Unverändert, wie aufgenommen.", None),
    ("Natürlich", "clean-studio", "Studio klar", "Neutral und sauber – für Innenaufnahmen.", {"preset": "clean-studio"}),
    ("Natürlich", "warm-daylight", "Warmes Tageslicht", "Etwas wärmer und freundlicher.", {"preset": "warm-daylight"}),
    ("Natürlich", "skin-soft", "Weiche Haut", "Schmeichelt Hauttönen, sanfte Lichter.", {"preset": "skin-soft"}),
    ("Natürlich", "night-lift", "Dunkles aufhellen", "Hebt zu dunkle Aufnahmen an.", {"preset": "night-lift"}),
    ("Kräftig", "soft-boost", "Sanft verstärkt", "Etwas mehr Farbe und Kontrast, bleibt natürlich.", {"preset": "soft-boost"}),
    ("Kräftig", "bright-pop", "Hell & knallig", "Helle, satte Social-Media-Optik.", {"preset": "bright-pop"}),
    ("Kräftig", "food-pop", "Satte Farben", "Starke Farben (Produkte, Essen, Natur).", {"preset": "food-pop"}),
    ("Kräftig", "deep-contrast", "Tiefer Kontrast", "Dunkle Schatten, markanter Look.", {"preset": "deep-contrast"}),
    ("Kino", "muted-editorial", "Gedämpft", "Zurückgenommene Farben, ruhig und edel.", {"preset": "muted-editorial"}),
    ("Kino", "teal-orange", "Teal & Orange", "Blaugrüne Schatten, warme Haut – Kino-Look.",
     {"intensity": 0.85, "adjust": {"contrast": 0.18, "saturation": 0.06, "vibrance": 0.12},
      "wheels": {"shadows": {"hue": 192, "amount": 0.22, "level": 0}, "highlights": {"hue": 32, "amount": 0.16, "level": 0}}}),
    ("Kino", "bleach-bypass", "Bleach Bypass", "Hart, entsättigt, tiefe Schwärzen.",
     {"intensity": 0.8, "adjust": {"blacks": 0.04, "shadows": -0.08, "highlights": 0.08, "whites": 0.18, "contrast": 0.55,
                                   "temperature": -0.02, "saturation": -0.72, "vibrance": -0.25}}),
    ("Kino", "film-fade", "Film verblasst", "Angehobene Schwärzen, warm und weich.",
     {"intensity": 0.75, "adjust": {"blacks": 0.35, "shadows": 0.18, "highlights": 0.02, "whites": -0.03,
                                    "contrast": -0.28, "temperature": 0.16, "saturation": -0.12, "vibrance": -0.08}}),
    ("Kino", "vintage-wash", "Vintage", "Ausgewaschene Farben wie alte Fotos.", {"preset": "vintage-wash"}),
    ("Schwarzweiß", "mono-clean", "Schwarzweiß klar", "Kontrastreiches Schwarzweiß.", {"preset": "mono-clean"}),
    ("Schwarzweiß", "mono-fade", "Schwarzweiß weich", "Weiches, leicht verblasstes Schwarzweiß.", {"preset": "mono-fade"}),
    ("Retro", "creator-camcorder", "Camcorder", "Heimvideo-Kamera der 2000er.", {"preset": "creator-camcorder", "intensity": 0.72}),
    ("Retro", "vhs-playback", "VHS", "Videokassette mit Bildstörungen.", {"preset": "vhs-playback"}),
    ("Retro", "home-movie-8mm", "8-mm-Film", "Alter Schmalfilm mit Korn.", {"preset": "home-movie-8mm", "intensity": 0.72}),
]
LOOK_BY_ID = {lid: {"group": g, "id": lid, "name": n, "description": d, "grading": gr} for g, lid, n, d, gr in LOOKS}


def look_intensity(look_id: str) -> float:
    gr = (LOOK_BY_ID.get(look_id) or {}).get("grading") or {}
    return float(gr.get("intensity", 1.0))


def _clamp(v: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return round(min(max(float(v), lo), hi), 3)


def payload(G: dict) -> dict | None:
    """Einstellungen -> data-color-grading (None = keine Farbkorrektur)."""
    look = LOOK_BY_ID.get(G.get("look") or "none") or LOOK_BY_ID["none"]
    g = copy.deepcopy(look["grading"]) if look["grading"] else {}
    g.pop("intensity", None)
    adjust = g.pop("adjust", {})
    for src in (G.get("auto") or {}, {k: G.get(k, 0.0) for k in ("exposure", "contrast", "temperature", "tint", "saturation")}):
        for k, v in src.items():
            if k in ADJUST_KEYS and v:
                adjust[k] = _clamp(adjust.get(k, 0.0) + float(v), -2 if k == "exposure" else -1, 2 if k == "exposure" else 1)
    if adjust:
        g["adjust"] = adjust
    details = {k: _clamp(G[k], 0, 1) for k in ("vignette", "grain") if G.get(k)}
    if details:
        g["details"] = details
    lut = G.get("lut")
    if lut:
        from . import media
        entry = media.find("lut", lut)
        if entry:
            g["lut"] = {"src": f"assets/{entry['file']}", "intensity": _clamp(G.get("lut_intensity", 0.8), 0, 1)}
    if not g:
        return None
    inten = G.get("intensity")
    g["intensity"] = _clamp(look_intensity(look["id"]) if inten is None else inten, 0, 1)
    return g


def attr(G: dict) -> str:
    """HTML-Attribut für ein <video> (leer, wenn nichts zu tun ist)."""
    p = payload(G)
    return f" data-color-grading='{json.dumps(p, separators=(',', ':'))}'" if p else ""


# ---------------------------------------------------------------- HyperFrames-Werkzeuge

def _hf(args: list[str], cwd: Path, timeout: int = 120) -> dict:
    p = subprocess.run([str(HYPERFRAMES), *args, "--json"], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    start = p.stdout.find("{")
    if p.returncode != 0 or start < 0:
        raise RuntimeError(f"hyperframes {args[0]} fehlgeschlagen: {(p.stderr or p.stdout).strip()[-400:]}")
    return json.loads(p.stdout[start:])


def auto_correct(proj: Project) -> dict:
    """Technische Korrektur (Belichtung, Kontrast, Farbstich) aus der Bildanalyse von HyperFrames."""
    if not (proj.hf_dir / "index.html").exists():
        from . import compose
        compose.compose(proj)
    res = _hf(["media-treatment", "--project", ".", "--file", "index.html", "--selector", "#base", "--analyze"], proj.hf_dir)
    sug = (res.get("suggestedPatch") or {}).get("adjust") or {}
    out = {k: _clamp(v, -0.5, 0.5) for k, v in sug.items() if k in ADJUST_KEYS and abs(float(v)) >= 0.005}
    return {"adjust": out, "diagnosis": res.get("diagnosis") or [], "warnings": res.get("warnings") or []}


def _cells(sheet: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Zellen eines grade-compare-Bogens finden: Spalten/Zeilen, die komplett Hintergrundfarbe sind, trennen."""
    bg = sheet[2, 2].astype(int)
    is_bg = (np.abs(sheet.astype(int) - bg).max(axis=2) <= 6)

    def runs(mask: np.ndarray) -> list[tuple[int, int]]:
        out, start = [], None
        for i, v in enumerate(mask):
            if not v and start is None:
                start = i
            elif v and start is not None:
                out.append((start, i))
                start = None
        if start is not None:
            out.append((start, len(mask)))
        return [r for r in out if r[1] - r[0] > 20]

    cols, rows = runs(is_bg.all(axis=0)), runs(is_bg.all(axis=1))
    return [(x0, y0, x1, y1) for y0, y1 in rows for x0, x1 in cols]


def sample_time(edit: dict) -> float:
    """Zeitpunkt für Stil-Karten und Filter-Vorschaubilder: das längste Wort im vorderen Drittel, in seiner
    zweiten Hälfte (dann ist jede Einblend-Animation fertig, auch bei nur einem Wort pro Einblendung)."""
    sample = edit.get("words", [])
    pool = sample[len(sample) // 6: max(len(sample) // 2, 1)] or sample
    sw = max(pool, key=lambda w: w["end"] - w["start"]) if pool else None
    return round(sw["start"] + max(0.18, (sw["end"] - sw["start"]) * 0.6), 2) if sw else round(edit.get("duration", 0.0) * 0.3, 2)


def look_thumbs(proj: Project, t: float, width: int = 240) -> dict[str, Path]:
    """Vorschaubilder aller Looks auf einem Bild des Videos (ein grade-compare-Lauf, ~4 s, dann zwischengespeichert)."""
    from PIL import Image

    sig = hashlib.sha1(json.dumps([LOOKS, round(t, 2), proj.base_video.stat().st_mtime], default=str).encode()).hexdigest()[:10]
    folder = proj.path("frames") / f"looks-{sig}"
    want = {lid: folder / f"{lid}.jpg" for _, lid, *_ in LOOKS}
    if all(p.exists() for p in want.values()):
        return want
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        ref = Path(td) / "ref.jpg"
        ffmpeg("-ss", f"{t:.2f}", "-i", proj.base_video, "-frames:v", "1", "-vf", f"scale={width * 2}:-2", "-q:v", "3", ref)
        rw, rh = Image.open(ref).size
        grades = [{"label": lid, "grading": gr} for _, lid, _, _, gr in LOOKS if gr]
        # Ein Bogen ist höchstens 4096 px hoch – bei 9:16 passen nur 3 volle Reihen à 4 Zellen. Daher Portionen
        # zu 12; die erste zeigt zusätzlich das Original
        batches = [grades[:11]] + [grades[k:k + 12] for k in range(11, len(grades), 12)]
        for n, batch in enumerate(batches):
            (Path(td) / "grades.json").write_text(json.dumps(batch), encoding="utf-8")
            _hf(["grade-compare", "--for", "ref.jpg", "--grades", "grades.json", "--out", "sheet.png", "--project", ".",
                 "--baseline" if n == 0 else "--no-baseline"], Path(td), timeout=180)
            sheet = np.asarray(Image.open(Path(td) / "sheet.png").convert("RGB"))
            cells = _cells(sheet)
            ids = (["none"] if n == 0 else []) + [g["label"] for g in batch]
            if len(cells) < len(ids):
                raise RuntimeError(f"Vergleichsbogen hat {len(cells)} statt {len(ids)} Zellen")
            for lid, (x0, y0, x1, y1) in zip(ids, cells):
                ih = round((x1 - x0) * rh / rw)  # Bild sitzt unten in der Zelle, darüber die Beschriftung
                if y1 - y0 < ih:
                    raise RuntimeError(f"Vergleichsbogen abgeschnitten (Zelle {lid})")
                img = Image.fromarray(sheet[y1 - ih:y1, x0:x1])
                img.thumbnail((width, width * 2))
                img.save(want[lid], quality=82)
    return want


def looks_info(proj: Project, t: float) -> list[dict]:
    thumbs = look_thumbs(proj, t)
    return [{**{k: v for k, v in LOOK_BY_ID[lid].items() if k != "grading"},
             "intensity": look_intensity(lid), "thumb": f"{p.parent.name}/{p.name}"} for lid, p in thumbs.items()]


# ---------------------------------------------------------------- Farbstimmung einer Referenz nachbilden

MATCH_KEYS = ("exposure", "contrast", "saturation", "temperature", "tint")
# Gewichte beim Vergleich: Hautton und Sättigung sagen am meisten über einen Look, die Mittelwerte des ganzen
# Bildes hängen stark vom Hintergrund ab
DESC_W = {"L": 0.6, "lo": 0.5, "hi": 0.4, "C": 1.2, "a": 0.3, "b": 0.4, "sh_a": 0.5, "sh_b": 0.6,
          "hi_a": 0.4, "hi_b": 0.5, "skin_L": 1.2, "skin_a": 0.9, "skin_b": 1.0}
# Für Referenzen aus fremdem Material: Werte, die vor allem vom Motiv abhängen (Helligkeit und Farbigkeit des Raums),
# kaum werten – Hautton, Schwarzwert und Tönung von Schatten/Lichtern beschreiben den Look motivunabhängiger
STYLE_W = {"L": 0.08, "lo": 0.4, "hi": 0.12, "C": 0.15, "a": 0.08, "b": 0.08, "sh_a": 0.6, "sh_b": 0.7,
           "hi_a": 0.3, "hi_b": 0.4, "skin_L": 0.25, "skin_a": 1.0, "skin_b": 1.1}


def face_box(bgr: np.ndarray) -> tuple[float, float, float, float] | None:
    """Größtes Gesicht (x, y, w, h) in Pixeln des Bildes (YuNet)."""
    import cv2

    from .cut import YUNET

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    s = 640 / max(bgr.shape[:2])
    small = cv2.resize(bgr, (round(bgr.shape[1] * s), round(bgr.shape[0] * s)))
    det = cv2.FaceDetectorYN.create(str(YUNET), "", (small.shape[1], small.shape[0]), 0.7)
    _, faces = det.detect(small)
    if faces is None or not len(faces):
        return None
    f = max(faces, key=lambda f: f[2] * f[3])
    return (float(f[0] / s), float(f[1] / s), float(f[2] / s), float(f[3] / s))


def describe(bgr: np.ndarray, face=None, mask: np.ndarray | None = None) -> dict:
    """Farbstimmung eines Bildes (Lab): Helligkeit, Schwarz-/Weißpunkt, Sättigung, Farbstich, Tönung der
    Schatten und Lichter, Hautton. face = (x, y, w, h) in Pixeln dieses Bildes, mask = zu zählende Pixel."""
    import cv2

    lab = cv2.cvtColor(bgr.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    m = np.ones(lab.shape[:2], bool) if mask is None else mask
    px = lab[m]
    if len(px) < 50:
        px = lab.reshape(-1, 3)
    L, a, b = px[:, 0], px[:, 1], px[:, 2]
    lo, p25, p75, hi = np.percentile(L, [3, 25, 75, 97])
    d = {"L": L.mean(), "lo": lo, "hi": hi, "C": np.hypot(a, b).mean(), "a": a.mean(), "b": b.mean(),
         "sh_a": a[L <= p25].mean(), "sh_b": b[L <= p25].mean(), "hi_a": a[L >= p75].mean(), "hi_b": b[L >= p75].mean()}
    if face:
        x, y, w, h = face
        y0, y1 = int(y + 0.35 * h), int(y + 0.8 * h)
        x0, x1 = int(x + 0.25 * w), int(x + 0.75 * w)
        skin = lab[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].reshape(-1, 3)
        if len(skin) > 20:
            d.update(skin_L=np.median(skin[:, 0]), skin_a=np.median(skin[:, 1]), skin_b=np.median(skin[:, 2]))
    return {k: round(float(v), 2) for k, v in d.items()}


def merge_descriptions(ds: list[dict]) -> dict:
    keys = {k for d in ds for k in d}
    return {k: round(float(np.median([d[k] for d in ds if k in d])), 2) for k in keys}


def distance(d: dict, target: dict, weights: dict | None = None) -> float:
    return float(sum(w * (d[k] - target[k]) ** 2 for k, w in (weights or DESC_W).items() if k in d and k in target)) ** 0.5


def _render_candidates(img_path: Path, grades: list[dict], td: Path) -> list[np.ndarray]:
    """Gradings mit grade-compare auf ein Standbild rechnen; liefert je Grading das Bild (BGR)."""
    from PIL import Image

    rw, rh = Image.open(img_path).size
    out = []
    for k in range(0, len(grades), 12):
        batch = grades[k:k + 12]
        (td / "grades.json").write_text(json.dumps(batch), encoding="utf-8")
        _hf(["grade-compare", "--for", img_path.name, "--grades", "grades.json", "--out", "sheet.png", "--project", ".",
             "--no-baseline"], td, timeout=180)
        sheet = np.asarray(Image.open(td / "sheet.png").convert("RGB"))
        cells = _cells(sheet)
        if len(cells) < len(batch):
            raise RuntimeError(f"Vergleichsbogen hat {len(cells)} statt {len(batch)} Zellen")
        for x0, y0, x1, y1 in cells[:len(batch)]:
            ih = round((x1 - x0) * rh / rw)
            out.append(np.ascontiguousarray(sheet[y1 - ih:y1, x0:x1][:, :, ::-1]))
    return out


def match(proj: Project, target: dict, t: float, base: dict | None = None, progress=None,
          weights: dict | None = None, limit: float = 0.5) -> dict:
    """Look und Korrekturen suchen, mit denen das Projekt der Farbstimmung `target` am nächsten kommt.

    1. Nächster Look über die vorhandenen Look-Vorschaubilder.
    2. Je Regler (Belichtung, Kontrast, Sättigung, Temperatur, Farbstich) ±0,15 rechnen lassen, Wirkung messen
       und daraus die Korrektur lösen (ein Newton-Schritt mit gemessener Jacobi-Matrix).
    3. Korrektur in drei Stärken prüfen und die beste nehmen.
    base = bisherige Filtereinstellungen des Projekts (auto, broll, … bleiben erhalten).
    weights = Gewichte der Messwerte (STYLE_W für fremdes Material), limit = größte Korrektur je Regler."""
    import cv2

    W = weights or DESC_W
    base = {**GRADE_DEFAULTS, **(base or {})}
    keep = {k: base[k] for k in ("auto", "broll", "vignette", "grain", "lut", "lut_intensity")}
    thumbs = look_thumbs(proj, t)
    face0 = face_box(cv2.imread(str(thumbs["none"])))
    mono_target = target.get("C", 99) < 4
    scores = []
    for lid, p in thumbs.items():
        if (LOOK_BY_ID[lid]["group"] == "Schwarzweiß") != mono_target:
            continue
        scores.append((distance(describe(cv2.imread(str(p)), face0), target, W), lid))
    scores.sort()
    look = scores[0][1]
    if progress:
        progress(f"Nächster Look: {LOOK_BY_ID[look]['name']}")

    def grading(x: dict) -> dict:
        g = payload({**GRADE_DEFAULTS, **keep, "look": look, **x})
        return g or {"adjust": {"exposure": 0.0}, "intensity": 1.0}

    step = 0.15
    with tempfile.TemporaryDirectory() as tdir:
        td = Path(tdir)
        ffmpeg("-ss", f"{t:.2f}", "-i", proj.base_video, "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "2", td / "ref.jpg")
        face = face_box(cv2.imread(str(td / "ref.jpg")))
        cands = [{}] + [{k: s * step} for k in MATCH_KEYS for s in (1, -1)]
        imgs = _render_candidates(td / "ref.jpg", [{"label": f"c{i}", "grading": grading(c)} for i, c in enumerate(cands)], td)
        sc = imgs[0].shape[1] / 480
        fc = tuple(v * sc for v in face) if face else None
        ds = [describe(im, fc) for im in imgs]
        keys = [k for k in W if k in target and k in ds[0]]
        w = np.sqrt(np.array([W[k] for k in keys]))
        d0 = np.array([ds[0][k] for k in keys])
        J = np.stack([(np.array([ds[1 + 2 * j][k] for k in keys]) - np.array([ds[2 + 2 * j][k] for k in keys])) / (2 * step)
                      for j in range(len(MATCH_KEYS))], axis=1)
        resid = np.array([target[k] for k in keys]) - d0
        A, y = J * w[:, None], resid * w
        lam = 4.0  # Dämpfung: lieber etwas zu wenig korrigieren als Ausreißer
        x = np.linalg.solve(A.T @ A + lam * np.eye(len(MATCH_KEYS)), A.T @ y)
        x = np.clip(x, -limit, limit)
        if progress:
            progress("Korrektur prüfen")
        trials = [{k: round(float(v * f), 3) for k, v in zip(MATCH_KEYS, x)} for f in (0.6, 1.0, 1.35)]
        timgs = _render_candidates(td / "ref.jpg", [{"label": f"t{i}", "grading": grading(c)} for i, c in enumerate(trials)], td)
        tds = [distance(describe(im, fc), target, W) for im in timgs]
    best = int(np.argmin(tds))
    before = distance(ds[0], target, W)
    adj = {k: _clamp(v, -limit, limit) for k, v in trials[best].items()} if tds[best] < before else {k: 0.0 for k in MATCH_KEYS}
    return {**keep, "look": look, "intensity": None, **adj,
            "match": {"look_distance": round(scores[0][0], 2), "before": round(before, 2),
                      "after": round(min(tds[best], before), 2)}}
