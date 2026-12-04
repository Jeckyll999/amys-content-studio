"""HyperFrames-Bausteine: Vorlagen aus der öffentlichen HyperFrames-Registry übernehmen.

Zwei Teile:
1. Bibliothek (assets/hyperframes/<name>/): der Originalbaustein als Nachschlagequelle, mit Lizenz in
   quelle.json und assets/manifest.json ("bausteine"). Geladen wird nur von GitHub
   (raw.githubusercontent.com/heygen-com/hyperframes, Apache-2.0) – nie über `hyperframes add`, nie von
   static.heygen.ai, ohne Nutzungsdaten. Dateien, die anderswo liegen (Vorschauvideos, Assets per URL),
   werden übersprungen.
2. Effekte (pipeline/fx/<id>.json + <id>.js): die Umsetzung eines Bausteins für unsere Pipeline. Die
   Registry-Bausteine sind eigenständige Demos (fester Beispieltext, Querformat, Schriften/GSAP aus dem
   Netz) – ihre Idee wird hier als Effekt nachgebaut, der mit unseren Untertiteln, Schriften und dem
   Board zusammenspielt. Neuer Baustein = neues Dateipaar in pipeline/fx/, sonst keine Code-Änderung.

Effekt-Datei <id>.json:
  {"id", "kind": "caption", "name", "description", "source": <Registry-Name>, "license",
   "params": {..} (an das Skript), "css": "..." (optional),
   "preset": {"font": <Schrift-ID>, "caption": {...}}   # Look, der beim Auswählen übernommen wird}
Effekt-Skript <id>.js definiert FX.group = function (c) {...} – siehe fx/README.md.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import urllib.request
from pathlib import Path

from .common import ASSETS, read_json, write_json

REGISTRY = "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry"
REPO_LICENSE = "https://raw.githubusercontent.com/heygen-com/hyperframes/main/LICENSE"
LICENSE = "Apache License 2.0"
LIB = ASSETS / "hyperframes"
LICENSE_FILE = LIB / "LICENSE-Apache-2.0.txt"
FX_DIR = Path(__file__).parent / "fx"
CACHE = ASSETS / ".cache" / "hyperframes-registry.json"
TYPE_DIRS = {"hyperframes:component": "components", "hyperframes:block": "blocks", "hyperframes:example": "examples"}
TYPE_NAMES = {"hyperframes:component": "Komponente", "hyperframes:block": "Block", "hyperframes:example": "Beispiel"}
# Lizenzen, die kostenlos und kommerziell nutzbar sind (falls ein Baustein eine eigene angibt)
FREE = {"apache-2.0", "mit", "cc0-1.0", "cc0", "ofl-1.1", "bsd-2-clause", "bsd-3-clause", "isc"}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
MAX_BYTES = 5 * 1024 * 1024


class BausteinError(ValueError):
    """Baustein nicht gefunden, nicht frei lizenziert oder nicht ladbar."""


def _get(url: str) -> bytes:
    if not url.startswith(("https://raw.githubusercontent.com/heygen-com/hyperframes/main/")):
        raise BausteinError(f"Nicht erlaubte Quelle: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "video-editor"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise BausteinError(f"Datei zu groß: {url}")
    return data


def katalog(suche: str | None = None, neu_laden: bool = False) -> list[dict]:
    """Alle Bausteine der Registry (Name, Art), gefiltert nach Suchwort; Stand höchstens 24 h alt."""
    cached = read_json(CACHE)
    if neu_laden or not cached or time.time() - cached.get("fetched", 0) > 24 * 3600:
        reg = json.loads(_get(f"{REGISTRY}/registry.json"))
        cached = {"fetched": time.time(), "items": [{"name": i["name"], "type": i["type"]} for i in reg["items"]
                                                     if i.get("type") in TYPE_DIRS and NAME_RE.match(i.get("name", ""))]}
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        write_json(CACHE, cached)
    items = cached["items"]
    if suche:
        words = suche.lower().split()
        items = [i for i in items if all(w in i["name"] for w in words)]
    have = {b["id"] for b in liste()}
    fx = {e["source"]: e["id"] for e in effects()}
    return [{**i, "geholt": i["name"] in have, "effekt": fx.get(i["name"])} for i in items]


def _safe_rel(path: str) -> str:
    p = path.replace("\\", "/")
    if p.startswith("/") or ".." in p.split("/") or ":" in p or not p:
        raise BausteinError(f"Unsicherer Dateipfad im Baustein: {path}")
    return p


def holen(name: str) -> dict:
    """Baustein von GitHub in die Bibliothek laden (nur Dateien aus dem Repository, keine Fremd-URLs)."""
    if not NAME_RE.match(name):
        raise BausteinError(f"Ungültiger Name: {name}")
    hit = next((i for i in katalog() if i["name"] == name), None) or \
        next((i for i in katalog(neu_laden=True) if i["name"] == name), None)
    if not hit:
        raise BausteinError(f"'{name}' gibt es in der HyperFrames-Registry nicht (Suche: baustein katalog --suche …)")
    base = f"{REGISTRY}/{TYPE_DIRS[hit['type']]}/{name}"
    item = json.loads(_get(f"{base}/registry-item.json"))
    lic = str(item.get("license") or "apache-2.0").lower()
    if lic not in FREE:
        raise BausteinError(f"'{name}' hat die Lizenz {item.get('license')} – nicht sicher kostenlos/kommerziell nutzbar")
    folder = LIB / name
    folder.mkdir(parents=True, exist_ok=True)
    if not LICENSE_FILE.exists():
        LICENSE_FILE.write_bytes(_get(REPO_LICENSE))
    files, skipped, external = [], [], set()
    for f in item.get("files", []):
        if f.get("url"):  # außerhalb des Repositorys gehostet (z. B. static.heygen.ai) -> nicht laden
            skipped.append(f.get("path") or f["url"])
            continue
        rel = _safe_rel(f["path"])
        data = _get(f"{base}/{rel}")
        dst = folder / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        files.append(rel)
        for host in re.findall(rb"https?://([a-zA-Z0-9.-]+)", data):
            external.add(host.decode())
    entry = {"id": name, "title": item.get("title", name), "description": item.get("description", ""),
             "type": TYPE_NAMES.get(hit["type"], hit["type"]), "tags": item.get("tags", []),
             "files": [f"hyperframes/{name}/{x}" for x in files], "skipped": skipped,
             "external_refs": sorted(external - {"www.w3.org"}),
             "source": f"https://github.com/heygen-com/hyperframes/tree/main/registry/{TYPE_DIRS[hit['type']]}/{name}",
             "license": LICENSE if lic == "apache-2.0" else item.get("license"),
             "license_file": "hyperframes/LICENSE-Apache-2.0.txt", "commercial_use": True,
             "attribution": "© HeyGen / HyperFrames-Mitwirkende, Apache-2.0", "added": dt.date.today().isoformat()}
    write_json(folder / "quelle.json", entry)
    man = read_json(ASSETS / "manifest.json")
    man["bausteine"] = [b for b in man.get("bausteine", []) if b["id"] != name] + [entry]
    write_json(ASSETS / "manifest.json", man)
    return entry


def liste() -> list[dict]:
    """Geholte Bausteine aus der Bibliothek."""
    return list((read_json(ASSETS / "manifest.json") or {}).get("bausteine", []))


# ------------------------------------------------------------------ Effekte (Umsetzungen)

def _fx_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8-sig"))  # verträgt BOM (Windows-Editoren)


def effects(kind: str | None = None) -> list[dict]:
    out = []
    for p in sorted(FX_DIR.glob("*.json")):
        e = _fx_json(p)
        if (p.with_suffix(".js")).exists() and (kind is None or e.get("kind") == kind):
            out.append(e)
    return out


def effect(effect_id: str | None) -> dict | None:
    if not effect_id or not NAME_RE.match(effect_id):
        return None
    p = FX_DIR / f"{effect_id}.json"
    return _fx_json(p) if p.exists() and p.with_suffix(".js").exists() else None


def effect_script(e: dict) -> str:
    return (FX_DIR / f"{e['id']}.js").read_text(encoding="utf-8")
