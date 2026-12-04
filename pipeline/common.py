"""Gemeinsame Helfer: Pfade, Projektordner, ffmpeg/ffprobe, JSON, .env."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ROOT / "projects"
EXPORT = ROOT / "export"
ASSETS = ROOT / "assets"
STYLES = ROOT / "styles"
HYPERFRAMES = ROOT / "node_modules" / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")

OUT_W, OUT_H, OUT_FPS = 1080, 1920, 30


def _refresh_path() -> None:
    """Shells, die vor der winget-Installation offen waren, kennen ffmpeg/node noch nicht."""
    if shutil.which("ffmpeg") and shutil.which("node"):
        return
    if os.name != "nt":
        return
    import winreg

    parts = []
    for hive, key in (
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    ):
        try:
            with winreg.OpenKey(hive, key) as k:
                parts.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            pass
    os.environ["PATH"] = os.pathsep.join(parts + [os.environ.get("PATH", "")])


_refresh_path()

# Keine Nutzungsdaten an HeyGen (Wunsch des Nutzers) – zusätzlich zu `hyperframes telemetry disable`
os.environ.setdefault("HYPERFRAMES_NO_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")


def init_gpu() -> None:
    """torch zuerst importieren: macht cublas/cudnn aus torch/lib für ctranslate2 und onnxruntime ladbar."""
    import torch  # noqa: F401


def run(cmd: list, quiet: bool = False, **kw) -> subprocess.CompletedProcess:
    cmd = [str(c) for c in cmd]
    if not quiet:
        print("  $", " ".join(c if " " not in c else f'"{c}"' for c in cmd)[:300], flush=True)
    return subprocess.run(cmd, check=True, **kw)


def ffmpeg(*args, quiet: bool = True) -> None:
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], quiet=quiet)


def ffprobe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    data = json.loads(out)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    info = {"duration": float(data["format"]["duration"]), "has_audio": a is not None}
    if v:
        num, den = (v.get("avg_frame_rate") or v["r_frame_rate"]).split("/")
        w, h = int(v["width"]), int(v["height"])
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(sd["rotation"])
        rot = int(v.get("tags", {}).get("rotate", rot))
        if abs(rot) % 180 == 90:  # Handyvideos: hochkant gefilmt, aber mit Rotations-Flag gespeichert
            w, h = h, w
        info.update(width=w, height=h, fps=float(num) / float(den) if float(den) else 30.0, rotation=rot)
    return info


def read_json(path: Path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_env() -> dict:
    env = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def slugify(text: str) -> str:
    text = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "projekt"


@dataclass
class Project:
    """Arbeitsordner eines Videos unter projects/<name>/."""

    name: str

    @property
    def dir(self) -> Path:
        return PROJECTS / self.name

    def path(self, name: str) -> Path:
        return self.dir / name

    # feste Dateinamen der Pipeline-Schritte
    source = property(lambda s: s.path("source.json"))         # Pfad + ffprobe-Infos zum Rohvideo
    audio = property(lambda s: s.path("audio16k.wav"))          # Mono 16 kHz für die Spracherkennung
    transcript = property(lambda s: s.path("transcript.json"))  # Wörter mit Zeitstempeln (Rohvideo-Zeit)
    transcript_txt = property(lambda s: s.path("transcript.txt"))  # nummerierte Wörter zum Durchsehen
    review = property(lambda s: s.path("review.json"))          # Versprecher/Wiederholungen zum Entfernen
    edit = property(lambda s: s.path("edit.json"))              # Bearbeitungsplan
    base_video = property(lambda s: s.path("base.mp4"))         # geschnitten + 9:16, ohne Grafik
    hf_dir = property(lambda s: s.path("hf"))                   # HyperFrames-Projekt

    def raw_video(self) -> Path:
        return Path(read_json(self.source)["path"])
