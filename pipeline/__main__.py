"""Kommandozeile der Pipeline (Grundlage für den Claude-Skill „video-schnitt“).

  Gesamt
    python -m pipeline run VIDEO [--name NAME] [--style ID]       # alles am Stück, ohne Rückfragen
  Schritte
    python -m pipeline transcribe VIDEO [--name NAME]             # Projekt anlegen + Transkript + Neuanfänge
    python -m pipeline review NAME [--drop 12-15 "Grund"] [--raus 3.2-5.8] [--undrop 12-15] [--keep 40] [--unkeep 40] [--fix 30 "Wort"]
    python -m pipeline cut NAME                                   # Schnitt + 9:16 neu berechnen
    python -m pipeline highlights NAME [--auto | --set DATEI.json] [--json]
    python -m pipeline hook NAME "Titel mit *Akzent*" [--sub "Untertitel"] [--dauer 3.5|auto] [--weg]
    python -m pipeline broll-search "Suchbegriff" [--lang de|en] [--n 12] [--need 3] [--out bild.jpg]
    python -m pipeline broll-add DATEI [--title T] [--license L]  # eigenes Video/Bild als B-Roll (Bild -> 8-s-Clip)
    python -m pipeline broll NAME                                 # ausgewählte Clips laden, fehlende suchen
    python -m pipeline design NAME [--style ID] [--font ID] [--set bereich.wert=X ...] [--reset bereich] [--auto-grade]
    python -m pipeline check NAME [--at 1.5,7,12]                 # Kontrollbilder der fertigen Komposition
    python -m pipeline render NAME [--quality draft|standard|high]
  Referenzvideos
    python -m pipeline ref list | add LINK_ODER_DATEI [--title T] | analyze ID | show ID | apply ID NAME [--no-colors]
  Nachschlagen
    python -m pipeline catalog [styles|fonts|looks|sounds|music]
    python -m pipeline library                                    # Medienbibliothek mit Lizenzen
    python -m pipeline hintergrund DATEI --titel T --lizenz L     # Hintergrundbild für die Karten-Optik
  HyperFrames-Bausteine (nur von GitHub, Apache-2.0, ohne Nutzungsdaten)
    python -m pipeline baustein katalog [--suche caption]         # was die Registry anbietet
    python -m pipeline baustein holen NAME                        # Original in assets/hyperframes/NAME
    python -m pipeline baustein liste                             # geholte Bausteine und fertige Effekte
    python -m pipeline freistellen NAME                           # Person freistellen (für Effekte hinter der Person)
    python -m pipeline compose NAME [--style ID]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .common import Project, read_json, slugify


def _project(name: str) -> Project:
    p = Project(name)
    if not p.source.exists():
        raise SystemExit(f"Projekt '{name}' gibt es nicht (projects/{name}/source.json fehlt).")
    return p


def _value(text: str):
    """--set-Werte: Zahlen, true/false/null und JSON wie gewohnt, alles andere als Text."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def _print_highlights(proj: Project) -> None:
    from . import highlights as hl

    data = hl.load(proj)
    words = read_json(proj.transcript)["words"]
    edit = read_json(proj.edit, {}) or {}
    out_words = edit.get("words", [])
    hook = data.get("hook")
    print(f"Quelle: {data.get('source')} – {len(data['items'])} Einträge")
    if hook:
        end = hl.hook_end(hook, out_words, edit.get("duration", 60.0))
        dauer = f"{hook['duration']} s" if hook.get("duration") else f"bis Satzende, ca. {end:.1f} s"
        print(f"    0.00s  Hook      {hook['title']!r}" + (f" / {hook['subtitle']!r}" if hook.get("subtitle") else "")
              + f"  ({dauer})")
    for it in hl.describe(data["items"], words, out_words, edit.get("segments")):
        t = f"{it['t']:6.2f}s" if it["t"] is not None else "  (weg)"
        extra = ""
        if it["type"] == "bullet":
            extra = f" [{it.get('number') or '-'}] {it.get('text')!r}"
        elif it["type"] == "zoom":
            extra = f" ({it.get('mode')})"
        elif it["type"] == "broll":
            extra = f" {it.get('query')!r} -> {it.get('media') or 'noch kein Clip'}" + (f" ({it['mode']})" if it.get("mode") else "")
            if it.get("length"):
                extra += " [ganzer Clip]" if it["length"] == "clip" else f" [{it['length']} s]"
        elif it["type"] == "animation":
            extra = f" {it.get('template')}: {it.get('text')!r} ({'über dem Video' if it.get('mode') == 'overlay' else 'Vollbild'})"
            if it.get("length"):
                extra += f" [{it['length']} s]"
            if it.get("vars"):
                extra += " " + ", ".join(f"{k}={v}" for k, v in it["vars"].items())
            if it.get("x") or it.get("y"):
                extra += f" verschoben x={it.get('x') or 0:+d} y={it.get('y') or 0:+d} px"
        print(f"  {t}  {it['id']:4s} {it['type']:8s}{extra}  <- {it['spoken'][:60]}")
    for w in hl.warnings(data["items"], words, out_words, hook, edit.get("duration"), edit.get("segments")):
        print(f"  Hinweis: {w}")


