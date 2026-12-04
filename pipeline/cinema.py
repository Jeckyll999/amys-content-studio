"""Cinematic Effects: weicher, filmischer Look bei scharfem Bild und natürlicher Haut.

Eigene Kategorie neben Filtern und Farbkorrektur (grade.py), die unverändert bleiben und darüber liegen:
Die Effekte bearbeiten das Bild des Sprechers (base.mp4) – die Farbkorrektur von HyperFrames färbt das
Ergebnis danach wie bisher. Beides ist frei kombinierbar.

Eine einzige Bildverarbeitung (Processor) rechnet
  - das Vorschaubild im Board (still(), ein Bild in ~1 s, sofort nach jeder Änderung) und
  - das bearbeitete Basisvideo (bake()), das Board-Vorschau beim Abspielen und Render verwenden.
Dadurch sehen Vorschau und Export gleich aus.

Keine pauschale Weichzeichnung: Jeder Effekt wirkt nur dort, wo er hingehört –
  Hautglättung nur auf Haut (Farbe am Gesicht gemessen, Augen/Brauen/Mund ausgespart, feine Poren bleiben),
  Hintergrund-Unschärfe nur hinter der freigestellten Person, Schärfen nur an echten Details (nicht Haut,
  Rauschen oder Hintergrund), Diffusion/Bloom/Halation nur in den Lichtern und als Zugabe zum scharfen Bild.

Lokal und kostenlos: OpenCV, YuNet (Gesicht, MIT) und U²-Net (Person, Apache-2.0) aus assets/models.

Einstellungen in edit.json → design.cinema: <effekt> (an/aus) und <effekt>_amount (0..1).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import queue
import threading
import time
from pathlib import Path

import numpy as np

from .common import Project, ffprobe

VERSION = 4  # bei Änderungen an der Bildverarbeitung erhöhen: alte Zwischenstände werden neu gerechnet

# Reihenfolge = Verarbeitungsreihenfolge
EFFECTS = [
    ("denoise", "Noise Reduction", "Entfernt Bildrauschen, feine Details bleiben erhalten.", 0.4),
    ("skin", "Skin Smoothing", "Gleicht Unebenheiten der Haut aus – nur auf der Haut, Poren, Augen und Mund bleiben.", 0.4),
    ("bg_blur", "Background Blur", "Hintergrund weich wie bei offener Blende, die Person bleibt scharf.", 0.5),
    ("sharpen", "Selective Sharpening", "Schärft Augen, Haare und Kanten – nicht Haut, Rauschen oder Hintergrund.", 0.4),
    ("diffusion", "Soft Diffusion", "Sanfter Schimmer in den Lichtern wie ein Diffusionsfilter vor dem Objektiv.", 0.35),
    ("bloom", "Bloom", "Helle Stellen strahlen weich aus.", 0.3),
    ("halation", "Halation", "Warmer, rötlicher Filmschimmer um helle Kanten.", 0.3),
]
IDS = [e[0] for e in EFFECTS]
NAMES = {e[0]: e[1] for e in EFFECTS}
CINEMA_DEFAULTS: dict = {}
for _id, _n, _d, _amt in EFFECTS:
    CINEMA_DEFAULTS[_id] = False
    CINEMA_DEFAULTS[f"{_id}_amount"] = _amt


def info() -> list[dict]:
    return [{"id": i, "name": n, "description": d, "default": a} for i, n, d, a in EFFECTS]


def active(C: dict | None) -> dict[str, float]:
    """Eingeschaltete Effekte mit Stärke > 0 -> {id: stärke 0..1}."""
    C = C or {}
    out = {}
    for i in IDS:
        amt = float(C.get(f"{i}_amount", CINEMA_DEFAULTS[f"{i}_amount"]) or 0)
        if C.get(i) and amt > 0:
            out[i] = round(min(max(amt, 0.0), 1.0), 3)
    return out


def clean(patch: dict) -> dict:
    """Eingaben prüfen: Schalter -> bool, Stärken -> 0..1 (Prozentwerte > 1 werden umgerechnet)."""
    out = {}
    for k, v in patch.items():
        if k in IDS:
            out[k] = bool(v)
        elif k.endswith("_amount") and k[:-7] in IDS:
            v = float(v)
            if v > 1:
                v /= 100
            out[k] = round(min(max(v, 0.0), 1.0), 3)
    return out


def signature(proj: Project, act: dict) -> str:
    st = proj.base_video.stat()
    raw = json.dumps([VERSION, sorted(act.items()), st.st_size, round(st.st_mtime, 3)])
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def folder(proj: Project) -> Path:
    return proj.path("cinema")


def baked_path(proj: Project, act: dict) -> Path:
    return folder(proj) / f"base-{signature(proj, act)}.mp4"


def ready_video(proj: Project, C: dict | None) -> Path | None:
    """Bearbeitetes Basisvideo, wenn Effekte aktiv sind und es fertig gerechnet ist."""
    act = active(C)
    if not act:
        return None
    p = baked_path(proj, act)
    return p if p.exists() else None


# ---------------------------------------------------------------- Rechnen mit PyTorch (Grafikkarte, sonst CPU)

_dev = None


def _torch():
    """(torch, F, Gerät). Auf der Grafikkarte, wenn vorhanden – sonst auf der CPU (gleiches Ergebnis, langsamer)."""
    global _dev
    import torch
    import torch.nn.functional as F

    if _dev is None:
        _dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        torch.set_grad_enabled(False)
    return torch, F, _dev


_kernels: dict = {}


def _blur(x, sigma: float):
    """Gauß-Weichzeichnung eines Tensors (C, H, W), getrennt in x und y."""
    torch, F, _ = _torch()
    sigma = max(float(sigma), 0.3)
    key = (round(sigma, 3), x.device)
    if key not in _kernels:
        r = max(1, int(np.ceil(3 * sigma)))
        t = torch.arange(-r, r + 1, dtype=torch.float32, device=x.device)
        k = torch.exp(-t * t / (2 * sigma * sigma))
        _kernels[key] = k / k.sum()
    k = _kernels[key]
    r = (k.numel() - 1) // 2
    C = x.shape[0]
    y = F.pad(x[None], (r, r, 0, 0), mode="replicate")
    y = F.conv2d(y, k.view(1, 1, 1, -1).expand(C, 1, 1, -1), groups=C)
    y = F.pad(y, (0, 0, r, r), mode="replicate")
    return F.conv2d(y, k.view(1, 1, -1, 1).expand(C, 1, -1, 1), groups=C)[0]


def _box(x, r: int):
    _, F, _ = _torch()
    return F.avg_pool2d(x[None], 2 * r + 1, 1, r, count_include_pad=False)[0]


def _resize(x, h: int, w: int):
    _, F, _ = _torch()
    down = h < x.shape[1]
    return F.interpolate(x[None], size=(h, w), mode="area" if down else "bilinear",
                         **({} if down else {"align_corners": False}))[0]


def _lum(x):
    return 0.2126 * x[0:1] + 0.7152 * x[1:2] + 0.0722 * x[2:3]


def _ss(e0: float, e1: float, x):
    """smoothstep (auch fallend, wenn e0 > e1) – für Tensoren und NumPy-Arrays."""
    t = (x - e0) / (e1 - e0)
    t = t.clamp(0.0, 1.0) if hasattr(t, "clamp") else np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---------------------------------------------------------------- Modelle (einmal je Prozess)

_model_lock = threading.Lock()
_models: dict = {}


def _u2net():
    with _model_lock:
        if "u2" not in _models:
            from . import cutout

            cutout.ensure_model(False)
            sess = cutout._session()
            _models["u2"] = (sess, sess.get_inputs()[0].name)
        return _models["u2"]


def _yunet(w: int, h: int):
    import cv2

    from .cut import YUNET

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    return cv2.FaceDetectorYN.create(str(YUNET), "", (w, h), 0.6)


# ---------------------------------------------------------------- Bildverarbeitung

class Processor:
    """Rechnet die aktiven Effekte auf Einzelbilder (RGB uint8). analyze() bestimmt Gesicht und Person der Reihe
    nach und beruhigt sie zeitlich, apply() rechnet die Effekte (PyTorch)."""

    def __init__(self, act: dict, w: int, h: int):
        self.a, self.w, self.h = act, w, h
        self.need_face = "skin" in act or "sharpen" in act
        self.need_person = "bg_blur" in act
        self.det = None
        self.face = None
        self.miss = 0
        self.person = None
        if self.need_face:
            s = 640 / max(w, h)
            self.det_scale = s
            self.det = _yunet(round(w * s), round(h * s))
        if self.need_person:
            self.u2 = _u2net()

    # -- Masken (der Reihe nach)
    def analyze(self, rgb: np.ndarray) -> tuple:
        import cv2

        face = person = None
        if self.det is not None:
            s = self.det_scale
            small = cv2.resize(rgb, (round(self.w * s), round(self.h * s)), interpolation=cv2.INTER_AREA)
            _, faces = self.det.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
            if faces is not None and len(faces):
                f = max(faces, key=lambda f: f[2] * f[3])[:14].astype(np.float32) / s
                if self.face is not None and abs(f[0] - self.face[0]) < 0.25 * f[2]:
                    f = 0.55 * f + 0.45 * self.face  # ruhiger Verlauf, kein Zittern der Maske
                self.face, self.miss = f, 0
            else:
                self.miss += 1
                if self.miss > 12:
                    self.face = None
            face = self.face
        if self.need_person:
            from .cutout import SIZE, SMOOTH, _mask

            sess, name = self.u2
            m = _mask(sess, name, rgb, SIZE, SIZE)  # klein lassen, vergrößert wird auf der Grafikkarte
            if self.person is not None:
                m = (1 - SMOOTH) * m + SMOOTH * self.person
            self.person = m
            person = m
        return face, person

    # -- Hautmaske um das Gesicht (verkleinert gerechnet: die Maske ist ohnehin weich)
    @staticmethod
    def skin_mask(rgb: np.ndarray, f: np.ndarray):
        """-> (Maske klein HxW, ROI (y0, y1, x0, x1), Maßstab s, ROI klein als float RGB) oder None."""
        import cv2

        H, W = rgb.shape[:2]
        x, y, fw, fh = (float(v) for v in f[:4])
        if fw < 24:
            return None
        lm = f[4:14].reshape(5, 2)  # rechtes Auge, linkes Auge, Nase, rechter/linker Mundwinkel (Bildsicht)
        x0, x1 = int(max(0, x - 0.45 * fw)), int(min(W, x + 1.45 * fw))
        y0, y1 = int(max(0, y - 0.55 * fh)), int(min(H, y + 1.7 * fh))
        if x1 - x0 < 16 or y1 - y0 < 16:
            return None
        s = min(1.0, 160.0 / fw)  # Gesicht etwa 160 px breit
        sw, sh = max(8, round((x1 - x0) * s)), max(8, round((y1 - y0) * s))
        Rs = cv2.resize(rgb[y0:y1, x0:x1], (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        ycc = cv2.cvtColor(Rs, cv2.COLOR_RGB2YCrCb)
        xx = (np.arange(sw, dtype=np.float32) + 0.5) / s + x0  # Koordinaten in Vollbild-Pixeln
        yy = ((np.arange(sh, dtype=np.float32) + 0.5) / s + y0)[:, None]
        # Hautfarbe an den Wangen messen (zwischen Auge und Mundwinkel) -> passt sich jedem Hautton und Licht an
        samples = []
        rad = max(2, int(0.05 * fw * s))
        for eye, mouth in ((lm[0], lm[3]), (lm[1], lm[4])):
            cx, cy = (eye + mouth) / 2
            cx = cx + (cx - lm[2][0]) * 0.25
            px, py = int((cx - x0) * s), int((cy - y0) * s)
            patch = ycc[max(0, py - rad):py + rad, max(0, px - rad):px + rad].reshape(-1, 3)
            if len(patch):
                samples.append(patch)
        if not samples:
            return None
        ref = np.median(np.concatenate(samples), axis=0)
        d2 = (ycc[..., 1] - ref[1]) ** 2 + (ycc[..., 2] - ref[2]) ** 2
        color = np.exp(-d2 / (2 * 0.035 ** 2)) * _ss(0.06, 0.18, ycc[..., 0])

        def ell(cx, cy, ax, ay):
            return np.sqrt(((xx - cx) / ax) ** 2 + ((yy - cy) / ay) ** 2)

        # Form: Gesicht samt Stirn und Hals, weich auslaufend
        geo = _ss(1.0, 0.82, ell(x + fw / 2, y + 0.62 * fh, 0.78 * fw, 1.25 * fh))
        # Augen samt Brauen, Mund und Nasenlöcher aussparen: dort sitzen die Details, die scharf bleiben sollen
        eye_d = float(np.hypot(*(lm[1] - lm[0])))
        keep = np.zeros((sh, sw), np.float32)
        for ex_, ey_ in lm[:2]:
            keep = np.maximum(keep, _ss(1.15, 0.85, ell(ex_, ey_ - 0.1 * eye_d, 0.34 * eye_d, 0.3 * eye_d)))
        mx, my = (lm[3] + lm[4]) / 2
        mw = float(np.hypot(*(lm[4] - lm[3])))
        keep = np.maximum(keep, _ss(1.15, 0.85, ell(mx, my, 0.62 * mw + 0.03 * fw, 0.13 * fw)))
        nx, ny = lm[2]
        keep = np.maximum(keep, 0.7 * _ss(1.15, 0.85, ell(nx, ny + 0.04 * fw, 0.13 * fw, 0.06 * fw)))
        S = cv2.GaussianBlur((color * geo * (1 - keep)).astype(np.float32), (0, 0), max(0.8, 0.012 * fw * s))
        return S, (y0, y1, x0, x1), s, Rs

    # -- Effekte auf ein Bild
    def apply(self, rgb: np.ndarray, face, person) -> np.ndarray:
        torch, F, dev = _torch()
        a = self.a
        H, W = rgb.shape[:2]
        if not rgb.flags.writeable:  # Bild aus dem Lesepuffer: Torch braucht ein beschreibbares Array
            rgb = rgb.copy()
        x = torch.from_numpy(rgb).to(dev).permute(2, 0, 1).float().div_(255)
        T = lambda arr: torch.from_numpy(np.ascontiguousarray(arr)).to(dev)  # noqa: E731
        skin = self.skin_mask(rgb, face) if face is not None and ("skin" in a or "sharpen" in a) else None
        S = None
        if skin is not None:
            S_small, (y0, y1, x0, x1), s, Rs = skin
            S = _resize(T(S_small)[None], y1 - y0, x1 - x0)  # (1, h, w)

        if "skin" in a and S is not None:
            fw = float(face[2])
            R = x[:, y0:y1, x0:x1]
            # kantenerhaltende Glättung (Guided Filter) verkleinert rechnen und auf das volle Bild anwenden:
            # out = A·R + B – Kanten bleiben in voller Auflösung erhalten
            Rt = T(Rs).permute(2, 0, 1)
            r = max(1, round(0.028 * fw * s))
            mean = _box(Rt, r)
            var = _box(Rt * Rt, r) - mean * mean
            A = var / (var + 0.0016)
            B = mean - A * mean
            A = _resize(_box(A, r), y1 - y0, x1 - x0)
            B = _resize(_box(B, r), y1 - y0, x1 - x0)
            fine = R - _blur(R, max(0.8, fw / 420))  # Poren und feine Hautstruktur bleiben
            target = A * R + B + fine * 0.6
            x[:, y0:y1, x0:x1] = R + (target - R) * (S * (0.9 * a["skin"]))

        P = None
        if "bg_blur" in a and person is not None:
            P = _blur(_ss(0.2, 0.75, _resize(T(person.astype(np.float32))[None], H, W)), 1.5)  # (1, H, W)
            sh, sw = H // 4, W // 4
            Is = _resize(x, sh, sw)
            Bs = 1 - _resize(P, sh, sw)
            sig = 1.5 + 9.0 * a["bg_blur"]
            num = _blur(Is * Bs, sig)
            den = _blur(Bs, sig)
            bg = torch.where(den > 0.03, num / den.clamp_min(1e-4), _blur(Is, sig))  # Person blutet nicht hinein
            x = x + (_resize(bg, H, W) - x) * ((1 - P) * min(1.0, 0.45 + a["bg_blur"]))

        if "sharpen" in a:
            Y = _lum(x)
            D = (Y - _blur(Y, 1.3)).clamp(-0.12, 0.12)
            Wt = _ss(0.004, 0.022, D.abs()) * (1.6 * a["sharpen"])  # nur echte Details, kein Rauschen
            if S is not None:
                Wt[:, y0:y1, x0:x1] *= 1 - 0.85 * S
            if P is not None:
                Wt = Wt * P
            x = x + D * Wt

        if "diffusion" in a or "bloom" in a or "halation" in a:
            sh, sw = H // 4, W // 4
            Is = _resize(x.clamp(0, 1), sh, sw)
            Ys = _lum(Is)
            add = torch.zeros_like(Is)
            if "bloom" in a:
                br = Is * _ss(0.6, 1.0, Ys)
                add += (0.5 * _blur(br, 3.0) + 0.3 * _blur(br, 8.0) + 0.2 * _blur(br, 20.0)) * (1.5 * a["bloom"])
            if "halation" in a:
                hl = _ss(0.68, 0.95, Ys)
                ring = (0.7 * _blur(hl, 2.5) + 0.5 * _blur(hl, 7.0) - 0.8 * hl).clamp(0, 1)
                add += ring * torch.tensor([1.0, 0.3, 0.12], device=dev).view(3, 1, 1) * (1.4 * a["halation"])
            if "diffusion" in a:
                hi = Is * _ss(0.35, 0.95, Ys)
                glow = (0.6 * _blur(hi, 5.0) + 0.4 * _blur(hi, 14.0)) * (0.85 * a["diffusion"])
                x = 1 - (1 - x.clamp(0, 1)) * (1 - _resize(glow, H, W))
            x = x + _resize(add, H, W)

        out = (x.clamp(0, 1) * 255 + 0.5).to(torch.uint8).permute(1, 2, 0).contiguous()
        return out.cpu().numpy()


# ---------------------------------------------------------------- Video lesen / schreiben

def _denoise_filter(act: dict) -> str:
    d = act.get("denoise")
    if not d:
        return ""
    # hqdn3d: räumlich + zeitlich (zeitlich entfernt Rauschen, ohne Kanten weich zu machen)
    return (f"hqdn3d=luma_spatial={0.5 + 3.5 * d:.2f}:chroma_spatial={1 + 4 * d:.2f}"
            f":luma_tmp={1 + 5 * d:.2f}:chroma_tmp={1.5 + 6 * d:.2f},")


def _reader(src: Path, act: dict, start: float | None = None, frames: int | None = None) -> subprocess.Popen:
    cmd = ["ffmpeg", "-v", "error"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src)]
    if frames:
        cmd += ["-frames:v", str(frames)]
    cmd += ["-vf", _denoise_filter(act) + "scale=in_color_matrix=bt709:in_range=tv,format=rgb24",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE)


def still(proj: Project, C: dict | None, t: float) -> bytes:
    """Ein Bild zum Zeitpunkt t mit den aktiven Effekten (JPEG). Für die sofortige Vorschau im Board."""
    import cv2

    act = active(C)
    v = ffprobe(proj.base_video)
    w, h, fps = int(v["width"]), int(v["height"]), float(v.get("fps") or 30)
    t = max(0.0, float(t))
    pre = min(t, 0.5 if "denoise" in act else 0.0)  # zeitliche Rauschminderung braucht ein paar Bilder davor
    n = int(round(pre * fps)) + 1
    r = _reader(proj.base_video, act, t - pre, n)
    size = w * h * 3
    last = None
    try:
        while True:
            buf = r.stdout.read(size)
            if len(buf) < size:
                break
            last = buf
    finally:
        r.stdout.close()
        r.wait()
    if last is None:
        raise RuntimeError("Bild konnte nicht gelesen werden")
    rgb = np.frombuffer(last, np.uint8).reshape(h, w, 3)
    if act:
        with _model_lock_still:
            pr = Processor(act, w, h)
            rgb = pr.apply(rgb, *pr.analyze(rgb))
    ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("Bild konnte nicht kodiert werden")
    return jpg.tobytes()


_model_lock_still = threading.Lock()
_project_locks: dict[str, threading.Lock] = {}
_locks_lock = threading.Lock()


def _project_lock(proj: Project) -> threading.Lock:
    with _locks_lock:
        return _project_locks.setdefault(proj.name, threading.Lock())


class Cancelled(Exception):
    pass


def bake(proj: Project, C: dict | None, progress=None, cancel: threading.Event | None = None) -> Path:
    """Basisvideo mit den aktiven Effekten rechnen (zwischengespeichert je Einstellung). Ohne aktive Effekte:
    das unveränderte base.mp4. progress(anteil 0..1, text)."""
    act = active(C)
    if not act:
        return proj.base_video
    out = baked_path(proj, act)
    with _project_lock(proj):
        if out.exists():
            return out
        folder(proj).mkdir(exist_ok=True)
        for old in folder(proj).glob("base-*"):  # nur die aktuelle Fassung behalten
            try:
                old.unlink(missing_ok=True)
            except OSError:  # spielt gerade in der Vorschau (Windows sperrt die Datei) – beim nächsten Mal
                pass
        v = ffprobe(proj.base_video)
        w, h = int(v["width"]), int(v["height"])
        fps = v.get("fps") or 30
        total = int(round(float(v.get("duration") or 0) * float(fps))) or 1
        part = out.with_name(out.stem + ".part.mp4")
        pr = Processor(act, w, h)
        reader = _reader(proj.base_video, act)
        writer = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
             "-i", "-", "-i", str(proj.base_video), "-map", "0:v", "-map", "1:a?",
             "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-g", "30",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
             "-c:a", "copy", "-movflags", "+faststart", str(part)],
            stdin=subprocess.PIPE)
        size = w * h * 3
        n, t0 = 0, time.time()
        frames_in: queue.Queue = queue.Queue(maxsize=8)
        frames_out: queue.Queue = queue.Queue(maxsize=8)

        def read_loop() -> None:  # Dekodieren läuft parallel zum Rechnen
            while True:
                buf = reader.stdout.read(size)
                if len(buf) < size:
                    frames_in.put(None)
                    return
                frames_in.put(buf)

        def write_loop() -> None:  # Kodieren ebenso
            while (item := frames_out.get()) is not None:
                try:
                    writer.stdin.write(item)
                except OSError:
                    return

        threads = [threading.Thread(target=read_loop, daemon=True), threading.Thread(target=write_loop, daemon=True)]
        for th in threads:
            th.start()
        failed = None
        try:
            while (buf := frames_in.get()) is not None:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                rgb = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
                frames_out.put(pr.apply(rgb, *pr.analyze(rgb)).tobytes())
                n += 1
                if progress and n % 15 == 0:
                    progress(min(n / total, 0.99), f"{n}/{total} Bilder ({time.time() - t0:.0f} s)")
        except BaseException as e:  # noqa: BLE001 – aufräumen, dann weiterreichen
            failed = e
        finally:
            frames_out.put(None)
            threads[1].join(timeout=60)
            try:
                writer.stdin.close()
            except OSError:
                pass
            writer.wait()
            reader.kill()
            while threads[0].is_alive():  # Lesefaden freigeben, falls er an der vollen Warteschlange hängt
                try:
                    frames_in.get_nowait()
                except queue.Empty:
                    threads[0].join(timeout=0.1)
            reader.stdout.close()
            reader.wait()
        if failed is not None or writer.returncode != 0 or n == 0:
            part.unlink(missing_ok=True)
            if failed is not None:
                raise failed
            raise RuntimeError("Cinematic Effects: Kodieren fehlgeschlagen (ffmpeg)")
        part.replace(out)
        if progress:
            progress(1.0, f"fertig in {time.time() - t0:.0f} s")
        return out


# ---------------------------------------------------------------- Hintergrund-Berechnung fürs Board

class Baker:
    """Rechnet je Projekt im Hintergrund; eine neue Einstellung bricht die laufende Rechnung ab."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, dict] = {}

    def status(self, proj: Project, C: dict | None) -> dict:
        act = active(C)
        if not act:
            return {"active": False, "ready": True, "running": False, "progress": 1.0, "sig": None}
        sig = signature(proj, act)
        st = self._state.get(proj.name) or {}
        ready = baked_path(proj, act).exists()
        running = st.get("sig") == sig and st.get("running", False)
        return {"active": True, "ready": ready, "running": running and not ready, "sig": sig,
                "progress": 1.0 if ready else (st.get("progress", 0.0) if running else 0.0),
                "eta": st.get("eta") if running else None, "error": st.get("error") if st.get("sig") == sig else None}

    def ensure(self, proj: Project, C: dict | None) -> dict:
        """Rechnung für die aktuelle Einstellung starten, falls nötig (bricht eine veraltete ab)."""
        act = active(C)
        with self._lock:
            st = self._state.get(proj.name)
            if not act or baked_path(proj, act).exists():
                if st and st.get("running"):
                    st["cancel"].set()
                return self.status(proj, C)
            sig = signature(proj, act)
            if st and st.get("sig") == sig and st.get("running"):
                return self.status(proj, C)
            if st and st.get("running"):
                st["cancel"].set()
            cancel = threading.Event()
            new = {"sig": sig, "running": True, "progress": 0.0, "cancel": cancel, "started": time.time()}
            self._state[proj.name] = new

        def prog(frac: float, _msg: str) -> None:
            new["progress"] = round(frac, 3)
            el = time.time() - new["started"]
            new["eta"] = round(el / frac - el) if frac > 0.02 else None

        def run() -> None:
            try:
                bake(proj, {**{i: True for i in act}, **{f"{i}_amount": v for i, v in act.items()}}, prog, cancel)
            except Cancelled:
                pass
            except Exception as e:  # noqa: BLE001 – Fehler im Board anzeigen
                new["error"] = str(e)[-300:]
            finally:
                new["running"] = False

        threading.Thread(target=run, daemon=True, name=f"cinema-{proj.name}").start()
        return self.status(proj, C)


BAKER = Baker()
