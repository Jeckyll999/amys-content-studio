"""Baut für ein Projekt jede Stil-Vorlage einmal und meldet Einblendungen + größte Breite.

Aufruf: .venv\\Scripts\\python.exe tools\\check_styles.py <projektname>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import Project, read_json  # noqa: E402
from pipeline.compose import (Measure, build_html, caption_box, list_styles, make_groups,  # noqa: E402
                              resolve_design)

proj = Project(sys.argv[1])
edit = read_json(proj.edit)
for s in list_styles():
    st = resolve_design({"style": s["id"]})
    m = Measure(st["font"], st["caption"])
    groups = make_groups(edit["words"], st["caption"], edit["duration"], m)
    widest = max(m.width([w["t"] for w in g["words"]], g["size"]) for g in groups)
    html = build_html(edit, st, "preview")
    print(f"{s['id']:16s} {st['font']['family']:18s} {len(groups):3d} Einblendungen, "
          f"breiteste {widest:5.0f}px / max {caption_box(st['caption'])[1]:.0f}px, HTML {len(html) // 1024} KB")
