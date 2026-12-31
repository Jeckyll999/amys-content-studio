"""FastAPI-Server des Design Boards. Läuft nur lokal (127.0.0.1).

Seiten:   /                      Board-Oberfläche
          /p/<projekt>/preview.html   Live-Vorschau (dieselbe Komposition wie beim Rendern)
API:      /api/...               JSON für die Oberfläche
"""
from __future__ import annotations

import asyncio
import re
import secrets
import shutil
import subprocess
from pathlib import Path

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from pipeline import cinema, compose, cut, cutout, grade, media, reference, render, streifen, transcribe
from pipeline import design as design_mod
from pipeline import highlights as hl
from pipeline.common import ASSETS, EXPORT, PROJECTS, ROOT, Project, ffmpeg, read_json, slugify, write_json

from . import chat
from .jobs import JOBS, Job

RAW = ROOT / "raw footage"
STATIC = Path(__file__).resolve().parent / "static"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}
NO_CACHE = {"Cache-Control": "no-store"}

app = FastAPI(title="Design Board", docs_url=None, redoc_url=None)


@app.middleware("http")
async def revalidate_static(request, call_next):
    """Board-Code nach Änderungen sofort neu laden (ETag-Prüfung statt Browser-Heuristik).
    Nur unter dem eigenen Namen antworten: So kommt keine fremde Webseite über einen umgebogenen Domainnamen herein."""
    if request.url.hostname not in ("127.0.0.1", "localhost", "::1"):
        return PlainTextResponse("Nur lokal erreichbar", 403)
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")


# ---------------------------------------------------------------- Helfer

def project(name: str) -> Project:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name or ""):
        raise HTTPException(400, "Ungültiger Projektname")
    p = Project(name)
    if not p.source.exists():
        raise HTTPException(404, f"Projekt '{name}' nicht gefunden")
    return p


def safe_child(base: Path, rel: str) -> Path:
    path = (base / rel).resolve()
    if base.resolve() not in path.parents and path != base.resolve():
        raise HTTPException(400, "Ungültiger Pfad")
    return path


def start_job(name: str, kind: str, title: str, fn) -> dict:
    if chat.CHAT.belegt == name:
        raise HTTPException(409, "Claude arbeitet gerade an diesem Projekt. Warte kurz oder drücke im Chat „Stopp“.")
    try:
        job = JOBS.start(name, kind, title, fn)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    return {"project": job.project, "title": job.title}


def removed_info(edit: dict, words: list[dict], review: dict) -> list[dict]:
    """Transkript-Wörter mit Status für die Schnitt-Ansicht."""
    drop = {k: d for d in review.get("drop", []) for k in range(d["from"], d["to"] + 1)}
    keep, gone = set(review.get("keep", [])), cut.removed_words(words, review)
    kept_in_edit = {w["i"]: w for w in edit.get("words", [])}
    pause_after: dict[int, list] = {}
    for r in edit.get("removed", []):
        if r.get("reason") == "Pause":
            before = [w for w in words if w["end"] <= r["start"] + 0.05]
            if before:
                pause_after[before[-1]["i"]] = [r["start"], r["end"]]
    out = []
    for w in words:
        is_removed = w["i"] in gone
        reason = ""
        if is_removed:
            reason = (drop[w["i"]].get("reason", "Versprecher") if w["i"] in drop
                      else "Füllwort" if w["filler"] else "im Bilderstreifen herausgeschnitten")
        out.append({
            "i": w["i"], "text": w["text"], "removed": is_removed, "reason": reason,
            "restored": not is_removed and (w["i"] in keep or w["i"] in drop or w["filler"]), "manual": bool(drop.get(w["i"], {}).get("manual")),
            "t": kept_in_edit[w["i"]]["start"] if w["i"] in kept_in_edit else None,
            "pause_after": pause_after.get(w["i"]),
        })
    return out


def project_summary(p: Project) -> dict:
    edit = read_json(p.edit, {}) or {}
    exp = EXPORT / f"{p.name}.mp4"
    design = edit.get("design") or {"style": edit.get("style", "default")}
    job = JOBS.get(p.name)
    return {
        "name": p.name,
        "ready": p.base_video.exists() and "words" in edit,
        "duration": edit.get("duration"),
        "source_duration": edit.get("source_duration"),
        "style": design.get("style"),
        "export": f"/export/{exp.name}" if exp.exists() else None,
        "export_mtime": exp.stat().st_mtime if exp.exists() else None,
        "job": job.status if job else None,
    }


# ---------------------------------------------------------------- Seiten

@app.get("/", include_in_schema=False)
def index(modus: str = "") -> HTMLResponse:
    """Oberfläche. Einfacher Modus: über ?modus=einfach oder dauerhaft mit {"modus": "einfach"} in studio.json."""
    if modus not in ("einfach", "voll"):
        modus = (read_json(ROOT / "studio.json", {}) or {}).get("modus", "voll")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    if modus == "einfach":
        html = html.replace('<html lang="de">', '<html lang="de" data-modus="einfach">')
        html = html.replace("</head>", '  <link rel="stylesheet" href="/static/einfach.css" />\n</head>')
        html = html.replace("</body>", '  <script src="/static/einfach.js"></script>\n</body>')
    if chat.an():
        html = html.replace("</head>", f'  <link rel="stylesheet" href="/static/chat.css" />\n  <meta name="studio-chat" content="{chat.TOKEN}" />\n</head>')
        html = html.replace("</body>", '  <script src="/static/chat.js"></script>\n</body>')
    return HTMLResponse(html, headers=NO_CACHE)


