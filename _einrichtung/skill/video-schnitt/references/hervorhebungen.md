# Hervorhebungen: was, wo, wie oft

Ein Talking-Head-Reel lebt davon, dass sich alle paar Sekunden etwas tut, ohne dass es zappelig wird. Die
Hervorhebungen setzen Akzente auf das, was gesagt wird – sie sollen den Inhalt tragen, nicht übertönen. Darum
entscheidest du sie nach Bedeutung, nicht nach Schlagwörtern.

## Die vier Typen

| Typ | Wirkung im Bild | Gut für |
| --- | --- | --- |
| `keyword` | Wort in den Untertiteln farbig/größer (Vorlage, Bereich `emphasis`) | Zahlen, Beträge, Verneinungen („nie“), das Schlüsselwort eines Satzes |
| `zoom` | `punch`: schneller Sprung näher ans Gesicht · `push`: langsames Heranfahren | Pointen, starke Behauptungen (`punch`); ruhige, persönliche Sätze (`push`) |
| `bullet` | Textkarte (Stil aus der Vorlage), bleibt 2,5–6 s stehen | Aufzählungen, Kernaussagen zum Mitnehmen, Hook-Titel |
| `broll` | Zwischenschnitt mit Stock-Video (Vollbild oder Bild-im-Bild) | Konkretes, das man zeigen kann: Orte, Tätigkeiten, Gegenstände |
| `animation` | Bearbeitbare Text-Animation aus `pipeline/anim` (z. B. `hashtag-pille`: Hashtag wird getippt und rastet als Pille ein), Vollbild oder über dem Video | Ein Schlagwort, Motto oder Hashtag zum Mitnehmen; höchstens 1–2 pro Video |

## Tempo

**Mit Referenz:** Werte aus `ref show <id>` → `Tempo` umrechnen auf die Länge deines Schnitts:
`zooms_per_min` → Zooms, `broll_per_min` → B-Roll, `cards_per_min` → Bullets. Hat die Vorlage
Jumpcut-Zooms (`zoom.jumpcut`), wechseln die Schnitte ohnehin die Bildgröße – dann nur noch die Pointen extra
zoomen. Die Referenz ist ein Richtwert: Hat dein Video weniger zeigbare Inhalte, weniger B-Roll setzen, statt
unpassende Bilder zu erzwingen.

**Ohne Referenz** (Richtwerte für 30–90 s):
- Schlüsselwörter: 6–12 pro Minute, höchstens eins pro Untertitel-Einblendung.
- Zooms: 4–8 pro Minute; zwischen zwei Zooms mindestens ~3 s; `punch` und `push` abwechseln.
- B-Roll: 2–5 pro Minute, je 1,5–4 s gesprochener Text.
- Bullets: bei Aufzählungen eine Karte pro Punkt; sonst 0–2 Kernaussagen pro Minute.

Lieber etwas zu wenig als zu viel: Ein Reel, in dem jede Sekunde blinkt, wirkt billig und ermüdet.

## Platzierung

- `from`/`to` sind Wort-Indizes. Die Einblendung beginnt beim ersten Wort; wähle den Bereich, in dem der Gedanke
  ausgesprochen wird (bei Bullets den ganzen Satzteil, bei Keywords nur das Wort, bei Zooms 1–4 s rund um die
  Pointe, bei B-Roll die Worte, die das Bild beschreiben).
- Die ersten 2–3 Sekunden gehören dem Gesicht und dem Hook: keine B-Roll und keine Bullets, solange der
  Hook-Titel steht (die Ausgabe von `highlights` warnt).
- Bullets und B-Roll nicht überlappen lassen (Text über bewegtem Fremdbild ist schwer lesbar); die Ausgabe von
  `highlights` warnt davor.
- Keine B-Roll über persönliche, emotionale Sätze („mir ging es damals richtig schlecht“) – da zählt das Gesicht.
- Kein Zoom gleichzeitig mit einer B-Roll (man sieht ihn nicht) und nicht zwei Zooms direkt hintereinander.
- Nur Wörter verwenden, die nach dem Schnitt noch da sind (`review` zeigt ⟦…⟧ für herausgeschnittene).

## Hook-Titel am Anfang

Großer Titel ab Sekunde 0, darunter optional ein kleinerer Untertitel. Gesetzt mit
`hook <name> "Titel" --sub "Untertitel" [--dauer 3|auto]` (oder `"hook"` in der `--set`-Datei, siehe
`befehle.md`). Ohne Dauer steht er bis zum Ende des ersten Satzes (Vorgabe 2–4,5 s, Bereich `hook`).

- **Titel**: das Versprechen oder die Spannung des Videos, nicht der erste Satz abgeschrieben. Höchstens ~40
  Zeichen (über 55 warnt die Ausgabe), Zahlen als Ziffern, kein Punkt am Ende. Fragen und Zahlen ziehen:
  „3 Fehler, die dich Reichweite kosten“, „Mein 2. Auftrag als Pinterest-Managerin“.
- **Akzent**: ein, höchstens zwei Wörter in `*Sternchen*` bekommen die Akzentfarbe – das Wort, um das es geht.
  `|` erzwingt einen Umbruch (auch ohne Leerzeichen, „als|Pinterest“), sonst bricht die Pipeline ausgewogen um.
- **Untertitel**: ergänzt den Titel (Wendung, Nutzen, „und warum …“), höchstens ~70 Zeichen; weglassen, wenn
  der Titel allein trägt.
- Wiederholt der erste gesprochene Satz den Titel wörtlich, ist das gewollt (man liest und hört dasselbe); die
  Untertitel weichen aus, wenn der Hook an ihrer Stelle sitzt.
