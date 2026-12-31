# Content Studio – Anleitung

Automatischer Videoschnitt für TikTok, Instagram Reels und YouTube Shorts: Du gibst ein Rohvideo (du sprichst
in die Kamera), Claude Code schneidet Versprecher und Pausen heraus, setzt animierte Untertitel, Bullet Points,
Zooms, B-Roll, Musik, Filter und Cinematic Effects – im Content Studio (läuft im Browser) feilst du nach und
renderst das fertige Video.

Geschnitten und gerendert wird lokal auf deinem Computer. Das Studio ist kostenlos, für Claude brauchst du ein eigenes Konto.

## Was du brauchst

- Windows 10/11 oder ein Mac mit Apple Silicon, etwa 10 GB freien Speicher
- Claude Code (Desktop-App oder Terminal)
- Empfohlen: NVIDIA-Grafikkarte – ohne geht alles auch, nur langsamer

## Einrichten (einmalig, ca. 15 Minuten)

1. ZIP entpacken, z. B. nach `C:\Content Studio`.
2. Den Ordner in Claude Code öffnen und schreiben: **„Richte das Content Studio ein.“**
   Claude führt `einrichten.ps1` (Mac: `einrichten.sh`) aus und fragt nach, falls Python, Node.js oder ffmpeg fehlen.

   Ohne Claude geht es auch: Rechtsklick auf `einrichten.ps1` → „Mit PowerShell ausführen“, oder in PowerShell:
   `powershell -ExecutionPolicy Bypass -File einrichten.ps1 -Installieren`
   (`-Installieren` holt fehlende Programme über winget.)

   Auf dem Mac ohne Claude, im Terminal im Studio-Ordner: `brew install node ffmpeg uv`, danach
   `zsh einrichten.sh`.
3. Claude Code einmal neu starten (dann kennt es den Skill „video-schnitt“).
4. Optional, für die B-Roll-Suche: kostenloses Konto bei https://pixabay.com anlegen, den API-Schlüssel von
   https://pixabay.com/api/docs/ kopieren und in die Datei `.env` hinter `PIXABAY_API_KEY=` eintragen.

## Benutzen

- Rohvideo in den Ordner `raw footage` legen und Claude sagen: **„Schneide mir das Video zu einem Reel.“**
  Gern mit Wünschen („girly, rosa-beige“, „wie dieses Reel: <Link>“, „ohne Rückfragen“).
- Content Studio öffnen: Doppelklick auf **`Content Studio starten.cmd`** (Mac: **`Content Studio starten.command`**; öffnet http://127.0.0.1:8765), oder
  Claude bitten, die Vorschau zu öffnen.
- Chat im Studio: Rechts neben der Vorschau schreibst du Claude direkt, was anders werden soll. „Hier“ meint die
  markierte Stelle oder die Abspielposition. Löschen, Installieren und Laden aus dem Internet passiert nur, wenn du im
  Chat auf „Erlauben“ klickst (Zwischenbilder von Pixabay holt Claude ohne Nachfrage). Beim ersten Mal meldest du dich in
  Claude Code mit deinem eigenen Konto an; der Chat zählt zu deinem Nutzungslimit. Ausschalten: `"chat": false` in
  `studio.json`.
- Schneiden im Reiter „Schnitt“: Wörter anklicken oder unten im Bilderstreifen eine Stelle markieren und „Entfernen“
  drücken. Kanten ziehen kürzt, Klick auf Grau holt zurück. So lassen sich auch Videos ohne gesprochenen Text schneiden.
- Eigene Videos und Bilder als B-Roll: im Reiter „Hervorhebungen“ beim Wählen eines Clips „Eigenes Video oder Bild
  hochladen“. Videos werden auf 60 s gekürzt, Bilder werden zu einem 8-s-Clip mit sanftem Zoom.
- Fertige Videos landen in `export`.

## Was im Paket ist – und was nicht

Dabei: Programmcode, Oberfläche, Vorlagen, 41 Schriften (SIL Open Font License), Gesichtserkennung (YuNet,
MIT) und Freistellung (U²-Net, Apache-2.0), CC0-Soundeffekte und eine CC0-Musik, HyperFrames-Bausteine
(Apache-2.0). Die Pixabay-Soundeffekte von HyperFrames kommen bei der Einrichtung automatisch dazu.

Nicht dabei: Projekte und Videos des Absenders, B-Roll-Clips (die lädt jede:r selbst über die Pixabay-Suche),
eigene LUTs/Hintergründe, Referenzvideos, API-Schlüssel.

## Datenschutz

HyperFrames (Render-Werkzeug von HeyGen) ist so eingerichtet, dass es keine Nutzungsdaten sendet. Ins Internet
geht es nur für: Downloads bei der Einrichtung, das Spracherkennungsmodell beim ersten Transkript (Hugging
Face), Pixabay-/Openverse-Suche und Referenzvideos, wenn du sie benutzt, und für Claude.
Mit Claude gehen deine Nachrichten, der gesprochene Text und einzelne Kontrollbilder an Anthropic, die Videodatei nicht.
