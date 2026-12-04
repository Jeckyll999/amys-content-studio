# Gestaltung: Bereiche, Werte, Referenz verfeinern

Ändern mit `design <name> --set <bereich>.<wert>=<x>` (mehrfach möglich), zurücksetzen mit `--reset <bereich>`,
Vorlage wechseln mit `--style <id>` (setzt alle Anpassungen außer Ton und Filter zurück), Schrift mit
`--font <id>` (`catalog fonts`; `none` = Schrift der Vorlage). Gespeichert werden nur die Abweichungen von der
Vorlage in `edit.json → design`; das Board zeigt dieselben Werte als Regler.

Schriften (41, alle OFL/Apache, mit Umlauten) sind in `catalog fonts` nach Charakter gruppiert: klar & modern,
kräftig & schmal, Serifen & elegant, Handschrift & Comic, Schreibschrift. Gewichte und Kursive sind eigene IDs
(`poppins-black`, `poppins-semibold-italic`, `jost-italic` …); bei variablen Schriften gilt das Gewicht aus dem
Katalog. Schreibschriften (Allura, Great Vibes …) nur für kurze Schlüsselwörter oder Hooks
(`emphasis.font`), nie für Untertitel – lange Zeilen sind darin kaum lesbar. `italiana` hat kein €-Zeichen.

## Inhalt
1. Bereiche und Werte
2. Typische Korrekturen
3. Referenz verfeinern

## 1. Bereiche und Werte

Farben als `#RRGGBB`. Positionen sind Anteile des 1080×1920-Bildes (y 0 = oben, 1 = unten).

**caption** – Untertitel
- `size` 36–180 px · `max_words` 1–6 pro Einblendung · `uppercase` · `strip_punct` (Satzzeichen weg)
- `letter_spacing` −0,02–0,12 em · `word_gap` 0–0,6 em · `line_height`
- `color`, `active_color` (gesprochenes Wort), `active_bg` (Kasten hinter dem gesprochenen Wort oder `null`),
  `inactive_opacity` 0,2–1 (noch nicht gesprochene Wörter gedimmt)
- `stroke_width` 0–18 px, `stroke_color`, `shadow` (CSS-Schatten)
- `animation` `pop` | `fade` | `reveal` (Wörter erscheinen beim Sprechen) · `active_scale` 1–1,25
- `effect` Effekt aus einem HyperFrames-Baustein (`baustein liste`) oder `null`. Er übernimmt die Einblendung,
  und beim Setzen kommen Schrift und Look des Bausteins mit; danach lässt sich alles einzeln ändern.
  `caption-weight-shift` (Gewichtswechsel) setzt zwei Zeilen, die gesprochene fett und die andere dünn. Dazu
  kommen Montserrat, gemischte Schreibung und bis zu 4 Wörter pro Einblendung. Das Original schreibt alles
  klein; das ist hier bewusst aus, weil es im Deutschen schlecht lesbar ist.
  `caption-editorial-emphasis` (Editorial) zeigt Inter, Wörter erscheinen beim Sprechen; Schlüsselwörter
  kommen riesig in Playfair kursiv, in eigener Zeile von links. Setzt auch `emphasis` (Schrift, scale 1.9).
  `caption-parallax-layers` (Parallax) zeigt Instrument Serif; das erste Schlüsselwort einer Einblendung erscheint
  statt im Satz riesig, rot und auf volle Breite gestreckt. Ist die Person freigestellt (`freistellen NAME`), steht
  es hinter ihr, auf der Höhe mit dem meisten freien Hintergrund (meist hinter dem Kopf). Füllt die Person das Bild
  (enge Selfies) oder fehlt die Freistellung, steht es kleiner vor ihr, unter dem Kinn.
  Beide leben von Schlüsselwörtern: ohne `keyword`-Einträge in highlights.json sieht man nur die Grundschrift.
  Ein Effekt-Preset darf neben `caption` auch andere Bereiche setzen (z. B. `emphasis`).
