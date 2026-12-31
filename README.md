# Amys Content Studio

Automatischer Videoschnitt für TikTok, Instagram Reels und YouTube Shorts – gesteuert von Claude Code.
Du gibst ein Rohvideo (du sprichst in die Kamera), Claude schneidet Versprecher und Pausen heraus, setzt
animierte Untertitel, Bullet Points, Zooms, B-Roll, Musik, Filter und Cinematic Effects. Im **Content Studio**
(läuft im Browser) feilst du nach und renderst das fertige 9:16-Video. Geschnitten und gerendert wird lokal auf deinem Computer; das Studio ist kostenlos,
für Claude brauchst du ein eigenes Konto.

## Installation mit Claude Code

Sag deinem Claude Code einfach:

> Klone https://github.com/Jeckyll999/amys-content-studio nach `C:\Content Studio` und richte es ein.

Claude lädt das Repo, führt `einrichten.ps1` (Windows) oder `einrichten.sh` (Mac) aus und fragt nach, falls
Programme fehlen. Auf dem Mac einen anderen Zielordner nennen, z. B. `~/Content Studio`.
Danach Claude Code einmal neu starten – dann kennt es den Skill **video-schnitt**.

Ohne Claude (Windows):

```powershell
git clone https://github.com/Jeckyll999/amys-content-studio "C:\Content Studio"
cd "C:\Content Studio"
powershell -ExecutionPolicy Bypass -File einrichten.ps1 -Installieren
```

Ohne Claude (Mac, Apple Silicon; braucht [Homebrew](https://brew.sh)):

```bash
brew install node ffmpeg uv
git clone https://github.com/Jeckyll999/amys-content-studio ~/"Content Studio"
cd ~/"Content Studio"
zsh einrichten.sh
```

(`-Installieren` holt unter Windows fehlende Programme über winget.) Die erste Einrichtung dauert 10–20 Minuten
(PyTorch und weitere Pakete, mehrere GB).

## Voraussetzungen

- Windows 10/11 oder ein Mac mit Apple Silicon, etwa 10 GB freier Speicher
- Claude Code (Desktop-App oder Terminal)
- Empfohlen: NVIDIA-Grafikkarte – ohne läuft alles auf dem Prozessor, nur langsamer

## Benutzen

- Rohvideo in `raw footage` legen und Claude sagen: **„Schneide mir das Video zu einem Reel.“**
  Gern mit Wünschen („girly, rosa-beige“, „wie dieses Reel: <Link>“, „ohne Rückfragen“).
- Content Studio öffnen: Doppelklick auf **`Content Studio starten.cmd`** (Mac: **`Content Studio starten.command`**) → http://127.0.0.1:8765
- **Chat im Studio:** Rechts neben der Vorschau schreibst du Claude direkt, was anders werden soll („Nimm das hier raus“,
  „Größere Untertitel“). Dafür muss Claude Code auf deinem Computer installiert und mit deinem eigenen Claude-Konto
  angemeldet sein; das zählt zu deinem Nutzungslimit. Ausschalten: `"chat": false` in `studio.json`.
- Eigene Videos und Bilder als B-Roll: im Reiter „Hervorhebungen“ beim Wählen eines Clips hochladen.
- Fertige Videos landen in `export`.
- Für die B-Roll-Suche: kostenlosen Schlüssel von https://pixabay.com/api/docs/ in `.env` eintragen
  (`PIXABAY_API_KEY=…`).

**Auf dem Mac anders:** Texte in Referenzvideos werden nicht erkannt (das nutzt die Texterkennung von Windows), und
einzelne Befehlsbeispiele im Skill sind noch für PowerShell geschrieben. HEIC-Fotos lassen sich nur auf dem Mac
hochladen, unter Windows bitte als JPG.

Mehr in [ANLEITUNG.md](ANLEITUNG.md).

## Enthaltene Fremdinhalte und Lizenzen

Alle Medien sind kostenlos und kommerziell nutzbar; Quelle und Lizenz jeder Datei stehen in
`assets/manifest.json`.

- Schriften: Google Fonts, SIL Open Font License 1.1 (Lizenztext je Ordner in `assets/fonts`)
- Gesichtserkennung YuNet (OpenCV Zoo), MIT – `assets/models/YUNET_LICENSE.txt`
- Freistellung U²-Net (`u2net_human_seg`), Apache-2.0 – wird bei der Einrichtung geladen, `assets/models/U2NET_LICENSE.txt`
- Untertitel-Bausteine aus HyperFrames (HeyGen), Apache-2.0 – `assets/hyperframes`
- Soundeffekte und Musik von Openverse/Freesound, CC0; die Pixabay-Soundeffekte von HyperFrames kommen bei der
  Einrichtung aus dem npm-Paket dazu
- Gerendert wird mit [HyperFrames](https://www.npmjs.com/package/hyperframes); die Einrichtung schaltet dessen
  Telemetrie ab.
