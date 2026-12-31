---
name: video-schnitt
description: Schneidet Talking-Head-Rohvideos mit der lokalen Pipeline in {{STUDIO}} automatisch zu fertigen 9:16-Reels (TikTok, Instagram Reels, YouTube Shorts) – Transkript, Versprecher und Pausen raus, animierte Untertitel, Bullet Points, Schlüsselwörter, Zooms, B-Roll von Pixabay, Soundeffekte, Musik, Farbfilter, Video als Karte, Stil eines Referenzvideos übernehmen, Design Board (Oberfläche heißt jetzt „Content Studio“) zum Feinschliff, Render. Immer verwenden, wenn jemand ein Video schneiden, kürzen, untertiteln, „reel-fertig“ oder hochkant machen will, ein Rohvideo oder raw footage erwähnt, den Look eines Insta-/TikTok-Videos kopieren möchte, nach dem Design Board oder Content Studio fragt oder an einem Projekt in projects/ weiterarbeiten will, auch bei Videos ohne gesprochenen Text (Schnitt nach Zeit) – auch wenn das Wort „Skill“ nicht fällt. Nicht für Animationen, Erklärfilme ohne Sprecher oder reine Audio-Arbeit.
---

# Video-Schnitt: Rohvideo → fertiges 9:16-Reel