- `y` 0,3–0,66 · `x` 0,3–0,7 (0,5 = mittig) · `max_width` 0,5–0,92 · `strict_safe_zone` · `max_gap`

**emphasis** – Schlüsselwörter
- `enabled` · `mode` `inline` (im Satz) | `solo` (eigene große Einblendung) · `color` · `bg` (Kasten oder `null`)
- `scale`, `solo_scale` · `font` (andere Schrift-ID oder `null`) · `animation` `pop` | `none`

**bullet** – Textkarten
- `enabled` · `look` `box` (Karte) | `marker` (Textmarker) | `plain` (freier Text mit Schatten)
- `position` `auto` (oben, weicht dem Gesicht aus) | `top` | `center` (an Stelle der Untertitel)
- `font`, `size`, `uppercase`, `color`, `bg`, `accent` (Nummernkreis), `accent_text`, `number` (Nummern zeigen)
- `y`, `max_width`, `min_hold`, `max_hold`, `linger` (Sekunden), `hide_captions`, `animation` `slide` | `pop` | `fade`

**hook** – Hook-Titel am Anfang (Text in highlights.json, siehe `befehle.md`)
- `enabled` · `look` `plain` (freier Text mit Schatten) | `box` (auf einer Fläche) | `lines` (jede Zeile hinterlegt)
- `position` `auto` (oben, weicht dem Gesicht aus) | `top` | `center` (an Stelle der Untertitel) · `y`, `max_width`
- `font`, `size` (Titel, px), `uppercase`, `color`, `bg` (Fläche), `accent` (Farbe der `*Wörter*`; `null` =
  aus der Vorlage) · `sub_font`, `sub_size`, `sub_color`
- `animation` `pop` | `slide` | `fade` | `words` (Wort für Wort) | `none` · `min_hold`, `max_hold` (Dauer ohne
  feste Angabe) · `hide_captions`

**zoom** – `enabled` · `strength` (Punch, z. B. 1,18) · `push_strength` · `speed` (s) ·
`jumpcut` (jedes zweite Segment leicht näher – gegen sichtbare Sprünge bei Schnitten im Satz) · `jumpcut_strength`

**broll** – `enabled` · `mode` `full` | `card` · `entry` `zoom` | `cut` | `fade` · `min_len`, `max_len` (s) ·
`card_position` `auto` (oben, weicht sonst unter das Kinn aus) | `top` | `bottom` (unter dem Gesicht) · `card_y` (Höhe bei oben), `card_width`

**frame** – Video als abgerundete Karte · `enabled` · `width` (Anteil, z. B. 0,89) · `height` (z. B. 0,62) ·
`y` (Mitte der Karte) · `radius` (px) · `bg` (Hintergrundfarbe) · `bg_image` (ID eines Hintergrundbilds aus der
Bibliothek oder `null`; liegt hinter der Karte, füllt das ganze 9:16-Bild). Der Ausschnitt folgt dem Gesicht und lässt
Kopffreiheit; Vollbild-B-Roll erscheint in der Karte, Bullets sitzen in der Karte.

**sound** – `enabled` · `sfx_level` (dB zur Stimme, Standard −4) · `sfx_broll`, `sfx_bullet`, `sfx_zoom`,
`sfx_keyword`, `sfx_hook` (Effekt-Gruppe aus `catalog sounds` oder `none`) · `music` (ID aus `catalog music` oder `null`) ·
`music_level` (dB zur Stimme, Standard −18) · `music_fade_out` (s). Bleibt beim Vorlagenwechsel erhalten.

**grade** – Filter · `look` (`catalog looks`) · `intensity` 0–1 (`null` = Empfehlung des Looks) ·
`exposure`, `contrast`, `temperature`, `tint`, `saturation` −1–1 · `vignette`, `grain` 0–1 · `broll` (Look
auch auf B-Roll) · `lut`, `lut_intensity` (eigene LUT aus der Bibliothek) · `auto` (setzt `--auto-grade`).
Bleibt beim Vorlagenwechsel erhalten.

