# Befehle und Dateien der Pipeline

Alle Befehle aus `{{STUDIO}}` mit `.\.venv\Scripts\python.exe -m pipeline …`
(PowerShell, vorher `$env:PYTHONIOENCODING='utf-8'`). Projektdateien liegen in `projects\<name>\`.

## Inhalt
1. Befehle (Übersicht)
2. review.json – Versprecher
3. highlights.json – Hervorhebungen
4. edit.json – Schnittplan und Gestaltung
5. Referenzvideos
6. Design Board
7. Testkopie anlegen und wieder löschen
8. Wenn etwas schiefgeht

## 1. Befehle

| Befehl | Wirkung | Dauer |
| --- | --- | --- |
| `transcribe VIDEO --name NAME` | Projekt anlegen, Transkript (Parakeet), Neuanfänge markieren | < 1 min |
| `review NAME` | Transkript mit Wort-Nummern, ⟦herausfallende⟧ Stellen, Text nach dem Schnitt | sofort |
| `review NAME --drop 12-15 "Grund"` | Bereich herausnehmen (überlappende Markierungen werden ersetzt) | sofort |
| `review NAME --undrop 12-15` | Markierungen in dem Bereich aufheben | sofort |
| `review NAME --keep 40` / `--unkeep 40` | Wort trotz Füllwort/Markierung behalten / wieder freigeben | sofort |
| `review NAME --raus 3.2-5.8` / `--zurueck 3.2-5.8` | Bereich in Sekunden des Rohvideos herausschneiden / drinlassen, auch ohne Text und für Pausen (`40-ende` geht) | sofort |
| `review NAME --fix 30 "Edmonds,"` | Erkennungsfehler korrigieren (wirkt ohne neuen Schnitt) | sofort |
| `review NAME --listen 18.9-20.9` | Ausschnitt (Sekunden im Rohvideo) einzeln nachhören, ändert nichts | ~5 s |
| `review NAME --insert-after 40 "Es ist so cool!"` | verschluckte Wörter in die Lücke nach Wort 40 eintragen | ~5 s |
| `cut NAME [--max-gap 0.25]` | Schnitt + 9:16-Zuschnitt aufs Gesicht neu berechnen | < 1 min |
| `highlights NAME` | Hervorhebungen mit Zeitpunkt und Hinweisen anzeigen | sofort |
| `highlights NAME --json` | dasselbe als JSON (Grundlage zum Bearbeiten) | sofort |
| `highlights NAME --set DATEI.json` | komplette Liste ersetzen, Quelle wird `claude` | sofort |
| `hook NAME "Titel mit *Akzent*" [--sub "Untertitel"] [--dauer 3.5\|auto]` | Hook-Titel am Anfang setzen (`hook NAME` zeigt ihn, `--weg` entfernt ihn) | sofort |
| `highlights NAME --auto` | einfache Regel-Vorschläge (Notlösung, findet in freier Rede wenig) | sofort |
| `broll-search "begriff" --lang en --need 3 [--n 12] [--out bild.jpg]` | Pixabay-Treffer + Kontaktbogen | Sekunden |
| `broll-add DATEI [--title T] [--license L]` | Eigenes Video/Bild der Person als B-Roll in die Bibliothek (Bild → 8-s-Clip mit sanftem Zoom; Lizenz Standard „Eigene Aufnahme“). ID dann als `media` in highlights.json; Bilder als Einblendung mit `"mode": "card"` | Sekunden |
| `broll NAME` | ausgewählte `pixabay-…`-Clips laden, Stellen ohne Clip automatisch füllen | je Clip ~10 s |
| `design NAME` | aktuelle Gestaltung anzeigen | sofort |
| `design NAME --style ID --font ID --set bereich.wert=X --reset bereich --auto-grade` | Gestaltung ändern | sofort |
| `design NAME --set cinema.skin=true --set cinema.skin_amount=0.4` | Cinematic Effects (ids: denoise, skin, bg_blur, sharpen, diffusion, bloom, halation); das bearbeitete Video rechnet `check`/`render` bei Bedarf mit | sofort (Rechnung ~1–3× Videolänge) |
| `check NAME [--at 1.5,7]` | Kontrollbilder der Komposition → `check\uebersicht.jpg` | 10–30 s |
| `render NAME --quality draft\|standard\|high` | Komposition + Render → `export\NAME.mp4` | 3–6× Videolänge |
| `ref list` / `ref add LINK_ODER_DATEI [--title T]` | Referenzen anzeigen / anlegen | – |
| `ref analyze ID` / `ref show ID` | Referenz vermessen (+ Vorlage speichern) / Ergebnis zeigen | 1–3 min |
| `ref apply ID NAME [--no-colors]` | Referenz-Vorlage + Farbangleich auf ein Projekt | ~30 s |
| `catalog [styles\|fonts\|looks\|sounds\|music]` | Vorlagen, Schriften, Filter, Effekt-Gruppen, Musik | sofort |
| `library` | Medienbibliothek mit Lizenzen (B-Roll, Effekte, Musik, Hintergründe) | sofort |
| `hintergrund DATEI --titel T --lizenz L` | eigenes Bild als Hintergrund für die Karten-Optik (→ 1080×1920 JPG in `assets\backgrounds`); einschalten mit `design NAME --set frame.enabled=true --set frame.bg_image=ID` | Sekunden |
| `baustein katalog [--suche caption]` | Bausteine der HyperFrames-Registry (Stand ≤ 24 h, von GitHub) mit Status geholt/Effekt | Sekunden |
| `baustein holen NAME` | Original nach `assets\hyperframes\NAME\` + Lizenz in manifest.json (`bausteine`) | Sekunden |
| `baustein liste` | geholte Bausteine und fertige Effekte | sofort |
| `freistellen NAME [--neu]` | Person freistellen → `cutout.webm` + kleine Masken (nur für Effekte hinter der Person; nach neuem `cut` erneut) | 2–3× Videolänge |
| `run VIDEO --name NAME` | alles am Stück nur mit Regeln, ohne deine Entscheidungen (Notlösung) | – |

`--set`-Werte werden als JSON gelesen: `caption.size=64`, `caption.uppercase=false`, `emphasis.bg=null`,
`caption.color=#FFFFFF` (Text bleibt Text). Unbekannte Einstellungen werden mit der Liste der möglichen abgelehnt.

