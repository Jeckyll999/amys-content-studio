"""Schritt 5: HyperFrames rendern und Lautheit auf Social-Media-Standard (-14 LUFS) bringen."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

from .common import EXPORT, HYPERFRAMES, OUT_FPS, Project, ffmpeg

LUFS, TRUE_PEAK, LRA = -14.0, -1.5, 11.0


def loudnorm(src: Path, dst: Path) -> dict:
    """Zweistufige EBU-R128-Normalisierung, Bild wird nur kopiert."""
    flt = f"loudnorm=I={LUFS}:TP={TRUE_PEAK}:LRA={LRA}"
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(src), "-af", flt + ":print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    m = json.loads(re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr)[-1])
    if not float(m["input_i"]) > -65:  # (fast) stumm: nichts anzugleichen, Stille nicht hochziehen
        ffmpeg("-i", src, "-c:v", "copy", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", dst)
        return m
    flt2 = (f"{flt}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    ffmpeg("-i", src, "-c:v", "copy", "-af", flt2, "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", dst)
    return m


def render(proj: Project, quality: str = "standard", out: Path | None = None,
           on_progress: Callable[[float, str], None] | None = None) -> Path:
    """Rendert hf/ zu MP4. on_progress(prozent 0..100, phase) wird aus den @hf-progress-Zeilen gespeist."""
    EXPORT.mkdir(exist_ok=True)
    out = Path(out) if out else EXPORT / f"{proj.name}.mp4"
    raw = proj.path("render_raw.mp4")
    cmd = [str(HYPERFRAMES), "render", "-o", str(raw), "--fps", str(OUT_FPS), "-q", quality]
    # Mac mit 8 GB: HyperFrames schaltet sonst in den Sparmodus (1 Worker) – getestet: 3 Worker + GPU-Encoding
    # ist gut doppelt so schnell bei gleichem Bild. --browser-gpu: die automatische GPU-Erkennung fällt sonst auf
    # Software-Rendering zurück, dann kostet der Farblook ~4x so viel Zeit (Test: 70 s -> 19 s, Bild gleich).
    # Auf dem Mac an, sonst aus (dort wählt HyperFrames passend selbst). CS_RENDER_FAST=1 / 0 erzwingt es.
    if os.environ.get("CS_RENDER_FAST", "1" if sys.platform == "darwin" else "0") != "0":
        cmd += ["--no-low-memory-mode", "-w", os.environ.get("CS_RENDER_WORKERS", "3"), "--gpu", "--browser-gpu"]
    print("  $", " ".join(cmd), flush=True)
    p = subprocess.Popen(cmd, cwd=proj.hf_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    tail = []
    for line in p.stdout:
        tail = (tail + [line.rstrip()])[-40:]
        if line.startswith("@hf-progress") and on_progress:
            try:
                d = json.loads(line.split(" ", 1)[1])
                on_progress(min(float(d.get("pct", 0)), 99.0), d.get("code", ""))
            except (ValueError, IndexError):
                pass
    if p.wait() != 0:
        raise RuntimeError("HyperFrames-Render fehlgeschlagen:\n" + "\n".join(tail[-15:]))
    if on_progress:
        on_progress(99.0, "loudness")
    m = loudnorm(raw, out)
    print(f"  Lautheit {float(m['input_i']):.1f} LUFS -> {LUFS} LUFS" if float(m["input_i"]) > -65 else "  Ohne Ton")
    print(f"  Fertig: {out}")
    return out