## 2. Typische Korrekturen

| Beobachtung im Kontrollbild | Korrektur |
| --- | --- |
| Untertitel über dem Mund/Kinn | `caption.y` größer = tiefer ins Bild, unter das Kinn (höchstens 0,66 wegen der Bedienleisten) |
| Untertitel schlecht lesbar auf hellem Hintergrund | `caption.stroke_width=6` oder `caption.shadow` kräftiger oder `caption.active_bg` |
| Zu viele Zeilen / Untertitel springen | `caption.max_words` kleiner, `caption.size` kleiner |
| Bullet verdeckt die Augen | `bullet.position=auto` (Standard) oder `bullet.position=center` |
| Bullet-Text zu klein (Schrift schrumpft bei langem Text) | Text kürzen statt `bullet.size` erhöhen |
| Hauttöne zu rot/orange nach Filter | `grade.intensity` senken oder `grade.saturation=-0.1` |
| Dunkles, flaues Material | `--auto-grade`, ggf. Look `night-lift` oder `soft-boost` |
| Sichtbare Sprünge bei Schnitten mitten im Satz | `zoom.jumpcut=true` |
| B-Roll unscharf | anderen Clip mit kleinerer Vergrößerung wählen oder `highlights … mode: card` |
| Hook verdeckt Mund oder Augen (enges Selfie, besonders im Kartenrahmen) | `hook.position=top`, `hook.y≈0,15`, `hook.size` ~70, `hook.sub_size` ~36 – er sitzt dann über den Augen auf Stirn/Haar |
| Schreibschrift-Schlüsselwort (`emphasis.font` greatvibes, allura …) auf heller B-Roll oder auf der farbigen Pille unlesbar | `emphasis.bg` setzen (helles Kästchen) und `emphasis.color` dunkel (z. B. Beerenrosa `#9B2D5E`) – lesbar auf Gesicht, Strand und Pille |
| Weiße Untertitel auf heller B-Roll (weißer Hintergrund, Sand) schwach | `caption.shadow` zweistufig: `0 2px 4px rgba(…,0.55), 0 4px 18px rgba(…,0.6)` |

## Cinematic Effects (`cinema`)

Eigene Kategorie, unabhängig von Filtern/Farbkorrektur (`grade`), die unverändert darüber liegen. Jeder Effekt:
`cinema.<id>=true|false` und `cinema.<id>_amount=0..1` (Board: Reiter „Cinematic“, 0–100 %). Reihenfolge der
Verarbeitung wie in der Tabelle.

| id | Name | wirkt nur … |
| --- | --- | --- |
| `denoise` | Noise Reduction | zeitlich + räumlich (ffmpeg hqdn3d), Kanten bleiben |
| `skin` | Skin Smoothing | auf Haut am Gesicht/Hals (Farbe an den Wangen gemessen), Augen, Brauen, Mund ausgespart, Poren bleiben |
| `bg_blur` | Background Blur | hinter der freigestellten Person (U²-Net, lokal) |
| `sharpen` | Selective Sharpening | an echten Details – nicht auf Haut, Rauschen oder unscharfem Hintergrund |
| `diffusion` | Soft Diffusion | in den Lichtern, als Schimmer über dem scharfen Bild |
| `bloom` | Bloom | an sehr hellen Stellen |
| `halation` | Halation | rötlicher Saum um helle Kanten |

Technik: `pipeline/cinema.py` (PyTorch, Grafikkarte). Dieselbe Verarbeitung liefert das Standbild im Board
(sofort) und das bearbeitete Basisvideo `projects/<name>/cinema/base-<signatur>.mp4`, das Vorschau beim
Abspielen und Render verwenden (`compose` rechnet es bei Bedarf, ~1–3× Videolänge; im Board im Hintergrund).
Nicht auf B-Roll, Hintergrundbild und die freigestellte Person-Ebene der Untertitel-Effekte „hinter der Person“
(die zeigt die Person ohne Effekte – mit solchen Effekten Skin Smoothing nur schwach einsetzen).

