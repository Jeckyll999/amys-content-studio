# Animationen (Hervorhebungs-Typ `animation`)

Bearbeitbare Text-Animationen, die in der Komposition selbst gezeichnet werden. Text, Farben, Darstellung und
Länge sind je Stelle im Content Studio einstellbar (Reiter „Hervorhebungen“ → „+ Animation“). Vorschau und
Render sind gleich. Anders als B-Roll gibt es keinen fertigen Clip.

Eine Vorlage besteht aus zwei Dateien mit derselben ID:

- `<id>.json`:
  - `id`, `name` (deutsch, steht im Board), `description`, `license`, `source`
  - `font`: Schrift-ID aus `assets/manifest.json`. Sie steht im CSS als `"Anim-<id>"` bereit.
  - `duration`: Standardlänge in s. `min_duration`: kürzer wird sie nicht gezeigt.
  - `height`: Höhe des Motivs in px. Damit weicht „über dem Video“ dem Gesicht aus.
  - `sounds`: `[{"at": s, "group": <Effekt-Gruppe>, "max": s, "main": true}]`. Bei kürzerer Länge werden die Zeiten mitgestaucht. `main` ist der Höhepunkt, wenn im Ton-Bereich eine feste Gruppe gewählt ist.
  - `vars`: einstellbare Werte `{id, label, type: text|select|color|number, default, overlay?, options?, min?, max?}`. `overlay` ist die Vorgabe für die Darstellung über dem Video. `text` ist der Haupttext und steht im Eintrag selbst.
  - `css`
- `<id>.js`: definiert `ANIM["<id>"] = function (c) { … }`. Die Funktion wird einmal je Einblendung aufgerufen.

| Feld | Inhalt |
| --- | --- |
| `c.tl` | GSAP-Timeline der Komposition (Zeiten absolut in Sekunden) |
| `c.layer` | eigene Ebene der Einblendung (1080×1920). Ist zwischen `t0` und `t1` sichtbar. |
| `c.t0`, `c.t1` | Beginn und Ende |
| `c.v` | fertige Werte (Vorgaben + Eintrag) |
| `c.mode` | `full` (eigener Hintergrund, z. B. `c.layer.style.background`) oder `overlay` |
| `c.cy` | senkrechte Mitte des Motivs in px |
| `c.el(tag, cls, text)` | Element anlegen |
| `c.x` | waagrechte Verschiebung in px (Schieberegler im Board). Ebenen, die sich mitbewegen, bekommen `data-slot` und `style.left = c.x`. |

Es gelten dieselben Regeln wie bei `pipeline/fx`:
- Alles hängt nur von der Timeline-Zeit ab: kein `Math.random()` (fester Zufall mit Startwert geht), keine Timer.
- Startzustände als Inline-Style setzen, Tweens mit `immediateRender: false`. Ein- und Ausblenden nur per Deckkraft (`fromTo` opacity/autoAlpha); `display` oder `visibility` per `set()` verträgt der Abspieler nicht zuverlässig.
- Nichts aus dem Netz laden.

Die bearbeitbare Original-Komposition von `hashtag-pille` (für eigene HyperFrames-Renders) liegt in
`animationen/hashtag-pille`.
