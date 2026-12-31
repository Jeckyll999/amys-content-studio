"use strict";
/* Bilderstreifen: Schnitt nach Zeit, für beide Ansichten. Zeigt das ganze Rohvideo als kleine Bilder mit Tonwelle;
   Herausgeschnittenes ist grau. Änderungen gehen sofort in review.json (wie Klicks im Text) und wirken im Video
   erst mit „Schnitt anwenden“. Zeiten sind Sekunden im Rohvideo. */
const Streifen = (() => {
  const LINEAL = 18, BILD = 72, WELLE = 40, HOEHE = LINEAL + BILD + WELLE;
  const S = { name: null, info: null, plan: null, bild: null, zoom: 0, sel: null, zug: null, zeiger: null, kopf: 0 };
  let box, rolle, breit, cv, blase, gezeichnet = "";

  const farbe = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const dauer = () => S.info?.duration || 0;
  const bild1 = (t) => Math.min(dauer(), Math.max(0, Math.round(t * S.info.fps) / S.info.fps));  // auf ganze Bilder
  const weite = () => rolle.clientWidth || 1;
  const kleinster = () => weite() / Math.max(dauer(), 0.1);
  const px = (t) => t * S.zoom - rolle.scrollLeft;
  const zeit = (x) => (x + rolle.scrollLeft) / S.zoom;
  const gap = () => Number($("#gapSlider").value);
  const sichtbar = () => box && box.offsetParent !== null;

  function start() {
    box = $("#streifen"); rolle = $("#stRolle"); breit = $("#stBreit"); cv = $("#stBild"); blase = $("#stBlase");
    cv.addEventListener("pointerdown", runter);
    cv.addEventListener("pointermove", bewegt);
    cv.addEventListener("pointerup", hoch);
    cv.addEventListener("pointercancel", () => { S.zug = null; blase.hidden = true; zeichne(); });
    cv.addEventListener("pointerleave", () => { if (!S.zug) { S.zeiger = null; zeichne(); } });
    cv.addEventListener("keydown", taste);
    rolle.addEventListener("scroll", zeichne);
    rolle.addEventListener("wheel", (e) => {
      if (!S.info) return;
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) zoome(e.deltaY < 0 ? 1.25 : 0.8, e.clientX - rolle.getBoundingClientRect().left);
      else rolle.scrollLeft += e.deltaY + e.deltaX;
    }, { passive: false });
    $("#stRaus").addEventListener("click", () => bereich(true));
    $("#stRein").addEventListener("click", () => bereich(false));
    $("#stBroll").addEventListener("click", zwischenbild);
    $("#stZurueck").addEventListener("click", rueckgaengig);
    $("#stPlus").addEventListener("click", () => zoome(1.6));
    $("#stMinus").addEventListener("click", () => zoome(1 / 1.6));
    $("#stGanz").addEventListener("click", () => { S.zoom = kleinster(); messen(); });
    let alt = 0;
    new ResizeObserver(() => {  // auch beim Einblenden des Schritts
      if (!sichtbar()) return;
      if (S.name !== state.current) lade();
      else if (weite() !== alt && S.info) { if (S.zoom <= (alt || 1) / dauer() + 1e-6) S.zoom = kleinster(); messen(); }
      alt = weite();
    }).observe(rolle);
  }

  // ---------------------------------------------------------------- Laden
  async function lade() {
    const name = state.current;
    if (!name) return;
    if (S.name !== name) Object.assign(S, { name, info: null, plan: null, bild: null, sel: null });
    try {
      const r = await api(`/api/projects/${name}/streifen?max_gap=${gap()}`);
      if (state.current !== name) return;
      S.info = r;
      S.zoom = kleinster();
      setze(r.schnitt);
      messen();
      const im = new Image();
      im.onload = () => { if (S.name === name) { S.bild = im; S.fehlt = false; zeichne(); } };
      im.onerror = () => { if (S.name === name) { S.fehlt = true; zeichne(); } };
      im.src = `/p/${name}/streifen.jpg?v=${r.bogen.stand}`;
    } catch (e) { S.name = null; toast(e.message, true); }
  }
  function offen() {  // neues oder neu geschnittenes Projekt
    if (S.name === state.current && S.info) neu();
    else { S.name = null; if (sichtbar()) lade(); else neu(); }
  }
  async function neu() {  // Stand nach Änderungen im Text oder am Pausenregler
    const name = state.current;
    try {
      const st = await api(`/api/projects/${name}/schnitt?max_gap=${gap()}`);
      if (name === state.current) setze(st);
    } catch (e) { toast(e.message, true); }
  }
  function setze(st) {
    S.plan = st;
    state.cutDirty = st.offen;
    const laeuft = state.jobs?.[state.current]?.status === "running";
    $("#applyCutBtn").disabled = !st.offen || !!st.fehler || laeuft;
    $("#stZurueck").disabled = !st.zurueck;
    $("#stDauer").innerHTML = st.fehler ? esc(st.fehler)
      : `${st.offen ? "Nach dem Anwenden" : "Geschnitten"}: <b>${de(st.duration)} s</b>` + (S.info ? ` von ${de(dauer())} s` : "");
    leiste();
    zeichne();
  }

  // ---------------------------------------------------------------- Ändern
  async function sende(body) {
    try {
      const st = await api(`/api/projects/${state.current}/schnitt`, { method: "POST", body: { ...body, max_gap: gap() } });
      S.sel = null;
      setze(st);
      const d = await api(`/api/projects/${state.current}`);  // Text zeigt denselben Schnitt
      if (d.name === state.current) { state.detail = d; const g = $("#gapSlider").value; renderCut(); $("#gapSlider").value = g; $("#gapValue").textContent = de(Number(g), 2) + " s"; renderHl(); }
    } catch (e) { toast(e.message, true); }
    zeichne();
  }
  const bereich = (raus) => S.sel && sende({ von: S.sel[0], bis: S.sel[1], raus });
  const rueckgaengig = () => sende({ zurueck: true });
  async function zwischenbild() {
    if (!S.sel) return;
    const [at, until] = S.sel.map((t) => Math.round(t * 100) / 100);
    const vorher = new Set((state.detail.highlights || []).map((h) => h.id));
    await saveHighlights([...(state.detail.highlights || []), { type: "broll", at, until, query: "", lang: state.detail.lang || "de" }]);
    const h = state.detail.highlights.find((x) => !vorher.has(x.id));
    if (!h) return;
    openBroll(h);
    $("#brollDialog").addEventListener("close", () => {  // abgebrochen: keinen leeren Eintrag zurücklassen
      if (!br.gewaehlt) saveHighlights(state.detail.highlights.filter((x) => x.id !== h.id));
    }, { once: true });
  }
  function leiste() {
    const s = S.sel, weg = S.plan?.removed || [], drin = S.plan?.segs || [];
    const trifft = (l, f) => s && l.some((r) => { const [a, b] = f(r); return Math.min(b, s[1]) - Math.max(a, s[0]) > 0.01; });
    $("#stRaus").disabled = !trifft(drin, (r) => r);
    $("#stRein").disabled = !trifft(weg, (r) => [r.start, r.end]);
    $("#stBroll").disabled = !s;
    $("#stAuswahl").textContent = s ? `Markiert: ${fmtTime(s[0])} bis ${fmtTime(s[1])} (${de(s[1] - s[0], 2)} s)`
      : "Ziehen markiert eine Stelle. Kanten ziehen kürzt. Klick auf Grau holt zurück.";
  }

  // ---------------------------------------------------------------- Maus und Tastatur
  function treffer(x, y) {  // was liegt unter dem Zeiger?
    if (S.sel) for (const k of [0, 1]) if (Math.abs(px(S.sel[k]) - x) <= 7) return { art: "auswahl", k };
    if (y > LINEAL) {
      let best = null;
      (S.plan?.segs || []).forEach((s, n) => [0, 1].forEach((k) => {
        const d = Math.abs(px(s[k]) - x) - (k ? (x <= px(s[1]) ? 0.5 : 0) : (x >= px(s[0]) ? 0.5 : 0));  // bei Gleichstand die Innenseite
        if (d <= 6 && (!best || d < best.d)) best = { art: "kante", n, k, d };
      }));
      if (best) return best;
    }
    return { art: "flaeche" };
  }
  const grau = (x) => (S.plan?.removed || []).find((r) => {  // auch sehr schmale Stellen sollen treffbar sein
    const a = px(r.start), b = px(r.end), rand = Math.max(0, (10 - (b - a)) / 2);
    return x >= a - rand && x <= b + rand;
  });
  const ort = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };

  function runter(e) {
    if (!S.info || !S.plan || e.button) return;
    const [x, y] = ort(e), t = treffer(x, y);
    cv.setPointerCapture(e.pointerId);
    cv.focus({ preventScroll: true });
    S.zug = { ...t, x0: x, t0: bild1(zeit(x)), t: null, weit: false };
    if (t.art === "kante") {  // nach außen bis zum Nachbarn, nach innen mindestens drei Bilder stehen lassen
      const segs = S.plan.segs, s = segs[t.n], rest = 3 / S.info.fps;
      Object.assign(S.zug, t.k ? { von: s[1], min: s[0] + rest, max: segs[t.n + 1]?.[0] ?? dauer() }
        : { von: s[0], min: segs[t.n - 1]?.[1] ?? 0, max: s[1] - rest });
    }
  }
  function bewegt(e) {
    if (!S.info) return;
    const [x, y] = ort(e), z = S.zug;
    if (!z) {
      const t = treffer(x, y).art;
      cv.style.cursor = t !== "flaeche" ? "ew-resize" : grau(x) && y > LINEAL ? "pointer" : "crosshair";
      S.zeiger = x;
      zeichne();
      return;
    }
    if (!z.weit && Math.abs(x - z.x0) < 4) return;
    z.weit = true;
    if (x < 12) rolle.scrollLeft -= 14; else if (x > weite() - 12) rolle.scrollLeft += 14;  // am Rand weiterrollen
    const t = bild1(zeit(x));
    if (z.art === "kante") z.t = Math.min(z.max, Math.max(z.min, t));
    else if (z.art === "auswahl") { const fest = S.sel[1 - z.k]; if (t !== fest) { S.sel = [Math.min(t, fest), Math.max(t, fest)]; z.k = t < fest ? 0 : 1; } }
    else S.sel = t === z.t0 ? null : [Math.min(z.t0, t), Math.max(z.t0, t)];
    zeigeBlase(z.art === "kante" ? z.t : t);
    leiste();
    zeichne();
  }
  function hoch() {
    const z = S.zug;
    S.zug = null;
    blase.hidden = true;
    if (!z) return;
    if (!z.weit) return klick(z);
    if (z.art === "kante" && z.t != null && Math.abs(z.t - z.von) > 0.01) {
      const raus = z.k ? z.t < z.von : z.t > z.von;
      S.sel = null;
      sende({ von: Math.min(z.t, z.von), bis: Math.max(z.t, z.von), raus });
    }
    zeichne();
  }
  function klick(z) {
    const g = grau(z.x0);
    if (g) return sende({ von: g.start, bis: g.end, raus: false });
    if (S.sel) { S.sel = null; leiste(); }
    springe(z.t0);
  }
  function springe(t) {
    S.kopf = t;
    const s = (S.plan?.jetzt || []).find((j) => t >= j[0] && t < j[1]);
    if (s) P.seek(s[2] + t - s[0]);
    zeichne();
  }
  let blaseT = null, blaseLaed = false;
  function zeigeBlase(t) {  // Bild genau an der Schnittkante, nie mehr als eine Anfrage gleichzeitig
    blase.hidden = false;
    const r = rolle.getBoundingClientRect(), b = blase.offsetWidth || 120;
    blase.style.left = `${Math.min(innerWidth - b - 8, Math.max(8, r.left + px(t) - b / 2))}px`;
    blase.style.bottom = `${innerHeight - r.top + 8}px`;
    $("span", blase).textContent = fmtTime(t).replace(/,\d$/, "") + "," + String(Math.floor((t % 1) * 100)).padStart(2, "0") + " s";
    blaseT = t;
    if (blaseLaed) return;
    blaseLaed = true;
    const im = $("img", blase);
    im.onload = im.onerror = () => { blaseLaed = false; if (blaseT !== t && !blase.hidden) zeigeBlase(blaseT); };
    im.src = `/p/${state.current}/quelle.jpg?t=${t.toFixed(3)}`;
  }
  function taste(e) {
    if (!S.info) return;
    const k = e.key, strg = e.ctrlKey || e.metaKey;
    if (k === "ArrowLeft" || k === "ArrowRight") {
      const alt = S.kopf, t = bild1(alt + (k === "ArrowLeft" ? -1 : 1) * (strg ? 1 : 1 / S.info.fps));
      if (e.shiftKey) {
        const fest = S.sel ? (Math.abs(S.sel[0] - alt) < 0.01 ? S.sel[1] : S.sel[0]) : alt;
        S.sel = t === fest ? null : [Math.min(fest, t), Math.max(fest, t)];
      }
      P.pause();
      springe(t);
      if (px(t) < 0 || px(t) > weite()) rolle.scrollLeft = t * S.zoom - weite() / 2;
      leiste();
    } else if (k === "Delete" || k === "Backspace") bereich(true);
    else if (k === "Escape") { S.sel = null; leiste(); zeichne(); }
    else if (strg && k.toLowerCase() === "z") { if (S.plan?.zurueck) rueckgaengig(); }
    else if (k === "+" || k === "-") zoome(k === "+" ? 1.6 : 1 / 1.6);
    else return;
    e.preventDefault();
  }

  // ---------------------------------------------------------------- Zeichnen
  function messen() {
    if (!S.info) return;
    breit.style.width = `${Math.max(weite(), Math.floor(dauer() * S.zoom))}px`;
    $("#stMinus").disabled = $("#stGanz").disabled = S.zoom <= kleinster() * 1.001;
    zeichne();
  }
  function zoome(f, x) {
    if (!S.info) return;
    if (x == null) { const k = px(S.sel ? (S.sel[0] + S.sel[1]) / 2 : S.kopf); x = k >= 0 && k <= weite() ? k : weite() / 2; }
    const t = zeit(x);
    S.zoom = Math.max(kleinster(), Math.min(400, S.zoom * f));
    messen();
    rolle.scrollLeft = t * S.zoom - x;
    zeichne();
  }
  let geplant = false;
  function zeichne() {
    if (geplant) return;
    geplant = true;
    requestAnimationFrame(() => { geplant = false; male(); });
  }
  function male() {
    if (!sichtbar()) return;
    const W = weite(), r = devicePixelRatio || 1, c = cv.getContext("2d");
    if (cv.width !== Math.round(W * r) || cv.height !== Math.round(HOEHE * r)) {
      cv.width = Math.round(W * r); cv.height = Math.round(HOEHE * r);
      cv.style.width = `${W}px`; cv.style.height = `${HOEHE}px`;
    }
    c.setTransform(r, 0, 0, r, 0, 0);
    c.clearRect(0, 0, W, HOEHE);
    const muted = farbe("--muted"), stark = farbe("--accent-strong"), text = farbe("--text"), bg = farbe("--bg");
    c.font = "12px 'Segoe UI', system-ui, sans-serif";
    c.textBaseline = "middle";
    if (!S.info) { c.fillStyle = muted; c.fillText("Bilder werden geladen …", 12, LINEAL + BILD / 2); return; }
    const ende = Math.min(W, px(dauer())), b = S.info.bogen, y1 = LINEAL + BILD;
    // Zeitlineal
    const schritt = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find((s) => s * S.zoom >= 70) || 600;
    c.fillStyle = muted; c.strokeStyle = farbe("--line"); c.lineWidth = 1;
    for (let k = Math.floor(Math.max(0, zeit(0)) / schritt); k * schritt <= Math.min(dauer(), zeit(W)); k++) {
      const x = Math.round(px(k * schritt)) + 0.5;
      c.beginPath(); c.moveTo(x, 4); c.lineTo(x, LINEAL); c.stroke();
      c.fillText(schritt < 1 ? fmtTime(k * schritt) : fmtDur(k * schritt), x + 4, 9);
    }
    // Bilder
    c.fillStyle = "#e9e4df"; c.fillRect(Math.max(0, px(0)), LINEAL, ende - Math.max(0, px(0)), BILD);
    if (S.bild) {
      c.save(); c.beginPath(); c.rect(0, LINEAL, ende, BILD); c.clip();
      for (let k = Math.floor(rolle.scrollLeft / b.w); k * b.w - rolle.scrollLeft < ende; k++) {
        const n = Math.min(b.n - 1, Math.max(0, Math.round((k + 0.5) * b.w / S.zoom / b.step)));
        c.drawImage(S.bild, (n % b.cols) * b.w, Math.floor(n / b.cols) * b.h, b.w, b.h, k * b.w - rolle.scrollLeft, LINEAL, b.w, BILD);
      }
      c.restore();
    } else { c.fillStyle = muted; c.fillText(S.fehlt ? "Keine Bilder: Das Originalvideo wurde nicht gefunden." : "Bilder werden geladen …", 12, LINEAL + BILD / 2); }
    // Tonwelle
    c.fillStyle = bg; c.fillRect(Math.max(0, px(0)), y1, ende - Math.max(0, px(0)), WELLE);
    const w = S.info.welle, rate = S.info.rate, mitte = y1 + WELLE / 2;
    c.fillStyle = stark;
    for (let x = 0; x < ende; x += 2) {
      const i0 = Math.floor(zeit(x) * rate), i1 = Math.max(i0 + 1, Math.ceil(zeit(x + 2) * rate));
      let m = 0;
      for (let i = Math.max(0, i0); i < i1 && i < w.length; i++) if (w[i] > m) m = w[i];
      const h = Math.max(1, (m / 100) * (WELLE - 8));
      c.fillRect(x, mitte - h / 2, 1.4, h);
    }
    if (!S.info.ton) { c.fillStyle = muted; c.fillText("Dieses Video hat keinen Ton.", 12, mitte - 9); }
    // Herausgeschnittenes, mit der gerade gezogenen Kante
    const segs = (S.plan?.segs || []).map((s) => [...s]), z = S.zug;
    if (z?.art === "kante" && z.t != null) segs[z.n][z.k] = z.t;
    let t = 0;
    const weg = (a, e) => {
      const xa = Math.max(0, px(a)), xe = Math.min(W, px(e));
      if (xe <= xa) return;
      c.globalCompositeOperation = "saturation"; c.fillStyle = "#888"; c.fillRect(xa, LINEAL, xe - xa, BILD + WELLE);
      c.globalCompositeOperation = "source-over"; c.globalAlpha = 0.78; c.fillStyle = bg; c.fillRect(xa, LINEAL, xe - xa, BILD + WELLE);
      c.globalAlpha = 1;
      if (xe - xa > 26) {  // durchgestrichen, wie Wörter im Text
        c.strokeStyle = farbe("--danger"); c.lineWidth = 2;
        c.beginPath(); c.moveTo(xa + 6, LINEAL + BILD / 2); c.lineTo(xe - 6, LINEAL + BILD / 2); c.stroke();
      }
    };
    for (const s of segs) { if (s[0] - t > 0.005) weg(t, s[0]); t = s[1]; }
    if (dauer() - t > 0.005) weg(t, dauer());
    // Rahmen und Griffe der Teile, die bleiben
    for (const s of segs) {
      const xa = px(s[0]), xe = px(s[1]);
      if (xe < 0 || xa > W) continue;
      c.strokeStyle = text; c.lineWidth = 1.5;
      c.strokeRect(xa + 0.75, LINEAL + 0.75, xe - xa - 1.5, BILD + WELLE - 1.5);
      if (xe - xa < 14) continue;
      c.fillStyle = text;
      for (const x of [xa, xe - 5]) { c.beginPath(); c.roundRect(x, LINEAL + 20, 5, BILD - 40, 2); c.fill(); }
    }
    if (S.sel) {
      const xa = px(S.sel[0]), xe = px(S.sel[1]);
      c.globalAlpha = 0.28; c.fillStyle = stark; c.fillRect(xa, LINEAL, xe - xa, BILD + WELLE); c.globalAlpha = 1;
      c.strokeStyle = stark; c.lineWidth = 3; c.strokeRect(xa, LINEAL + 1.5, xe - xa, BILD + WELLE - 3);
    }
    if (S.zeiger != null && !z && S.zeiger < ende) {
      c.strokeStyle = muted; c.lineWidth = 1;
      c.beginPath(); c.moveTo(S.zeiger + 0.5, LINEAL); c.lineTo(S.zeiger + 0.5, HOEHE); c.stroke();
    }
    const xk = px(S.kopf);  // Abspielposition
    c.fillStyle = text; c.fillRect(xk - 1, 6, 2, HOEHE - 6);
    c.beginPath(); c.arc(xk, 7, 5, 0, 7); c.fill();
  }

  /* von transportLoop bei jedem Bild: Position der Vorschau auf das Rohvideo umrechnen */
  function lauf(t) {
    if (!S.plan || !sichtbar()) return;
    const zeichen = t.toFixed(3);
    if (zeichen === gezeichnet) return;
    gezeichnet = zeichen;
    const s = S.plan.jetzt.find((j) => t >= j[2] - 1e-3 && t < j[2] + j[1] - j[0]) || S.plan.jetzt.at(-1);
    if (!s) return;
    const k = Math.min(s[1], s[0] + t - s[2]);
    if (!P.playing() && Math.abs(k - S.kopf) < 0.05) return;  // Rundung der Vorschau: die genaue Position behalten
    S.kopf = k;
    if (P.playing() && (px(S.kopf) > weite() - 20 || px(S.kopf) < 0)) rolle.scrollLeft = S.kopf * S.zoom - 60;
    zeichne();
  }
  const zurueckholen = (von, bis) => sende({ von, bis, raus: false });
  /* für den Chat: was „hier“ meint – Markierung und Abspielposition in Sekunden des Rohvideos */
  function stelle() {
    if (!S.plan || S.name !== null && S.name !== state.current) return {};
    const t = P.time(), s = S.plan.jetzt.find((j) => t >= j[2] - 1e-3 && t < j[2] + j[1] - j[0]) || S.plan.jetzt.at(-1);
    return { markiert: sichtbar() ? S.sel : null, position: sichtbar() ? S.kopf : s ? Math.min(s[1], s[0] + t - s[2]) : null };
  }
  return { start, offen, neu, lauf, zurueckholen, stelle };
})();