## 2. review.json – Versprecher

```json
{"drop": [{"from": 12, "to": 15, "reason": "Neuanfang", "text": "ich habe ich", "source": "claude"}],
 "keep": [40], "source": "auto"}
```

Wort-Indizes beziehen sich auf `transcript.json` (Rohvideo), deshalb bleiben Markierungen gültig, wenn sich der
Schnitt ändert. Ausnahme `--insert-after`: Es schiebt alle späteren Nummern nach hinten (Markierungen und
Hervorhebungen werden mitverschoben, eigene Notizen mit Nummern nicht) – daher zuerst einfügen, dann neu
`review` lesen. Innerhalb eines Aufrufs beziehen sich alle Nummern auf den Stand vor dem Aufruf.
Eingefügte Wörter sind im Transkript mit `"added": true` und in `review` mit ⁺ gekennzeichnet. Einträge mit `"manual": true` hat die Person im Board gesetzt – nicht entfernen.
Füllwörter sind im Transkript markiert (`"filler": true`) und brauchen keinen Eintrag.

Schnitt nach Zeit (Bilderstreifen im Studio oder `--raus`/`--zurueck`), Sekunden im Rohvideo:
`"cuts": [[3.2, 5.8]]` fällt heraus, `"holds": [[8.9, 10.3]]` bleibt drin, auch wenn dort niemand spricht. Wörter folgen
dem Bereich, in dem ihre Mitte liegt. Diese Einträge stammen meist von der Person: nicht verwerfen. Bei kaum Sprache
setzt `transcribe` einen `holds`-Bereich über das ganze Video. `schnitt-verlauf.json` gehört zu „Rückgängig“ im Studio.