@app.get("/p/{name}/preview.html", response_class=HTMLResponse)
def preview(name: str, style: str | None = None, still: float | None = None) -> HTMLResponse:
    p = project(name)
    edit = read_json(p.edit)
    if not edit or "words" not in edit:
        raise HTTPException(409, "Projekt ist noch nicht fertig vorbereitet")
    design = {"style": style} if style else (edit.get("design") or {"style": "default"})
    if edit.get("voice_level") is None:  # Bezugspegel für Effekte/Musik einmalig messen
        compose.ensure_voice_level(p, edit)
        write_json(p.edit, edit)
    data = hl.load(p)
    html = compose.build_html(edit, compose.resolve_design(design), "preview", still=still,
                              highlights=data["items"], hook=data.get("hook"),
                              cutout=cutout.Masks(p) if cutout.ready(p) else None)
    return HTMLResponse(html, headers=NO_CACHE)


@app.get("/p/{name}/frame.jpg")
def frame(name: str, t: float = 0.0) -> FileResponse:
    """Standbild aus dem Basisvideo (für Stil-Karten), zwischengespeichert pro Zeitpunkt."""
    p = project(name)
    t = max(0.0, round(t, 2))
    cache = p.path("frames") / f"{t:.2f}.jpg"
    base_mtime = p.base_video.stat().st_mtime
    if not cache.exists() or cache.stat().st_mtime < base_mtime:
        cache.parent.mkdir(exist_ok=True)
        ffmpeg("-ss", f"{t:.2f}", "-i", p.base_video, "-frames:v", "1", "-q:v", "3", cache)
    return FileResponse(cache, media_type="image/jpeg", headers=NO_CACHE)


@app.get("/p/{name}/assets/{rel:path}")
def preview_asset(name: str, rel: str) -> FileResponse:
    p = project(name)
    if rel == "base.mp4":
        fx = cinema.ready_video(p, project_cinema(p))
        return FileResponse(fx or p.base_video, media_type="video/mp4", headers=NO_CACHE)
    if rel == "cutout.webm" and cutout.ready(p):
        return FileResponse(cutout.path(p), media_type="video/webm", headers=NO_CACHE)
    if rel == "gsap.min.js":
        return FileResponse(compose.GSAP_LOCAL, media_type="text/javascript")
    if rel == "hf-runtime.js":
        return FileResponse(compose.HF_RUNTIME, media_type="text/javascript")
    path = safe_child(ASSETS, rel)
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/p/{name}/looks/{folder}/{file}")
def look_thumb(name: str, folder: str, file: str) -> FileResponse:
    p = project(name)
    if not re.fullmatch(r"looks-[0-9a-f]{10}", folder) or not re.fullmatch(r"[a-z0-9-]+\.jpg", file):
        raise HTTPException(400, "Ungültiger Pfad")
    path = p.path("frames") / folder / file
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg")


@app.get("/export/{file}")
def export_file(file: str) -> FileResponse:
    path = safe_child(EXPORT, file)
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="video/mp4", headers=NO_CACHE)


# ---------------------------------------------------------------- Lesen

@app.get("/api/projects")
def projects() -> list[dict]:
    PROJECTS.mkdir(exist_ok=True)
    out = [project_summary(Project(d.name)) for d in PROJECTS.iterdir() if (d / "source.json").exists()]
    return sorted(out, key=lambda x: x["name"])


@app.get("/api/projects/{name}")
def project_detail(name: str) -> dict:
    p = project(name)
    edit = read_json(p.edit, {}) or {}
    tr = read_json(p.transcript, {"words": []})
    review = read_json(p.review, {"drop": []})
    design = edit.get("design") or {"style": edit.get("style", "default")}
    words = tr["words"]
    try:  # Pausen so zeigen, wie sie nach dem nächsten Anwenden herausfallen
        geplant = {**edit, "removed": cut.plan_project(p)[1]} if edit and tr.get("duration") else edit
    except ValueError:
        geplant = edit
    return {
        **project_summary(p),
        "design": design,
        "resolved": compose.resolve_design(design) if edit else None,
        "cut_settings": {**cut.CUT_DEFAULTS, **edit.get("cut_settings", {})},
        "cuts": len(edit.get("removed", [])),
        "words": removed_info(geplant, words, review),
        "sample_time": sample_time(edit),
        "cutout": cutout.ready(p),
        "grading": grade.payload(compose.resolve_design(design)["grade"]) if edit else None,
        "cinema": cinema.BAKER.ensure(p, project_cinema(p)) if edit and p.base_video.exists() else None,
        **highlights_info(p, words, edit),
    }


def project_cinema(p: Project) -> dict:
    edit = read_json(p.edit, {}) or {}
    return compose.resolve_design(edit.get("design") or {"style": edit.get("style", "default")})["cinema"]


@app.get("/api/cinema")
def cinema_effects() -> list[dict]:
    return cinema.info()


@app.get("/api/projects/{name}/cinema")
def cinema_status(name: str) -> dict:
    """Stand der Cinematic Effects: aktiv, fertig gerechnet (Vorschau beim Abspielen), Fortschritt."""
    p = project(name)
    return cinema.BAKER.status(p, project_cinema(p))  # gestartet wird beim Öffnen und bei Änderungen


