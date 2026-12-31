"""Medienbibliothek: B-Roll (Pixabay), Soundeffekte und Musik.

Alles liegt projektübergreifend in assets/<art>/ und wird in assets/manifest.json mit Quelle und Lizenz
festgehalten. Nur kostenlose UND kommerziell nutzbare Inhalte ohne Namensnennungspflicht:
  * B-Roll:  Pixabay-Video-API (Pixabay Content License)
  * Effekte: mitgelieferte HyperFrames-Sounds (stammen von Pixabay) + Openverse-Suche, nur CC0
  * Musik:   Openverse-Suche, nur CC0 – oder eigene Dateien mit eigener Lizenzangabe

Pixabay-Bedingungen: Suchergebnisse höchstens 24 h zwischenspeichern, Dateien vor der Nutzung herunterladen
(nicht direkt einbinden), bei Suchergebnissen Pixabay als Quelle zeigen.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np

from .common import ASSETS, OUT_FPS, ROOT, ffmpeg, ffprobe, load_env, read_json, slugify, write_json

MANIFEST = ASSETS / "manifest.json"
CACHE = ASSETS / ".cache"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130.0 Safari/537.36"}  # Pixabay blockt Python-Kennungen (Cloudflare 1010)

SECTION = {"broll": "broll", "sfx": "sounds", "music": "music", "lut": "luts", "background": "backgrounds"}
FOLDER = {"broll": "broll", "sfx": "sfx", "music": "music", "lut": "luts", "background": "backgrounds"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
PIXABAY = {"license": "Pixabay Content License", "license_url": "https://pixabay.com/service/license-summary/"}
CC0 = {"license": "CC0 1.0 (gemeinfrei)", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/"}
# Mitgelieferte HyperFrames-Effekte: aus dem npm-Paket (immer da) oder aus dem media-use-Skill
BUNDLED_SFX = next((p for p in (ROOT / "node_modules" / "hyperframes" / "dist" / "skills" / "media-use" / "audio" / "assets" / "sfx",
                                Path.home() / ".claude" / "skills" / "media-use" / "audio" / "assets" / "sfx")
                    if (p / "manifest.json").exists()),
                   Path.home() / ".claude" / "skills" / "media-use" / "audio" / "assets" / "sfx")

SFX_GROUPS = {  # Gruppe -> Anzeigename; Ereignisse im Video wählen eine Gruppe, die Takes wechseln sich ab
    "whoosh": "Whoosh (Wischen)", "pop": "Pop", "click": "Klick", "impact": "Bass-Schlag", "riser": "Riser",
    "glitch": "Glitch", "ding": "Ding", "sparkle": "Glitzer", "typing": "Tippen", "error": "Fehlerton",
    "other": "Sonstige",
}
_BUNDLED_GROUP = {
    "whoosh": "whoosh", "whoosh-short": "whoosh", "whoosh-cinematic": "whoosh", "pop": "pop",
    "click": "click", "click-soft": "click", "key-press": "click", "impact-bass-1": "impact",
    "impact-bass-2": "impact", "riser": "riser", "glitch-1": "glitch", "glitch-2": "glitch", "glitch-3": "glitch",
    "chime": "ding", "ping": "ding", "notification": "ding", "sparkle": "sparkle", "typing": "typing",
    "error": "error",
}


# ---------------------------------------------------------------- Manifest

def manifest() -> dict:
    m = read_json(MANIFEST, {}) or {}
    for sec in SECTION.values():
        m.setdefault(sec, [])
    return m


def library(kind: str) -> list[dict]:
    return manifest()[SECTION[kind]]


def find(kind: str, media_id: str | None) -> dict | None:
    if not media_id:
        return None
    return next((x for x in library(kind) if x["id"] == media_id), None)


def _store(kind: str, entry: dict) -> dict:
    m = manifest()
    sec = m[SECTION[kind]]
    sec[:] = [x for x in sec if x["id"] != entry["id"]] + [entry]
    write_json(MANIFEST, m)
    return entry


def remove(kind: str, media_id: str) -> None:
    """Eintrag und Dateien aus der Bibliothek löschen (Aufrufer prüft vorher, dass nichts ihn nutzt)."""
    entry = find(kind, media_id)
    if not entry:
        return
    for key in ("file", "thumb"):
        if entry.get(key):
            (ASSETS / entry[key]).unlink(missing_ok=True)
    m = manifest()
    m[SECTION[kind]] = [x for x in m[SECTION[kind]] if x["id"] != media_id]
    write_json(MANIFEST, m)


# ---------------------------------------------------------------- Netz

def _get_json(url: str, params: dict, cache_hours: float = 24) -> dict:
    """GET mit Zwischenspeicher (Pixabay verlangt höchstens 24 h). Der API-Schlüssel landet nie im Cache-Namen."""
    visible = {k: v for k, v in params.items() if k != "key"}
    tag = hashlib.sha1((url + json.dumps(visible, sort_keys=True)).encode()).hexdigest()[:16]
    cache = CACHE / f"{tag}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < cache_hours * 3600:
        return read_json(cache)
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.loads(r.read().decode("utf-8"))
    CACHE.mkdir(parents=True, exist_ok=True)
    write_json(cache, data)
    return data


def _download(url: str, dst: Path) -> Path:
    req = urllib.request.Request(url, headers=UA)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as fh:
        shutil.copyfileobj(r, fh, length=1 << 20)
    tmp.replace(dst)
    return dst


# ---------------------------------------------------------------- Pixabay (B-Roll)

def _pixabay_key() -> str:
    key = load_env().get("PIXABAY_API_KEY")
    if not key:
        raise RuntimeError("PIXABAY_API_KEY fehlt in .env")
    return key


def _hit(h: dict) -> dict:
    v = h["videos"]
    best = max(v.values(), key=lambda r: r.get("height") or 0)
    return {"id": h["id"], "page_url": h["pageURL"], "tags": h["tags"], "duration": h["duration"],
            "user": h["user"], "thumb": v["tiny"].get("thumbnail") or v["small"].get("thumbnail"),
            "preview": v["tiny"]["url"], "width": best["width"], "height": best["height"],
            "vertical": best["height"] > best["width"], "ai": bool(h.get("isAiGenerated")),
            "in_library": find("broll", f"pixabay-{h['id']}") is not None}


def pixabay_search(query: str, lang: str = "de", page: int = 1, per_page: int = 24, vertical_first: bool = False) -> dict:
    params = {"key": _pixabay_key(), "q": query[:100], "lang": lang, "page": page, "per_page": per_page,
              "safesearch": "true", "video_type": "film"}
    data = _get_json("https://pixabay.com/api/videos/", params)
    hits = [_hit(h) for h in data.get("hits", [])]
    if vertical_first:  # hochkant passt ohne Beschnitt ins 9:16-Bild
        hits.sort(key=lambda x: not x["vertical"])
    return {"total": data.get("totalHits", 0), "hits": hits}


def _cover_scale(w: int, h: int) -> str:
    """Speicherauflösung: so groß, dass ein 9:16-Ausschnitt möglichst 1080x1920 scharf bleibt."""
    return "scale=-2:'min(ih,1920)'" if w >= h else "scale='min(iw,1080)':-2"


def pixabay_add(video_id: int, query: str = "", max_seconds: float = 15.0) -> dict:
    """Video in die Bibliothek laden: größte Fassung bis ~60 MB, auf 30 fps mit Keyframe pro Sekunde umwandeln."""
    mid = f"pixabay-{int(video_id)}"
    have = find("broll", mid)
    if have and (ASSETS / have["file"]).exists():
        return have
    data = _get_json("https://pixabay.com/api/videos/", {"key": _pixabay_key(), "id": int(video_id)})
    if not data.get("hits"):
        raise RuntimeError(f"Pixabay-Video {video_id} nicht gefunden")
    h = data["hits"][0]
    rends = sorted(h["videos"].values(), key=lambda r: r.get("height") or 0, reverse=True)
    pick = next((r for r in rends if r.get("url") and (r.get("size") or 0) <= 60e6), rends[-1])

    folder = ASSETS / FOLDER["broll"]
    folder.mkdir(parents=True, exist_ok=True)
    dst, thumb = folder / f"{mid}.mp4", folder / f"{mid}.jpg"
    with tempfile.TemporaryDirectory() as td:
        raw = _download(pick["url"], Path(td) / "raw.mp4")
        ffmpeg("-i", raw, "-t", str(max_seconds), "-an", "-vf", f"{_cover_scale(pick['width'], pick['height'])},fps={OUT_FPS}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-g", str(OUT_FPS), "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", dst)
    info = ffprobe(dst)
    ffmpeg("-ss", str(min(1.0, info["duration"] / 2)), "-i", dst, "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", thumb)
    tags = [t.strip() for t in h["tags"].split(",") if t.strip()]
    fx, fy = _focus(dst, info)
    return _store("broll", {
        "id": mid, "kind": "broll", "file": f"broll/{dst.name}", "thumb": f"broll/{thumb.name}",
        "title": ", ".join(tags[:3]), "tags": tags, "query": query, "source": "Pixabay", "source_id": h["id"],
        "page_url": h["pageURL"], "author": h["user"], "ai_generated": bool(h.get("isAiGenerated")),
        "width": info["width"], "height": info["height"], "duration": round(info["duration"], 2),
        "focus_x": fx, "focus_y": fy, **PIXABAY, "added": date.today().isoformat(),
    })


def _focus(path: Path, info: dict | None = None) -> tuple[float, float]:
    """Bildschwerpunkt für den Zuschnitt (0..1): Mitte des größten Gesichts (YuNet, Median über den Clip),
    ohne Gesicht die Bildmitte."""
    from .cut import detect_faces  # erst hier: OpenCV wird nur beim Hinzufügen gebraucht

    info = info or ffprobe(path)
    faces = detect_faces(path, OUT_FPS, step=0.5)
    if len(faces) < 2:
        return 0.5, 0.5
    fx = float(np.median([f[1] for f in faces])) / info["width"]
    fy = float(np.median([f[2] for f in faces])) / info["height"]
    return round(min(max(fx, 0.0), 1.0), 3), round(min(max(fy, 0.0), 1.0), 3)


def ensure_focus(entry: dict) -> dict:
    """Ältere Bibliothekseinträge einmalig um den Bildschwerpunkt ergänzen."""
    if "focus_x" in entry or not (ASSETS / entry["file"]).exists():
        return entry
    entry["focus_x"], entry["focus_y"] = _focus(ASSETS / entry["file"])
    return _store("broll", entry)


def _matches(query: str, tags: str) -> int:
    """Wie gut die Schlagworte zum Suchbegriff passen (Wortanfang genügt: „Laptops“ ~ „laptop“).
    Das letzte Wort zählt doppelt – es trägt meist die Hauptsache („coach client conversation“)."""
    tags = tags.lower()
    words = [w for w in query.lower().replace(",", " ").split() if len(w) >= 3]
    return sum((2 if k == len(words) - 1 else 1) for k, w in enumerate(words) if w[:max(4, len(w) - 2)] in tags)


def upscale(width: int, height: int) -> float:
    """Wie stark der 9:16-Vollbild-Ausschnitt vergrößert werden muss (>1 = unscharf).
    1920x1080 quer: 1,78 · 4K quer: 0,89 · 1080x1920 hochkant: 1,0."""
    return round(1080 / max(1.0, min(width, height * 9 / 16)), 2)


def choose_broll(query: str, lang: str = "de", need: float = 3.0, avoid: set | None = None) -> dict | None:
    """Für die Automatik: unter den relevantesten Treffern den besten wählen – Schlagworte müssen passen,
    lang genug, nicht KI-generiert, noch nicht benutzt; hochkant und scharf bevorzugt."""
    avoid = avoid or set()
    for lg in (lang, "en") if lang != "en" else ("en",):
        hits = pixabay_search(query, lg, per_page=20, vertical_first=False)["hits"]
        ok = [(rank, h) for rank, h in enumerate(hits)
              if h["duration"] >= need + 1 and f"pixabay-{h['id']}" not in avoid and not h["ai"]
              and _matches(query, h["tags"]) > 0]
        if ok:
            # Relevanz zuerst; ein Hochkant-Clip darf bis zu 4 Plätze aufrücken, mehr passende Wörter 3 Plätze je
            # Wort; muss das Bild stark vergrößert werden (HD quer oder kleiner), rückt der Clip nach hinten
            def score(x):
                rank, h = x
                up = upscale(h["width"], h["height"])
                blur = 0 if up <= 1.25 else 3 if up <= 1.9 else 8
                return rank - (4 if h["vertical"] else 0) - 3 * _matches(query, h["tags"]) + blur
            return min(ok, key=score)[1]
    return None


def search_sheet(query: str, out: Path, lang: str = "de", n: int = 12, need: float = 0.0) -> list[dict]:
    """Pixabay-Suche als Kontaktbogen: Vorschaubilder mit Nummer, damit Claude den passenden Clip sieht
    statt sich auf die schwache Relevanz-Sortierung zu verlassen. Gibt die Treffer (mit 'nr') zurück."""
    import cv2  # erst hier: nur dieser Befehl braucht Bilder
    from concurrent.futures import ThreadPoolExecutor

    hits = [h for h in pixabay_search(query, lang, per_page=max(n * 2, 20))["hits"] if h["duration"] >= need][:n]
    tdir = CACHE / "thumbs"
    tdir.mkdir(parents=True, exist_ok=True)
    for old in tdir.glob("*.jpg"):  # wie die Suchergebnisse höchstens 24 h aufheben (Pixabay-Bedingungen)
        if time.time() - old.stat().st_mtime > 24 * 3600:
            old.unlink(missing_ok=True)

    def load(h: dict):
        dst = tdir / f"{h['id']}.jpg"
        if not dst.exists() and h.get("thumb"):
            try:
                _download(h["thumb"], dst)
            except OSError:
                return None
        return cv2.imread(str(dst)) if dst.exists() else None

    with ThreadPoolExecutor(6) as ex:
        imgs = list(ex.map(load, hits))
    tw, th, lab = 320, 240, 44
    tiles = []
    for k, (h, img) in enumerate(zip(hits, imgs), 1):
        h["nr"] = k
        h["upscale"] = upscale(h["width"], h["height"])
        tile = np.full((th + lab, tw, 3), 24, np.uint8)
        if img is not None:
            s = min(tw / img.shape[1], th / img.shape[0])
            im = cv2.resize(img, (max(1, int(img.shape[1] * s)), max(1, int(img.shape[0] * s))))
            y0, x0 = (th - im.shape[0]) // 2, (tw - im.shape[1]) // 2
            tile[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
        cv2.putText(tile, f"{k}  pixabay-{h['id']}", (6, th + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (90, 230, 255), 1, cv2.LINE_AA)
        info = f"{h['duration']}s {h['width']}x{h['height']}" + (" hoch" if h["vertical"] else "") + (" KI" if h["ai"] else "")
        cv2.putText(tile, info, (6, th + 38), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1, cv2.LINE_AA)
        tiles.append(tile)
    if tiles:
        cols = 4
        while len(tiles) % cols:
            tiles.append(np.full_like(tiles[0], 12))
        rows = [np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return hits


def pick_broll(query: str, lang: str = "de", need: float = 3.0, avoid: set | None = None) -> dict | None:
    best = choose_broll(query, lang, need, avoid)
    return pixabay_add(best["id"], query) if best else None


# ---------------------------------------------------------------- Audio-Analyse

def _pcm(path: Path, sr: int = 22050) -> np.ndarray:
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32)


def analyze_audio(path: Path, kind: str) -> dict:
    """Pegel in dBFS (RMS über 400-ms-Fenster, für alle Dateien gleich gemessen -> Verhältnisse stimmen),
    Zeitpunkt des Höhepunkts (Effekte) bzw. Beginn des kräftigen Teils (Musik)."""
    sr = 22050
    x = _pcm(path, sr)
    if not len(x):
        return {"level": -60.0, "peak_t": 0.0, "start_t": 0.0}
    hop, win = sr // 100, int(sr * 0.4)
    rms_short = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, mode="valid")[::hop] + 1e-12)
    rms_long = np.sqrt(np.convolve(x ** 2, np.ones(win) / win, mode="valid")[::hop] + 1e-12) if len(x) > win else rms_short
    db = 20 * np.log10(rms_long)
    if kind == "sfx":  # kurze Akzente: lautestes 100-ms-Fenster (kürzere Dateien mit Stille aufgefüllt), so sind
        w100 = sr // 10  # ein 0,13-s-Pop und ein 0,7-s-Pop vergleichbar laut eingestuft
        xs = np.pad(x, (0, max(0, w100 - len(x))))
        level = float(10 * np.log10(np.convolve(xs ** 2, np.ones(w100) / w100, mode="valid")[::hop].max() + 1e-12))
    else:  # Stimme/Musik: Mittel der aktiven Fenster (ähnlich einer LUFS-Gating-Messung)
        active = db[db > db.max() - 30]
        level = float(10 * np.log10(np.mean(10 ** (active / 10))))
    peak_t = float(np.argmax(rms_short) * hop / sr)
    start_t = 0.0
    if kind == "music":
        strong = np.nonzero(db >= level - 3)[0]
        start_t = float(strong[0] * hop / sr) if len(strong) else 0.0
    return {"level": round(level, 2), "peak_t": round(peak_t, 3), "start_t": round(start_t, 2)}


def reanalyze(kind: str) -> int:
    """Pegel aller Einträge einer Art neu messen (nach einer Änderung der Messmethode)."""
    m = manifest()
    n = 0
    for e in m[SECTION[kind]]:
        if (ASSETS / e["file"]).exists():
            e.update(analyze_audio(ASSETS / e["file"], kind))
            n += 1
    write_json(MANIFEST, m)
    return n


def voice_level(video: Path) -> float:
    return analyze_audio(video, "voice")["level"]


# ---------------------------------------------------------------- Effekte und Musik

def import_bundled_sfx() -> int:
    """Die 21 mitgelieferten HyperFrames-Effekte (Pixabay-Lizenz) einmalig in die Bibliothek kopieren."""
    src_manifest = read_json(BUNDLED_SFX / "manifest.json", {}) or {}
    folder = ASSETS / FOLDER["sfx"]
    folder.mkdir(parents=True, exist_ok=True)
    n = 0
    md5 = lambda p: hashlib.md5(p.read_bytes()).hexdigest()  # noqa: E731
    have = {md5(p) for p in folder.glob("*.mp3")}
    for key, meta in src_manifest.items():
        mid = f"hf-{key}"
        src = BUNDLED_SFX / meta["file"]
        if find("sfx", mid) or not src.exists() or md5(src) in have:
            continue  # einige mitgelieferte Dateien sind inhaltsgleich (click/click-soft, whoosh/whoosh-short)
        have.add(md5(src))
        dst = folder / f"{mid}.mp3"
        shutil.copy2(src, dst)
        _store("sfx", {
            "id": mid, "kind": "sfx", "file": f"sfx/{dst.name}", "title": key, "group": _BUNDLED_GROUP.get(key, "other"),
            "description": meta.get("description", ""), "duration": round(ffprobe(dst)["duration"], 3),
            "source": "Pixabay (mitgeliefert mit HyperFrames)", "page_url": "https://pixabay.com/sound-effects/",
            **PIXABAY, **analyze_audio(dst, "sfx"), "added": date.today().isoformat(),
        })
        n += 1
    return n


def openverse_search(query: str, kind: str, page: int = 1) -> dict:
    """Nur CC0. Effekte bis 10 s, Musik ab 20 s."""
    data = _get_json("https://api.openverse.org/v1/audio/",
                     {"q": query[:100], "license": "cc0", "page_size": 20, "page": page})
    out = []
    for r in data.get("results", []):
        dur = (r.get("duration") or 0) / 1000
        if r.get("license") != "cc0" or not r.get("url"):
            continue
        if (kind == "sfx" and not 0 < dur <= 10) or (kind == "music" and dur < 20):
            continue
        out.append({"id": r["id"], "title": r.get("title") or "", "author": r.get("creator") or "",
                    "duration": round(dur, 2), "url": r["url"], "page_url": r.get("foreign_landing_url"),
                    "source": r.get("source") or "", "tags": [t["name"] for t in (r.get("tags") or [])][:8],
                    "in_library": find(kind, f"ov-{r['id'][:8]}") is not None})
    return {"total": data.get("result_count", 0), "hits": out}


def openverse_add(result: dict, kind: str, group: str = "other") -> dict:
    """Treffer aus openverse_search herunterladen, als MP3 speichern und vermessen."""
    mid = f"ov-{result['id'][:8]}"
    have = find(kind, mid)
    if have and (ASSETS / have["file"]).exists():
        return have
    folder = ASSETS / FOLDER[kind]
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / f"{slugify(result['title'])[:40]}-{mid}.mp3"
    with tempfile.TemporaryDirectory() as td:
        raw = _download(result["url"], Path(td) / "raw")
        ffmpeg("-i", raw, "-vn", "-ac", "2", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "192k", dst)
    entry = {"id": mid, "kind": kind, "file": f"{FOLDER[kind]}/{dst.name}", "title": result["title"],
             "author": result.get("author"), "duration": round(ffprobe(dst)["duration"], 2),
             "source": f"Openverse ({result.get('source') or 'Freesound'})", "page_url": result.get("page_url"),
             **CC0, **analyze_audio(dst, kind), "added": date.today().isoformat()}
    if kind == "sfx":
        entry["group"] = group if group in SFX_GROUPS else "other"
    return _store(kind, entry)


def check_cube(path: Path) -> int:
    """3D-LUT (.cube) prüfen, ohne sie zu interpretieren: Größe ≤ 65, passende Zahl an Datenzeilen."""
    size, rows = None, 0
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            t = line.strip()
            if not t or t.startswith("#"):
                continue
            head = t.split()[0].upper()
            if head == "LUT_1D_SIZE":
                raise ValueError("1D-LUTs werden nicht unterstützt, nur 3D (.cube mit LUT_3D_SIZE)")
            if head == "LUT_3D_SIZE":
                size = int(t.split()[1])
            elif head[0].isdigit() or head[0] in "-.":
                rows += 1
    if not size or not 2 <= size <= 65:
        raise ValueError("Keine gültige 3D-LUT (LUT_3D_SIZE fehlt oder ist größer als 65)")
    if rows != size ** 3:
        raise ValueError(f"LUT unvollständig: {rows} statt {size ** 3} Farbwerte")
    return size


def add_lut(file: Path, title: str, license_note: str) -> dict:
    """Eigene 3D-LUT übernehmen (z. B. gekauftes LUT-Paket); die Lizenzangabe kommt vom Nutzer."""
    size = check_cube(file)
    folder = ASSETS / FOLDER["lut"]
    folder.mkdir(parents=True, exist_ok=True)
    mid = f"lut-{slugify(title)[:30]}-{int(time.time()) % 100000}"
    dst = folder / f"{mid}.cube"
    shutil.copy2(file, dst)
    return _store("lut", {"id": mid, "kind": "lut", "file": f"{FOLDER['lut']}/{dst.name}", "title": title,
                          "size": size, "source": "Eigene Datei", "license": license_note, "license_url": None,
                          "added": date.today().isoformat()})


def add_background(file: Path, title: str, license_note: str) -> dict:
    """Eigenes Hintergrundbild für die Karten-Optik (Video als Karte). Wird auf 1080×1920 zugeschnitten (füllend,
    mittig) und als JPG gespeichert, dazu ein kleines Vorschaubild. Die Lizenzangabe kommt vom Nutzer."""
    folder = ASSETS / FOLDER["background"]
    folder.mkdir(parents=True, exist_ok=True)
    mid = f"bg-{slugify(title)[:30] or 'bild'}-{int(time.time()) % 100000}"
    dst, thumb = folder / f"{mid}.jpg", folder / f"{mid}.thumb.jpg"
    cover = "scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},format=yuvj420p"
    try:
        ffmpeg("-i", file, "-frames:v", "1", "-vf", cover.format(w=1080, h=1920), "-q:v", "2", dst)
        ffmpeg("-i", dst, "-frames:v", "1", "-vf", "scale=216:384", "-q:v", "4", thumb)
    except Exception as e:  # kein lesbares Bild
        dst.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
        raise ValueError("Bild konnte nicht gelesen werden (jpg, png oder webp verwenden)") from e
    return _store("background", {"id": mid, "kind": "background", "file": f"{FOLDER['background']}/{dst.name}",
                                 "thumb": f"{FOLDER['background']}/{thumb.name}", "title": title,
                                 "width": 1080, "height": 1920, "source": "Eigene Datei", "license": license_note,
                                 "license_url": None, "added": date.today().isoformat()})


HEIC_EXT = {".heic", ".heif"}
OWN_VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}


def add_own_broll(file: Path, title: str, license_note: str, max_seconds: float = 60.0,
                  image_seconds: float = 8.0) -> dict:
    """Eigenes B-Roll-Video oder Bild übernehmen. Videos werden wie Pixabay-Clips umgewandelt (30 fps, Keyframe pro
    Sekunde, ohne Ton); ein Bild wird zu einem kurzen Clip mit sanftem Zoom, damit es wie B-Roll eingeblendet werden
    kann (Vollbild oder als Karte). Die Lizenzangabe kommt vom Nutzer."""
    suffix = file.suffix.lower()
    is_image = suffix in IMAGE_EXT or suffix in HEIC_EXT
    if not is_image and suffix not in OWN_VIDEO_EXT:
        raise ValueError("Bitte ein Video (mp4, mov …) oder Bild (jpg, png, webp) hochladen")
    if suffix in HEIC_EXT and not shutil.which("sips"):
        raise ValueError("HEIC-Bilder lassen sich nur auf dem Mac umwandeln – bitte das Foto als JPG speichern und erneut hochladen")
    tmp = Path(tempfile.mkdtemp(prefix="broll-"))  # Zwischendateien nie neben das Original legen
    try:
        if is_image:
            from PIL import Image, ImageOps

            if suffix in HEIC_EXT:  # iPhone-Fotos: mit dem macOS-Werkzeug sips nach PNG wandeln
                conv = tmp / "heic.png"
                subprocess.run(["sips", "-s", "format", "png", str(file), "--out", str(conv)], check=True,
                               capture_output=True)
                file = conv
            with Image.open(file) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")  # Handyfotos: Drehung aus den EXIF-Daten anwenden
                w, h = im.size
                tmp_png = tmp / "norm.png"
                im.save(tmp_png)
        else:
            src = ffprobe(file)
            w, h = int(src["width"]), int(src["height"])
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("Datei konnte nicht gelesen werden") from e
    folder = ASSETS / FOLDER["broll"]
    folder.mkdir(parents=True, exist_ok=True)
    mid = f"own-{slugify(title)[:30] or ('bild' if is_image else 'clip')}-{int(time.time()) % 100000}"
    dst, thumb = folder / f"{mid}.mp4", folder / f"{mid}.jpg"
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", str(OUT_FPS), "-pix_fmt", "yuv420p",
           "-movflags", "+faststart"]
    try:
        if is_image:
            # Zielgröße wie bei Videos (9:16-tauglich), gerade Maße; zuerst doppelt so groß rechnen, damit der Zoom
            # nicht ruckelt
            s = min(1.0, (1080 / w) if w < h else (1920 / h))
            ow, oh = max(2, int(w * s) // 2 * 2), max(2, int(h * s) // 2 * 2)
            frames = int(image_seconds * OUT_FPS)
            vf = (f"scale={ow * 2}:{oh * 2}:flags=lanczos,"
                  f"zoompan=z='1+0.06*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}"
                  f":s={ow}x{oh}:fps={OUT_FPS},format=yuv420p")
            ffmpeg("-i", tmp_png, "-frames:v", str(frames), "-vf", vf, *enc, dst)
        else:
            ffmpeg("-i", file, "-t", str(max_seconds), "-an", "-vf", f"{_cover_scale(w, h)},fps={OUT_FPS}", *enc, dst)
        info = ffprobe(dst)
        ffmpeg("-ss", str(min(1.0, info["duration"] / 2)), "-i", dst, "-frames:v", "1", "-vf", "scale=480:-2",
               "-q:v", "4", thumb)
    except Exception as e:  # noqa: BLE001
        dst.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
        raise ValueError("Datei konnte nicht umgewandelt werden") from e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    fx, fy = _focus(dst, info)
    return _store("broll", {
        "id": mid, "kind": "broll", "file": f"broll/{dst.name}", "thumb": f"broll/{thumb.name}",
        "title": title, "tags": [], "query": "", "source": "Eigenes Bild" if is_image else "Eigenes Video",
        "image": is_image, "width": info["width"], "height": info["height"], "duration": round(info["duration"], 2),
        "focus_x": fx, "focus_y": fy, "license": license_note, "license_url": None,
        "added": date.today().isoformat(),
    })


def add_own(file: Path, kind: str, title: str, license_note: str, group: str = "other") -> dict:
    """Eigene Datei (z. B. gekaufte Musik) übernehmen; die Lizenzangabe kommt vom Nutzer."""
    folder = ASSETS / FOLDER[kind]
    folder.mkdir(parents=True, exist_ok=True)
    mid = f"own-{slugify(title)[:30]}-{int(time.time()) % 100000}"
    dst = folder / f"{mid}.mp3"
    ffmpeg("-i", file, "-vn", "-ac", "2", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "192k", dst)
    entry = {"id": mid, "kind": kind, "file": f"{FOLDER[kind]}/{dst.name}", "title": title,
             "duration": round(ffprobe(dst)["duration"], 2), "source": "Eigene Datei", "license": license_note,
             "license_url": None, **analyze_audio(dst, kind), "added": date.today().isoformat()}
    if kind == "sfx":
        entry["group"] = group if group in SFX_GROUPS else "other"
    return _store(kind, entry)
