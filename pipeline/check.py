"""Kontrollbilder: Standbilder der fertigen Komposition an den wichtigen Stellen, als ein Übersichtsblatt.

Dieselbe Komposition wie beim Rendern (HyperFrames snapshot), aber in Sekunden statt Minuten – damit Claude
vor dem Rendern sieht, ob Untertitel, Karten, B-Roll, Zooms, Rahmen und Filter so sitzen wie gedacht.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import animationen, compose
from . import highlights as hl
from .common import HYPERFRAMES, Project, read_json

LABEL = {"bullet": "Bullet", "broll": "B-Roll", "zoom": "Zoom", "keyword": "Wort", "animation": "Animation"}
PRIORITY = {"bullet": 0, "animation": 0, "broll": 1, "zoom": 2, "keyword": 3, "": 4}


def moments(edit: dict, items: list[dict], limit: int = 16, hook: dict | None = None) -> list[tuple[float, str]]:
    """(Zeit, Beschriftung): Anfang, jede Hervorhebung an ihrer aussagekräftigsten Stelle, Lücken gleichmäßig gefüllt.
    Mit Hook-Titel zeigt das Anfangsbild den Hook vollständig eingeblendet."""
    dur = edit["duration"]
    start = (min(1.2, hl.hook_end(hook, edit["words"], dur) - 0.4), "Hook") if hook else (0.4, "Anfang")
    cand = []
    for it in hl.to_timeline(items, edit["words"], edit.get("segments")):
        a, b = it["start"], it["end"]
        if it["type"] == "animation":  # nach dem Tippen, wenn das Endbild steht
            t = a + 0.75 * (it.get("length") or (animationen.template(it.get("template")) or {}).get("duration", 2.0))
        else:
            t = {"bullet": a + 0.8, "broll": (a + b) / 2, "zoom": a + 0.35, "keyword": a + 0.12}[it["type"]]
        cand.append((min(t, dur - 0.1), f"{LABEL[it['type']]} {it['id']}", it["type"]))
    cand.sort(key=lambda c: (PRIORITY[c[2]], c[0]))
    picked = [(*start, "")] + cand[:limit - 1]  # der Anfang (Hook) immer
    # bei wenigen Hervorhebungen gleichmäßig auffüllen, damit das ganze Video zu sehen ist
    n_fill = max(0, min(limit, 8) - len(picked))
    for k in range(n_fill):
        picked.append(((k + 0.5) * dur / n_fill, "", ""))
    picked.sort(key=lambda c: c[0])
    merged: list[tuple[float, str]] = []
    for t, label, _ in picked:
        if merged and t - merged[-1][0] < 0.5:
            merged[-1] = (merged[-1][0], " + ".join(x for x in (merged[-1][1], label) if x))
        else:
            merged.append((round(t, 2), label))
    return merged


def snapshots(proj: Project, times: list[float], out_dir: Path) -> list[Path]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    at = ",".join(f"{t:.2f}" for t in times)
    p = subprocess.run([str(HYPERFRAMES), "snapshot", str(proj.hf_dir), "--at", at, "--no-end", "-o", str(out_dir)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    shots = sorted(out_dir.glob("frame-*.png"))  # frame-00-at-1.50s.png … in der Reihenfolge von --at
    if p.returncode != 0 or len(shots) != len(times):
        raise RuntimeError(f"Snapshot fehlgeschlagen ({len(shots)}/{len(times)} Bilder):\n{(p.stdout + p.stderr)[-1500:]}")
    return shots


def sheet(shots: list[Path], labels: list[str], out: Path, cols: int = 6, tile_w: int = 270) -> Path:
    tile_h = tile_w * 16 // 9
    tiles = []
    for shot, label in zip(shots, labels):
        img = cv2.resize(cv2.imread(str(shot)), (tile_w, tile_h), interpolation=cv2.INTER_AREA)
        bar = np.full((30, tile_w, 3), 30, np.uint8)
        cv2.putText(bar, label[:34], (6, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (90, 230, 255), 1, cv2.LINE_AA)
        tiles.append(np.vstack([bar, img]))
    cols = min(cols, len(tiles))
    while len(tiles) % cols:
        tiles.append(np.full_like(tiles[0], 12))
    gap = np.full((tiles[0].shape[0], 6, 3), 60, np.uint8)
    rows = [np.hstack([x for t in tiles[i:i + cols] for x in (t, gap)][:-1]) for i in range(0, len(tiles), cols)]
    hgap = np.full((6, rows[0].shape[1], 3), 60, np.uint8)
    cv2.imwrite(str(out), np.vstack([x for r in rows for x in (r, hgap)][:-1]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return out


def check(proj: Project, at: list[float] | None = None) -> dict:
    """Komposition schreiben, Standbilder erzeugen, Übersichtsblatt projects/<name>/check/uebersicht.jpg."""
    compose.compose(proj)
    edit = read_json(proj.edit)
    data = hl.load(proj)
    plan = [(round(t, 2), "") for t in at] if at else moments(edit, data["items"], hook=data.get("hook"))
    plan = [(min(max(t, 0.0), edit["duration"] - 0.05), lab) for t, lab in plan]
    folder = proj.path("check")
    shots = snapshots(proj, [t for t, _ in plan], folder / "bilder")
    labels = [f"{t:.1f}s {lab}".strip() for t, lab in plan]
    out = sheet(shots, labels, folder / "uebersicht.jpg")
    return {"sheet": out, "shots": [{"t": t, "label": lab, "file": str(f)} for (t, lab), f in zip(plan, shots)]}