def _ref_cmd(a) -> None:
    from . import reference

    if a.action == "list":
        for r in reference.list_refs():
            state = f"Vorlage {r['style_id']}" if r.get("style_id") else ("analysiert" if r["analyzed"] else "nicht analysiert")
            print(f"  {r['id']:36s} {r.get('platform', ''):9s} {r.get('duration', 0):5.1f}s  {state}  – {r.get('title', '')[:50]}")
        return
    if a.action == "add":
        src = a.args[0]
        ref = reference.fetch(src) if src.startswith(("http://", "https://")) else reference.add_file(Path(src), a.title or "")
        print(f"  Referenz angelegt: {ref.name}")
        return
    ref = reference.Reference(a.args[0])
    if not ref.info_path.exists():
        raise SystemExit(f"Referenz '{a.args[0]}' nicht gefunden (python -m pipeline ref list).")
    if a.action == "analyze":
        reference.analyze(ref, progress=lambda p, m: print(f"  {p:3.0f} %  {m}", flush=True))
        sid = reference.save_style(ref)
        print(f"  Vorlage gespeichert: {sid}")
    if a.action in ("analyze", "show"):
        an = ref.analysis()
        if not an:
            raise SystemExit("Noch nicht analysiert: python -m pipeline ref analyze " + ref.name)
        print("Zusammenfassung:")
        for line in an["summary"]:
            print(f"  - {line}")
        print("Tempo (pro Minute):", json.dumps(an["design"].get("pace", {}), ensure_ascii=False))
        print("Vorschlag:", json.dumps({k: an["design"].get(k) for k in ("base_style", "font", "notes")}, ensure_ascii=False))
        print("Bilder zum Ansehen:")
        for f in ("overview.jpg", "captions.jpg"):
            p = ref.frames_dir / f
            if p.exists():
                print(f"  {p}")
    if a.action == "apply":
        if len(a.args) < 2:
            raise SystemExit("Aufruf: python -m pipeline ref apply REFERENZ PROJEKT")
        res = reference.apply(ref, _project(a.args[1]), colors=not a.no_colors,
                              progress=lambda p, m: print(f"  {p:3.0f} %  {m}", flush=True))
        print(f"  Vorlage {res['style']} angewendet" + (f", Filter {res.get('grade')}" if res.get("grade") else ""))