@app.get("/p/{name}/cinema.jpg")
def cinema_still(name: str, t: float = 0.0, original: bool = False) -> Response:
    """Ein Bild mit den aktuellen Cinematic Effects (sofortige Vorschau, auch während die Fassung noch rechnet)."""
    p = project(name)
    try:
        jpg = cinema.still(p, {} if original else project_cinema(p), round(max(0.0, t), 2))
    except (RuntimeError, OSError) as e:
        raise HTTPException(500, str(e)) from e
    return Response(jpg, media_type="image/jpeg", headers=NO_CACHE)


sample_time = grade.sample_time


@app.get("/api/projects/{name}/looks")
def looks(name: str) -> list[dict]:
    """Alle Filter-Looks mit Vorschaubild auf einem Bild dieses Videos (beim ersten Mal ~10 s)."""
    p = project(name)
    try:
        info = grade.looks_info(p, sample_time(read_json(p.edit, {}) or {}))
    except (RuntimeError, OSError) as e:
        raise HTTPException(500, f"Vorschaubilder konnten nicht erzeugt werden: {e}") from e
    return [{**x, "thumb": f"/p/{name}/looks/{x['thumb']}"} for x in info]


def highlights_info(p: Project, words: list[dict], edit: dict) -> dict:
    data = hl.load(p)
    items = hl.describe(data["items"], words, edit.get("words", []), edit.get("segments"))
    for it in items:  # B-Roll: Vorschaubild und Titel des gewählten Clips für die Liste
        clip = media.find("broll", it.get("media")) if it["type"] == "broll" else None
        if clip:
            it["clip"] = {"thumb": f"/assets/{clip['thumb']}", "title": clip["title"], "duration": clip["duration"],
                          "vertical": clip["height"] > clip["width"]}
    hook, hook_end = data.get("hook"), None
    if hook and edit.get("duration"):  # Ende der Einblendung im geschnittenen Video, wie beim Rendern
        H = compose.resolve_design(edit.get("design"))["hook"]
        hook_end = round(hl.hook_end(hook, edit.get("words", []), edit["duration"], H["min_hold"], H["max_hold"]), 2)
    return {"highlights": items, "highlights_source": data.get("source", "none"), "lang": hl.language(words),
            "hook": hook, "hook_end": hook_end}


@app.get("/api/styles")
def styles() -> list[dict]:
    return compose.list_styles()


@app.get("/api/effects")
def effects() -> list[dict]:
    """Effekte aus HyperFrames-Bausteinen (pipeline/fx)."""
    from pipeline import bausteine
    return [{k: e.get(k) for k in ("id", "kind", "name", "description", "source", "license", "needs")} for e in bausteine.effects()]


@app.get("/api/animations")
def animations() -> list[dict]:
    """Animations-Vorlagen (pipeline/anim) mit ihren einstellbaren Werten."""
    from pipeline import animationen
    return [{k: t.get(k) for k in ("id", "name", "description", "license", "duration", "vars")}
            for t in animationen.templates()]


@app.get("/api/fonts")
def fonts() -> list[dict]:
    return compose.list_fonts()


@app.get("/api/raw")
def raw_files() -> list[dict]:
    RAW.mkdir(exist_ok=True)
    used = {}
    for d in PROJECTS.glob("*/source.json"):
        used[str(Path(read_json(d)["path"]).resolve()).lower()] = d.parent.name
    return [{"file": f.name, "size_mb": round(f.stat().st_size / 1e6, 1), "suggested": slugify(f.stem),
             "project": used.get(str(f.resolve()).lower())}
            for f in sorted(RAW.iterdir()) if f.suffix.lower() in VIDEO_EXT]


@app.get("/api/jobs")
def jobs() -> list[dict]:
    return JOBS.all()


# ---------------------------------------------------------------- Ändern

def _new_project_job(video: Path, name: str):
    def run(job: Job) -> dict:
        job.update(3, "Rohvideo einlesen")
        proj = transcribe.ingest(video, name)
        job.update(10, "Transkript mit Parakeet")
        transcribe.transcribe(proj)
        job.update(45, "Versprecher prüfen")
        if not proj.review.exists():
            transcribe.auto_review(proj)
        job.update(50, "Grobschnitt und 9:16-Zuschnitt")
        cut.cut(proj)
        job.update(90, "Hervorhebungen vorschlagen")
        if not proj.path("highlights.json").exists():
            hl.auto_suggest(proj)
        job.update(92, "Komposition")
        compose.compose(proj)
        return {"project": name}
    return run


@app.post("/api/projects")
def create_project(body: dict = Body(...)) -> dict:
    video = safe_child(RAW, body.get("file", ""))
    if not video.is_file() or video.suffix.lower() not in VIDEO_EXT:
        raise HTTPException(400, "Datei nicht in 'raw footage' gefunden")
    name = slugify(body.get("name") or video.stem)
    return start_job(name, "new", f"Neues Projekt „{name}“", _new_project_job(video, name))


@app.post("/api/upload")
async def upload(file: UploadFile = File(...), name: str = Form("")) -> dict:
    fname = Path(file.filename or "video.mp4").name
    if Path(fname).suffix.lower() not in VIDEO_EXT:
        raise HTTPException(400, "Bitte eine Videodatei hochladen (mp4, mov, mkv, webm …)")
    RAW.mkdir(exist_ok=True)
    target = safe_child(RAW, fname)
    with target.open("wb") as fh:
        shutil.copyfileobj(file.file, fh, length=4 * 1024 * 1024)
    pname = slugify(name or target.stem)
    return start_job(pname, "new", f"Neues Projekt „{pname}“", _new_project_job(target, pname))