- In `check` ist das erste Bild „Hook“: lesbar, nicht über Augen/Mund, Akzent hebt sich ab?

## Texte für Bullets

- Liegt das Gesicht hoch im Bild (Selfie, Nahaufnahme), weicht die Karte an die Stelle der Untertitel aus und
  die Untertitel sind solange aus. Dann muss die Karte den **Kern** des Gesagten tragen (z. B. „Zweiter Auftrag
  als Pinterest-Managerin“ statt nur „Zweiter Auftrag“) – sonst fehlt genau die Information. In `check` sieht man,
  wo die Karte sitzt.
- Die Karte räumt automatisch vor dem nächsten Zoom ab, B-Roll endet vor dem nächsten Zoom bzw. der nächsten
  Karte. Setze Zooms deshalb bewusst auf die Pointe direkt nach einer Karte/B-Roll – dann bekommt sie das Bild.
- Sprache des Videos, höchstens ~40 Zeichen, keine Satzzeichen am Ende, Zahlen als Ziffern.
- Verdichtet statt abgeschrieben: „Ich würde dir echt empfehlen, morgens als Erstes …“ → „Morgens zuerst das
  Wichtigste“.
- In einer Aufzählung gleich gebaut (alle Substantive oder alle Imperative) und durchnummeriert (`number` 1, 2, 3);
  die Nummer folgt der gesprochenen Aufzählung, nicht der Reihenfolge in der Datei.
- Eigennamen und Fachwörter so schreiben, wie sie richtig heißen (auch wenn das Transkript sie falsch erkannt
  hat – das korrigierst du ohnehin mit `review --fix`).

## B-Roll-Suchbegriffe

- Englisch (`"lang": "en"`) liefert bei Pixabay deutlich mehr Treffer.
- Konkret und sichtbar, 2–3 Wörter: „hands typing laptop“, „city street night“, „coffee pouring cup“. Abstrakte
  Begriffe („success“, „motivation“, „growth“) liefern Klischees – übersetze sie in eine Szene („person running
  sunrise“).
- Nach `broll-search` immer den Kontaktbogen ansehen und den Clip bewusst wählen (siehe SKILL.md, Schritt 6).
- `mode`: `full` (Standard, deckt den Sprecher ab) für kurze Einschübe; `card` (Bild-im-Bild oben, Sprecher bleibt
  sichtbar) für längere Erklärungen, bei denen das Gesicht wichtig bleibt.

## Animationen

- Vorlagen: `pipeline/anim/<id>.json` (Name, Dauer, einstellbare Werte). Zurzeit `hashtag-pille`
  (4,2 s: tippen bis 1,85 s, Schnitt zur Pille bei 2,1 s, dann stehen).
- Eintrag: `{"type": "animation", "from": 50, "to": 52, "template": "hashtag-pille", "text": "endlich frei",
  "mode": "full"}`. `text` kurz halten (bis ~20 Zeichen, ohne `#` – das Zeichen setzt die Vorlage), Sprache des
  Videos. `mode`: `full` (eigener Hintergrund, deckt die Person ab, Untertitel pausieren) oder `overlay`
  (über dem Video, weicht dem Gesicht aus). Optional `length` in Sekunden und `vars` (z. B.
  `{"icon": "stern", "pillenfarbe": "#ffe3ee"}`) – Farben passend zum Look wählen.
  `x`/`y`: Verschiebung in px gegenüber der automatischen Lage (negativ = links/höher), z. B. `"y": -200`.
- Wie eine Vollbild-B-Roll behandeln: nicht im Hook, nicht über einer B-Roll oder Karte (die Ausgabe warnt), kein
  Zoom gleichzeitig. Ton: Vorgabe „auto“ (Tippen + Pop), im Bereich `sound` als `sfx_animation` änderbar.

## Beispiel

Transkript-Ausschnitt (nach `review`):

```
  12.40s  [41]Es [42]gibt [43]drei [44]Fehler, [45]die [46]fast [47]jeder [48]macht.
  14.90s  [49]Erstens: [50]Du [51]postest [52]ohne [53]Hook.
  17.10s  [54]Zweitens: [55]Du [56]filmst [57]im [58]Querformat.
  19.30s  [59]Und [60]drittens: [61]Du [62]gibst [63]nach [64]einer [65]Woche [66]auf.
  22.00s  [67]Ich [68]saß [69]selbst [70]monatelang [71]am [72]Schreibtisch [73]und [74]hab [75]nichts [76]verdient.
```

```json
{"items": [
  {"type": "keyword", "from": 43, "to": 43},
  {"type": "zoom",    "from": 43, "to": 48, "mode": "punch"},
  {"type": "bullet",  "from": 49, "to": 53, "text": "Posten ohne Hook", "number": 1},
  {"type": "bullet",  "from": 54, "to": 58, "text": "Filmen im Querformat", "number": 2},
  {"type": "bullet",  "from": 59, "to": 66, "text": "Nach einer Woche aufgeben", "number": 3},
  {"type": "broll",   "from": 67, "to": 72, "query": "man desk frustrated laptop", "lang": "en",
   "media": "pixabay-123456", "mode": "full"},
  {"type": "keyword", "from": 75, "to": 76}
]}
```

Warum so: Die Zahl „drei“ kündigt die Liste an (Keyword + Punch-Zoom), jeder Fehler bekommt eine nummerierte
Karte, die Rückblende „am Schreibtisch“ ist zeigbar (B-Roll), die Pointe „nichts verdient“ wird eingefärbt.
Kein Zoom auf den Bullets – die Karten sind schon der Akzent.
