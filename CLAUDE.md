# Content Studio – automatischer Videoschnitt für Reels (Hinweise für Claude Code)

Dieser Ordner ist eine lokale Pipeline, die Talking-Head-Rohvideos zu fertigen 9:16-Reels schneidet
(Transkript, Versprecher/Pausen raus, animierte Untertitel, Bullet Points, Zooms, B-Roll, Musik, Filter,
Cinematic Effects), plus die Weboberfläche „Content Studio“ zum Feinschliff. Gesteuert wird sie über den
Claude-Code-Skill `video-schnitt`, den die Einrichtung installiert.

## Sprache

Antworten, Zwischenmeldungen und alle angelegten Texte auf Deutsch.

## 1. Ist alles eingerichtet?

**Auf dem Mac** gilt statt der Windows-Befehle unten: `zsh einrichten.sh` (braucht Node.js, ffmpeg und uv; fehlen
sie, die Person fragen, ob `brew install node ffmpeg uv` laufen darf), Python liegt in `.venv/bin/python`, gestartet
wird mit `Content Studio starten.command`. PowerShell-Beispiele im Skill sinngemäß in zsh übertragen.

Eingerichtet ist es, wenn `.venv\Scripts\python.exe` und `node_modules\.bin\hyperframes.cmd` existieren und der
Skill unter `~\.claude\skills\video-schnitt` liegt. Fehlt etwas oder bittet die Person darum („richte das ein“,
„mach das startklar“):

1. Kurz sagen, was passiert: Python-Pakete (inkl. PyTorch, mehrere GB), HyperFrames, ein Chrome für den Render
   und der Skill werden geladen; das dauert beim ersten Mal 10–20 Minuten.
2. Ausführen – im Hintergrund, weil es lange dauert:
   `powershell -ExecutionPolicy Bypass -File einrichten.ps1`
3. Meldet das Skript, dass Python, Node.js oder ffmpeg fehlen: **die Person fragen**, ob sie per winget
   installiert werden dürfen (sie akzeptiert damit die Lizenzbedingungen dieser Programme). Nur nach einem
   klaren Ja erneut mit `-Installieren` starten. Nach einer Installation muss eventuell ein neues Terminal
   geöffnet werden – das Skript sagt es dann.
4. Danach: Claude Code einmal neu starten, damit der Skill `video-schnitt` erscheint.
5. Optional: Für die B-Roll-Suche braucht es einen kostenlosen Pixabay-Schlüssel in `.env`
   (`PIXABAY_API_KEY=…`, https://pixabay.com/api/docs/). Den Schlüssel trägt die Person selbst ein; nie
   ausgeben oder in andere Dateien schreiben.

Beim ersten Transkript lädt die Pipeline das Spracherkennungsmodell (Parakeet, ~600 MB) von Hugging Face –
einmalig und automatisch.

## Chat im Content Studio

Rechts im Content Studio gibt es einen Chat, in dem die Person direkt mit Claude am offenen Projekt arbeitet. Er benutzt
Claude Code für die Kommandozeile auf diesem Computer; die Claude-App allein reicht dafür nicht. Richte ihn bei der Einrichtung mit ein:

1. Prüfe, ob `~/.local/bin/claude` (Windows: `~\.local\bin\claude.exe`) oder `claude` da ist, unter Windows auch `git`.
2. Fehlt etwas, frag um Erlaubnis und installiere es: Claude Code mit dem offiziellen Skript
   (Windows: `irm https://claude.ai/install.ps1 | iex`, Mac: `curl -fsSL https://claude.ai/install.sh | bash`), Git mit
   `winget install --id Git.Git -e`. Danach das Content Studio neu starten.
3. Anmelden muss sich die Person selbst, mit ihrem eigenen Claude-Konto: im Chat auf „Claude Code zum Anmelden öffnen“
   klicken, auf dem Mac den dort gezeigten Befehl ins Terminal kopieren. Nie Zugangsdaten entgegennehmen.
4. Sag dazu: Der Chat zählt zum Nutzungslimit ihres Claude-Abos.

Wer den Chat nicht möchte: in `studio.json` `"chat": false` setzen und das Studio neu starten.

## 2. Benutzen

- Videos schneiden: Skill `video-schnitt` verwenden (Rohvideos gehören in `raw footage\`).
- Content Studio (Oberfläche) öffnen: in der Claude-App mit `preview_start` und dem Namen `design-board`
  (steht in `.claude\launch.json`), sonst Doppelklick auf `Content Studio starten.cmd`.
  Adresse: http://127.0.0.1:8765

## 3. Regeln dieser Installation

- **Keine Nutzungsdaten an HeyGen:** HyperFrames (von HeyGen) wird nur lokal benutzt, die Telemetrie ist aus.
  Nie `hyperframes events`, `feedback`, `share`, `auth`, `publish`, `add` oder Cloud-Befehle ausführen,
  keine HyperFrames-Skills (hyperframes, media-use, …) laden, nichts von static.heygen.ai.
- **Nur freie Medien:** Alles in `assets\manifest.json` hat Quelle und Lizenz und ist kostenlos kommerziell
  nutzbar (Schriften OFL, Modelle MIT/Apache-2.0, Sounds CC0/Pixabay). B-Roll kommt von Pixabay, eigene
  Dateien nur mit Lizenzangabe der Person.
- Originalvideos nie verändern; zum Ausprobieren eine Testkopie eines Projekts anlegen (steht im Skill).