## 3. highlights.json – Hervorhebungen

```json
{"source": "claude",
 "items": [
  {"type": "bullet",  "from": 12, "to": 18, "text": "Mehr Reichweite durch Hooks", "number": 1},
  {"type": "keyword", "from": 30, "to": 30},
  {"type": "zoom",    "from": 41, "to": 46, "mode": "punch"},
  {"type": "broll",   "from": 50, "to": 55, "query": "coffee office", "lang": "en",
   "media": "pixabay-123456", "mode": "full"}
 ]}
```

- `from`/`to`: Wort-Indizes aus `review`/`transcript.txt` (beide einschließlich). Die Einblendung beginnt mit dem
  ersten Wort und richtet sich nach der gesprochenen Länge.
- `bullet`: `text` (max. ~40 Zeichen, höchstens zwei Zeilen), `number` (Zahl oder `null` = ohne Nummer).
- `keyword`: färbt das Wort/die Wörter in den Untertiteln ein (Farbe/Größe aus der Vorlage, Bereich `emphasis`).
- `zoom`: `mode` `punch` (schneller Sprung ins Bild) oder `push` (weicher Zoom).
- `broll`: `query` + `lang` (Suchbegriff), `media` (`pixabay-<id>` oder eine ID aus der Bibliothek, leer = Automatik
  füllt), `mode` `full` (Vollbild, im Kartenrahmen: die ganze Karte) / `card` (Bild-im-Bild oben) / weglassen =
  Vorgabe der Vorlage.
- `broll` `length` (optional): weglassen/`null` = automatisch (gesprochene Stelle, Grenzen `broll.min_len`/`max_len`,
  endet vor dem nächsten Zoom/der nächsten Karte), `"clip"` = ganzer Clip, Zahl = so viele Sekunden. Feste Längen
  laufen auch über Zooms/Karten hinweg, enden aber spätestens vor der nächsten B-Roll und am Clipende.
- Statt `from`/`to` geht bei allen Typen außer `keyword` eine Stelle nach Zeit: `"at": 3.2, "until": 6.0` (Sekunden im
  Rohvideo), z. B. für Videos ohne gesprochenen Text. Herausgeschnittene Teile werden übersprungen.
- `id` darfst du weglassen; sie wird vergeben (`b1`, `k1`, `z1`, `r1` …). Vorhandene IDs beibehalten, wenn du eine
  bestehende Liste änderst.

`--set` nimmt die Datei als komplette neue Liste. Eine Datei mit nur `[...]` (ohne `items`) geht auch.

Hook-Titel steht daneben als eigener Schlüssel (kein Eintrag in `items`):
`"hook": {"title": "Mein 2. Auftrag als *Pinterest-Managerin*", "subtitle": "Und warum ich bald kündige",
"duration": null}` – `*Wort*` = Akzentfarbe, `|` = Umbruch, `duration` in Sekunden oder `null` (bis Satzende).
Fehlt `"hook"` in der `--set`-Datei, bleibt der vorhandene Hook; `"hook": null` entfernt ihn.

## 4. edit.json – Schnittplan und Gestaltung

Wird von `cut` erzeugt: `segments` (Abschnitte mit Zuschnitt und Gesichtsdaten), `words` (Wörter auf der neuen
Zeitachse), `removed`, `duration`. Nicht von Hand ändern – dafür gibt es `review` + `cut`.
`edit.json → design` gehört der Gestaltung und wird mit `design` geändert (Bereiche und Werte:
`references/gestaltung.md`).

## 5. Referenzvideos