def _catalog(what: str | None) -> None:
    from . import compose, grade, media

    if what in (None, "styles"):
        print("Vorlagen (styles):")
        for s in compose.list_styles():
            print(f"  {s['id']:38s} {s['name'][:40]:40s} {s.get('description', '')[:90]}")
    if what in (None, "fonts"):
        print("Schriften (fonts):")
        groups = {"sans": "klar & modern", "display": "kräftig & schmal", "serif": "Serifen & elegant",
                  "hand": "Handschrift & Comic", "script": "Schreibschrift (nur kurze Texte)"}
        fonts = compose.list_fonts()
        for cat, label in groups.items():
            members = [f for f in fonts if f.get("category", "sans") == cat]
            if members:
                print(f"  -- {label}")
            for f in members:
                extra = (" (variabel)" if f.get("variable") else "") + (f"  Achtung: {f['warning']}" if f.get("warning") else "")
                print(f"  {f['id']:24s} {f['family']:32s} Gewicht {f['weight']}  {f['license']}{extra}")
    if what in (None, "looks"):
        print("Filter-Looks (grade.look):")
        for lk in grade.LOOK_BY_ID.values():
            print(f"  {lk['id']:18s} {lk['group']:12s} {lk['name']:20s} {lk['description']}")
    if what in (None, "sounds"):
        print("Effekt-Gruppen (sound.sfx_broll / sfx_bullet / sfx_zoom / sfx_keyword, oder none):")
        print("  " + ", ".join(f"{k} ({v})" for k, v in media.SFX_GROUPS.items()))
    if what in (None, "music"):
        print("Musik in der Bibliothek (sound.music):")
        for m in media.library("music"):
            print(f"  {m['id']:28s} {m.get('duration', 0):6.1f}s  {m['license']:28s} {m.get('title', '')[:50]}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):  # Umlaute auch in Windows-Konsolen
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="pipeline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "transcribe"):
        p = sub.add_parser(name)
        p.add_argument("video", type=Path)
        p.add_argument("--name")
        p.add_argument("--style", default="default")
        p.add_argument("--quality", default="standard")
        p.add_argument("--no-auto-review", action="store_true", help="keine automatische Neuanfang-Erkennung")
    p = sub.add_parser("review"); p.add_argument("name")
    p.add_argument("--drop", nargs=2, action="append", default=[], metavar=("BEREICH", "GRUND"))
    p.add_argument("--undrop", action="append", default=[], metavar="BEREICH")
    p.add_argument("--keep", action="append", default=[], metavar="BEREICH")
    p.add_argument("--unkeep", action="append", default=[], metavar="BEREICH")
    p.add_argument("--raus", action="append", default=[], metavar="VON-BIS",
                   help="Bereich in Sekunden (Rohvideo) herausschneiden, auch ohne gesprochenen Text, z. B. --raus 3.2-5.8")
    p.add_argument("--zurueck", action="append", default=[], metavar="VON-BIS",
                   help="Bereich in Sekunden (Rohvideo) drinlassen, auch wenn dort niemand spricht")
    p.add_argument("--fix", nargs=2, action="append", default=[], metavar=("WORT", "TEXT"),
                   help="Erkennungsfehler korrigieren, z. B. --fix 30 Edmonds")
    p.add_argument("--listen", action="append", default=[], metavar="VON-BIS",
                   help="Ausschnitt in Sekunden (Rohvideo) einzeln nachhören, z. B. --listen 19.6-20.3")
    p.add_argument("--insert-after", nargs=2, action="append", default=[], metavar=("WORT", "TEXT"),
                   help="verschluckte Wörter in die Lücke nach WORT eintragen (-1 = ganz am Anfang)")
    p = sub.add_parser("cut"); p.add_argument("name")
    p.add_argument("--max-gap", type=float, help="Pausen länger als das herausschneiden (Sekunden)")
    p = sub.add_parser("highlights"); p.add_argument("name")
    p.add_argument("--auto", action="store_true", help="regelbasierte Vorschläge erzeugen (ersetzt die Liste)")
    p.add_argument("--set", type=Path, help="JSON-Datei mit der kompletten Liste (Quelle wird 'claude')")
    p.add_argument("--json", action="store_true", help="aktuelle Liste als JSON ausgeben")
    p = sub.add_parser("hook", help="Hook-Titel am Anfang setzen"); p.add_argument("name")
    p.add_argument("title", nargs="?", default="", help="großer Titel; *Wort* = Akzentfarbe, ' | ' = Zeilenumbruch")
    p.add_argument("--sub", default="", help="Untertitel darunter (kleiner)")
    p.add_argument("--dauer", default="auto", help="Sekunden oder 'auto' (bis zum Ende des ersten Satzes)")
    p.add_argument("--weg", action="store_true", help="Hook entfernen")
    p = sub.add_parser("broll"); p.add_argument("name")
    p = sub.add_parser("broll-add", help="eigenes Video oder Bild als B-Roll in die Bibliothek")
    p.add_argument("file", type=Path); p.add_argument("--title", default="")
    p.add_argument("--license", default="Eigene Aufnahme", help="Quelle/Lizenz (Standard: Eigene Aufnahme)")
    p = sub.add_parser("broll-search"); p.add_argument("query")
    p.add_argument("--lang", default="de", choices=("de", "en")); p.add_argument("--n", type=int, default=12)
    p.add_argument("--need", type=float, default=0.0, help="Mindestlänge des Clips in Sekunden")
    p.add_argument("--out", type=Path, help="Kontaktbogen (Standard: assets/.cache/broll-suche.jpg)")
    p = sub.add_parser("design"); p.add_argument("name")
    p.add_argument("--style"); p.add_argument("--font", help="Schrift-ID, 'none' = Schrift der Vorlage")
    p.add_argument("--set", action="append", default=[], metavar="BEREICH.WERT=X")
    p.add_argument("--reset", action="append", default=[], metavar="BEREICH")
    p.add_argument("--auto-grade", action="store_true", help="Belichtung/Kontrast/Farbstich automatisch korrigieren")
    p = sub.add_parser("check"); p.add_argument("name")
    p.add_argument("--at", help="eigene Zeitpunkte in Sekunden, kommagetrennt")
    p = sub.add_parser("ref"); p.add_argument("action", choices=("list", "add", "analyze", "show", "apply"))
    p.add_argument("args", nargs="*"); p.add_argument("--title"); p.add_argument("--no-colors", action="store_true")
    p = sub.add_parser("catalog"); p.add_argument("what", nargs="?", choices=("styles", "fonts", "looks", "sounds", "music"))
    sub.add_parser("library")
    p = sub.add_parser("hintergrund"); p.add_argument("datei"); p.add_argument("--titel", default="")
    p.add_argument("--lizenz", required=True)
    p = sub.add_parser("freistellen"); p.add_argument("name")
    p.add_argument("--neu", action="store_true", help="auch wenn schon passend vorhanden")
    p = sub.add_parser("baustein"); p.add_argument("action", choices=("katalog", "holen", "liste"))
    p.add_argument("names", nargs="*"); p.add_argument("--suche")
    p = sub.add_parser("compose"); p.add_argument("name"); p.add_argument("--style")
    p = sub.add_parser("render"); p.add_argument("name"); p.add_argument("--quality", default="standard",
                                                                       choices=("draft", "standard", "high"))
    a = ap.parse_args()

    t0 = time.time()
    if a.cmd in ("run", "transcribe"):
        from . import compose, cut, render, transcribe
        from . import highlights as hl

        name = a.name or slugify(a.video.stem)
        print("[1/5] Rohvideo einlesen"); proj = transcribe.ingest(a.video, name)
        print("[2/5] Transkript (Parakeet)"); transcribe.transcribe(proj)
        if not a.no_auto_review and not proj.review.exists():
            r = transcribe.auto_review(proj)
            print(f"      {len(r['drop'])} mögliche Neuanfänge markiert")
        if a.cmd == "run":
            print("[3/5] Grobschnitt + 9:16"); cut.cut(proj)
            if not proj.path("highlights.json").exists():
                hl.auto_suggest(proj)
            print("[4/5] Komposition"); compose.compose(proj, a.style)
            print("[5/5] Rendern"); render.render(proj, a.quality)
        else:
            print(f"  Projekt: {proj.name} – Transkript: {proj.transcript_txt}")
    elif a.cmd == "review":
        from . import review

        from . import transcribe

        proj = _project(a.name)
        if a.listen:  # nur nachhören, nichts ändern
            for rng in a.listen:
                t0, _, t1 = rng.partition("-")
                heard = transcribe.listen(proj, float(t0), float(t1))
                print(f"  {rng} s: „{' '.join(w['text'] for w in heard) or '(nichts erkannt)'}“  "
                      + "  ".join(f"{w['text']}@{w['start']:.2f}" for w in heard))
            return
        changed = bool(a.drop or a.undrop or a.keep or a.unkeep or a.insert_after or a.raus or a.zurueck)
        try:
            # alle Nummern beziehen sich auf den Stand vor dem Aufruf: erst korrigieren und markieren, dann
            # einfügen (von hinten nach vorn) – das Einfügen verschiebt Markierungen selbst mit
            for line in review.fix_words(proj, a.fix) if a.fix else ():
                print(f"  korrigiert {line}")
            if a.drop or a.undrop or a.keep or a.unkeep or a.raus or a.zurueck:
                review.change(proj, a.drop, a.undrop, a.keep, a.unkeep, a.raus, a.zurueck)
            for idx, text in sorted(a.insert_after, key=lambda x: -int(x[0])):
                added = review.insert_words(proj, int(idx), text)
                print(f"  eingefügt nach [{idx}]: " + " ".join(f"{w['text']}@{w['start']:.2f}" for w in added)
                      + f" – spätere Wort-Nummern sind um {len(added)} gestiegen")
        except ValueError as e:
            raise SystemExit(str(e)) from e
        print(review.overview(proj))
        if changed:
            print("\nSchnitt geändert – wirkt nach: python -m pipeline cut " + proj.name)
    elif a.cmd == "cut":
        from . import cut

        cut.cut(_project(a.name), {"max_gap": a.max_gap} if a.max_gap else None)
    elif a.cmd == "highlights":
        from . import highlights as hl

        proj = _project(a.name)
        if a.auto:
            hl.auto_suggest(proj)
        if a.set:
            raw = json.loads(a.set.read_text(encoding="utf-8"))
            items = raw["items"] if isinstance(raw, dict) else raw
            n = len(read_json(proj.transcript)["words"])
            clean = hl.clean_items(items, n)
            if len(clean) != len(items):
                print(f"  Achtung: {len(items) - len(clean)} Einträge verworfen (unbekannter Typ oder Wortbereich außerhalb 0–{n - 1})")
            data = {"source": "claude", "items": clean}
            if isinstance(raw, dict) and "hook" in raw:  # Hook gleich mit setzen (null = entfernen)
                data["hook"] = hl.clean_hook(raw["hook"])
            hl.save(proj, data)
        if a.json:
            print(json.dumps(hl.load(proj), ensure_ascii=False, indent=1))
        else:
            _print_highlights(proj)
    elif a.cmd == "hook":
        from . import highlights as hl

        proj = _project(a.name)
        if a.weg:
            hl.set_hook(proj, None)
            print("  Hook entfernt.")
        elif not a.title and not a.sub:
            hook = hl.load(proj).get("hook")
            print("  Kein Hook gesetzt." if not hook else "  " + json.dumps(hook, ensure_ascii=False))
        else:
            dauer = None if a.dauer in ("auto", "") else a.dauer.replace(",", ".")
            if not hl.set_hook(proj, {"title": a.title, "subtitle": a.sub, "duration": dauer}):
                raise SystemExit("Hook braucht einen Titel oder Untertitel.")
        _print_highlights(proj)
    elif a.cmd == "broll":
        from . import highlights as hl

        for it, clip in hl.fill_broll(_project(a.name)):
            print(f"  {it['id']}: {it.get('query', '')!r} -> {clip['id'] + ' (' + clip['title'] + ')' if clip else 'nichts gefunden'}")
    elif a.cmd == "broll-add":
        from . import media

        if not a.file.is_file():
            sys.exit(f"Datei nicht gefunden: {a.file}")
        e = media.add_own_broll(a.file, (a.title or a.file.stem).strip()[:80], a.license.strip()[:200])
        print(f"  {e['id']}  {e['source']}  {e['width']}x{e['height']}  {e['duration']:.1f}s  – in highlights.json als \"media\" eintragen")
    elif a.cmd == "broll-search":
        from . import media

        out = a.out or media.CACHE / "broll-suche.jpg"
        hits = media.search_sheet(a.query, out, a.lang, a.n, a.need)
        if not hits:
            print("  Keine Treffer – anderen oder englischen Suchbegriff probieren (--lang en).")
        for h in hits:
            flags = ("hochkant " if h["vertical"] else "") + ("KI-generiert " if h["ai"] else "") + ("schon geladen" if h["in_library"] else "")
            print(f"  {h['nr']:2d}  pixabay-{h['id']:<9} {h['duration']:3d}s  {h['width']}x{h['height']}  "
                  f"Vergrößerung {h['upscale']:.2f}  {flags:24s} {h['tags'][:60]}")
        if hits:
            print(f"Kontaktbogen: {out}")
    elif a.cmd == "design":
        from . import compose, design, grade

        proj = _project(a.name)
        body: dict = {}
        if a.style:
            body["style"] = a.style
        if a.font:
            body["font"] = None if a.font == "none" else a.font
        for s in a.set:
            key, eq, val = s.partition("=")
            section, _dot, field = key.partition(".")
            if not field or not eq:
                raise SystemExit(f"--set '{s}' nicht lesbar (Beispiel: caption.size=72)")
            body.setdefault(section, {})[field] = _value(val)
        for sec in a.reset:
            body[f"reset_{sec}"] = True
        unknown = [k for k in body if k not in ("style", "font") and not k.startswith("reset_") and k not in compose.SECTIONS]
        if unknown:
            raise SystemExit(f"Unbekannter Bereich: {', '.join(unknown)} (möglich: {', '.join(compose.SECTIONS)})")
        try:
            if body:
                design.update(proj, body, strict=True)
            if a.auto_grade:
                res = grade.auto_correct(proj)
                design.update(proj, {"grade": {"auto": res["adjust"] or None}})
                print(f"  Auto-Korrektur: {res['adjust'] or 'nichts nötig'}")
        except (design.DesignError, ValueError, TypeError) as e:
            raise SystemExit(f"Nicht übernommen: {e}") from e
        for line in design.describe((read_json(proj.edit) or {}).get("design") or {}):
            print(line)
    elif a.cmd == "check":
        from . import check

        at = [float(x) for x in a.at.split(",")] if a.at else None
        res = check.check(_project(a.name), at)
        for s in res["shots"]:
            print(f"  {s['t']:6.2f}s  {s['label'] or '-':28s} {s['file']}")
        print(f"Übersicht: {res['sheet']}")
    elif a.cmd == "ref":
        _ref_cmd(a)
    elif a.cmd == "catalog":
        _catalog(a.what)
    elif a.cmd == "library":
        from . import media

        media.import_bundled_sfx()
        for kind in ("broll", "sfx", "music", "background"):
            lib = media.library(kind)
            print(f"{kind}: {len(lib)}")
            for x in lib:
                print(f"  {x['id']:28s} {x.get('group', ''):8s} {x.get('duration', 0):6.1f}s  {x['license']:28s} {x.get('title', '')[:40]}")
    elif a.cmd == "hintergrund":
        from . import media

        src = Path(a.datei)
        if not src.is_file() or src.suffix.lower() not in media.IMAGE_EXT:
            raise SystemExit("Bitte eine Bilddatei angeben (jpg, png, webp)")
        if len(a.lizenz.strip()) < 3:
            raise SystemExit("Bitte mit --lizenz angeben, woher das Bild stammt und dass es kommerziell genutzt werden darf")
        e = media.add_background(src, (a.titel or src.stem).strip()[:80], a.lizenz.strip()[:200])
        print(f"Hintergrund {e['id']} hinzugefügt – einschalten: design NAME --set frame.enabled=true --set frame.bg_image={e['id']}")
    elif a.cmd == "freistellen":
        from . import cutout

        proj = _project(a.name)
        if cutout.ready(proj) and not a.neu:
            print("Freistellung ist aktuell (cutout.webm passt zum Schnitt).")
        else:
            try:
                info = cutout.make(proj)
            except RuntimeError as e:
                raise SystemExit(str(e)) from e
            print(f"  {info['frames']} Bilder in {info['seconds']} s ({info['provider']}) -> {cutout.path(proj)}")
    elif a.cmd == "baustein":
        from . import bausteine

        try:
            if a.action == "katalog":
                items = bausteine.katalog(a.suche)
                for i in items:
                    mark = f"Effekt {i['effekt']}" if i["effekt"] else ("geholt" if i["geholt"] else "")
                    print(f"  {i['name']:36s} {bausteine.TYPE_NAMES[i['type']]:11s} {mark}")
                print(f"{len(items)} Bausteine")
            elif a.action == "holen":
                if not a.names:
                    raise SystemExit("Welcher Baustein? z. B. baustein holen caption-weight-shift")
                for n in a.names:
                    e = bausteine.holen(n)
                    print(f"{e['id']}: {e['title']} – {e['description']}")
                    print(f"  Lizenz: {e['license']} (kommerziell nutzbar), Dateien: {', '.join(e['files'])}")
                    if e["skipped"]:
                        print(f"  nicht geladen (liegt außerhalb von GitHub): {', '.join(e['skipped'])}")
                    if e["external_refs"]:
                        print(f"  Original lädt aus dem Netz: {', '.join(e['external_refs'])} – beim Nachbau lokal ersetzen")
                    fx = [x["id"] for x in bausteine.effects() if x.get("source") == n]
                    print(f"  Effekt: {', '.join(fx)}" if fx else "  noch kein Effekt – Nachbau nach pipeline/fx/README.md")
            else:
                fx = bausteine.effects()
                for b in bausteine.liste():
                    mine = [x["id"] for x in fx if x.get("source") == b["id"]]
                    print(f"  {b['id']:36s} {b['license']:20s} {'Effekt ' + ', '.join(mine) if mine else 'kein Effekt'}")
                print("Effekte:")
                for x in fx:
                    print(f"  {x['id']:36s} {x['kind']:8s} {x['name']} – {x['description']}")
        except bausteine.BausteinError as e:
            raise SystemExit(str(e)) from e
    elif a.cmd == "compose":
        from . import compose

        compose.compose(_project(a.name), a.style)
    elif a.cmd == "render":
        from . import compose, render

        proj = _project(a.name)
        compose.compose(proj)  # immer mit dem aktuellen Stand aus Board/edit.json rendern
        render.render(proj, a.quality)
    print(f"Dauer: {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