| Beobachtung | Korrektur |
| --- | --- |
| Haut wirkt wachsartig / Plastik | `cinema.skin_amount` ≤ 0,45 |
| Hintergrund-Unschärfe frisst Haarsträhnen oder Hände | `cinema.bg_blur_amount` senken (Maske ist weich) |
| Bild wirkt milchig/flau | `cinema.diffusion_amount` senken, ggf. `grade.contrast` leicht anheben |
| Rote Säume an Haaren/Kanten zu stark | `cinema.halation_amount` ≤ 0,3 |

## Vorlage „Rosa & Beige (girly)“ (`rosa-beige`)

Für feminine, pastellige Looks (Wunsch „girly“, Rosa/Beige/Weiß). Video als abgerundete Karte auf zartem Rosa
(`frame.bg #F6DCE3`), Poppins SemiBold weiß mit rosa Pille (`#EE8FB3`) auf dem gesprochenen Wort,
Schlüsselwörter in Great Vibes Beerenrosa auf Creme-Kästchen, Bullets und Hook in Playfair kursiv auf
Beige/Creme, Hook oben über den Augen. Dazu passt Filter `skin-soft` mit leicht wärmerer, rosiger Tönung
(`temperature` ~0,08, `tint` ~0,1, `exposure` ~0,08, `contrast` ~−0,06) und helle B-Roll.

## 3. Referenz verfeinern

Die Analyse (`ref analyze`) misst automatisch und liegt meist nah dran, aber sie hat blinde Flecken. Deshalb
siehst du dir `overview.jpg` und `captions.jpg` selbst an und vergleichst sie mit der Zusammenfassung:

- **Schrift**: Die Analyse wählt die ähnlichste Schrift der Bibliothek (ohne Schreibschriften). Passt
  der Charakter nicht (z. B. Serifen vs. ohne, schmal vs. breit), eine andere aus `catalog fonts` wählen. Eine
  neue Schrift nur nach Rückfrage hinzufügen und nur mit freier Lizenz (OFL/Apache) – Eintrag in
  `assets/manifest.json` mit Lizenz, wie `tools/fetch_fonts.py` es macht.
- **Hervorhebungsfarbe**: Kurz eingeblendete farbige Wörter sieht die Analyse oft nicht (zu wenige
  Stichproben). Siehst du sie in den Bildern: `emphasis.color` setzen.
- **Hook-Titel**: wird nicht automatisch erkannt. Hat die Referenz einen, mit `hook` nachbauen und den Stil über
  `hook.look`, `hook.bg`, `hook.color`, `hook.accent`, `hook.font` angleichen.
- **Sticker, Emojis, Fotos**: werden nicht nachgebaut.
- **Position**: Höhe und Seite der Untertitel stammen aus der Referenz, gemessen an deren Bildausschnitt. Sitzt
  dein Gesicht größer oder tiefer im Bild, landen die Untertitel leicht auf Mund oder Kinn – in `check` prüfen
  und `caption.y` (bzw. `caption.x`) nachziehen. Ein dunkles Oberteil unter dem Kinn ist oft der lesbarste Platz.
- **Farblook**: `ref apply` gleicht vorsichtig an (Hautton, Schatten, Schwarzwert, nicht die Raumhelligkeit).
  Wirkt es danach flau oder zu bunt, lieber `grade.intensity` senken als nachschärfen.
- **Tempo**: Wird nicht über die Vorlage übertragen, sondern über deine Hervorhebungen
  (`references/hervorhebungen.md`) und `cut --max-gap`.

Zum Schluss `check <name>` und das Übersichtsblatt neben `overview.jpg` der Referenz betrachten: Stimmt der
Gesamteindruck (Ruhe vs. Energie, Textmenge, Farbstimmung)? Was bewusst anders bleibt (weil es zur Person oder
zum Material passt), im Abschlussbericht erwähnen.