- `ref add https://…` lädt öffentliche Videos per yt-dlp (TikTok, YouTube Shorts; Instagram ist oft gesperrt →
  dann bitten, das Video zu speichern und als Datei zu geben). `ref add C:\pfad\video.mp4` kopiert eine Datei.
  Eigene Referenzen der Person liegen oft in `references\videos\` – die Originale dort nicht anfassen.
- `ref analyze ID` wertet bis zu 90 s aus, speichert `analysis.json`, die Vorlage `styles\ref-<id>.json` und die
  Bilder `references\<id>\frames\overview.jpg` und `captions.jpg`.
- `ref show ID` gibt Zusammenfassung, Tempo (`pace`: cuts/zooms/broll/cards pro Minute, wpm, max_gap, music)
  und die Bildpfade aus.
- `ref apply ID NAME` setzt die Vorlage, behält Ton-Einstellungen, übernimmt den Musikpegel und gleicht die
  Farben an (vorsichtig, höchstens ±0,35). `--no-colors` lässt den Filter, wie er ist.
- Übernommen wird nur der Look, nie Inhalte, Texte oder Musik der Referenz.

## 6. Design Board (Oberfläche „Content Studio“)

Lokale Weboberfläche auf http://127.0.0.1:8765 (Vorschau = dieselbe Komposition wie beim Rendern).

- Läuft es schon? `Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/api/projects` (Antwort = läuft).
- Starten: im Browser-Bereich der App mit `preview_start` und dem Namen `design-board` (in
  `{{STUDIO}}\.claude\launch.json` eingetragen). Geht das nicht, im Hintergrund
  `.\.venv\Scripts\python.exe start_board.py --no-browser` starten und die Adresse öffnen.
- Änderungen über die Kommandozeile sieht das Board nach dem Neuladen der Seite. Während die Person im Board
  arbeitet, nichts parallel ändern – sonst überschreibt einer den anderen.
- Nach Änderungen am Python-Code der Pipeline muss der Board-Server neu starten (Daten-Änderungen nicht).

## 7. Testkopie anlegen und wieder löschen

Zum Ausprobieren eines Stils an einem Projekt, das der Person gehört:

```powershell
Set-Location {{STUDIO}}; $src='projects\<name>'; $dst='projects\<name>-test'; New-Item -ItemType Directory $dst | Out-Null; Get-ChildItem $src -File | Where-Object { $_.Extension -in '.json','.txt','.wav' } | ForEach-Object { Copy-Item $_.FullName $dst }; New-Item -ItemType HardLink -Path "$dst\base.mp4" -Target (Resolve-Path "$src\base.mp4") | Out-Null
```

`base.mp4` ist ein Hardlink (kein Platzbedarf). `cut` erkennt solche fremden Hardlinks und schreibt dann eine
eigene Datei, statt das Original mit zu überschreiben. Danach die Kopie und ein eventuelles
`export\<name>-test.mp4` löschen. Meldet Windows „wird von einem anderen
Prozess verwendet“, hält das Board die Datei offen: Board stoppen, löschen, Board neu starten.

## 8. Wenn etwas schiefgeht

- `PIXABAY_API_KEY fehlt in .env` → die Person bitten, den Schlüssel in `.env` einzutragen (nicht im Chat).
- Pixabay 403/Cloudflare → kurz warten und erneut; die Pipeline sendet schon eine Browser-Kennung.
- `Snapshot fehlgeschlagen` / Render bricht ab → Ausgabe lesen; oft fehlt eine Datei in `hf\assets` (B-Roll aus
  der Bibliothek gelöscht?) → `highlights NAME` zeigt Hinweise, `broll NAME` lädt nach.
- Gesicht nicht gefunden (`cut` meldet 0 Stichproben) → Zuschnitt bleibt mittig; im Board prüfen.
- CUDA/DLL-Fehler bei `transcribe` → die Pipeline importiert torch vor onnxruntime; nicht selbst umbauen,
  sondern die Fehlermeldung zeigen.
