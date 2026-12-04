// Parallax – nachgebaut nach dem HyperFrames-Baustein "caption-parallax-layers"
// (Apache License 2.0, © HeyGen / HyperFrames-Mitwirkende; Original: assets/hyperframes/caption-parallax-layers/).
// Vorne: Wörter erscheinen beim Sprechen. Schlüsselwörter erscheinen statt vorne als riesiges rotes, senkrecht
// gestrecktes Wort. Mit freigestellter Person (c.cutout, c.g.bg = Hintergrund-Anteil je Zeile) steht es groß
// HINTER der Person, auf der Höhe mit dem meisten freien Hintergrund. Ist dort zu wenig frei (Person füllt das
// Bild) oder fehlt die Freistellung, steht es kleiner vor der Person, unter dem Kinn – das Gesicht bleibt frei.
// Größe aus der Wortlänge berechnet (kein Messen -> jedes Bild gleich).
FX.group = function (c) {
  var P = c.params, ws = c.g.words, layer = c.behind || c.layer;
  var capY = parseFloat(c.grp.parentNode.style.top) || 1200;
  var bottom = capY - c.g.size * 0.75;  // Unterkante des roten Worts: knapp über den Untertiteln
  c.tl.set(c.grp, { opacity: 1 }, c.g.start);
  var used = false;  // nur das erste Schlüsselwort einer Gruppe kommt groß nach hinten, weitere bleiben im Satz
  c.spans.forEach(function (span, k) {
    var w = ws[k];
    if (!w.k || used) {
      span.style.opacity = 0;
      c.tl.set(span, { opacity: 1 }, w.s);
      return;
    }
    used = true;
    span.style.display = "none";
    // Hinter der Person nur, wenn dort genug Hintergrund frei ist – sonst vor der Person, unter dem Gesicht
    var behind = !!c.cutout && !!c.g.bg && !c.covered(w.s);
    var size = Math.min(behind ? P.max_size_behind : P.max_size, P.width / (Math.max(w.t.length, 3) * P.char_w));
    var h = size * 0.9 * P.stretch, top = 0;
    if (behind) {
      var rows = c.g.bg, rowH = 1920 / rows.length, best = -1;
      for (var y = P.min_top; y + h <= bottom; y += 20) {  // Höhe mit dem meisten freien Hintergrund
        var a = Math.floor(y / rowH), b = Math.min(rows.length, Math.ceil((y + h) / rowH)), sum = 0;
        for (var r = a; r < b; r++) sum += rows[r];
        var vis = sum / Math.max(b - a, 1);
        if (vis > best + 0.02) { best = vis; top = y; }
      }
      if (best < P.min_visible) behind = false;
    }
    if (!behind) {
      size = Math.min(P.max_size, P.width / (Math.max(w.t.length, 3) * P.char_w));
      h = size * 0.9 * P.stretch;
      var minTop = Math.max(P.min_top, c.g.chin ? c.g.chin + P.chin_gap : 0);
      var room = bottom - minTop;
      if (room < h) { size *= Math.max(room, P.min_height) / h; h = size * 0.9 * P.stretch; }
      top = bottom - h;
    }
    var box = document.createElement("div");
    box.className = "fx-behind";
    box.style.top = Math.round(top) + "px";
    var t = document.createElement("span");
    t.textContent = w.t;
    t.style.fontSize = Math.round(size) + "px";
    t.style.color = P.color;
    t.style.webkitTextStroke = Math.max(2, Math.round(size / 44)) + "px " + P.color;
    t.style.textShadow = "2px 4px 4px " + P.shade;
    // wie im Original auf volle Breite ziehen (Breite geschätzt, nicht gemessen -> jedes Bild gleich)
    var sx = Math.max(0.6, Math.min(P.max_stretch_x, P.width / (size * P.char_w * Math.max(w.t.length, 1))));
    t.style.transform = "scaleX(" + sx.toFixed(3) + ") scaleY(" + P.stretch + ")";
    box.appendChild(t);
    layer.appendChild(box);
    c.tl.fromTo(box, { opacity: 0 }, { opacity: 1, duration: P.entry, ease: "power2.out", immediateRender: false }, w.s);
    c.tl.set(box, { opacity: 0 }, c.g.end);
    if (behind) {  // Person darüberlegen, solange das Wort steht
      c.tl.set(c.cutout, { autoAlpha: 1 }, w.s);
      c.tl.set(c.cutout, { autoAlpha: 0 }, c.g.end);
    }
  });
  return { entry: true };
};
