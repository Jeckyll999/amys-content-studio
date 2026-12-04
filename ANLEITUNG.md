# Content Studio – Anleitung

Automatischer Videoschnitt für TikTok, Instagram Reels und YouTube Shorts: Du gibst ein Rohvideo (du sprichst
in die Kamera), Claude Code schneidet Versprecher und Pausen heraus, setzt animierte Untertitel, Bullet Points,
Zooms, B-Roll, Musik, Filter und Cinematic Effects – im Content Studio (läuft im Browser) feilst du nach und
renderst das fertige Video.

Alles läuft lokal auf deinem PC und ist kostenlos.

## Was du brauchst

- Windows 10 oder 11, etwa 10 GB freien Speicher
- Claude Code (Desktop-App oder Terminal)
- Empfohlen: NVIDIA-Grafikkarte – ohne geht alles auch, nur langsamer

## Einrichten (einmalig, ca. 15 Minuten)

1. ZIP entpacken, z. B. nach `C:\Content Studio`.
2. Den Ordner in Claude Code öffnen und schreiben: **„Richte das Content Studio ein.“**
   Claude führt `einrichten.ps1` aus und fragt nach, falls Python, Node.js oder ffmpeg fehlen.

   Ohne Claude geht es auch: Rechtsklick auf `einrichten.ps1` → „Mit PowerShell ausführen“, oder in PowerShell:
   `powershell -ExecutionPolicy Bypass -File einrichten.ps1 -Installieren`
   (`-Installieren` holt fehlende Programme über winget.)
3. Claude Code einmal neu starten (dann kennt es den Skill „video-schnitt“).
4. Optional, für die B-Roll-Suche: kostenloses Konto bei https://pixabay.com anlegen, den API-Schlüssel von
   https://pixabay.com/api/docs/ kopieren und in die Datei `.env` hinter `PIXABAY_API_KEY=` eintragen.

## Benutzen

- Rohvideo in den Ordner `raw footage` legen und Claude sagen: **„Schneide mir das Video zu einem Reel.“**
  Gern mit Wünschen („girly, rosa-beige“, „wie dieses Reel: <Link>“, „ohne Rückfragen“).
- Content Studio öffnen: Doppelklick auf **`Content Studio starten.cmd`** (öffnet http://127.0.0.1:8765), oder
  Claude bitten, die Vorschau zu öffnen.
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
Face), Pixabay-/Openverse-Suche und Referenzvideos, wenn du sie benutzt.