@app.put("/api/projects/{name}/design")
def set_design(name: str, body: dict = Body(...)) -> dict:
    """{style} wählt eine Vorlage (setzt Anpassungen zurück), {font} eine Schrift (null = Schrift der Vorlage),
    {caption|emphasis|bullet|zoom: {...}} einzelne Werte, {reset_<bereich>: true} verwirft die Anpassungen."""
    p = project(name)
    try:
        design = design_mod.update(p, body)
    except (design_mod.DesignError, ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e
    resolved = compose.resolve_design(design)
    out = {"design": design, "resolved": resolved, "grading": grade.payload(resolved["grade"])}
    if "cinema" in body or "style" in body or "reset_cinema" in body:
        out["cinema"] = cinema.BAKER.ensure(p, resolved["cinema"])  # neue Fassung im Hintergrund rechnen
    return out


@app.post("/api/projects/{name}/grade/auto")
def grade_auto(name: str) -> dict:
    """Automatische technische Korrektur (Belichtung, Kontrast, Farbstich) messen und einschalten."""
    p = project(name)
    try:
        res = grade.auto_correct(p)
    except (RuntimeError, OSError) as e:
        raise HTTPException(500, f"Analyse fehlgeschlagen: {e}") from e
    out = set_design(name, {"grade": {"auto": res["adjust"] or None}})
    return {**out, "auto": res}


@app.post("/api/projects/{name}/words/{i}/toggle")
def toggle_word(name: str, i: int) -> dict:
    """Wort entfernen bzw. zurückholen. Wirkt erst nach „Schnitt anwenden“."""
    p = project(name)
    words = read_json(p.transcript)["words"]
    if not 0 <= i < len(words):
        raise HTTPException(404, "Wort nicht gefunden")
    streifen.wort(p, words, i)
    return {"ok": True}


# ---------------------------------------------------------------- Bilderstreifen (Schnitt nach Zeit)

def _gap(value) -> float | None:
    return max(0.1, min(float(value), 3.0)) if value is not None else None


@app.get("/api/projects/{name}/streifen")
def strip_info(name: str, max_gap: float | None = None) -> dict:
    """Tonwelle, Maße des Bilderbogens und der geplante Schnitt."""
    p = project(name)
    if not p.audio.exists() or not p.transcript.exists():
        raise HTTPException(409, "Projekt ist noch nicht fertig vorbereitet")
    return {**streifen.info(p), "schnitt": streifen.stand(p, _gap(max_gap))}


@app.get("/api/projects/{name}/schnitt")
def strip_state(name: str, max_gap: float | None = None) -> dict:
    return streifen.stand(project(name), _gap(max_gap))


@app.post("/api/projects/{name}/schnitt")
def strip_change(name: str, body: dict = Body(...)) -> dict:
    """{von, bis, raus: true|false} schneidet einen Bereich des Rohvideos heraus bzw. holt ihn zurück,
    {zurueck: true} macht den letzten Schritt rückgängig. Wirkt erst nach „Schnitt anwenden“."""
    p, gap = project(name), _gap(body.get("max_gap"))
    try:
        if body.get("zurueck"):
            return streifen.zurueck(p, gap)
        return streifen.aendern(p, float(body["von"]), float(body["bis"]), bool(body.get("raus")), gap)
    except (KeyError, TypeError) as e:
        raise HTTPException(400, "Bereich fehlt") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/p/{name}/streifen.jpg")
def strip_images(name: str) -> FileResponse:
    try:
        return FileResponse(streifen.bilder(project(name)), media_type="image/jpeg", headers=NO_CACHE)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as e:
        raise HTTPException(500, f"Bilder konnten nicht erzeugt werden: {e}") from e


@app.get("/p/{name}/quelle.jpg")
def source_frame(name: str, t: float = 0.0) -> Response:
    """Ein Bild des Rohvideos, auch von herausgeschnittenen Stellen."""
    try:
        return Response(streifen.einzelbild(project(name), t), media_type="image/jpeg", headers=NO_CACHE)
    except (OSError, RuntimeError) as e:
        raise HTTPException(500, str(e)) from e


@app.put("/api/projects/{name}/highlights")
def set_highlights(name: str, body: dict = Body(...)) -> dict:
    """Komplette Liste der Hervorhebungen ersetzen (Board verwaltet sie). Quelle wird „manual“."""
    p = project(name)
    words = read_json(p.transcript)["words"]
    items = hl.clean_items(body.get("items") or [], len(words))
    hl.save(p, {"source": "manual", "items": items})
    return highlights_info(p, words, read_json(p.edit, {}) or {})


@app.put("/api/projects/{name}/hook")
def set_hook(name: str, body: dict = Body(...)) -> dict:
    """Hook-Titel am Videoanfang setzen ({title, subtitle, duration}); leerer Titel und Untertitel = entfernen."""
    p = project(name)
    hl.set_hook(p, body)
    return highlights_info(p, read_json(p.transcript)["words"], read_json(p.edit, {}) or {})


@app.post("/api/projects/{name}/highlights/auto")
def auto_highlights(name: str) -> dict:
    """Regelbasierte Vorschläge (Aufzählungen, Zahlen, Signalwörter). Ersetzt die bisherige Liste."""
    p = project(name)
    hl.auto_suggest(p)
    return highlights_info(p, read_json(p.transcript)["words"], read_json(p.edit, {}) or {})


@app.post("/api/projects/{name}/apply-cut")
def apply_cut(name: str, body: dict = Body(default={})) -> dict:
    p = project(name)
    cfg = {}
    if "max_gap" in body:
        cfg["max_gap"] = max(0.1, min(float(body["max_gap"]), 3.0))

    def run(job: Job) -> dict:
        job.update(10, "Schnitt berechnen und Basisvideo erzeugen")
        cut.cut(p, cfg)
        job.update(95, "Komposition")
        compose.compose(p)
        return {}
    return start_job(name, "cut", "Schnitt anwenden", run)


@app.post("/api/projects/{name}/render")
def start_render(name: str, body: dict = Body(default={})) -> dict:
    p = project(name)
    quality = body.get("quality", "standard")
    if quality not in ("draft", "standard", "high"):
        raise HTTPException(400, "Unbekannte Qualität")

    def run(job: Job) -> dict:
        job.update(2, "Komposition")

        def fx_progress(frac: float, _msg: str) -> None:
            job.update(2, f"Cinematic Effects berechnen ({round(frac * 100)} %)")
        compose.compose(p, progress=fx_progress)
        phases = {"compile": "Vorbereiten", "extract": "Video lesen", "capture": "Bilder rendern",
                  "encode": "Kodieren", "assemble": "Zusammensetzen", "loudness": "Lautstärke angleichen"}
        out = render.render(p, quality, on_progress=lambda pct, code: job.update(
            3 + pct * 0.95, phases.get(code, "Rendern")))
        return {"export": f"/export/{out.name}", "path": str(out)}
    return start_job(name, "render", "Video rendern", run)


@app.post("/api/projects/{name}/cutout")
def start_cutout(name: str) -> dict:
    """Person einmalig freistellen (für Effekte hinter der Person); läuft im Hintergrund."""
    p = project(name)
    if not cutout.model_ready():
        raise HTTPException(409, "Das Freistellungsmodell fehlt (assets/models/u2net_human_seg.onnx).")

    def run(job: Job) -> dict:
        job.update(2, "Modell laden")
        total = max(1, round((read_json(p.edit) or {}).get("duration", 30) * 30))

        def progress(msg: str) -> None:
            import re as _re
            m = _re.search(r"(\d+)", msg)
            job.update(3 + 92 * int(m.group(1)) / total if m else None, "Person freistellen")
        info = cutout.make(p, progress)
        return {"seconds": info["seconds"]}
    return start_job(name, "cutout", "Person freistellen", run)


@app.post("/api/projects/{name}/broll/auto")
def auto_broll(name: str) -> dict:
    """Für alle B-Roll-Stellen ohne Clip automatisch einen Pixabay-Clip holen."""
    p = project(name)

    def run(job: Job) -> dict:
        def progress(k, n, it):
            job.update(5 + 85 * k / max(n, 1), f"„{it['query']}“ ({k + 1}/{n})")
        res = hl.fill_broll(p, progress)
        job.update(95, "Komposition")
        compose.compose(p)
        return {"found": sum(1 for _, c in res if c), "missing": [it["query"] for it, c in res if not c]}
    return start_job(name, "broll", "B-Roll-Clips suchen", run)


# ---------------------------------------------------------------- Medienbibliothek

def media_usage() -> dict[str, list[str]]:
    """Medien-ID -> Projekte, die sie verwenden (B-Roll in den Hervorhebungen, Musik in der Gestaltung)."""
    used: dict[str, list[str]] = {}
    PROJECTS.mkdir(exist_ok=True)
    for d in sorted(PROJECTS.iterdir()):
        if not (d / "source.json").exists():
            continue
        p = Project(d.name)
        ids = {it.get("media") for it in hl.load(p)["items"] if it.get("type") == "broll"}
        design = (read_json(p.edit, {}) or {}).get("design") or {}
        ids.add((design.get("sound") or {}).get("music"))
        ids.add((design.get("grade") or {}).get("lut"))
        ids.add((design.get("frame") or {}).get("bg_image"))
        for mid in ids - {None}:
            used.setdefault(mid, []).append(p.name)
    return used


def media_entry(e: dict, used: dict) -> dict:
    out = {k: e.get(k) for k in ("id", "title", "author", "duration", "source", "page_url", "license", "license_url",
                                 "group", "query", "width", "height", "size")}
    out["url"] = f"/assets/{e['file']}"
    out["thumb"] = f"/assets/{e['thumb']}" if e.get("thumb") else None
    out["used_by"] = used.get(e["id"], [])
    return out


@app.get("/api/media")
def media_library() -> dict:
    if not media.library("sfx"):
        media.import_bundled_sfx()
    used = media_usage()
    return {kind: [media_entry(e, used) for e in media.library(kind)]
            for kind in ("broll", "sfx", "music", "lut", "background")} | {
        "groups": media.SFX_GROUPS}


@app.get("/api/media/pixabay")
def media_pixabay(q: str, lang: str = "de", page: int = 1) -> dict:
    if not q.strip():
        raise HTTPException(400, "Bitte einen Suchbegriff eingeben")
    try:
        return media.pixabay_search(q.strip(), "en" if lang == "en" else "de", max(1, min(page, 20)))
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from e
    except OSError as e:
        raise HTTPException(502, f"Pixabay nicht erreichbar: {e}") from e


@app.post("/api/media/pixabay")
def media_pixabay_add(body: dict = Body(...)) -> dict:
    try:
        e = media.pixabay_add(int(body["id"]), str(body.get("query") or "")[:80])
    except (KeyError, ValueError) as err:
        raise HTTPException(400, "Ungültige Video-ID") from err
    except OSError as err:
        raise HTTPException(502, f"Download fehlgeschlagen: {err}") from err
    return media_entry(e, media_usage())


_OV_HITS: dict[str, dict] = {}  # zuletzt gefundene Openverse-Treffer: hinzugefügt wird nur, was die Suche lieferte


@app.get("/api/media/openverse")
def media_openverse(q: str, kind: str = "sfx", page: int = 1) -> dict:
    if kind not in ("sfx", "music") or not q.strip():
        raise HTTPException(400, "Bitte einen Suchbegriff eingeben")
    try:
        res = media.openverse_search(q.strip(), kind, max(1, min(page, 20)))
    except OSError as e:
        raise HTTPException(502, f"Openverse nicht erreichbar: {e}") from e
    for h in res["hits"]:
        _OV_HITS[h["id"]] = h
    return res


@app.post("/api/media/openverse")
def media_openverse_add(body: dict = Body(...)) -> dict:
    kind = body.get("kind")
    hit = _OV_HITS.get(str(body.get("id")))
    if kind not in ("sfx", "music") or not hit:
        raise HTTPException(400, "Treffer nicht gefunden – bitte neu suchen")
    try:
        e = media.openverse_add(hit, kind, body.get("group") or "other")
    except OSError as err:
        raise HTTPException(502, f"Download fehlgeschlagen: {err}") from err
    return media_entry(e, media_usage())


@app.post("/api/media/upload")
async def media_upload(file: UploadFile = File(...), kind: str = Form(...), title: str = Form(""),
                       license: str = Form(""), group: str = Form("other")) -> dict:
    """Eigene Audiodatei, LUT, Hintergrundbild oder B-Roll (Video oder Bild) übernehmen. Die Lizenzangabe ist Pflicht
    (wird im Manifest festgehalten)."""
    if kind not in ("sfx", "music", "lut", "background", "broll"):
        raise HTTPException(400, "Art muss Effekt, Musik, LUT, Hintergrund oder B-Roll sein")
    if len(license.strip()) < 3:
        raise HTTPException(400, "Bitte angeben, woher die Datei stammt und dass du sie kommerziell nutzen darfst")
    fname = Path(file.filename or "audio.mp3").name
    if kind == "lut" and Path(fname).suffix.lower() != ".cube":
        raise HTTPException(400, "Bitte eine .cube-Datei (3D-LUT) hochladen")
    if kind == "background" and Path(fname).suffix.lower() not in media.IMAGE_EXT:
        raise HTTPException(400, "Bitte ein Bild hochladen (jpg, png oder webp)")
    if kind == "broll" and Path(fname).suffix.lower() not in (media.OWN_VIDEO_EXT | media.IMAGE_EXT | media.HEIC_EXT):
        raise HTTPException(400, "Bitte ein Video (mp4, mov …) oder ein Bild (jpg, png, webp, heic) hochladen")
    if kind in ("sfx", "music") and Path(fname).suffix.lower() not in AUDIO_EXT:
        raise HTTPException(400, "Bitte eine Audiodatei hochladen (mp3, wav, m4a, ogg, flac …)")
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / ("upload" + Path(fname).suffix.lower())
        with tmp.open("wb") as fh:
            shutil.copyfileobj(file.file, fh, length=1 << 20)
        name = (title or Path(fname).stem).strip()[:80]
        if kind == "broll":
            if tmp.stat().st_size > 1.5e9:
                raise HTTPException(400, "Datei ist zu groß (höchstens 1,5 GB)")
            try:
                e = await asyncio.to_thread(media.add_own_broll, tmp, name, license.strip()[:200])
            except ValueError as err:
                raise HTTPException(400, str(err)) from err
        elif kind == "background":
            if tmp.stat().st_size > 40e6:
                raise HTTPException(400, "Bild ist zu groß (höchstens 40 MB)")
            try:
                e = media.add_background(tmp, name, license.strip()[:200])
            except ValueError as err:
                raise HTTPException(400, str(err)) from err
        elif kind == "lut":
            if tmp.stat().st_size > 30e6:
                raise HTTPException(400, "LUT-Datei ist zu groß (höchstens 30 MB)")
            try:
                e = media.add_lut(tmp, name, license.strip()[:200])
            except ValueError as err:
                raise HTTPException(400, str(err)) from err
        else:
            e = media.add_own(tmp, kind, name, license.strip()[:200], group)
    return media_entry(e, media_usage())


@app.delete("/api/media/{kind}/{media_id}")
def media_delete(kind: str, media_id: str) -> dict:
    if kind not in ("broll", "sfx", "music", "lut", "background") or not media.find(kind, media_id):
        raise HTTPException(404, "Nicht in der Bibliothek")
    users = media_usage().get(media_id)
    if users:
        raise HTTPException(409, f"Wird noch verwendet in: {', '.join(users)}")
    media.remove(kind, media_id)
    return {"ok": True}


# ---------------------------------------------------------------- Referenzvideos (Phase 6)

REF_JOB = "Referenz"  # nur eine Referenz-Analyse gleichzeitig


def ref_or_404(rid: str) -> reference.Reference:
    if not re.fullmatch(r"[a-z0-9_][a-z0-9-]*", rid or "") or not (reference.REFS / rid / "info.json").exists():
        raise HTTPException(404, "Referenz nicht gefunden")
    return reference.Reference(rid)


def ref_detail(ref: reference.Reference) -> dict:
    a = ref.analysis()
    fd = ref.frames_dir
    sid = reference.style_id(ref.name)
    used = [pp.name for pp in sorted(PROJECTS.glob("*/")) if ((read_json(pp / "edit.json", {}) or {}).get("design") or {}).get("style") == sid]
    out = {**ref.info(), "id": ref.name, "analyzed": a is not None,
           "style_id": sid if (compose.STYLES / f"{sid}.json").exists() else None, "used_by": used,
           "video": f"/refs/{ref.name}/video" if ref.video else None,
           "frames": {k: f"/refs/{ref.name}/frames/{k}.jpg?v={int((fd / f'{k}.jpg').stat().st_mtime)}"
                      for k in ("overview", "captions", "thumb") if (fd / f"{k}.jpg").exists()}}
    if a:
        c = a["captions"]
        out.update(summary=a["summary"], design={k: v for k, v in a["design"].items() if k != "look"},
                   captions={k: c.get(k) for k in ("found", "y", "max_words", "uppercase", "color", "active_color",
                                                   "active_bg", "emphasis_color", "stroke_width", "stroke_color", "font", "reveal")},
                   analyzed_seconds=a["duration"], cuts=a["cuts"], zooms={k: v for k, v in a["zooms"].items() if k != "jumps"},
                   broll={k: v for k, v in a["broll"].items() if k != "segments"}, audio=a["audio"])
    return out


@app.get("/api/refs")
def refs() -> list[dict]:
    return [ref_detail(reference.Reference(r["id"])) for r in reference.list_refs()]


@app.get("/api/refs/{rid}")
def ref_get(rid: str) -> dict:
    return ref_detail(ref_or_404(rid))


@app.get("/refs/{rid}/frames/{file}")
def ref_frame(rid: str, file: str) -> FileResponse:
    ref = ref_or_404(rid)
    if file not in ("overview.jpg", "captions.jpg", "thumb.jpg") or not (ref.frames_dir / file).exists():
        raise HTTPException(404, "Bild nicht gefunden")
    return FileResponse(ref.frames_dir / file, headers=NO_CACHE)


@app.get("/refs/{rid}/video")
def ref_video(rid: str) -> FileResponse:
    ref = ref_or_404(rid)
    if not ref.video:
        raise HTTPException(404, "Kein Video")
    return FileResponse(ref.video)


def _ref_job(make):
    """Auftrag: Referenz holen (make liefert die Referenz) und analysieren."""
    def run(job: Job) -> dict:
        ref = make(job)
        job.title = f"Referenz „{ref.info().get('title', ref.name)[:40]}“ analysieren"
        reference.analyze(ref, progress=lambda pct, msg: job.update(8 + pct * 0.92, msg))
        return {"id": ref.name}
    return run


@app.post("/api/refs/fetch")
def ref_fetch(body: dict = Body(...)) -> dict:
    url = (body.get("url") or "").strip()
    if not re.match(r"^https?://", url):
        raise HTTPException(400, "Bitte einen vollständigen Link (https://…) einfügen")
    return start_job(REF_JOB, "ref", "Referenz laden", _ref_job(
        lambda job: reference.fetch(url, progress=lambda pct, msg: job.update(pct, msg))))


@app.post("/api/refs/upload")
async def ref_upload(file: UploadFile = File(...), title: str = Form("")) -> dict:
    fname = Path(file.filename or "video.mp4").name
    if Path(fname).suffix.lower() not in reference.VIDEO_EXT:
        raise HTTPException(400, "Bitte eine Videodatei hochladen (mp4, mov, webm …)")
    import tempfile
    td = Path(tempfile.mkdtemp(prefix="ref-"))
    tmp = td / ("upload" + Path(fname).suffix.lower())
    with tmp.open("wb") as fh:
        shutil.copyfileobj(file.file, fh, length=4 * 1024 * 1024)
    name = (title or Path(fname).stem).strip()[:80]

    def make(job: Job) -> reference.Reference:
        try:
            return reference.add_file(tmp, name, keep_original=False)
        finally:
            shutil.rmtree(td, ignore_errors=True)
    return start_job(REF_JOB, "ref", "Referenz übernehmen", _ref_job(make))


@app.post("/api/refs/{rid}/analyze")
def ref_analyze(rid: str) -> dict:
    ref = ref_or_404(rid)
    return start_job(REF_JOB, "ref", "Referenz analysieren", _ref_job(lambda job: ref))


@app.post("/api/refs/{rid}/style")
def ref_style(rid: str, body: dict = Body(default={})) -> dict:
    ref = ref_or_404(rid)
    if not ref.analysis():
        raise HTTPException(409, "Die Referenz ist noch nicht analysiert")
    sid = reference.save_style(ref, (body.get("name") or "").strip()[:40] or None)
    return {"style_id": sid, "styles": compose.list_styles()}


@app.post("/api/projects/{name}/apply-ref")
def ref_apply(name: str, body: dict = Body(...)) -> dict:
    p = project(name)
    ref = ref_or_404(body.get("ref", ""))
    if not ref.analysis():
        raise HTTPException(409, "Die Referenz ist noch nicht analysiert")
    colors = bool(body.get("colors", True))

    def run(job: Job) -> dict:
        return reference.apply(ref, p, progress=lambda pct, msg: job.update(pct, msg), colors=colors)
    return start_job(name, "refapply", f"Stil aus „{ref.info().get('title', ref.name)[:30]}“ übernehmen", run)


@app.delete("/api/refs/{rid}")
def ref_delete(rid: str) -> dict:
    ref = ref_or_404(rid)
    if JOBS.running(REF_JOB):
        raise HTTPException(409, "Gerade läuft eine Referenz-Analyse")
    d = ref_detail(ref)
    keep_style = bool(d["used_by"])
    sid = reference.style_id(rid)
    style_file = compose.STYLES / f"{sid}.json"
    keep = style_file.read_bytes() if keep_style and style_file.exists() else None
    reference.delete(rid)
    if keep is not None:  # Vorlage wird noch von Projekten benutzt -> bleibt erhalten
        style_file.write_bytes(keep)
    return {"ok": True, "kept_style": keep is not None}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> RedirectResponse:
    return RedirectResponse("/static/favicon.svg")


# ---------------------------------------------------------------- Chat mit Claude (nur mit "chat": true in studio.json)

def chat_erlaubt(request: Request) -> None:
    """Nur die eigene Oberfläche: Schlüssel aus der Seite, und nie von einer anderen Herkunft."""
    herkunft = request.headers.get("origin")
    if not chat.an():
        raise HTTPException(404)
    if (herkunft and herkunft != f"{request.url.scheme}://{request.url.netloc}") or \
            not secrets.compare_digest(request.headers.get("x-studio-chat", ""), chat.TOKEN):
        raise HTTPException(403, "Bitte die Seite neu laden.")


@app.get("/api/chat", dependencies=[Depends(chat_erlaubt)])
def chat_stand(rev: int = 0) -> dict:
    return chat.CHAT.stand(rev)


@app.get("/api/chat/konto", dependencies=[Depends(chat_erlaubt)])
def chat_konto() -> dict:
    return chat.konto()


@app.post("/api/chat/anmelden", dependencies=[Depends(chat_erlaubt)])
def chat_anmelden() -> dict:
    try:
        chat.anmelden()
    except (RuntimeError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.post("/api/chat", dependencies=[Depends(chat_erlaubt)])
def chat_senden(request: Request, body: dict = Body(...)) -> dict:
    text = str(body.get("text") or "").strip()[:8000]
    if not text:
        raise HTTPException(400, "Schreib zuerst eine Nachricht.")
    if not chat.programm():
        raise HTTPException(400, "Claude Code ist nicht installiert.")
    try:
        chat.CHAT.senden(text, chat_kontext(body.get("studio") or {}), request.url.port or 80)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    return chat.CHAT.stand()


def chat_kontext(s: dict) -> str:
    """Was im Studio gerade offen ist, als Block vor der Nachricht."""
    zeilen = []
    name = str(s.get("projekt") or "")
    if re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) and Project(name).source.exists():
        zeilen.append(f"Offenes Projekt: {name}")
        for key, titel in (("markiert", "Im Bilderstreifen markiert (Sekunden im Rohvideo)"), ("position", "Abspielposition (Sekunden im Rohvideo)")):
            w = s.get(key)
            if isinstance(w, list) and len(w) in (1, 2) and all(isinstance(x, (int, float)) for x in w):
                zeilen.append(f"{titel}: " + " bis ".join(f"{x:.2f}" for x in w))
        w = s.get("woerter")
        if isinstance(w, list) and len(w) == 2 and all(isinstance(x, int) for x in w):
            zeilen.append(f"Markierte Wörter: {w[0]}-{w[1]}")
        if s.get("schnitt_offen"):
            zeilen.append("Es gibt Schnittänderungen, die noch nicht angewendet sind.")
    else:
        zeilen.append("Kein Projekt offen.")
    andere = [d.name for d in PROJECTS.iterdir() if (d / "source.json").exists() and d.name != name] if PROJECTS.exists() else []
    if andere:
        zeilen.append("Weitere Projekte: " + ", ".join(sorted(andere)[:20]))
    zeilen.append("Ansicht: " + ("einfach" if s.get("einfach") else "voll") + ", Bereich: " + re.sub(r"[^\w -]", "", str(s.get("bereich") or ""))[:30])
    return "[Studio\n" + "\n".join(zeilen) + "]"


@app.post("/api/chat/antwort", dependencies=[Depends(chat_erlaubt)])
def chat_antwort(body: dict = Body(...)) -> dict:
    try:
        chat.CHAT.antwort(str(body.get("schluessel")), body.get("ja") is True)
    except KeyError as e:
        raise HTTPException(410, "Diese Frage ist nicht mehr offen.") from e
    return chat.CHAT.stand()


@app.post("/api/chat/stopp", dependencies=[Depends(chat_erlaubt)])
def chat_stopp() -> dict:
    chat.CHAT.stopp()
    return {"ok": True}


@app.post("/api/chat/leeren", dependencies=[Depends(chat_erlaubt)])
def chat_leeren() -> dict:
    try:
        chat.CHAT.leeren()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    return chat.CHAT.stand()


@app.post("/api/chat/pruefen", include_in_schema=False)
def chat_pruefen(request: Request, body: dict = Body(...)) -> dict:
    """Hook von Claude Code vor jedem Werkzeug. Bei Rückfragen wartet der Aufruf auf den Klick der Person."""
    if not chat.an() or request.headers.get("origin") or \
            not secrets.compare_digest(request.headers.get("x-studio-hook", ""), chat.HOOK_TOKEN):
        raise HTTPException(403)
    return chat.CHAT.hook(body)
