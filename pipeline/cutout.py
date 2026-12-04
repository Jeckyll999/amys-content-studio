"""Person freistellen: base.mp4 -> cutout.webm (VP9 mit Transparenz), für Effekte „hinter der Person“.

Lokal mit U²-Net (u2net_human_seg, Apache-2.0, assets/models) über onnxruntime, auf der Grafikkarte wenn
möglich. Das Modell wird nur geladen, wenn es fehlt und ausdrücklich erlaubt ist (allow_download) – von
GitHub, mit fester Prüfsumme. Kodierung wie bei HyperFrames `remove-background`, damit die Farben der
freigestellten Person genau auf dem Basisvideo sitzen.
"""
from __future__ import annotations

import hashlib
import subprocess
import time
import urllib.request

import numpy as np

from .common import ASSETS, Project, ffprobe, init_gpu, read_json, write_json

MODEL = ASSETS / "models" / "u2net_human_seg.onnx"
MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
MODEL_SHA256 = "01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c"
SIZE = 320
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
SMOOTH = 0.3  # Anteil der vorigen Maske (beruhigt Flackern an den Haaren)
GRID = (48, 27)  # kleine Masken je Bild (Zeilen x Spalten) für die Platzwahl der Effekte


def model_ready() -> bool:
    return MODEL.exists() and MODEL.stat().st_size == 175997641


def ensure_model(allow_download: bool = False) -> None:
    if model_ready():
        return
    if not allow_download:
        raise RuntimeError("Freistellungsmodell fehlt (assets/models/u2net_human_seg.onnx, 176 MB). "
                           "Laden nur mit Erlaubnis: python -m pipeline freistellen NAME --modell-laden")
    part = MODEL.with_suffix(".part")
    h = hashlib.sha256()
    with urllib.request.urlopen(MODEL_URL, timeout=60) as r, part.open("wb") as fh:
        while chunk := r.read(1 << 20):
            h.update(chunk)
            fh.write(chunk)
    if h.hexdigest() != MODEL_SHA256:
        part.unlink()
        raise RuntimeError("Prüfsumme des Modells stimmt nicht – nicht übernommen")
    part.replace(MODEL)


def _stamp(proj: Project) -> dict:
    st = proj.base_video.stat()
    return {"base_size": st.st_size, "base_mtime": round(st.st_mtime, 3)}


def path(proj: Project):
    return proj.path("cutout.webm")


def ready(proj: Project) -> bool:
    """Freistellung vorhanden und passend zum aktuellen Schnitt (base.mp4)?"""
    info = read_json(proj.path("cutout.json"))
    return bool(info and path(proj).exists() and proj.path("cutout_masks.npy").exists() and proj.base_video.exists()
                and {k: info.get(k) for k in ("base_size", "base_mtime")} == _stamp(proj))


def _session():
    init_gpu()
    import onnxruntime as ort

    ort.set_default_logger_severity(3)
    return ort.InferenceSession(str(MODEL), providers=["CUDAExecutionProvider", "CPUExecutionProvider"])


def _mask(sess, name: str, rgb: np.ndarray, w: int, h: int) -> np.ndarray:
    import cv2

    small = cv2.resize(rgb, (SIZE, SIZE), interpolation=cv2.INTER_AREA).astype(np.float32)
    small = (small / max(float(small.max()), 1.0) - MEAN) / STD
    out = sess.run(None, {name: small.transpose(2, 0, 1)[None]})[0][0, 0]
    lo, hi = float(out.min()), float(out.max())
    out = (out - lo) / ((hi - lo) or 1.0)
    return cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)


def make(proj: Project, progress=print) -> dict:
    """Ganzes Basisvideo freistellen. Dauer etwa 2-3× Videolänge (Grafikkarte) bzw. mehr auf der CPU."""
    import cv2

    ensure_model(False)
    v = ffprobe(proj.base_video)
    w, h = int(v["width"]), int(v["height"])
    fps = v.get("fps") or 30
    total = int(round(float(v.get("duration") or 0) * fps)) or None
    sess = _session()
    name = sess.get_inputs()[0].name
    out = path(proj)
    tmp = out.with_suffix(".part.webm")
    reader = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(proj.base_video), "-f", "rawvideo",
                               "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    writer = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps),
         "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=neighbor",
         "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "30", "-deadline", "good", "-row-mt", "1", "-cpu-used", "4",
         "-auto-alt-ref", "0", "-pix_fmt", "yuva420p", "-colorspace", "bt709", "-color_primaries", "bt709",
         "-color_trc", "bt709", "-color_range", "tv", "-metadata:s:v:0", "alpha_mode=1", "-an", str(tmp)],
        stdin=subprocess.PIPE)
    frame_bytes = w * h * 3
    prev, n, t0 = None, 0, time.time()
    small = []
    rgba = np.empty((h, w, 4), np.uint8)
    try:
        while True:
            buf = reader.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            rgb = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            m = _mask(sess, name, rgb, w, h)
            if prev is not None:
                m = (1 - SMOOTH) * m + SMOOTH * prev
            prev = m
            small.append(cv2.resize(m, (GRID[1], GRID[0]), interpolation=cv2.INTER_AREA))
            rgba[..., :3] = rgb
            rgba[..., 3] = np.clip(m * 255 + 0.5, 0, 255).astype(np.uint8)
            writer.stdin.write(rgba.tobytes())
            n += 1
            if n % 150 == 0:
                progress(f"  freigestellt: {n}{f'/{total}' if total else ''} Bilder ({time.time() - t0:.0f} s)")
    finally:
        writer.stdin.close()
        writer.wait()
        reader.stdout.close()
        reader.wait()
    if writer.returncode != 0 or n == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Freistellen fehlgeschlagen (ffmpeg)")
    tmp.replace(out)
    np.save(proj.path("cutout_masks.npy"), (np.clip(np.stack(small), 0, 1) * 255).astype(np.uint8))
    info = {**_stamp(proj), "frames": n, "fps": fps, "seconds": round(time.time() - t0, 1),
            "provider": sess.get_providers()[0], "model": "u2net_human_seg"}
    write_json(proj.path("cutout.json"), info)
    return info


class Masks:
    """Kleine Personen-Masken des Projekts: wo ist zu einem Zeitpunkt Hintergrund (für Effekte hinter der Person)."""

    def __init__(self, proj: Project):
        self.m = np.load(proj.path("cutout_masks.npy"))
        self.fps = float((read_json(proj.path("cutout.json")) or {}).get("fps") or 30)

    def bg_rows(self, t: float, x0: float = 60 / 1080, x1: float = 1020 / 1080) -> list[float]:
        """Anteil Hintergrund je Zeile (48 Zeilen über die Bildhöhe) im waagrechten Bereich x0..x1, zum Zeitpunkt t."""
        i = min(max(int(round(t * self.fps)), 0), len(self.m) - 1)
        a, b = int(x0 * GRID[1]), max(int(round(x1 * GRID[1])), int(x0 * GRID[1]) + 1)
        return [round(1 - float(r) / 255, 2) for r in self.m[i, :, a:b].mean(axis=1)]
