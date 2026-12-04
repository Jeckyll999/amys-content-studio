# Effekte aus HyperFrames-Bausteinen

Jeder Effekt besteht aus zwei Dateien mit derselben ID (am besten der Registry-Name):

- `<id>.json`:
  - `id`, `kind` (zurzeit `caption`), `name` (deutsch, steht im Board), `description`
  - `source`: der Registry-Name des Originals
  - `license`
  - `params`: werden ans Skript gereicht
  - `css`: optional, wird in die Komposition eingefügt
  - `preset`: `{"font": <Schrift-ID>, "caption": {...}, "emphasis": {...}}`. Dieser Look wird übernommen, wenn man den Effekt auswählt (auch andere Bereiche als `caption`).
  - `needs`: optional `["cutout"]`, wenn der Effekt die freigestellte Person braucht (`python -m pipeline freistellen NAME`, im Board ein Knopf unter dem Effekt).
- `<id>.js`: definiert `FX.group = function (c) { … }`. Die Funktion wird für jede Untertitel-Gruppe aufgerufen, nachdem deren Wörter angelegt sind.

Was in `c` steht:

| Feld | Inhalt |
| --- | --- |
| `c.tl` | die GSAP-Timeline der Komposition |
| `c.grp` | das Gruppen-Element (`.cap-group`, flex-wrap) |
| `c.spans` | die Wort-Elemente (`.cap-word`, darin `.txt`, `.hl` = Farbe beim Sprechen, ggf. `.bg`) |
| `c.g` | `{start, end, words: [{t, s, e, k}], size, solo, chin}`: Zeiten in Sekunden, `k` = Schlüsselwort, `chin` = Kinnhöhe in px zu Beginn (fehlt ohne Gesicht) |
| `c.gi`, `c.layer` | Nummer der Gruppe, Ebene aller Untertitel (für zusätzliche Elemente) |
| `c.params` | `params` aus der JSON-Datei |
| `c.behind` | Ebene unter der freigestellten Person (z-index 8; Untertitel liegen bei 10) |
| `c.cutout` | die Personen-Ebene (z-index 9) oder `null`. Ist standardmäßig aus; der Effekt blendet sie mit `autoAlpha` ein und aus, nur solange er sie braucht (nie `visibility` allein – HyperFrames-Regel) |
| `c.covered(t)` | `true`, wenn zur Zeit `t` eine Vollbild-B-Roll die Person verdeckt |
| `c.g.bg` | nur mit Freistellung und `needs: ["cutout"]`: Anteil Hintergrund je Zeile (48 Zeilen über 1920 px, Bereich x 60–1020) beim ersten Schlüsselwort der Gruppe |
| `c.C`, `c.E` | Untertitel- und Schlüsselwort-Einstellungen |

Rückgabe: `{entry: true}`, wenn der Effekt die Einblendung der Gruppe selbst übernimmt. Dann entfällt die Standard-Einblendung (pop/fade/reveal). Das Hervorheben des gesprochenen Worts und das Ausblenden am Ende laufen weiter wie gewohnt.

Regeln von HyperFrames, die auch hier gelten:
- Alles hängt nur von der Timeline-Zeit ab: keine Timer, kein `Math.random()`, kein `Date.now()`.
- Anfangszustände setzt der Effekt beim Aufbau (inline-Styles) oder mit `fromTo` und `immediateRender: false`. So stimmt jedes Einzelbild, auch beim Springen.
- Nichts aus dem Netz laden. Schriften kommen aus `assets/fonts`, GSAP ist schon da.
