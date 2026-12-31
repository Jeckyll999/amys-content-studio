  // Animation „Hashtag wird Pille“ (Vorlage: animationen/hashtag-pille). Tippen, harter Schnitt zur Pille, stehen.
  // Nur Deckkraft-Tweens (fromTo, immediateRender: false): stimmen beim Abspielen und bei jedem Sprung –
  // display/visibility per set() verträgt der HyperFrames-Abspieler nicht zuverlässig.
  ANIM["hashtag-pille"] = function (c) {
    var v = c.v, tl = c.tl, t0 = c.t0;
    // Ablauf aus der Pipeline (natürliches Tipp-Tempo, bei kurzer Länge steht die Pille kürzer)
    var ph = c.ph || { type0: 0.25, type1: 1.85, cut: 2.1 };
    var START = t0 + ph.type0, END = t0 + ph.type1, CUT = t0 + ph.cut;
    var ICONS = {
      herz: "M50 88C20 66 6 50 6 32 6 18 17 8 30 8c9 0 16 5 20 12 4-7 11-12 20-12 13 0 24 10 24 24 0 18-14 34-44 56z",
      stern: "M50 6l13 28 30 3-23 20 7 30-27-16-27 16 7-30L7 37l30-3z"
    };
    var text = String(v.text || ""), word = String(v.zeichen || "") + text;
    var hasIcon = ICONS[v.icon] !== undefined;
    // Pille bleibt im sicheren Bereich: höchstens ~680 px breit, Mitte bei x = 480 (rechts liegen TikToks Knöpfe)
    var emWidth = text.length * 0.52 + (hasIcon ? 1.06 : 0) + 1.3;
    var fs = Math.min(Number(v.schriftgroesse) || 112, Math.floor(680 / emWidth));
    if (c.mode === "full") c.layer.style.background = v.hintergrund;

    function on(target, t) {  // ab Zeit t sichtbar
      tl.fromTo(target, { opacity: 0 }, { opacity: 1, duration: 0.001, immediateRender: false }, t);
    }
    function off(target, t) {  // ab Zeit t unsichtbar
      tl.fromTo(target, { opacity: 1 }, { opacity: 0, duration: 0.001, immediateRender: false }, t);
    }
    function caretEl(cls) {
      var k = c.el("span", "hp-k " + cls);
      k.style.background = v.cursorfarbe;
      k.style.opacity = 0;
      return k;
    }

    // Phase 1: Tippen. Der ganze Text ist gesetzt (unsichtbar), die Zeichen erscheinen nacheinander –
    // der Cursor steht jeweils hinter dem letzten sichtbaren Zeichen.
    var slotA = c.el("div", "hp-slot");
    slotA.dataset.slot = "1";  // Board: Schieberegler verschieben alle Ebenen mit data-slot
    slotA.style.top = c.cy + "px";
    slotA.style.left = (c.x || 0) + "px";
    var typed = c.el("div", "hp-typed");
    typed.style.fontSize = fs + "px";
    typed.style.color = v.textfarbe;
    var first = null;
    var chars = Array.from(word).map(function (ch, i) {
      var box = c.el("span", "hp-ch");
      var t = c.el("span", "hp-t", ch);
      t.style.opacity = 0;
      box.appendChild(t);
      var k = caretEl("hp-after");
      box.appendChild(k);
      if (i === 0) { first = caretEl("hp-before"); box.appendChild(first); }
      typed.appendChild(box);
      return { t: t, k: k };
    });
    slotA.appendChild(typed);
    c.layer.appendChild(slotA);

    // Phase 2: Pille, gleiche Größe, gleiche Mitte
    var slotB = c.el("div", "hp-slot");
    slotB.dataset.slot = "1";
    slotB.style.top = c.cy + "px";
    slotB.style.left = (c.x || 0) + "px";
    slotB.style.opacity = 0;
    var pill = c.el("div", "hp-pill" + (hasIcon ? "" : " ohne-icon"));
    pill.style.fontSize = fs + "px";
    pill.style.background = v.pillenfarbe;
    pill.style.color = v.pillentext;
    if (hasIcon) {
      var NS = "http://www.w3.org/2000/svg";
      var svg = document.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", "0 0 100 100");
      svg.setAttribute("class", "hp-icon");
      var path = document.createElementNS(NS, "path");
      path.setAttribute("fill", "currentColor");
      path.setAttribute("d", ICONS[v.icon]);
      svg.appendChild(path);
      pill.appendChild(svg);
    }
    pill.appendChild(c.el("span", "hp-ptext", text));
    slotB.appendChild(pill);
    c.layer.appendChild(slotB);

    // menschlicher Tipp-Rhythmus mit fester Streuung (mulberry32, immer gleich)
    var seed = 7;
    function rnd() {
      seed |= 0; seed = seed + 0x6D2B79F5 | 0;
      var t = Math.imul(seed ^ seed >>> 15, 1 | seed);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    }
    // Zeitpunkte je Zeichen mit leichter Streuung, genau auf START … END verteilt
    var marks = [0], acc = 0;
    for (var i = 1; i < chars.length; i++) {
      acc += (word[i] === " " || word[i - 1] === " " ? 1.3 : 1) * (0.7 + rnd() * 0.6);
      marks.push(acc);
    }
    var times = marks.map(function (m) { return START + (acc ? m / acc : 0) * (END - START); });

    // Cursor vor dem ersten Zeichen vom Beginn an, dann wandert er mit
    if (first) {
      on(first, t0);
      off(first, times[0]);
    }
    chars.forEach(function (ch, i) {
      on(ch.t, times[i]);
      on(ch.k, times[i]);
      if (i + 1 < chars.length) off(ch.k, times[i + 1]);
    });
    // harter Schnitt, dann kleines Einrasten 1,03 → 1 in 3 Bildern, kein Federn
    off(slotA, CUT);
    on(slotB, CUT);
    tl.fromTo(pill, { scale: 1.03 }, { scale: 1, duration: 0.1, ease: "power2.out", immediateRender: false }, CUT);
  };
