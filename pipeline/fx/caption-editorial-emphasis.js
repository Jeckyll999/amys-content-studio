// Editorial – nachgebaut nach dem HyperFrames-Baustein "caption-editorial-emphasis"
// (Apache License 2.0, © HeyGen / HyperFrames-Mitwirkende; Original: assets/hyperframes/caption-editorial-emphasis/).
// Normale Wörter erscheinen beim Sprechen (leicht vergrößert -> normal, Drehpunkt unten links).
// Schlüsselwörter (aus den Hervorhebungen) stehen in eigener Zeile und gleiten von links herein.
FX.group = function (c) {
  var P = c.params, ws = c.g.words, spans = c.spans, n = spans.length;
  c.tl.set(c.grp, { opacity: 1 }, c.g.start);
  spans.forEach(function (span, k) {
    var w = ws[k];
    span.style.opacity = 0;
    if (w.k && n > 1) {
      if (k > 0) c.grp.insertBefore(Object.assign(document.createElement("span"), { className: "fx-br" }), span);
      if (k < n - 1) c.grp.insertBefore(Object.assign(document.createElement("span"), { className: "fx-br" }), spans[k + 1]);
    }
    if (w.k) {
      c.tl.fromTo(span, { opacity: 0, x: -P.slide_from }, { opacity: 1, x: 0, duration: P.slide, ease: "power2.out",
                                                           immediateRender: false }, w.s);
    } else {
      span.style.transformOrigin = "0% 100%";
      c.tl.fromTo(span, { opacity: 0, scale: P.word_scale }, { opacity: 1, scale: 1, duration: P.entry,
                                                               ease: "power2.out", immediateRender: false }, w.s);
    }
  });
  return { entry: true };
};