Die Pipeline in `{{STUDIO}}` erledigt die Handarbeit (Transkript, Schnitt, Zuschnitt aufs Gesicht,
Komposition, Render). Deine Aufgabe sind die Entscheidungen, die Regeln schlecht treffen: was herausfällt, was
hervorgehoben wird, welche B-Roll passt, ob das Ergebnis gut aussieht. Du arbeitest über die Kommandozeile
`python -m pipeline …`; die Person verfeinert danach im Design Board, das dieselben Dateien liest. In der Oberfläche heißt es
„Content Studio“ – beide Namen meinen dasselbe (http://127.0.0.1:8765).

## Grundsätze (bitte nicht verhandeln)

- **Deutsch**: Antworten, Zwischenmeldungen und alle Texte, die du anlegst, auf Deutsch.
- **Keine Nutzungsdaten an HeyGen**: Die Pipeline nutzt HyperFrames (von HeyGen) nur lokal. Führe nie
  `hyperframes events`, `feedback`, `share`, `auth`, `publish` oder Cloud-/Katalog-Befehle aus und lade nicht die
  Skills hyperframes, hyperframes-cli, hyperframes-registry, media-use, reverse-any-video oder style-sampling –
  die senden beim Start Nutzungsdaten. Nichts von static.heygen.ai laden. Auch `hyperframes add` nicht:
  HyperFrames-Bausteine holt `python -m pipeline baustein holen NAME` direkt von GitHub (siehe unten).
- **Nur freie Medien**: B-Roll von Pixabay (Pixabay-Lizenz), Effekte/Musik nur CC0 oder eigene Dateien mit
  Lizenzangabe. Alles steht mit Lizenz in `assets/manifest.json` – nichts an der Bibliothek vorbei einbauen.
- **Geheimnisse**: Der Pixabay-Schlüssel steht nur in `.env`. Nie ausgeben, nie in Dateien schreiben.
  `.cube`-LUTs nicht inhaltlich lesen (groß, bringt nichts).
- **Fremde Arbeit schützen**: Originalvideos nie verändern oder verschieben. Projekte, an denen die Person selbst
  im Board arbeitet, nicht für Experimente benutzen – zum Ausprobieren eine Kopie anlegen (siehe
  `references/befehle.md`, „Testkopie“). Vorhandene Hervorhebungen mit Quelle `manual` stammen von der Person:
  darauf aufbauen statt sie zu ersetzen.

## So rufst du die Pipeline auf

PowerShell, immer im Projektordner und mit dem Python der venv:

```powershell
Set-Location {{STUDIO}}; $env:PYTHONIOENCODING='utf-8'; .\.venv\Scripts\python.exe -m pipeline <befehl>
```

`python -m pipeline --help` listet alle Befehle. Alle Befehle, Dateiformate und Beispiel-Ausgaben stehen in
`references/befehle.md` – lies die Datei, bevor du zum ersten Mal Dateien wie highlights.json schreibst.
`transcribe` und `cut` brauchen auf der GPU meist unter einer Minute. `render` braucht etwa das 3- bis 6-Fache
der Videolänge: im Hintergrund laufen lassen und der Person in einem Satz sagen, worauf du wartest.

## Ablauf

### 1. Klären, was gebraucht wird

Aus der Anfrage ablesen: welches Video, welcher Projektname (Kleinbuchstaben, Bindestriche), gibt es ein
Referenzvideo oder Stilwünsche, will die Person zwischendurch draufschauen oder „ohne Rückfragen“ ein fertiges
Video? Nur fragen, wenn das Video selbst unklar ist – alles andere hat sinnvolle Vorgaben und lässt sich im Board
ändern. Liegt das Video nicht in `raw footage\`, dorthin **kopieren** (nicht verschieben), damit das Board es
findet. Läuft schon ein Projekt (`projects\<name>\`), mit dessen Stand weiterarbeiten.

### 2. Projekt anlegen und Transkript

```
transcribe "raw footage\<datei>" --name <name>
```

Legt `projects\<name>\` an, erkennt die Sprache selbst (Parakeet, auch Deutsch) und markiert offensichtliche
Neuanfänge („ich habe – ich habe gestern“). Die erste Zeile nennt die Auflösung: Liegt sie deutlich unter
1080×1920 (WhatsApp-Videos haben oft nur ~464×832), wird das Bild hochgerechnet und weich – weitermachen, aber im
Bericht empfehlen, die Originaldatei vom Handy zu nehmen (per Kabel, Cloud oder als „Dokument“ verschickt).

### 3. Versprecher und Erkennungsfehler

`review <name>` zeigt das Transkript satzweise mit Wort-Nummern; was herausfällt, steht in ⟦…⟧, darunter der
Text, wie er nach dem Schnitt klingt. Lies den ganzen Text wie ein Cutter:

- **Herausnehmen** (`--drop VON-BIS "Grund"`): abgebrochene Sätze und Neuanfänge (meist die spätere Fassung
  behalten, sie ist die gewollte), doppelt gesprochene Passagen, Regieanweisungen an sich selbst („nochmal“,
  „warte“, „schneid das raus“), Räuspern, das als Wort erkannt wurde.
- **Drinlassen**: bewusste Wiederholungen und Aufzählungen („vielleicht im Job, vielleicht privat“), Pointen,
  rhetorische Pausen-Wörter, die zum Ton gehören. Im Zweifel drinlassen – ein fehlendes Wort zerstört den Satz,
  ein überflüssiges stört kaum.
- **Füllwörter** (äh, ähm …) fallen automatisch heraus; wurde ein echtes Wort fälschlich als Füllwort erkannt:
  `--keep NR`.
- **Erkennungsfehler** (Namen, Marken, Fachwörter, Zahlen) mit `--fix NR "Text"` korrigieren – sonst stehen sie
  falsch in den Untertiteln. Satzzeichen am Wort mitgeben, wenn eins dranhing. Wörter mit niedriger Sicherheit
  (`conf` in transcript.json unter ~0,8), die im Zusammenhang seltsam klingen, nicht raten, sondern nachhören:
  `review <name> --listen VON-BIS` (Sekunden im Rohvideo, ruhig 1 s Kontext davor und danach mitnehmen – ganz
  kurze Ausschnitte erkennt die Spracherkennung schlecht). Bleibt es unsicher, im Bericht nachfragen.
- **Ton ohne Text** (`⟪… s Ton ohne Text⟫`): Dort hat die Spracherkennung manchmal ganze Satzteile verschluckt –
  `cut` würde sie als Pause herausschneiden. Jede markierte Stelle mit `--listen` nachhören (mit Kontext). Ist es
  Sprache, mit `--insert-after NR "Text"` eintragen (spätere Wort-Nummern rücken nach, Markierungen und
  Hervorhebungen werden mitverschoben); ist es Zögern, Lachen oder Atmen, so lassen.

Prüfe danach den Abschnitt „So klingt es nach dem Schnitt“: Jeder Satz muss vollständig und verständlich sein.
**Ohne gesprochenen Text** (0 Wörter oder kaum Sprache) bleibt das Video erst einmal ganz. Dann schneidest du nach Zeit:
`review <name> --raus 3.2-5.8` nimmt Sekunden des Rohvideos heraus, `--zurueck 3.2-5.8` holt sie zurück (auch Pausen in
gesprochenen Videos). Sieh dir vorher Standbilder des Rohvideos an. Untertitel, Bullet Points zum Text und
Schlüsselwörter entfallen; Titel, Musik, Filter, Zooms und B-Roll gehen, mit `at`/`until` statt `from`/`to` (siehe
`references/befehle.md`). Die Person macht dasselbe im Studio unten im Bilderstreifen.

Dann `cut <name>` (schneidet Pausen über 0,3 s, macht 9:16 aufs Gesicht). Mit Referenz `--max-gap` aus deren
Tempo nehmen (Wert `max_gap` bei `ref show`).

### 4. Look festlegen

- **Mit Referenzvideo** (Link oder Datei): `ref add …`, `ref analyze <id>`, dann `ref show <id>` und **die beiden
  Bilder ansehen** (overview.jpg = Bildaufbau, Farben, Zooms; captions.jpg = Untertitel aus der Nähe). Die
  Analyse erkennt Schrift, Größe, Position, Farben, gedimmte Wörter, Wortabstand, Rahmen, Tempo und Farblook –
  aber nicht alles. Vergleiche ihre Zusammenfassung mit dem, was du siehst, und halte fest, was fehlt oder
  falsch ist (kurz eingeblendete Hervorhebungen, Hook-Texte, Kartenstil). Dann `ref apply <id> <name>` und die
  Abweichungen mit `design` nachziehen. Details: `references/gestaltung.md`, Abschnitt „Referenz verfeinern“.
- **Ohne Referenz**: `catalog styles` und eine Vorlage wählen, die zu Thema und Person passt (sachlich →
  minimal/editorial, Energie → default/wort-fuer-wort, verspielt → comic/handschrift, „girly“/feminin/pastell → rosa-beige). Stilwünsche der Person
  gehen vor. `design <name> --style <id>`. Wünscht die Person einen eigenen Look (z. B. Farbpalette), lege ihn
  als neue Vorlage in `styles\<id>.json` an statt nur Projektwerte zu setzen – dann ist er im Board wählbar.
  Werte, die sich in `check` bewährt haben, zurück in die Vorlage übernehmen (`--reset <bereich>` am Projekt).
- Untertitel-Effekte aus HyperFrames-Bausteinen (z. B. `caption-weight-shift` = Gewichtswechsel) wählt
  `design <name> --set caption.effect=<id>`; das übernimmt auch Schrift und Look des Bausteins.
  `baustein liste` zeigt, welche es gibt. Parallax wirkt erst richtig nach `freistellen <name>` (läuft lokal,
  2–3× Videolänge; im Hintergrund starten). Das Modell liegt in `assets\models`; fehlt es, nicht ungefragt laden.
- Karten-Optik (`frame.enabled`) kann statt einer Farbe ein Hintergrundbild haben (`frame.bg_image`). Bilder lädt
  die Person im Board unter Feinschliff → Bildrahmen → Hintergründe vom PC hoch (mit Lizenzangabe). Nur Bilder
  aus `library` verwenden; ein Bild aus dem Chat nur mit Lizenzangabe der Person über `hintergrund` aufnehmen.
  Ein unruhiges Muster macht Hook und Bullets oberhalb der Karte schwerer lesbar – in `check` ansehen.
- Ist das Material dunkel, flau oder farbstichig: `design <name> --auto-grade`. Einen Filter-Look nur, wenn er
  dem Video hilft (`catalog looks`).
- **Cinematic Effects** (eigene Kategorie neben den Filtern, Bereich `cinema`): Noise Reduction (`denoise`),
  Skin Smoothing (`skin`), Background Blur (`bg_blur`), Selective Sharpening (`sharpen`), Soft Diffusion
  (`diffusion`), Bloom, Halation – je `cinema.<id>=true` und `cinema.<id>_amount=0..1`. Sie wirken gezielt
  (Haut, Hintergrund, Lichter, Details), nie als Weichzeichner aufs ganze Bild, und bearbeiten nur das Video der
  Person (nicht B-Roll). Sparsam: für „hochwertig, weich, filmisch“ etwa denoise 0,3–0,4, skin 0,3–0,45,
  sharpen 0,3–0,4, diffusion 0,25–0,35; Bloom/Halation nur bei hellen Lichtquellen. Background Blur lohnt nur,
  wenn viel Hintergrund zu sehen ist. Details: `references/gestaltung.md`, Abschnitt „Cinematic Effects“.

### 5. Hervorhebungen schreiben

Das ist der Teil, der ein Reel lebendig macht, und er verlangt Verständnis des Inhalts. Lies
`references/hervorhebungen.md` (Regeln, Tempo, JSON-Format). Kurz: Bullet Points nur für echte Kernaussagen
oder Aufzählungen, Schlüsselwörter für Zahlen und starke Wörter, Zooms auf Pointen, B-Roll dort, wo etwas
Konkretes gesagt wird, das man zeigen kann, und sparsam (1–2 pro Video) eine Animation (`animation`, z. B.
Hashtag wird Pille) für ein Motto oder Schlagwort. Mit Referenz das Tempo aus `ref show` übernehmen.

Erst `highlights <name> --json` lesen (vielleicht gibt es schon Einträge der Person), dann die komplette Liste
als Datei schreiben (in deinen Scratchpad-Ordner, mit dem Write-Werkzeug oder Python – **nicht** mit PowerShell
`Set-Content`/`Out-File`, die ein BOM voranstellen, an dem `--set` scheitert) und mit
`highlights <name> --set <datei>` übernehmen. Die
Ausgabe zeigt jede Stelle mit Zeitpunkt und gibt Hinweise (Überschneidungen, zu lange Texte, Einträge im
herausgeschnittenen Text) – alle Hinweise auflösen oder bewusst stehen lassen.

**Hook-Titel**: Ein großer Titel (optional mit Untertitel) in den ersten Sekunden hält Zuschauer. Setze ihn, wenn
die Person es will oder der Anfang ein klares Versprechen/eine Frage hat: `hook <name> "Titel mit *Akzent*"
--sub "Untertitel"`. Er ist kein Bullet und braucht keine Wort-Nummern; Regeln in `references/hervorhebungen.md`.

### 6. B-Roll aussuchen

Pixabays Suche sortiert schwach („coaching conversation“ liefert Kaffeetassen und Strände). Für jede B-Roll-Stelle:
`broll-search "<englischer Begriff>" --lang en --need <Sekunden>` und den Kontaktbogen **ansehen**. Wähle den Clip,
der zum gesprochenen Satz passt; bevorzugt Vergrößerung ≤ 1,25 (scharf im 9:16-Bild) oder hochkant, keine
KI-Clips, keine Personen, die man mit dem Sprecher verwechselt, keine Clips mit eingebrannten schwarzen
Balken (im Kontaktbogen oft nur als dünner Rand zu sehen – fallen im Kartenrahmen sofort auf). Bei einer
Farbpalette Clips wählen, deren Farben dazu passen (hell/pastell statt dunkel und gesättigt). Trage `"media": "pixabay-<id>"` ein, setze die
Liste neu (`--set`) und lade mit `broll <name>` herunter. Findet sich nichts Passendes, die Stelle lieber
streichen als ein unpassendes Bild zeigen.

### 7. Ton

Effekte (Whoosh bei B-Roll, Pop bei Bullets) bringt die Vorlage mit. Musik nur aus der Bibliothek
(`catalog music`), über die Medien-Suche im Board (nur CC0) oder als eigene Datei der Person mit Lizenzangabe.
Musik muss die Person selbst anhören – sag das, statt sie stillschweigend festzulegen.

### 8. Kontrolle vor dem Rendern

`check <name>` erzeugt in Sekunden Standbilder der fertigen Komposition an allen wichtigen Stellen
(`projects\<name>\check\uebersicht.jpg`, Einzelbilder daneben). **Ansehen** und prüfen:

- Untertitel lesbar (Kontrast zum Hintergrund), nicht über Augen/Mund, nicht abgeschnitten.
- Bullet-Karten verdecken das Gesicht nicht, Text passt in die Karte, Nummerierung stimmt.
- B-Roll passt inhaltlich zum Satz, ist scharf, Bildausschnitt sinnvoll.
- Rahmen, Filter und Hautton sehen natürlich aus; nichts liegt am oberen/unteren Rand, wo TikTok/Instagram
  ihre Bedienelemente zeigen (sicherer Bereich y 288–1248 von 1920).
- Mit Referenz: neben deren overview.jpg legen – stimmt der Gesamteindruck?

Was nicht passt, mit `design`/`highlights` korrigieren und erneut prüfen. Einzelne Zeitpunkte gezielt:
`check <name> --at 3.2,10.5`.

### 9. Board zeigen, dann rendern

Das Board starten (siehe `references/befehle.md`, „Design Board“), das Projekt wählen lassen und kurz sagen,
was dort lohnt: Musik anhören, Filter vergleichen, Wörter per Klick zurückholen. Rendern, wenn die Person
zustimmt – oder sofort, wenn sie „ohne Rückfragen“ wollte:

```
render <name> --quality standard
```

Ergebnis: `export\<name>.mp4` (1080×1920, 30 fps, Lautheit −14 LUFS). Danach Länge und ein, zwei Bilder des
Exports prüfen, bevor du es als fertig meldest.

## Neue HyperFrames-Bausteine aufnehmen

Wenn die Person einen Baustein nennt (oft als `npx hyperframes add <name>`), führe diesen Befehl **nicht** aus.
Er kann Nutzungsdaten senden und lädt Vorschauen von static.heygen.ai. Stattdessen:

1. `baustein holen <name>` lädt das Original nur von GitHub nach `assets\hyperframes\<name>\`. Lizenz ist
   Apache-2.0, also kostenlos und kommerziell nutzbar. Bei einer anderen Lizenz bricht der Befehl ab. Dateien,
   die außerhalb von GitHub liegen, werden übersprungen und genannt. `baustein katalog --suche <wort>` zeigt,
   was es gibt.
2. Das Original lesen. Es ist eine eigenständige Demo mit festem Beispieltext, im Querformat und mit Schriften
   und GSAP aus dem Netz. Es wird deshalb nicht eingefügt, sondern als Effekt nachgebaut:
   `pipeline\fx\<name>.json` und `<name>.js` nach `pipeline\fx\README.md`. Darin stehen die Schnittstelle und
   die Regeln (deterministisch, nichts aus dem Netz). Schriften nur aus `assets\fonts`; fehlt eine, eine freie
   ähnliche wählen und das sagen.
3. An einer Testkopie mit `check` vor und nach den Zeitpunkten prüfen, an denen der Effekt etwas tut. Dann die
   Kopie löschen. Im Board erscheint der Effekt nach einem Neustart unter Untertitel → Bewegung → Effekt.

Zurzeit gibt es Effekte nur für Untertitel (`kind: "caption"`). Für andere Arten (Übergänge, Overlays, Titel)
braucht `compose.py` zuerst eine neue Andockstelle. Das ist eine Änderung an der Pipeline: mit der Person
absprechen.

## Abschlussbericht

Kurz und auf Deutsch, ohne Fachjargon:
- Länge vorher → nachher und was herausgeschnitten wurde (Anzahl Versprecher, Pausen, korrigierte Wörter).
- Gewählter Look (Vorlage, Schrift, Filter, Rahmen) und – bei Referenz – was übernommen wurde und was nicht ging.
- Hervorhebungen: Anzahl Bullets, Schlüsselwörter, Zooms, B-Roll-Clips (mit Quelle Pixabay).
- Offene Punkte für die Person (z. B. Musik anhören) und der Pfad zum Export bzw. Link zum Board.
