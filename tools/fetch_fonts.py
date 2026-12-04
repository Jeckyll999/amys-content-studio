"""Lädt freie Schriftarten (OFL/Apache, kommerziell nutzbar) aus dem Google-Fonts-Repository,
prüft deutsche Sonderzeichen und trägt sie in assets/manifest.json ein.

Aufruf: .venv\\Scripts\\python.exe tools\\fetch_fonts.py
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
MANIFEST = ROOT / "assets" / "manifest.json"
BASE = "https://raw.githubusercontent.com/google/fonts/main/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) video-pipeline/0.1"}
GERMAN = "ÄÖÜäöüß„“–"

# id, Familie, Repo-Ordner, Datei, Lizenzdatei, Lizenz, Standardgewicht, variabel
FONTS_TO_GET = [
    ("poppins", "Poppins", "ofl/poppins", "Poppins-ExtraBold.ttf", "OFL.txt", "SIL Open Font License 1.1", 800, False),
    ("inter", "Inter", "ofl/inter", "Inter[opsz,wght].ttf", "OFL.txt", "SIL Open Font License 1.1", 600, True),
    ("anton", "Anton", "ofl/anton", "Anton-Regular.ttf", "OFL.txt", "SIL Open Font License 1.1", 400, False),
    ("bebasneue", "Bebas Neue", "ofl/bebasneue", "BebasNeue-Regular.ttf", "OFL.txt", "SIL Open Font License 1.1", 400, False),
    ("archivoblack", "Archivo Black", "ofl/archivoblack", "ArchivoBlack-Regular.ttf", "OFL.txt", "SIL Open Font License 1.1", 400, False),
    ("bangers", "Bangers", "ofl/bangers", "Bangers-Regular.ttf", "OFL.txt", "SIL Open Font License 1.1", 400, False),
    ("permanentmarker", "Permanent Marker", "apache/permanentmarker", "PermanentMarker-Regular.ttf", "LICENSE.txt", "Apache License 2.0", 400, False),
    ("dmserif", "DM Serif Display", "ofl/dmserifdisplay", "DMSerifDisplay-Regular.ttf", "OFL.txt", "SIL Open Font License 1.1", 400, False),
    # schmale Serifenschrift, wie sie in vielen Reels für ruhige Untertitel genutzt wird
    ("instrumentserif", "Instrument Serif", "ofl/instrumentserif", "InstrumentSerif-Regular.ttf", "OFL.txt", "SIL Open Font License 1.1", 400, False),
]


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def missing_glyphs(path: Path) -> str:
    from fontTools.ttLib import TTFont

    cmap = TTFont(str(path)).getBestCmap()
    return "".join(c for c in GERMAN if ord(c) not in cmap)


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    have = {f["id"] for f in manifest["fonts"]}
    for fid, family, folder, file, lic, lic_name, weight, variable in FONTS_TO_GET:
        target = FONTS / fid
        target.mkdir(parents=True, exist_ok=True)
        local = target / file.replace("[", "-").replace("]", "").replace(",", "-")
        if not local.exists():
            local.write_bytes(get(BASE + folder + "/" + urllib.parse.quote(file)))
            (target / lic).write_bytes(get(BASE + folder + "/" + lic))
        miss = missing_glyphs(local)
        status = "ok" if not miss else f"FEHLT: {miss}"
        print(f"  {family:18s} {local.stat().st_size // 1024:5d} KB  Umlaute: {status}")
        if miss.strip("„“–"):  # ohne ÄÖÜß unbrauchbar für deutsche Untertitel
            print(f"    -> {family} wird nicht übernommen")
            continue
        if fid in have:
            continue
        manifest["fonts"].append({
            "id": fid, "family": family, "file": f"fonts/{fid}/{local.name}",
            "weight": weight, "variable": variable,
            "source": f"https://github.com/google/fonts/tree/main/{folder}",
            "license": lic_name, "license_file": f"fonts/{fid}/{lic}",
            "commercial_use": True, "attribution_required": False,
        })
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
