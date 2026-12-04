// Gewichtswechsel – nachgebaut nach dem HyperFrames-Baustein "caption-weight-shift"
// (Apache License 2.0, © HeyGen / HyperFrames-Mitwirkende; Original: assets/hyperframes/caption-weight-shift/).
// Gruppe in zwei Zeilen (Zeichen möglichst gleich verteilt); erste Zeile fett, zweite dünn. Sobald das erste
// Wort der zweiten Zeile gesprochen wird, tauschen beide das Gewicht. Einblendung: klein -> normal.
FX.group = function (c) {
  var P = c.params, spans = c.spans, ws = c.g.words, n = spans.length;
  var split = 0;
  if (n >= 2) {
    var len = ws.map(function (w) { return w.t.length + 1; });
    var total = len.reduce(function (a, b) { return a + b; }, 0), acc = 0, best = Infinity;
    for (var s = 1; s < n; s++) {
      acc += len[s - 1];
      var diff = Math.abs(total - 2 * acc);
      if (diff < best) { best = diff; split = s; }
    }
  }
  var lineA = split ? spans.slice(0, split) : spans, lineB = split ? spans.slice(split) : [];
  if (split) {
    var br = document.createElement("span");
    br.className = "fx-br";
    c.grp.insertBefore(br, spans[split]);
  }
  lineA.forEach(function (s) { s.style.fontWeight = P.bold; });
  lineB.forEach(function (s) { s.style.fontWeight = P.light; });
  c.tl.fromTo(c.grp, { opacity: 0, scale: P.entry_scale },
              { opacity: 1, scale: 1, duration: P.entry, ease: "power3.out" }, c.g.start);
  if (split) {
    var t = ws[split].s;
    c.tl.fromTo(lineA, { fontWeight: P.bold }, { fontWeight: P.light, duration: P.transition, ease: "power2.out",
                                                  immediateRender: false }, t);
    c.tl.fromTo(lineB, { fontWeight: P.light }, { fontWeight: P.bold, duration: P.transition, ease: "power2.out",
                                                   immediateRender: false }, t);
  }
  return { entry: true };
};
