"use strict";
/* Design Board – Oberfläche. Spricht mit board/server.py (FastAPI). */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const state = {
  projects: [], current: null, detail: null, styles: [], fonts: [],
  cutDirty: false, jobs: {}, jobsSeen: false, scrubbing: false, keptWords: [],
  cutEls: {}, hlEls: {}, hlSel: null, hlAnchor: null, media: null,
};
const SECTIONS = ["caption", "emphasis", "bullet", "zoom", "broll", "hook", "frame"];  // „sound“ bleibt beim Vorlagenwechsel erhalten

// ------------------------------------------------------------------ Helfer

async function api(path, opts = {}) {
  const isForm = opts.body instanceof FormData;
  const res = await fetch(path, {
    ...opts,
    headers: opts.body && !isForm ? { "Content-Type": "application/json" } : {},
    body: opts.body && !isForm ? JSON.stringify(opts.body) : opts.body,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const d = (await res.json()).detail;
      msg = Array.isArray(d) ? "Eingabe unvollständig: " + d.map((x) => x.loc?.at(-1)).join(", ") : d || msg;
    } catch { /* keine JSON-Antwort */ }
    throw new Error(msg);
  }
  return res.json();
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), isError ? 12000 : 4000);
}

const de = (n, digits = 1) => n.toFixed(digits).replace(".", ",");
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function fmtDur(t) {
  if (t == null) return "";
  return t < 60 ? `${de(t, t < 10 ? 1 : 0)} s` : `${Math.floor(t / 60)}:${String(Math.round(t % 60)).padStart(2, "0")} min`;
}
function fmtTime(t) {
  const m = Math.floor(t / 60);
  return `${m}:${de(t - m * 60).padStart(4, "0")}`;
}

function debounce(fn, ms) {
  let id;
  return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); };
}

function fitFrames() {
  const phone = $("#phone");
  $("#player").style.transform = `scale(${phone.clientWidth / 1080})`;
  $$(".card .thumb").forEach((th) => {
    const f = th.querySelector("iframe");
    if (f) f.style.transform = `scale(${th.clientWidth / 1080})`;
  });
}
new ResizeObserver(fitFrames).observe(document.body);

function injectFontFaces() {
  const css = state.fonts.map((f) =>
    `@font-face{font-family:"F-${f.id}";src:url("/assets/${f.file}");font-weight:${f.variable ? "100 900" : f.weight};}`
  ).join("\n");
  const el = document.createElement("style");
  el.textContent = css;
  document.head.appendChild(el);
}

// ------------------------------------------------------------------ Projekte

async function loadProjects() {
  state.projects = await api("/api/projects");
  const sel = $("#projectSelect");
  sel.innerHTML = "";
  if (!state.projects.length) sel.add(new Option("— keine Projekte —", ""));
  for (const p of state.projects) {
    const label = p.ready ? p.name : `${p.name} (wird vorbereitet …)`;
    const o = new Option(label, p.name, false, p.name === state.current);
    o.disabled = !p.ready;
    sel.add(o);
  }
}

async function openProject(name) {
  state.current = name;
  localStorage.setItem("board.project", name);
  $("#projectSelect").value = name;
  $("#emptyState").hidden = true;
  state.detail = await api(`/api/projects/${name}`);
  state.cutDirty = false;
  renderStyles();
  renderFonts();
  renderFine();
  renderLooks();
  renderSound();
  state.looks = null;
  renderGrade();
  renderCinema();
  setCinemaStatus(state.detail.cinema);
  if ($("#tab-filter").classList.contains("active")) loadLooks();
  renderCut();
  Streifen.offen();
  renderHl();
  renderExport();
  if (state.refs) renderRefDetail();
  reloadPlayer(false);
}

function showEmpty() {
  $("#emptyState").hidden = false;
  $("#player").removeAttribute("src");
}

// ------------------------------------------------------------------ Vorschau

// Die Vorschau läuft im HyperFrames-Player (dieselbe Laufzeit wie beim Rendern, inkl. Farbkorrektur)
const P = {
  get api() { try { return $("#player").contentWindow.__player || null; } catch { return null; } },
  get doc() { try { return $("#player").contentDocument; } catch { return null; } },
  time() { return this.api?.getTime() ?? 0; },
  duration() { return this.api?.getDuration() ?? NaN; },
  playing() { return !!this.api?.isPlaying(); },
  play() { this.api?.play(); },
  pause() { this.api?.pause(); },
  seek(t) { this.api?.seek(Math.max(0, t)); },
};

function reloadPlayer(keepTime = true) {
  if (!state.current) return;
  const t = keepTime ? P.time() : 0;
  const playing = keepTime && P.playing();
  const f = $("#player");
  f.onload = () => {
    fitFrames();
    if (!playing) return;
    const start = Date.now();
    (function resume() {  // Laufzeit braucht einen Moment, bis window.__player bereitsteht
      if (P.api) P.play();
      else if (Date.now() - start < 5000) setTimeout(resume, 50);
    })();
  };
  f.src = `/p/${state.current}/preview.html?t=${t.toFixed(2)}&n=${Date.now()}`;
}
const reloadPlayerSoon = debounce(() => reloadPlayer(true), 150);

function togglePlay() {
  if (!P.api) return;
  if (P.playing()) P.pause();
  else P.play();
}

function transportLoop() {
  if (P.api) {
    const t = P.time(), d = P.duration();
    if (d > 0 && Number($("#scrub").max) !== d) $("#scrub").max = d;
    if (!state.scrubbing) $("#scrub").value = t;
    $("#timeLabel").textContent = `${fmtTime(t)} / ${fmtTime(d || 0)}`;
    $("#playBtn").textContent = P.playing() ? "❚❚" : "▶";
    markCurrentWord(t);
    Streifen.lauf(t);
    updateCinemaStill();
  }
  requestAnimationFrame(transportLoop);
}

// aktuelles Wort in beiden Transkripten (Schnitt, Hervorhebungen) markieren
let lastCurrent = [], lastCurrentI = null;
function markCurrentWord(t) {
  const ws = state.keptWords;
  if (!ws.length) return;
  let lo = 0, hi = ws.length - 1, idx = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (ws[mid].t <= t) { idx = mid; lo = mid + 1; } else hi = mid - 1;
  }
  const i = idx >= 0 ? ws[idx].i : null;
  if (i === lastCurrentI) return;
  lastCurrent.forEach((el) => el.classList.remove("current"));
  lastCurrent = i == null ? [] : [state.cutEls[i], state.hlEls[i]].filter(Boolean);
  lastCurrent.forEach((el) => el.classList.add("current"));
  lastCurrentI = i;
}

// ------------------------------------------------------------------ Stil

function renderStyles() {
  const box = $("#styleCards");
  box.innerHTML = "";
  const d = state.detail;
  for (const s of state.styles) {
    const font = state.fonts.find((f) => f.id === s.font.id);
    const card = document.createElement("button");
    card.className = "card";
    card.dataset.style = s.id;
    card.innerHTML = `
      <div class="thumb"><iframe loading="lazy" tabindex="-1"
        src="/p/${d.name}/preview.html?style=${encodeURIComponent(s.id)}&still=${d.sample_time}"></iframe></div>
      <div class="meta"><h3>${s.name} <small>${font ? font.family : ""}</small></h3><p>${s.description || ""}</p></div>`;
    card.querySelector("iframe").addEventListener("load", fitFrames);
    card.addEventListener("click", () => chooseStyle(s.id));
    box.appendChild(card);
  }
  markSelectedStyle();
}

function markSelectedStyle() {
  $$(".card").forEach((c) => c.classList.toggle("selected", c.dataset.style === state.detail.design.style));
}

async function updateDesign(body) {
  const r = await api(`/api/projects/${state.current}/design`, { method: "PUT", body });
  state.detail.design = r.design;
  state.detail.resolved = r.resolved;
  state.detail.grading = r.grading;
  if (r.cinema) setCinemaStatus(r.cinema);
}

async function chooseStyle(id) {
  const d = state.detail.design;
  if (id === d.style && !d.font && !SECTIONS.some((k) => d[k])) return;
  try {
    await updateDesign({ style: id });
    markSelectedStyle();
    renderFonts();
    renderFine();
    renderLooks();
    renderSound();
    renderGrade();
    reloadPlayer(true);
    toast(`Vorlage „${state.styles.find((s) => s.id === id).name}“ gewählt`);
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ Schrift

const FONT_GROUPS = [["sans", "Klar & modern"], ["display", "Kräftig & schmal"], ["serif", "Serifen & elegant"],
  ["hand", "Handschrift & Comic"], ["script", "Schreibschrift – nur für kurze Texte"]];

function renderFonts() {
  const box = $("#fontList");
  box.innerHTML = "";
  const d = state.detail;
  const upper = d.resolved.caption.uppercase;
  const sample = "So geht's: 3 Tipps für mehr Reichweite";
  const tplFont = state.styles.find((s) => s.id === d.design.style)?.font.id;
  const tpl = state.fonts.find((f) => f.id === tplFont);
  const items = [{ id: null, family: "Schrift der Vorlage", sub: tpl?.family, file: null, weight: tpl?.weight }];
  for (const [cat, label] of FONT_GROUPS) {
    const fonts = state.fonts.filter((f) => (FONT_GROUPS.some(([c]) => c === f.category) ? f.category : "sans") === cat);
    if (fonts.length) items.push({ group: label }, ...fonts);
  }
  for (const f of items) {
    if (f.group) {
      const h = document.createElement("div");
      h.className = "font-group";
      h.textContent = f.group;
      box.appendChild(h);
      continue;
    }
    const fid = f.id || tplFont;
    const el = document.createElement("button");
    el.className = "font-item" + ((d.design.font || null) === f.id ? " selected" : "");
    const face = `font-family:'F-${fid}';font-weight:${f.weight || 400}`;
    el.innerHTML = `
      <div class="meta"><span>${f.family}${f.sub ? " · " + f.sub : ""}</span><span>${f.license ? f.license.replace("SIL Open Font License", "OFL") : ""}</span></div>
      <div class="sample" style="${face};text-transform:${upper ? "uppercase" : "none"}">${sample}</div>
      <div class="sample2" style="${face}">Grüße aus Köln – Äpfel, Öl &amp; Übermaß</div>`;
    el.addEventListener("click", async () => {
      try {
        await updateDesign({ font: f.id });
        renderFonts();
        renderFine();
        reloadPlayer(true);
      } catch (e) { toast(e.message, true); }
    });
    box.appendChild(el);
  }
}

// ------------------------------------------------------------------ Feinschliff

const pct = (v) => `${Math.round(v * 100)} %`;
const FINE = [
  { group: "Text" },
  { key: "size", label: "Schriftgröße", type: "range", min: 36, max: 180, step: 2, fmt: (v) => `${v} px` },
  { key: "max_words", label: "Wörter pro Einblendung", type: "range", min: 1, max: 6, step: 1, fmt: (v) => `${v}` },
  { key: "uppercase", label: "Großbuchstaben", type: "check" },
  { key: "strip_punct", label: "Satzzeichen ausblenden", type: "check" },
  { key: "letter_spacing", label: "Zeichenabstand", type: "range", min: -0.02, max: 0.12, step: 0.005, fmt: (v) => de(v, 3) + " em" },
  { key: "word_gap", label: "Wortabstand", type: "range", min: 0, max: 0.6, step: 0.01, fmt: (v) => de(v, 2) + " em" },
  { group: "Farben" },
  { key: "color", label: "Textfarbe", type: "color" },
  { key: "active_color", label: "Farbe des gesprochenen Worts", type: "color" },
  { key: "active_bg", label: "Hintergrund des gesprochenen Worts", type: "color-opt" },
  { key: "inactive_opacity", label: "Noch nicht gesprochene Wörter", type: "range", min: 0.2, max: 1, step: 0.05, fmt: pct },
  { key: "stroke_width", label: "Kontur", type: "range", min: 0, max: 18, step: 1, fmt: (v) => `${v} px` },
  { key: "stroke_color", label: "Konturfarbe", type: "color" },
  { group: "Bewegung" },
  { key: "animation", label: "Einblendung", type: "select",
    options: [["pop", "Aufploppen"], ["fade", "Weich einblenden"], ["reveal", "Wörter erscheinen beim Sprechen"]] },
  { key: "effect", label: "Effekt (HyperFrames-Baustein, übernimmt Einblendung und Look)", type: "select",
    options: () => [["", "keiner"], ...(state.effects || []).filter((e) => e.kind === "caption").map((e) => [e.id, e.name])] },
  { key: "_cutout", type: "cutout" },
  { key: "active_scale", label: "Gesprochenes Wort vergrößern", type: "range", min: 1, max: 1.25, step: 0.01, fmt: pct },
  { group: "Position" },
  { key: "y", label: "Höhe im Bild (Mitte)", type: "range", min: 0.3, max: 0.66, step: 0.005, fmt: (v) => `${Math.round(v * 1920)} px` },
  { key: "x", label: "Waagerecht (Mitte)", type: "range", min: 0.3, max: 0.7, step: 0.005,
    fmt: (v) => (Math.abs(v - 0.5) < 0.01 ? "mittig" : `${Math.round(v * 1080)} px ${v < 0.5 ? "links" : "rechts"}`) },
  { key: "max_width", label: "Maximale Breite", type: "range", min: 0.5, max: 0.92, step: 0.01, fmt: pct },
  { key: "strict_safe_zone", label: "Streng im sicheren Bereich aller Plattformen", type: "check" },
];

const fontOptions = () => [["", "Wie die Untertitel"], ...state.fonts.map((f) => [f.id, f.family])];
const sec = (v) => de(v) + " s";
const CONTROLS = {
  caption: FINE,
  bullet: [
    { key: "enabled", label: "Bullet-Point-Karten zeigen", type: "check" },
    { key: "look", label: "Aussehen", type: "select",
      options: [["box", "Karte"], ["marker", "Textmarker"], ["plain", "Freier Text mit Schatten"]] },
    { key: "position", label: "Position", type: "select",
      options: [["auto", "Automatisch – Gesicht bleibt frei"], ["top", "Immer oben"], ["center", "An Stelle der Untertitel"]] },
    { key: "y", label: "Höhe, wenn oben", type: "range", min: 0.1, max: 0.45, step: 0.005, fmt: (v) => `${Math.round(v * 1920)} px` },
    { key: "font", label: "Schrift", type: "select", options: fontOptions },
    { key: "size", label: "Schriftgröße", type: "range", min: 36, max: 110, step: 2, fmt: (v) => `${v} px` },
    { key: "uppercase", label: "Großbuchstaben", type: "check" },
    { key: "number", label: "Nummer anzeigen", type: "check" },
    { key: "color", label: "Textfarbe", type: "color" },
    { key: "bg", label: "Kartenfarbe", type: "color", fallback: "#FFFFFF" },
    { key: "accent", label: "Akzentfarbe (Nummer, Marker)", type: "color" },
    { key: "accent_text", label: "Schrift auf dem Akzent", type: "color" },
    { key: "animation", label: "Einblendung", type: "select",
      options: [["slide", "Von oben gleiten"], ["pop", "Aufploppen"], ["fade", "Weich einblenden"]] },
    { key: "min_hold", label: "Mindestens sichtbar", type: "range", min: 1, max: 6, step: 0.5, fmt: sec },
    { key: "hide_captions", label: "Untertitel währenddessen immer ausblenden", type: "check" },
  ],
  hook: [
    { key: "enabled", label: "Hook-Titel zeigen", type: "check" },
    { key: "look", label: "Aussehen", type: "select",
      options: [["plain", "Freier Text mit Schatten"], ["box", "Auf einer Fläche"], ["lines", "Jede Zeile hinterlegt"]] },
    { key: "position", label: "Position", type: "select",
      options: [["auto", "Automatisch – Gesicht bleibt frei"], ["top", "Immer oben"], ["center", "An Stelle der Untertitel"]] },
    { key: "y", label: "Höhe, wenn oben", type: "range", min: 0.1, max: 0.45, step: 0.005, fmt: (v) => `${Math.round(v * 1920)} px` },
    { group: "Titel" },
    { key: "font", label: "Schrift", type: "select", options: fontOptions },
    { key: "size", label: "Schriftgröße", type: "range", min: 56, max: 160, step: 2, fmt: (v) => `${v} px` },
    { key: "uppercase", label: "Großbuchstaben", type: "check" },
    { key: "color", label: "Textfarbe", type: "color" },
    { key: "accent", label: "Eigene Akzentfarbe für *Wörter*", type: "color-opt", fallback: "#FFE14D" },
    { key: "bg", label: "Fläche (bei „Auf einer Fläche“ / „Zeile hinterlegt“)", type: "color", fallback: "#111111" },
    { group: "Untertitel" },
    { key: "sub_font", label: "Schrift", type: "select", options: () => [["", "Wie der Titel"], ...state.fonts.map((f) => [f.id, f.family])] },
    { key: "sub_size", label: "Schriftgröße", type: "range", min: 30, max: 90, step: 2, fmt: (v) => `${v} px` },
    { key: "sub_color", label: "Textfarbe", type: "color" },
    { group: "Bewegung und Dauer" },
    { key: "animation", label: "Einblendung", type: "select",
      options: [["pop", "Aufploppen"], ["slide", "Von unten gleiten"], ["fade", "Weich einblenden"],
                ["words", "Wort für Wort"], ["none", "Sofort da"]] },
    { key: "min_hold", label: "Automatisch: mindestens", type: "range", min: 1, max: 6, step: 0.5, fmt: sec },
    { key: "max_hold", label: "Automatisch: höchstens", type: "range", min: 2, max: 10, step: 0.5, fmt: sec },
    { key: "hide_captions", label: "Untertitel währenddessen immer ausblenden", type: "check" },
  ],
  emphasis: [
    { key: "enabled", label: "Schlüsselwörter hervorheben", type: "check" },
    { key: "mode", label: "Darstellung", type: "select",
      options: [["inline", "Im Satz – größer und farbig"], ["solo", "Eigene, große Einblendung"]] },
    { key: "color", label: "Farbe", type: "color" },
    { key: "bg", label: "Kasten hinter dem Wort", type: "color-opt", fallback: "#FFE14D" },
    { key: "scale", label: "Größe im Satz", type: "range", min: 1, max: 1.6, step: 0.05, fmt: pct },
    { key: "solo_scale", label: "Größe als eigene Einblendung", type: "range", min: 1, max: 2.2, step: 0.05, fmt: pct },
    { key: "font", label: "Schrift", type: "select", options: fontOptions },
    { key: "animation", label: "Beim Sprechen", type: "select", options: [["pop", "Kurz aufploppen"], ["none", "Ruhig bleiben"]] },
  ],
  broll: [
    { key: "enabled", label: "B-Roll einblenden", type: "check" },
    { key: "mode", label: "Darstellung", type: "select",
      options: [["full", "Vollbild"], ["card", "Karte über dem Bild"]] },
    { key: "entry", label: "Einstieg bei Vollbild", type: "select",
      options: [["zoom", "Harter Schnitt mit kurzem Zoom"], ["cut", "Harter Schnitt"], ["fade", "Kurze Blende"]] },
    { key: "min_len", label: "Mindestens sichtbar", type: "range", min: 1, max: 4, step: 0.5, fmt: sec },
    { key: "max_len", label: "Höchstens sichtbar", type: "range", min: 2, max: 8, step: 0.5, fmt: sec },
    { key: "card_position", label: "Position der Karte", type: "select",
      options: [["auto", "Automatisch – Gesicht bleibt frei"], ["top", "Immer oben"], ["bottom", "Unter dem Gesicht"]] },
    { key: "card_y", label: "Höhe, wenn oben", type: "range", min: 0.1, max: 0.5, step: 0.005, fmt: (v) => `${Math.round(v * 1920)} px` },
    { key: "card_width", label: "Breite der Karte", type: "range", min: 0.6, max: 0.95, step: 0.01, fmt: pct },
  ],
  frame: [
    { key: "enabled", label: "Video als Karte zeigen", type: "check" },
    { key: "width", label: "Breite", type: "range", min: 0.6, max: 1, step: 0.01, fmt: pct },
    { key: "height", label: "Höhe", type: "range", min: 0.4, max: 1, step: 0.01, fmt: pct },
    { key: "y", label: "Mitte der Karte", type: "range", min: 0.3, max: 0.7, step: 0.005, fmt: (v) => `${Math.round(v * 1920)} px` },
    { key: "radius", label: "Ecken", type: "range", min: 0, max: 80, step: 2, fmt: (v) => `${v} px` },
    { key: "bg", label: "Hintergrundfarbe", type: "color", fallback: "#000000" },
    { key: "bg_image", label: "Hintergrundbild", type: "select",
      options: () => [["", "Keins – nur Farbe"], ...(state.media?.background || []).map((b) => [b.id, esc(b.title)])] },
  ],
  grade: [
    { key: "intensity", label: "Stärke des Filters", type: "range", min: 0, max: 1, step: 0.01, fmt: pct,
      value: () => gradeIntensity() },
    { group: "Korrekturen" },
    { key: "exposure", label: "Helligkeit", type: "range", min: -1, max: 1, step: 0.02, fmt: (v) => signed(v) },
    { key: "contrast", label: "Kontrast", type: "range", min: -1, max: 1, step: 0.02, fmt: (v) => signed(v) },
    { key: "temperature", label: "Farbtemperatur (kühl ↔ warm)", type: "range", min: -1, max: 1, step: 0.02, fmt: (v) => signed(v) },
    { key: "tint", label: "Farbstich (grün ↔ magenta)", type: "range", min: -1, max: 1, step: 0.02, fmt: (v) => signed(v) },
    { key: "saturation", label: "Sättigung", type: "range", min: -1, max: 1, step: 0.02, fmt: (v) => signed(v) },
    { group: "Finish" },
    { key: "vignette", label: "Vignette (dunkle Ränder)", type: "range", min: 0, max: 1, step: 0.02, fmt: pct },
    { key: "grain", label: "Filmkorn", type: "range", min: 0, max: 1, step: 0.02, fmt: pct },
    { key: "broll", label: "Filter auch auf B-Roll anwenden", type: "check" },
    { group: "Eigene LUT" },
    { key: "lut", label: "LUT", type: "select", options: () => [["", "Keine"], ...(state.media?.lut || []).map((l) => [l.id, l.title])] },
    { key: "lut_intensity", label: "Stärke der LUT", type: "range", min: 0, max: 1, step: 0.02, fmt: pct },
  ],
  sound: [
    { key: "enabled", label: "Effekte und Musik einsetzen", type: "check" },
    { group: "Soundeffekte" },
    { key: "sfx_broll", label: "Bei B-Roll", type: "select", options: () => groupOptions(), play: (v, b) => playGroup(v, b) },
    { key: "sfx_bullet", label: "Bei Bullet Point", type: "select", options: () => groupOptions(), play: (v, b) => playGroup(v, b) },
    { key: "sfx_zoom", label: "Bei Zoom", type: "select", options: () => groupOptions(), play: (v, b) => playGroup(v, b) },
    { key: "sfx_keyword", label: "Bei Schlüsselwort", type: "select", options: () => groupOptions(), play: (v, b) => playGroup(v, b) },
    { key: "sfx_hook", label: "Beim Hook-Titel", type: "select", options: () => groupOptions(), play: (v, b) => playGroup(v, b) },
    { key: "sfx_animation", label: "Bei Animation", type: "select",
      options: () => [["auto", "Wie die Animation vorsieht (Tippen + Pop)"], ...groupOptions()],
      play: (v, b) => v !== "auto" && playGroup(v, b) },
    { key: "sfx_level", label: "Lautstärke (zur Stimme)", type: "range", min: -24, max: 0, step: 1, fmt: (v) => dB(v) },
    { group: "Musik" },
    { key: "music", label: "Musikstück", type: "select", options: () => musicOptions(), play: (v, b) => playMedia("music", v, b) },
    { key: "music_level", label: "Lautstärke (zur Stimme)", type: "range", min: -30, max: -8, step: 1, fmt: (v) => dB(v) },
    { key: "music_fade_out", label: "Ausblenden am Ende", type: "range", min: 0, max: 4, step: 0.5, fmt: sec },
  ],
  zoom: [
    { key: "enabled", label: "Zooms einsetzen", type: "check" },
    { key: "strength", label: "Stärke Punch-in", type: "range", min: 1.04, max: 1.4, step: 0.01, fmt: pct },
    { key: "speed", label: "Dauer des Punch-ins", type: "range", min: 0, max: 0.5, step: 0.02,
      fmt: (v) => (v < 0.01 ? "hart" : de(v, 2) + " s") },
    { key: "push_strength", label: "Stärke weicher Zoom", type: "range", min: 1.03, max: 1.3, step: 0.01, fmt: pct },
    { key: "jumpcut", label: "Jump Cuts kaschieren (jeder 2. Abschnitt etwas näher)", type: "check" },
    { key: "jumpcut_strength", label: "Stärke dabei", type: "range", min: 1.03, max: 1.15, step: 0.01, fmt: pct },
  ],
};

// Änderungen sammeln und 300 ms nach der letzten Bewegung gebündelt speichern
let pendingPatch = {};
const flushDesign = debounce(async () => {
  const patch = pendingPatch;
  pendingPatch = {};
  try {
    await updateDesign(patch);
    markChanged();
    if (patch.caption && "effect" in patch.caption) { renderFine(); renderFonts(); }  // Effekt bringt seinen Look mit
    if (patch.frame && "bg_image" in patch.frame) renderBackgrounds();
    if (Object.keys(patch).every((k) => k === "grade")) {
      applyGrading();  // Filter wirken sofort, ohne die Vorschau neu zu laden
      if ("lut" in patch.grade || "look" in patch.grade) renderGrade();
    } else if (Object.keys(patch).every((k) => k === "cinema")) {
      renderCinemaRows();
      updateCinemaStill(true);  // angehaltenes Bild zeigt die Effekte sofort
    } else reloadPlayer(true);
  } catch (e) { toast(e.message, true); }
}, 120);

function queueDesign(section, key, value) {
  (pendingPatch[section] ||= {})[key] = value;
  flushDesign();
}

function renderFine() {
  buildControls($("#fineForm"), "caption");
  buildControls($("#look-frame"), "frame");
  renderBackgrounds();
}

// Hintergrundbilder für die Karten-Optik: Galerie zum Anklicken, Hochladen vom PC
function renderBackgrounds() {
  const box = $("#bgGrid");
  if (!box) return;
  const list = state.media?.background || [];
  const cur = state.detail?.resolved?.frame?.bg_image ?? state.detail?.design?.frame?.bg_image ?? null;
  box.innerHTML = list.length ? "" : `<p class="hint">Noch keine Hintergründe – unten eins vom PC hochladen.</p>`;
  for (const b of list) {
    const el = document.createElement("div");
    el.className = "bg-item" + (b.id === cur ? " selected" : "");
    el.innerHTML = `<img alt="" loading="lazy"><div class="bg-title"></div>
      <button class="icon del" ${b.used_by.length ? "disabled" : ""}
        title="${b.used_by.length ? "Wird verwendet in " + esc(b.used_by.join(", ")) + " – Löschen nicht möglich" : "Aus der Bibliothek löschen"}">✕</button>`;
    el.querySelector("img").src = b.thumb || b.url;
    el.querySelector(".bg-title").textContent = b.title;
    el.title = `${b.title} · ${b.license}`;
    el.querySelector("img").addEventListener("click", () => chooseBackground(b.id === cur ? null : b.id));
    el.querySelector(".del").addEventListener("click", async (ev) => {
      ev.stopPropagation();
      if (!confirm(`Hintergrund „${b.title}“ löschen?`)) return;
      try {
        await api(`/api/media/background/${encodeURIComponent(b.id)}`, { method: "DELETE" });
        await refreshMedia();
        renderFine();
      } catch (e) { toast(e.message, true); }
    });
    box.appendChild(el);
  }
}

async function chooseBackground(id) {
  try {
    await updateDesign(id ? { frame: { bg_image: id, enabled: true } } : { frame: { bg_image: null } });
    renderFine();
    markChanged();
    reloadPlayer(true);
  } catch (e) { toast(e.message, true); }
}

async function uploadBackground() {
  const file = $("#bgFile").files[0];
  if (!file) { toast("Bitte ein Bild auswählen.", true); return; }
  const fd = new FormData();
  fd.append("file", file);
  fd.append("kind", "background");
  fd.append("title", $("#bgTitle").value.trim() || file.name.replace(/\.[^.]+$/, ""));
  fd.append("license", $("#bgLicense").value.trim());
  const btn = $("#bgUpload");
  btn.disabled = true;
  try {
    const e = await api("/api/media/upload", { method: "POST", body: fd });
    $("#bgForm").reset();
    await refreshMedia();
    await chooseBackground(e.id);
    toast(`Hintergrund „${e.title}“ hinzugefügt und eingeschaltet.`);
  } catch (err) { toast(err.message, true); }
  btn.disabled = false;
}

function renderLooks() {
  for (const s of ["hook", "bullet", "emphasis", "zoom", "broll"]) buildControls($(`#look-${s}`), s);
}

function renderSound() {
  buildControls($("#look-sound"), "sound");
}

function buildControls(form, section) {
  form.innerHTML = "";
  const cap = state.detail.resolved[section];
  const queueCaption = (key, value) => queueDesign(section, key, value);
  for (const c of CONTROLS[section]) {
    if (c.type === "cutout") {  // Effekt braucht die freigestellte Person
      const fx = (state.effects || []).find((e) => e.id === cap.effect);
      if (!fx || !(fx.needs || []).includes("cutout")) continue;
      const row = document.createElement("div");
      row.className = "row cutout-row";
      row.innerHTML = state.detail.cutout
        ? `<label>Person ist freigestellt – das Wort steht hinter ihr, wo genug Hintergrund frei ist.</label><span>✓</span>`
        : `<label>Damit das Wort hinter der Person steht, muss sie einmal freigestellt werden
           (lokal, dauert etwa das 2- bis 3-Fache der Videolänge). Bis dahin steht es unter dem Gesicht.</label>
           <button type="button" class="btn">Person freistellen</button>`;
      row.querySelector("button")?.addEventListener("click", async () => {
        try { await api(`/api/projects/${state.current}/cutout`, { method: "POST" }); await pollJobs?.(); }
        catch (e) { toast(e.message, true); }
      });
      form.appendChild(row);
      continue;
    }
    if (c.group) {
      form.insertAdjacentHTML("beforeend", `<div class="group-title">${c.group}</div>`);
      continue;
    }
    const row = document.createElement("div");
    row.className = "row";
    row.dataset.key = c.key;
    row.dataset.section = section;
    const id = `${section}-${c.key}`;
    const v = c.value ? c.value() : cap[c.key];
    let input = "", out = "";
    if (c.type === "range") {
      input = `<input id="${id}" type="range" min="${c.min}" max="${c.max}" step="${c.step}" value="${v}">`;
      out = `<output>${c.fmt(Number(v))}</output>`;
    } else if (c.type === "check") {
      input = `<input id="${id}" type="checkbox" ${v ? "checked" : ""}>`;
    } else if (c.type === "color") {
      input = `<input id="${id}" type="color" value="${v || c.fallback || "#FFFFFF"}">`;
    } else if (c.type === "color-opt") {
      input = `<span><input id="${id}-on" type="checkbox" ${v ? "checked" : ""}> an &nbsp;
               <input id="${id}" type="color" value="${v || c.fallback || "#FF2D55"}" ${v ? "" : "disabled"}></span>`;
    } else if (c.type === "select") {
      const opts = typeof c.options === "function" ? c.options() : c.options;
      input = `<select id="${id}">${opts.map(([val, l]) =>
        `<option value="${val}" ${val === (v ?? "") ? "selected" : ""}>${l}</option>`).join("")}</select>`;
    }
    if (c.play) out = `<button type="button" class="icon play" title="Anhören">▶</button>`;
    row.innerHTML = `<label for="${id}">${c.label}</label>${input}${out}`;
    form.appendChild(row);

    const el = row.querySelector(`#${id}`);
    if (c.play) {
      const btn = row.querySelector(".play");
      btn.addEventListener("click", () => c.play(el.value, btn));
    }
    if (c.type === "range") {
      el.addEventListener("input", () => {
        row.querySelector("output").textContent = c.fmt(Number(el.value));
        queueCaption(c.key, Number(el.value));
      });
    } else if (c.type === "check") {
      el.addEventListener("change", () => queueCaption(c.key, el.checked));
    } else if (c.type === "color") {
      el.addEventListener("input", () => queueCaption(c.key, el.value));
    } else if (c.type === "select") {
      el.addEventListener("input", () => queueCaption(c.key, el.value === "" ? null : el.value));
    } else if (c.type === "color-opt") {
      const on = row.querySelector(`#${id}-on`);
      on.addEventListener("change", () => { el.disabled = !on.checked; queueCaption(c.key, on.checked ? el.value : null); });
      el.addEventListener("input", () => queueCaption(c.key, el.value));
    }
  }
  markChanged();
}

function markChanged() {
  $$(".fine .row[data-section]").forEach((r) => {
    const changed = state.detail.design[r.dataset.section] || {};
    r.classList.toggle("changed", r.dataset.key in changed);
  });
}

// ------------------------------------------------------------------ Filter

const signed = (v) => (v > 0 ? "+" : v < 0 ? "−" : "±") + de(Math.abs(v) * 100, 0);
function gradeIntensity() {
  const G = state.detail.resolved.grade;
  if (G.intensity != null) return G.intensity;
  return (state.looks || []).find((l) => l.id === G.look)?.intensity ?? 1;
}

function applyGrading(payload = state.detail.grading) {
  const doc = P.doc;
  if (!doc) return;
  const json = payload ? JSON.stringify(payload) : null;
  const onBroll = state.detail.resolved.grade.broll;
  for (const el of [doc.getElementById("base"), doc.getElementById("cine-still"), ...doc.querySelectorAll("video.broll")]) {
    if (!el) continue;
    if (json && (el.id === "base" || el.id === "cine-still" || onBroll)) el.setAttribute("data-color-grading", json);
    else el.removeAttribute("data-color-grading");
  }
}

async function loadLooks() {
  if (state.looks || state.looksLoading || !state.current) return;
  state.looksLoading = true;
  const name = state.current;
  $("#lookGrid").innerHTML = `<p class="hint">Vorschaubilder werden erzeugt … (beim ersten Mal etwa 10 Sekunden)</p>`;
  try {
    const looks = await api(`/api/projects/${name}/looks`);
    if (name === state.current) { state.looks = looks; renderGrade(); }
  } catch (e) { $("#lookGrid").innerHTML = ""; toast(e.message, true); }
  state.looksLoading = false;
}

function renderGrade() {
  const G = state.detail.resolved.grade;
  const grid = $("#lookGrid");
  if (state.looks) {
    grid.innerHTML = "";
    let group = null;
    for (const l of state.looks) {
      if (l.group !== group) {
        group = l.group;
        grid.insertAdjacentHTML("beforeend", `<div class="group-title">${esc(group)}</div>`);
      }
      const el = document.createElement("button");
      el.type = "button";
      el.className = "look" + (l.id === G.look ? " selected" : "");
      el.title = l.description;
      el.innerHTML = `<img alt="" loading="lazy"><span></span>`;
      el.querySelector("img").src = l.thumb;
      el.querySelector("span").textContent = l.name;
      el.addEventListener("click", async () => {
        try {
          await updateDesign({ grade: { look: l.id } });
          applyGrading();
          renderGrade();
        } catch (e) { toast(e.message, true); }
      });
      grid.appendChild(el);
    }
  }
  buildControls($("#look-grade"), "grade");
  const lutRow = $('#look-grade .row[data-key="lut_intensity"]');
  if (lutRow) lutRow.hidden = !G.lut;
  const auto = G.auto && Object.keys(G.auto).length ? G.auto : null;
  const names = { exposure: "Helligkeit", contrast: "Kontrast", temperature: "Wärme", tint: "Farbstich",
    blacks: "Schwarzwert", whites: "Weißwert", saturation: "Sättigung", highlights: "Lichter", shadows: "Schatten" };
  $("#gradeAutoInfo").innerHTML = auto
    ? `Automatische Korrektur aktiv: ${Object.entries(auto).map(([k, v]) => `${names[k] || k} ${signed(v)}`).join(", ")}
       · <a href="#" id="gradeAutoOff">ausschalten</a>` : "";
  $("#gradeAutoOff")?.addEventListener("click", async (e) => {
    e.preventDefault();
    await updateDesign({ grade: { auto: null } });
    applyGrading();
    renderGrade();
  });
  renderLuts();
}

function renderLuts() {
  const box = $("#lutList");
  const luts = state.media?.lut || [];
  box.innerHTML = luts.length ? "" : `<p class="hint">Noch keine eigenen LUTs.</p>`;
  for (const m of luts) {
    const el = document.createElement("div");
    el.className = "lib-item";
    el.innerHTML = `<span class="icon">◐</span><div class="li-main"><div class="li-title"></div><div class="li-meta"></div></div>
      <span class="li-used"></span><button class="icon del" ${m.used_by.length ? "disabled" : ""}
      title="${m.used_by.length ? "Wird verwendet – Löschen nicht möglich" : "Aus der Bibliothek löschen"}">✕</button>`;
    el.querySelector(".li-title").textContent = m.title;
    el.querySelector(".li-meta").textContent = `${m.size}³ · ${m.license}`;
    el.querySelector(".li-used").textContent = m.used_by.length ? `in ${m.used_by.join(", ")}` : "";
    el.querySelector(".del").addEventListener("click", async () => {
      if (!confirm(`LUT „${m.title}“ löschen?`)) return;
      try {
        await api(`/api/media/lut/${encodeURIComponent(m.id)}`, { method: "DELETE" });
        await refreshMedia();
        renderGrade();
      } catch (e) { toast(e.message, true); }
    });
    box.appendChild(el);
  }
}

async function uploadLut() {
  const file = $("#lutFile").files[0];
  if (!file) { toast("Bitte eine .cube-Datei auswählen.", true); return; }
  const fd = new FormData();
  fd.append("file", file);
  fd.append("kind", "lut");
  fd.append("title", $("#lutTitle").value.trim());
  fd.append("license", $("#lutLicense").value.trim());
  try {
    const e = await api("/api/media/upload", { method: "POST", body: fd });
    $("#lutForm").reset();
    await refreshMedia();
    await updateDesign({ grade: { lut: e.id } });
    applyGrading();
    renderGrade();
    toast(`LUT „${e.title}“ hinzugefügt und eingeschaltet.`);
  } catch (err) { toast(err.message, true); }
}

async function autoGrade() {
  const btn = $("#gradeAutoBtn");
  btn.disabled = true;
  btn.textContent = "Wird gemessen …";
  try {
    const r = await api(`/api/projects/${state.current}/grade/auto`, { method: "POST" });
    state.detail.design = r.design;
    state.detail.resolved = r.resolved;
    state.detail.grading = r.grading;
    applyGrading();
    renderGrade();
    toast(Object.keys(r.auto.adjust).length ? "Korrektur eingeschaltet." : "Das Bild ist technisch in Ordnung – nichts zu korrigieren.");
  } catch (e) { toast(e.message, true); }
  btn.disabled = false;
  btn.textContent = "Automatisch korrigieren";
}

// ------------------------------------------------------------------ Schnitt

function renderCut() {
  const d = state.detail;
  $("#cutStats").innerHTML = d.duration
    ? `Original <b>${de(d.source_duration)} s</b> → geschnitten <b>${de(d.duration)} s</b> · ${d.cuts} Schnitte`
    : "Noch kein Schnitt berechnet.";
  $("#gapSlider").value = d.cut_settings.max_gap;
  $("#gapValue").textContent = de(Number(d.cut_settings.max_gap), 2) + " s";
  $("#applyCutBtn").disabled = !state.cutDirty;

  const box = $("#transcript");
  const scroll = box.parentElement.scrollTop;
  box.innerHTML = "";
  $("#ohneText").hidden = !!d.words.length;
  $("#tab-schnitt").classList.toggle("ohne-text", !d.words.length);
  state.keptWords = [];
  state.cutEls = {};
  lastCurrentI = null;
  for (const w of d.words) {
    const s = document.createElement("span");
    s.className = "w" + (w.removed ? " removed" : "") + (w.restored ? " restored" : "");
    s.textContent = w.text;
    s.title = w.removed ? `Wird entfernt: ${w.reason}` : w.restored ? "Zurückgeholt" : w.t != null ? `bei ${fmtTime(w.t)}` : "";
    s.addEventListener("click", (e) => wordClick(e, w));
    box.appendChild(s);
    box.appendChild(document.createTextNode(" "));
    state.cutEls[w.i] = s;
    if (w.t != null && !w.removed) state.keptWords.push({ t: w.t, i: w.i });
    if (w.pause_after) {
      const [a, b] = w.pause_after;
      box.insertAdjacentHTML("beforeend", `<span class="pause" title="Diese Pause wird herausgeschnitten. Klick holt sie zurück.">⏸ ${de(b - a)} s</span> `);
      box.lastElementChild.addEventListener("click", () => Streifen.zurueckholen(a, b));
    }
  }
  box.parentElement.scrollTop = scroll;
}

async function wordClick(e, w) {
  if (e.ctrlKey || e.metaKey) {
    if (w.t != null) P.seek(w.t);
    else toast("Dieses Wort ist im aktuellen Schnitt nicht enthalten.");
    return;
  }
  try {
    await api(`/api/projects/${state.current}/words/${w.i}/toggle`, { method: "POST" });
    state.detail = await api(`/api/projects/${state.current}`);
    renderCut();
    await Streifen.neu();
  } catch (err) { toast(err.message, true); }
}

// ------------------------------------------------------------------ Hervorhebungen

const HL_NAMES = { bullet: "Bullet Point", keyword: "Schlüsselwort", zoom: "Zoom", broll: "B-Roll", animation: "Animation" };
const SRC_NAMES = { auto: "automatisch vorgeschlagen", claude: "von Claude gesetzt", manual: "von Hand bearbeitet" };

function renderHl() {
  const d = state.detail;
  const hls = d.highlights || [];
  const n = (t) => hls.filter((h) => h.type === t).length;
  const src = SRC_NAMES[d.highlights_source];
  const cnt = (t, one, many) => `<b>${n(t)}</b> ${n(t) === 1 ? one : many}`;
  $("#hlStats").innerHTML = `${cnt("bullet", "Bullet Point", "Bullet Points")} · ` +
    `${cnt("keyword", "Schlüsselwort", "Schlüsselwörter")} · ${cnt("zoom", "Zoom", "Zooms")} · ` +
    `${cnt("broll", "B-Roll", "B-Rolls")} · ${cnt("animation", "Animation", "Animationen")}${src ? ` <span class="src">· ${src}</span>` : ""}`;
  const missing = hls.filter((h) => h.type === "broll" && !h.media && h.query).length;
  $("#hlBrollAuto").hidden = !missing;
  $("#hlBrollAuto").textContent = missing === 1 ? "Fehlenden Clip suchen" : `${missing} fehlende Clips suchen`;

  // Liste, nach Zeit im Schnitt
  const list = $("#hlList");
  list.innerHTML = hls.length ? "" :
    `<p class="hint">Noch keine Hervorhebungen. „Automatisch vorschlagen“ oder Wörter im Transkript markieren.</p>`;
  const sorted = [...hls].sort((a, b) => (a.t ?? 1e9) - (b.t ?? 1e9) || (a.from ?? 0) - (b.from ?? 0));
  for (const h of sorted) list.appendChild(hlItem(h));

  // Transkript mit Markierungen
  const box = $("#hlTranscript");
  const scroll = box.closest(".tab").scrollTop;
  box.innerHTML = "";
  state.hlEls = {};
  lastCurrentI = null;
  const cls = {};
  for (const h of hls) for (let k = h.from; k <= h.to; k++) (cls[k] ||= new Set()).add("hl-" + h.type);
  for (const w of d.words) {
    const s = document.createElement("span");
    s.className = "w" + (w.removed ? " removed" : "") + (cls[w.i] ? " " + [...cls[w.i]].join(" ") : "");
    s.textContent = w.text;
    s.addEventListener("click", (e) => hlWordClick(e, w));
    box.appendChild(s);
    box.appendChild(document.createTextNode(" "));
    state.hlEls[w.i] = s;
  }
  box.closest(".tab").scrollTop = scroll;
  updateSelUi();
  renderHook();
}

function hlItem(h) {
  const el = document.createElement("div");
  el.className = `hl-item ${h.type}` + (h.t == null ? " gone" : "");
  el.innerHTML = `
    <div class="hl-top">
      <span class="tag">${HL_NAMES[h.type]}</span>
      <span class="time">${h.t != null ? fmtTime(h.t) : "herausgeschnitten"}</span>
      <button class="icon jump" title="In der Vorschau zu dieser Stelle springen" ${h.t == null ? "disabled" : ""}>▶</button>
      <button class="icon del" title="Löschen">✕</button>
    </div>
    ${h.type === "bullet" ? `<div class="hl-edit"><input class="num" type="number" min="1" max="99" placeholder="–"
        title="Nummer (leer = ohne Nummer)"><input class="txt" type="text" maxlength="120" title="Text auf der Karte"></div>` : ""}
    ${h.type === "zoom" ? `<div class="hl-edit"><select class="mode"><option value="punch">Punch-in (schnell)</option>
        <option value="push">Weicher Zoom</option></select></div>` : ""}
    ${h.type === "broll" ? `<div class="br-edit">
        <button class="br-thumb" title="Clip wählen">${h.clip ? `<img src="${esc(h.clip.thumb)}" alt="">` : "<span>Clip<br>wählen</span>"}</button>
        <div class="br-fields">
          <input class="query" type="text" maxlength="80" placeholder="Suchbegriff" title="Suchbegriff für die Clip-Suche">
          <div class="hl-edit"><select class="mode" title="Darstellung dieses Clips">
            <option value="">Wie eingestellt</option><option value="full">Vollbild</option><option value="card">Karte</option></select>
            <select class="len" title="Wie lange der Clip zu sehen ist">
              <option value="">Länge: automatisch</option><option value="clip">Ganzer Clip</option>
              ${[1.5, 2, 3, 4, 5, 6, 8, 10].map((n) => `<option value="${n}">${de(n, n % 1 ? 1 : 0)} s</option>`).join("")}
            </select>
            <button class="btn small pick">Clip wählen …</button></div>
          <div class="clip-title"></div>
        </div></div>` : ""}
    ${h.type === "animation" ? animEditHtml(h) : ""}
    <div class="spoken"></div>`;
  el.querySelector(".spoken").textContent = h.at != null ? h.spoken : `„${h.spoken}“`;
  const change = (patch) => saveHighlights(state.detail.highlights.map((x) => (x.id === h.id ? { ...x, ...patch } : x)));
  if (h.type === "bullet") {
    const txt = el.querySelector(".txt"), num = el.querySelector(".num");
    txt.value = h.text || "";
    num.value = h.number ?? "";
    txt.addEventListener("change", () => change({ text: txt.value }));
    num.addEventListener("change", () => change({ number: num.value === "" ? null : Number(num.value) }));
  }
  if (h.type === "zoom") {
    const mode = el.querySelector(".mode");
    mode.value = h.mode || "punch";
    mode.addEventListener("change", () => change({ mode: mode.value }));
  }
  if (h.type === "broll") {
    const q = el.querySelector(".query"), mode = el.querySelector(".mode");
    q.value = h.query || "";
    mode.value = h.mode || "";
    const len = el.querySelector(".len");
    if (typeof h.length === "number" && ![...len.options].some((o) => Number(o.value) === h.length))
      len.add(new Option(`${de(h.length)} s`, String(h.length)));  // eigene Zahl (z. B. von Claude gesetzt)
    len.value = h.length == null ? "" : String(h.length);
    len.addEventListener("change", () => change({ length: len.value === "" ? null : len.value === "clip" ? "clip" : Number(len.value) }));
    const tooLong = h.clip && typeof h.length === "number" && h.length > h.clip.duration;
    el.querySelector(".clip-title").textContent = h.clip ? `${h.clip.title} · ${fmtDur(h.clip.duration)}${h.clip.vertical ? " · hochkant" : ""}` +
      (tooLong ? ` · Clip ist nur ${fmtDur(h.clip.duration)} lang` : "")
      : h.media ? "Clip fehlt in der Bibliothek" : "Noch kein Clip – wird nicht eingeblendet";
    q.addEventListener("change", () => change({ query: q.value }));
    mode.addEventListener("change", () => change({ mode: mode.value || null }));
    el.querySelector(".pick").addEventListener("click", () => openBroll(h));
    el.querySelector(".br-thumb").addEventListener("click", () => openBroll(h));
  }
  if (h.type === "animation") bindAnimEdit(el, h, change);
  el.querySelector(".jump").addEventListener("click", () => { if (h.t != null) P.seek(h.t - 0.3); });
  el.querySelector(".del").addEventListener("click", () =>
    saveHighlights(state.detail.highlights.filter((x) => x.id !== h.id)));
  el.addEventListener("mouseenter", () => focusWords(h, true));
  el.addEventListener("mouseleave", () => focusWords(h, false));
  return el;
}

// Animation: Vorlage, Text, Darstellung, Länge; weitere Werte der Vorlage (Icon, Farben …) aufklappbar
const animTemplate = (id) => (state.anims || []).find((t) => t.id === id) || (state.anims || [])[0];
function animEditHtml(h) {
  const t = animTemplate(h.template);
  if (!t) return `<div class="hint">Keine Animations-Vorlagen gefunden (pipeline/anim).</div>`;
  const extra = t.vars.filter((v) => v.id !== "text");
  return `<div class="an-edit">
      <div class="hl-edit"><input class="txt an-text" type="text" maxlength="40" title="Text der Animation"></div>
      <div class="hl-edit">
        ${state.anims.length > 1 ? `<select class="an-tpl" title="Animation">${state.anims.map((a) =>
          `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</select>` : `<span class="an-name">${esc(t.name)}</span>`}
        <select class="an-mode" title="Darstellung"><option value="full">Vollbild</option><option value="overlay">Über dem Video</option></select>
        <select class="an-len" title="Wie lange die Animation zu sehen ist">
          <option value="">Länge: ${de(t.duration)} s</option>
          ${[2.5, 3, 3.5, 5, 6, 8].map((n) => `<option value="${n}">${de(n, n % 1 ? 1 : 0)} s</option>`).join("")}
        </select></div>
      <div class="an-pos">
        <label><span>Links ↔ Rechts</span><input type="range" class="an-x" min="-500" max="500" step="5"><b class="an-xv"></b></label>
        <label><span>Oben ↕ Unten</span><input type="range" class="an-y" min="-900" max="900" step="5"><b class="an-yv"></b></label>
        <button type="button" class="btn small an-center" title="Zurück an die automatische Position">Position zurücksetzen</button>
      </div>
      <details class="an-more"><summary>Aussehen anpassen</summary><div class="an-vars">
        ${extra.map((v) => `<label class="an-var"><span>${esc(v.label)}</span>${
          v.type === "select" ? `<select data-var="${v.id}">${v.options.map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("")}</select>`
          : v.type === "color" ? `<input type="color" data-var="${v.id}">`
          : v.type === "number" ? `<input type="number" data-var="${v.id}" min="${v.min ?? ""}" max="${v.max ?? ""}">`
          : `<input type="text" data-var="${v.id}" maxlength="${v.max || 40}">`}</label>`).join("")}
        <button type="button" class="btn small an-reset">Standard wiederherstellen</button>
      </div></details></div>`;
}

function bindAnimEdit(el, h, change) {
  const t = animTemplate(h.template);
  if (!t) return;
  const vars = h.vars || {};
  const txt = el.querySelector(".an-text"), mode = el.querySelector(".an-mode"), len = el.querySelector(".an-len");
  const textVar = t.vars.find((v) => v.id === "text");
  txt.value = h.text || "";
  txt.placeholder = textVar ? textVar.default : "";
  txt.addEventListener("change", () => change({ text: txt.value }));
  mode.value = h.mode || "full";
  mode.addEventListener("change", () => change({ mode: mode.value }));
  if (typeof h.length === "number" && ![...len.options].some((o) => Number(o.value) === h.length))
    len.add(new Option(`${de(h.length)} s`, String(h.length)));
  len.value = h.length == null ? "" : String(h.length);
  len.addEventListener("change", () => change({ length: len.value === "" ? null : Number(len.value) }));
  const tpl = el.querySelector(".an-tpl");
  if (tpl) {
    tpl.value = t.id;
    tpl.addEventListener("change", () => change({ template: tpl.value, vars: {} }));
  }
  for (const inp of el.querySelectorAll("[data-var]")) {
    const v = t.vars.find((x) => x.id === inp.dataset.var);
    const def = h.mode === "overlay" && v.overlay != null ? v.overlay : v.default;
    const cur = vars[v.id] ?? def;
    inp.value = v.type === "color" && !/^#[0-9a-f]{6}$/i.test(cur) ? "#ffffff" : cur;
    inp.addEventListener("change", () => change({ vars: { ...vars, [v.id]: v.type === "number" ? Number(inp.value) : inp.value } }));
  }
  el.querySelector(".an-reset").addEventListener("click", () => change({ vars: {} }));
  // Position: Schieberegler verschieben die Animation in der Vorschau sofort, gespeichert wird beim Loslassen
  const sx = el.querySelector(".an-x"), sy = el.querySelector(".an-y");
  const label = (n, neg, pos0) => (n ? `${Math.abs(n)} px ${n < 0 ? neg : pos0}` : "Mitte");
  const show = () => {
    el.querySelector(".an-xv").textContent = label(Number(sx.value), "links", "rechts");
    el.querySelector(".an-yv").textContent = Number(sy.value) ? label(Number(sy.value), "höher", "tiefer") : "automatisch";
  };
  sx.value = h.x || 0;
  sy.value = h.y || 0;
  show();
  const live = () => {  // Ebene dieser Animation in der Vorschau direkt verschieben; Endbild zeigen, wenn sie gerade nicht läuft
    const w = P.doc?.querySelector(`.an-wrap[data-item="${h.id}"]`);
    if (!w) return;
    for (const slot of w.querySelectorAll(".hp-slot, [data-slot]")) {
      slot.style.left = sx.value + "px";
      slot.style.top = (Number(w.dataset.cy0) + Number(sy.value)) + "px";
    }
    if (getComputedStyle(w).visibility === "hidden" && h.t != null) {
      P.pause();
      P.seek(h.t + Math.min(3, (h.length || t.duration) - 0.4));
    }
  };
  for (const s of [sx, sy]) {
    s.addEventListener("input", () => { show(); live(); });
    s.addEventListener("change", () => change({ x: Number(sx.value), y: Number(sy.value) }));
  }
  el.querySelector(".an-center").addEventListener("click", () => { sx.value = 0; sy.value = 0; show(); live(); change({ x: 0, y: 0 }); });
  if (Object.keys(vars).length) el.querySelector(".an-more").open = true;
}

function focusWords(h, on) {
  for (let k = h.from; k <= h.to; k++) state.hlEls[k]?.classList.toggle("focus", on);
}

function hlWordClick(e, w) {
  if (e.ctrlKey || e.metaKey) {
    if (w.t != null) P.seek(w.t);
    else toast("Dieses Wort ist im aktuellen Schnitt nicht enthalten.");
    return;
  }
  if (e.shiftKey && state.hlAnchor != null) {
    state.hlSel = { a: Math.min(state.hlAnchor, w.i), b: Math.max(state.hlAnchor, w.i) };
  } else if (state.hlSel && state.hlSel.a === w.i && state.hlSel.b === w.i) {
    state.hlSel = null;  // erneuter Klick hebt die Markierung auf
    state.hlAnchor = null;
  } else {
    state.hlAnchor = w.i;
    state.hlSel = { a: w.i, b: w.i };
  }
  updateSelUi();
}

function updateSelUi() {
  Object.values(state.hlEls).forEach((el) => el.classList.remove("sel"));
  const s = state.hlSel;
  if (s) for (let k = s.a; k <= s.b; k++) state.hlEls[k]?.classList.add("sel");
  $$("#tab-hl [data-add]").forEach((b) => (b.disabled = !s));
  if (!s) { $("#hlSelLabel").textContent = "Wörter im Transkript markieren …"; return; }
  const ws = state.detail.words.slice(s.a, s.b + 1).map((w) => w.text);
  const short = ws.length > 7 ? [...ws.slice(0, 4), "…", ...ws.slice(-2)] : ws;
  $("#hlSelLabel").textContent = `„${short.join(" ")}“ (${ws.length} ${ws.length === 1 ? "Wort" : "Wörter"})`;
}

// Hook-Titel: Felder füllen (nicht während der Eingabe überschreiben) und gebündelt speichern
function renderHook() {
  const d = state.detail, h = d.hook || {};
  const set = (el, v) => { if (document.activeElement !== el) el.value = v; };
  set($("#hookTitle"), h.title || "");
  set($("#hookSub"), h.subtitle || "");
  set($("#hookDur"), h.duration ? String(Math.round(h.duration)) : "");
  $("#hookDel").disabled = !d.hook;
  const off = d.resolved && d.resolved.hook && !d.resolved.hook.enabled;
  $("#hookInfo").textContent = !d.hook ? "kein Hook" : off ? "unter „Hook-Titel“ ausgeschaltet"
    : d.hook_end != null ? `sichtbar 0 – ${de(d.hook_end)} s` : "";
}

const saveHook = debounce(async () => {
  const body = { title: $("#hookTitle").value, subtitle: $("#hookSub").value, duration: $("#hookDur").value || null };
  try {
    const r = await api(`/api/projects/${state.current}/hook`, { method: "PUT", body });
    state.detail.hook = r.hook;
    state.detail.hook_end = r.hook_end;
    renderHook();
    reloadPlayerSoon();
  } catch (e) { toast(e.message, true); }
}, 500);

const stripComputed = ({ spoken, t, t_end, clip, ...rest }) => rest;
async function saveHighlights(items) {
  try {
    const r = await api(`/api/projects/${state.current}/highlights`, { method: "PUT", body: { items: items.map(stripComputed) } });
    state.detail.highlights = r.highlights;
    state.detail.highlights_source = r.highlights_source;
    renderHl();
    reloadPlayerSoon();
  } catch (e) { toast(e.message, true); }
}

async function addHighlight(type) {
  const s = state.hlSel;
  if (!s) return;
  const d = state.detail;
  const item = { type, from: s.a, to: s.b };
  if (type === "bullet") {
    const text = d.words.slice(s.a, s.b + 1).map((w) => w.text).join(" ").replace(/[.,;:!?]+$/, "");
    item.text = text.charAt(0).toUpperCase() + text.slice(1);
    item.number = d.highlights.filter((h) => h.type === "bullet" && h.from < s.a && h.number != null).length + 1;
  }
  if (type === "zoom") item.mode = "punch";
  if (type === "broll") {  // Startwert für die Suche: die markierten Wörter ohne Satzzeichen
    item.query = d.words.slice(s.a, s.b + 1).map((w) => w.text.replace(/[.,;:!?„“"]/g, "")).slice(0, 4).join(" ");
    item.lang = d.lang || "de";
  }
  if (type === "animation") {  // Startwert für den Text: die markierten Wörter (kurz) ohne Satzzeichen
    const t = (state.anims || [])[0];
    if (!t) { toast("Keine Animations-Vorlagen gefunden (pipeline/anim).", true); return; }
    item.template = t.id;
    item.text = d.words.slice(s.a, s.b + 1).map((w) => w.text.replace(/[.,;:!?„“"]/g, "")).slice(0, 3).join(" ").slice(0, 40);
    item.mode = "full";
  }
  state.hlSel = null;
  state.hlAnchor = null;
  await saveHighlights([...(d.highlights || []), item]);
  if (type === "broll") {
    const added = state.detail.highlights.find((h) => h.type === "broll" && h.from === item.from && h.to === item.to);
    if (added) openBroll(added);
    return;
  }
  if (type === "animation") {  // Text gleich zum Ändern anbieten
    const added = state.detail.highlights.find((h) => h.type === "animation" && h.from === item.from && h.to === item.to);
    const el = added && [...$$("#hlList .hl-item.animation")].find((x) => x.querySelector(".spoken").textContent === `„${added.spoken}“`);
    el?.querySelector(".an-text")?.select();
  }
  if (type === "bullet") {  // Kartentext gleich zum Kürzen anbieten
    const added = state.detail.highlights.find((h) => h.type === "bullet" && h.from === item.from && h.to === item.to);
    const el = added && [...$$("#hlList .hl-item.bullet")].find((x) => x.querySelector(".spoken").textContent === `„${added.spoken}“`);
    el?.querySelector(".txt")?.select();
  }
  toast(`${HL_NAMES[type]} hinzugefügt.`);
}

let autoArmed = null;
async function autoHighlights() {
  const btn = $("#hlAutoBtn");
  if ((state.detail.highlights || []).length && !autoArmed) {  // erst beim zweiten Klick ersetzen
    btn.textContent = "Bisherige ersetzen? Nochmal klicken";
    btn.classList.add("warn");
    autoArmed = setTimeout(() => { autoArmed = null; btn.textContent = "Automatisch vorschlagen"; btn.classList.remove("warn"); }, 4000);
    return;
  }
  clearTimeout(autoArmed);
  autoArmed = null;
  btn.textContent = "Automatisch vorschlagen";
  btn.classList.remove("warn");
  try {
    const r = await api(`/api/projects/${state.current}/highlights/auto`, { method: "POST" });
    state.detail.highlights = r.highlights;
    state.detail.highlights_source = r.highlights_source;
    renderHl();
    reloadPlayer(true);
    toast(`${r.highlights.length} Vorschläge gefunden.`);
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ B-Roll-Suche (Pixabay)

const br = { item: null, page: 1 };

function openBroll(h) {
  br.item = h;
  br.gewaehlt = false;
  $("#brSpoken").textContent = `Stelle: ${h.at != null ? "ohne Text" : `„${h.spoken}“`}${h.t != null ? ` bei ${fmtTime(h.t)}` : ""}`;
  $("#brQuery").value = h.query || "";
  $("#brLang").value = h.lang || state.detail.lang || "de";
  $("#brResults").innerHTML = "";
  $("#brTotal").textContent = "";
  $("#brMore").hidden = true;
  $("#brNone").hidden = !h.media;
  renderBrLib();
  $("#brollDialog").showModal();
  if (h.query) searchBroll();
  else $("#brQuery").focus();
}

function renderBrLib() {
  const lib = state.media?.broll || [];
  $("#brLibWrap").hidden = !lib.length;
  const box = $("#brLib");
  box.innerHTML = "";
  for (const c of lib) {
    box.appendChild(brCard({ thumb: c.thumb, preview: c.url, title: c.title, duration: c.duration, width: c.width,
      height: c.height, chosen: c.id === br.item.media }, () => chooseClip(c.id)));
  }
}

function qualityBadge(w, h) {
  const up = 1080 / Math.max(1, Math.min(w, h * 9 / 16));  // Vergrößerung im 9:16-Vollbild
  if (up <= 1.25) return `<span class="b ok" title="Bleibt im Vollbild scharf">${h > w ? "Hochkant" : "4K"}</span>`;
  if (up <= 1.9) return `<span class="b" title="Im Vollbild etwas weicher, als Karte scharf">HD</span>`;
  return `<span class="b warn" title="Wird im Vollbild unscharf – besser als Karte">klein</span>`;
}

function brCard(c, onPick) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "br-card" + (c.chosen ? " chosen" : "");
  el.innerHTML = `<img loading="lazy" alt="">
    <div class="badges">${qualityBadge(c.width, c.height)}<span class="b">${fmtDur(c.duration)}</span>
      ${c.ai ? `<span class="b warn" title="Von Pixabay als KI-generiert markiert">KI</span>` : ""}
      ${c.inLib ? `<span class="b ok">✓ Bibliothek</span>` : ""}${c.chosen ? `<span class="b ok">gewählt</span>` : ""}</div>
    <div class="cap"></div>`;
  el.querySelector("img").src = c.thumb || "";
  el.querySelector(".cap").textContent = c.title;
  el.title = c.title;
  let vid = null;
  el.addEventListener("mouseenter", () => {  // Vorschau beim Darüberfahren
    if (!c.preview || vid) return;
    vid = document.createElement("video");
    Object.assign(vid, { src: c.preview, muted: true, loop: true, autoplay: true, playsInline: true });
    el.prepend(vid);
  });
  el.addEventListener("mouseleave", () => { vid?.remove(); vid = null; });
  el.addEventListener("click", () => onPick(el));
  return el;
}

async function searchBroll(more = false) {
  const q = $("#brQuery").value.trim();
  if (!q) return;
  br.page = more ? br.page + 1 : 1;
  const box = $("#brResults");
  if (!more) box.innerHTML = `<p class="hint">Suche läuft …</p>`;
  try {
    const r = await api(`/api/media/pixabay?q=${encodeURIComponent(q)}&lang=${$("#brLang").value}&page=${br.page}`);
    if (!more) box.innerHTML = "";
    $("#brTotal").textContent = `· ${r.total} bei Pixabay`;
    if (!r.hits.length && !more) box.innerHTML = `<p class="hint">Nichts gefunden. Anderer Begriff oder andere Sprache?</p>`;
    for (const h of r.hits) {
      box.appendChild(brCard({ thumb: h.thumb, preview: h.preview, title: h.tags, duration: h.duration, width: h.width,
        height: h.height, ai: h.ai, inLib: h.in_library, chosen: br.item.media === `pixabay-${h.id}` },
      (el) => addAndChoose(h, el)));
    }
    $("#brMore").hidden = r.hits.length < 24 || br.page * 24 >= r.total;
  } catch (e) { box.innerHTML = ""; toast(e.message, true); }
}

async function addAndChoose(hit, el) {
  if (el.classList.contains("loading")) return;
  el.classList.add("loading");
  try {
    const e = await api("/api/media/pixabay", { method: "POST", body: { id: hit.id, query: $("#brQuery").value.trim() } });
    state.media = await api("/api/media");
    await chooseClip(e.id);
  } catch (err) { toast(err.message, true); }
  el.classList.remove("loading");
}

async function uploadOwnBroll() {
  const file = $("#brOwnFile").files[0];
  if (!file) { toast("Bitte ein Video oder Bild auswählen.", true); return; }
  const btn = $("#brOwnUpload");
  const fd = new FormData();
  fd.append("file", file);
  fd.append("kind", "broll");
  fd.append("title", $("#brOwnTitle").value.trim());
  fd.append("license", $("#brOwnLicense").value.trim());
  btn.disabled = true;
  btn.textContent = "Wird umgewandelt …";
  try {
    const e = await api("/api/media/upload", { method: "POST", body: fd });
    state.media = await api("/api/media");
    $("#brOwnFile").value = "";
    $("#brOwnTitle").value = "";
    await chooseClip(e.id);
  } catch (err) { toast(err.message, true); }
  btn.disabled = false;
  btn.textContent = "Hochladen & einsetzen";
}

async function chooseClip(mediaId) {
  const it = br.item;
  const patch = { media: mediaId, query: $("#brQuery").value.trim() || it.query, lang: $("#brLang").value };
  br.gewaehlt = true;
  $("#brollDialog").close();
  await saveHighlights(state.detail.highlights.map((x) => (x.id === it.id ? { ...x, ...patch } : x)));
  renderLibrary();
  toast(mediaId ? "Clip übernommen." : "Clip entfernt – an dieser Stelle wird nichts eingeblendet.");
}

// ------------------------------------------------------------------ Ton und Bibliothek

let sound = null, soundBtn = null;
function stopSound() {
  sound?.pause();
  sound = null;
  if (soundBtn) { soundBtn.textContent = "▶"; soundBtn.classList.remove("on"); }
  soundBtn = null;
}
function playUrl(url, btn) {
  const again = soundBtn === btn;
  stopSound();
  if (again || !url) return;  // zweiter Klick stoppt
  sound = new Audio(url);
  sound.volume = 0.8;
  sound.addEventListener("ended", stopSound);
  sound.play().catch((e) => { toast("Abspielen nicht möglich: " + e.message, true); stopSound(); });
  soundBtn = btn;
  btn.textContent = "■";
  btn.classList.add("on");
}
function playMedia(kind, id, btn) {
  const m = (state.media?.[kind] || []).find((x) => x.id === id);
  if (!m) { toast(kind === "music" ? "Kein Musikstück gewählt." : "Nichts gewählt."); return; }
  playUrl(m.url, btn);
}
const groupTurn = {};
function playGroup(group, btn) {  // jeder neue Klick spielt den nächsten Take der Gruppe, ■ stoppt
  if (soundBtn === btn) { stopSound(); return; }
  const takes = (state.media?.sfx || []).filter((x) => x.group === group);
  if (!takes.length) { toast("Kein Effekt gewählt."); return; }
  const k = groupTurn[group] = ((groupTurn[group] ?? -1) + 1) % takes.length;
  playUrl(takes[k].url, btn);
}
const dB = (v) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v)} dB`;
function groupOptions() {
  const sfx = state.media?.sfx || [];
  const opts = Object.entries(state.media?.groups || {})
    .map(([g, label]) => [g, label, sfx.filter((x) => x.group === g).length])
    .filter(([, , n]) => n > 0)
    .map(([g, label, n]) => [g, `${label} · ${n} ${n === 1 ? "Take" : "Takes"}`]);
  return [["none", "Kein Effekt"], ...opts];
}
const musicOptions = () => [["", "Keine Musik"],
  ...(state.media?.music || []).map((m) => [m.id, `${m.title} (${fmtDur(m.duration)})`])];

let libKind = "music";
function renderLibrary() {
  const box = $("#libList");
  if (!box || !state.media) return;
  $$("#libTabs button").forEach((b) => {
    const n = state.media[b.dataset.lib].length;
    b.classList.toggle("active", b.dataset.lib === libKind);
    b.textContent = `${{ music: "Musik", sfx: "Effekte", broll: "B-Roll" }[b.dataset.lib]} (${n})`;
  });
  box.innerHTML = "";
  let items = state.media[libKind];
  if (!items.length) {
    box.innerHTML = `<p class="hint">${libKind === "music" ? "Noch keine Musik. Unten „Neue Sounds suchen“ mit Art „Musik“ oder eine eigene Datei hinzufügen."
      : libKind === "broll" ? "Noch keine Clips. B-Roll wählst du im Reiter „Hervorhebungen“ – eigene Videos und Bilder lädst du unten bei „Eigene Datei hinzufügen“ hoch." : "Keine Effekte."}</p>`;
    return;
  }
  if (libKind === "sfx") items = [...items].sort((a, b) => (a.group || "").localeCompare(b.group || "") || a.title.localeCompare(b.title));
  let lastGroup = null;
  for (const m of items) {
    if (libKind === "sfx" && m.group !== lastGroup) {
      lastGroup = m.group;
      box.insertAdjacentHTML("beforeend", `<div class="group-title">${esc(state.media.groups[m.group] || m.group)}</div>`);
    }
    box.appendChild(libItem(m));
  }
}

function libItem(m) {
  const el = document.createElement("div");
  el.className = "lib-item";
  const lead = libKind === "broll" ? `<img class="lib-thumb" alt="">` : `<button class="icon play" title="Anhören">▶</button>`;
  el.innerHTML = `${lead}
    <div class="li-main"><div class="li-title"></div><div class="li-meta"></div></div>
    <span class="li-used"></span>
    <button class="icon del" title="${m.used_by.length ? "Wird verwendet – Löschen nicht möglich" : "Aus der Bibliothek löschen"}"
      ${m.used_by.length ? "disabled" : ""}>✕</button>`;
  el.querySelector(".li-title").textContent = m.title || m.id;
  const lic = m.license_url ? `<a href="${esc(m.license_url)}" target="_blank" rel="noopener">${esc(m.license)}</a>` : esc(m.license);
  const src = m.page_url ? `<a href="${esc(m.page_url)}" target="_blank" rel="noopener">${esc(m.source)}</a>` : esc(m.source);
  el.querySelector(".li-meta").innerHTML = [fmtDur(m.duration), m.author ? esc(m.author) : "", src, lic].filter(Boolean).join(" · ");
  el.querySelector(".li-used").textContent = m.used_by.length ? `in ${m.used_by.join(", ")}` : "";
  if (libKind === "broll") el.querySelector(".lib-thumb").src = m.thumb || "";
  else el.querySelector(".play").addEventListener("click", (e) => playUrl(m.url, e.currentTarget));
  el.querySelector(".del").addEventListener("click", async () => {
    if (!confirm(`„${m.title || m.id}“ aus der Bibliothek löschen? Die Datei wird entfernt.`)) return;
    try {
      await api(`/api/media/${libKind}/${encodeURIComponent(m.id)}`, { method: "DELETE" });
      await refreshMedia();
      toast("Gelöscht.");
    } catch (e) { toast(e.message, true); }
  });
  return el;
}

async function refreshMedia() {
  state.media = await api("/api/media");
  renderLibrary();
  if (state.detail) renderSound();
}

function fillGroupSelect(sel) {
  sel.innerHTML = Object.entries(state.media?.groups || {}).map(([g, l]) => `<option value="${g}">${esc(l)}</option>`).join("");
}

async function searchOv() {
  const q = $("#ovQuery").value.trim(), kind = $("#ovKind").value;
  if (!q) return;
  const box = $("#ovResults");
  box.innerHTML = `<p class="hint">Suche läuft …</p>`;
  try {
    const r = await api(`/api/media/openverse?q=${encodeURIComponent(q)}&kind=${kind}`);
    box.innerHTML = r.hits.length ? "" : `<p class="hint">Nichts Passendes (CC0, ${kind === "sfx" ? "bis 10 s" : "ab 20 s"}) gefunden.</p>`;
    for (const h of r.hits) {
      const el = document.createElement("div");
      el.className = "lib-item";
      el.innerHTML = `<button class="icon play" title="Anhören">▶</button>
        <div class="li-main"><div class="li-title"></div><div class="li-meta"></div></div>
        <button class="btn small add-ov">${h.in_library ? "✓ In Bibliothek" : "Hinzufügen"}</button>`;
      el.querySelector(".li-title").textContent = h.title || "(ohne Titel)";
      el.querySelector(".li-meta").innerHTML = [fmtDur(h.duration), esc(h.author),
        h.page_url ? `<a href="${esc(h.page_url)}" target="_blank" rel="noopener">${esc(h.source || "Quelle")}</a>` : esc(h.source),
        "CC0"].filter(Boolean).join(" · ");
      el.querySelector(".play").addEventListener("click", (e) => playUrl(h.url, e.currentTarget));
      const add = el.querySelector(".add-ov");
      add.disabled = h.in_library;
      add.addEventListener("click", async () => {
        add.disabled = true;
        add.textContent = "Lädt …";
        try {
          await api("/api/media/openverse", { method: "POST", body: { id: h.id, kind, group: $("#ovGroup").value } });
          add.textContent = "✓ In Bibliothek";
          libKind = kind;
          await refreshMedia();
          toast(kind === "music" ? "Musik hinzugefügt – oben unter „Musikstück“ wählbar." : "Effekt hinzugefügt.");
        } catch (e) { add.disabled = false; add.textContent = "Hinzufügen"; toast(e.message, true); }
      });
      box.appendChild(el);
    }
  } catch (e) { box.innerHTML = ""; toast(e.message, true); }
}

async function uploadOwn() {
  const file = $("#ownFile").files[0];
  if (!file) { toast($("#ownKind").value === "broll" ? "Bitte ein Video oder Bild auswählen." : "Bitte eine Audiodatei auswählen.", true); return; }
  const fd = new FormData();
  fd.append("file", file);
  fd.append("kind", $("#ownKind").value);
  fd.append("title", $("#ownTitle").value.trim());
  fd.append("license", $("#ownLicense").value.trim());
  fd.append("group", $("#ownGroup").value);
  try {
    toast($("#ownKind").value === "broll" ? "Wird umgewandelt – kann bei langen Videos etwas dauern …" : "Wird hinzugefügt …");
    await api("/api/media/upload", { method: "POST", body: fd });
    const kind = $("#ownKind").value;
    $("#ownForm").reset();
    $("#ownKind").dispatchEvent(new Event("change"));  // Dateiauswahl und Gruppe wieder passend zur Art
    libKind = kind;
    await refreshMedia();
    toast("Datei hinzugefügt.");
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ Rendern / Export

function renderExport() {
  const d = state.detail;
  const box = $("#renderResult");
  if (!d.export) { box.innerHTML = `<span class="hint">Noch nicht gerendert.</span>`; return; }
  const when = new Date(d.export_mtime * 1000).toLocaleString("de-DE");
  box.innerHTML = `<div>Letzter Export: ${when} · <a href="${d.export}?v=${d.export_mtime}" target="_blank">öffnen</a></div>`;
}

// ------------------------------------------------------------------ Aufträge

async function pollJobs() {
  let list = [];
  try { list = await api("/api/jobs"); } catch { return; }
  const byProject = Object.fromEntries(list.map((j) => [j.project, j]));
  if (state.jobsSeen) {
    for (const j of list) {
      const prev = state.jobs[j.project];
      if (prev && prev.status === "running" && j.status !== "running") jobFinished(j);
    }
  }
  state.jobs = byProject;
  state.jobsSeen = true;
  // neues Projekt in Vorbereitung: sobald sein Ordner existiert, als „wird vorbereitet …“ in der Liste zeigen
  if (list.some((j) => j.kind === "new" && j.status === "running" && !state.projects.some((p) => p.name === j.project))) {
    loadProjects();
  }

  const show = list.find((j) => j.status === "running" && j.project === state.current)
    || list.find((j) => j.status === "running")
    || (byProject[state.current]?.status === "error" ? byProject[state.current] : null);
  const box = $("#jobBox");
  if (show) {
    box.hidden = false;
    box.classList.toggle("error", show.status === "error");
    $("#jobTitle").textContent = show.title + (show.project !== state.current ? ` (${show.project})` : "");
    $("#jobStep").textContent = show.status === "error" ? "– fehlgeschlagen" : `– ${show.step} · ${Math.round(show.progress)} %`;
    $("#jobBar").style.width = `${show.status === "error" ? 100 : show.progress}%`;
  } else {
    box.hidden = true;
  }
  const busy = byProject[state.current]?.status === "running";
  $("#renderBtn").disabled = busy || !state.current;
  const refBusy = byProject[REF_JOB]?.status === "running";
  $("#refFetch").disabled = refBusy;
  $("#refUpload").disabled = refBusy;
  const applyBtn = $("#refApply");
  if (applyBtn) applyBtn.disabled = busy || !state.current;
  $("#applyCutBtn").disabled = busy || !state.cutDirty;
}

async function jobFinished(j) {
  if (j.status === "error") {
    toast(`${j.title} fehlgeschlagen:\n${j.error.split("\n")[0]}`, true);
    return;
  }
  if (j.kind === "new") {
    await loadProjects();
    toast(`Projekt „${j.project}“ ist fertig vorbereitet.`);
    await openProject(j.project);
  } else if (j.project === state.current && j.kind === "cut") {
    toast("Schnitt angewendet.");
    await openProject(j.project);
  } else if (j.kind === "broll") {
    const r = j.result || {};
    toast(`${r.found ?? 0} Clip(s) geladen.` + (r.missing?.length ? `\nNichts gefunden für: ${r.missing.join(", ")}` : ""), !!r.missing?.length);
    await refreshMedia();
    if (j.project === state.current) {
      state.detail = await api(`/api/projects/${j.project}`);
      renderHl();
      reloadPlayer(true);
    }
  } else if (j.kind === "cutout") {
    toast("Person freigestellt.");
    if (j.project === state.current) {
      state.detail = await api(`/api/projects/${j.project}`);
      renderFine();
      reloadPlayer(true);
    }
  } else if (j.kind === "ref") {
    toast("Referenz analysiert.");
    await loadRefs(j.result?.id);
  } else if (j.kind === "refapply") {
    const m = j.result?.match;
    toast("Stil der Referenz übernommen." + (m ? `\nFarbabstand zur Referenz: ${de(m.before)} → ${de(m.after)}` : ""));
    await refreshStyles();
    if (j.project === state.current) await openProject(j.project);
    loadRefs();
  } else if (j.kind === "render") {
    toast(`Video fertig: ${j.result.path}`);
    if (j.project === state.current) {
      state.detail = await api(`/api/projects/${j.project}`);
      renderExport();
    }
  }
}

// ------------------------------------------------------------------ Referenzvideos

const REF_JOB = "Referenz";

async function loadRefs(selectId) {
  try { state.refs = await api("/api/refs"); } catch (e) { toast(e.message, true); return; }
  if (selectId) state.refSel = selectId;
  if (state.refSel && !state.refs.some((r) => r.id === state.refSel)) state.refSel = null;
  if (!state.refSel && state.refs.length) state.refSel = state.refs[0].id;
  renderRefs();
}

const swatch = (c) => (c ? `<span class="sw" style="background:${esc(c)}" title="${esc(c)}"></span>` : "–");

function renderRefs() {
  const list = $("#refList");
  const refs = state.refs || [];
  list.innerHTML = refs.length ? "" : `<p class="hint">Noch keine Referenzen.</p>`;
  for (const r of refs) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "ref-card" + (r.id === state.refSel ? " selected" : "");
    const part = r.analyzed_seconds && r.duration && r.analyzed_seconds < r.duration - 1 ? ` (ausgewertet: ${fmtDur(r.analyzed_seconds)})` : "";
    const meta = [r.platform, r.duration ? fmtDur(r.duration) + part : "", r.style_id ? "Vorlage gespeichert" : ""].filter(Boolean).join(" · ");
    b.innerHTML = `${r.frames?.thumb ? `<img src="${r.frames.thumb}" alt="">` : `<div class="ph"></div>`}
      <div><strong>${esc(r.title)}</strong><small>${esc(meta)}</small>
      <span>${esc(r.analyzed ? (r.summary?.[1] || "") : "Noch nicht analysiert")}</span></div>`;
    b.addEventListener("click", () => { state.refSel = r.id; renderRefs(); });
    list.appendChild(b);
  }
  renderRefDetail();
}

function renderRefDetail() {
  const box = $("#refDetail");
  const r = (state.refs || []).find((x) => x.id === state.refSel);
  box.hidden = !r;
  if (!r) return;
  const c = r.captions || {};
  const f = c.font || {};
  const pace = r.design?.pace || {};
  const busy = state.jobs[REF_JOB]?.status === "running";
  const paceTxt = [
    pace.zooms_per_min ? `${de(pace.zooms_per_min)} Zooms/min` : "",
    pace.broll_per_min ? `B-Roll ${de(pace.broll_per_min)}/min` : "",
    pace.cards_per_min ? `${de(pace.cards_per_min)} Textkarten/min` : "",
    pace.cuts_per_min ? `${de(pace.cuts_per_min, 0)} Schnitte/min` : "",
  ].filter(Boolean).join(" · ");
  box.innerHTML = `
    <div class="ref-head">
      <h3>${esc(r.title)}</h3>
      ${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Original öffnen ↗</a>` : ""}
    </div>
    ${r.analyzed ? `
    <div class="ref-actions">
      <button class="btn primary" id="refApply" ${state.current ? "" : "disabled"}>Auf „${esc(state.current || "–")}“ anwenden</button>
      <label class="check"><input type="checkbox" id="refColors" checked> Farben angleichen</label>
      <button class="btn" id="refStyle">${r.style_id ? "Vorlage aktualisieren" : "Nur als Vorlage speichern"}</button>
    </div>` : ""}
    <div class="ref-body">
      ${r.video ? `<video class="ref-video" src="${r.video}" controls muted playsinline preload="metadata"></video>` : ""}
      <div class="ref-facts">
        ${r.analyzed ? `<ul class="ref-summary">${r.summary.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
        ${c.found ? `<div class="ref-values">
          <div><span>Schrift</span><b>${esc(f.family || "–")} ${f.weight || ""}${f.size ? ` · ${f.size} px` : ""}</b></div>
          <div><span>Text</span>${swatch(c.color)}<span>Gesprochenes Wort</span>${swatch(c.active_bg || c.active_color)}
            <span>Akzent</span>${swatch(c.emphasis_color)}<span>Kontur</span>${c.stroke_width ? `${swatch(c.stroke_color)} ${c.stroke_width} px` : c.stroke_width === 0 ? "keine" : "unklar"}</div>
        </div>` : ""}
        ${paceTxt ? `<p class="ref-pace"><span>Tempo der Referenz:</span> ${paceTxt}</p>` : ""}`
        : `<p class="hint">${busy ? "Wird gerade analysiert …" : "Noch nicht analysiert."}</p>`}
      </div>
    </div>
    ${r.frames?.overview ? `<details class="ref-pics" open><summary>Übersicht</summary><img src="${r.frames.overview}" alt="Übersicht der Referenz"></details>` : ""}
    ${r.frames?.captions ? `<details class="ref-pics"><summary>Untertitel-Ausschnitte</summary><img src="${r.frames.captions}" alt="Untertitel der Referenz"></details>` : ""}
    <div class="ref-foot">
      <button class="btn ghost" id="refReanalyze" ${busy ? "disabled" : ""}>Neu analysieren</button>
      <button class="btn ghost" id="refDelete">Referenz löschen</button>
      ${r.used_by?.length ? `<small>Vorlage benutzt in: ${r.used_by.map(esc).join(", ")}</small>` : ""}
    </div>`;
  $("#refApply")?.addEventListener("click", () => applyRef(r));
  $("#refStyle")?.addEventListener("click", () => saveRefStyle(r));
  $("#refReanalyze").addEventListener("click", async () => {
    try { await api(`/api/refs/${r.id}/analyze`, { method: "POST" }); toast("Analyse gestartet."); pollJobs(); }
    catch (e) { toast(e.message, true); }
  });
  $("#refDelete").addEventListener("click", async () => {
    if (!confirm(`Referenz „${r.title}“ löschen? Das gespeicherte Video und die Analyse werden entfernt.`)) return;
    try {
      const res = await api(`/api/refs/${r.id}`, { method: "DELETE" });
      toast(res.kept_style ? "Referenz gelöscht. Die Vorlage bleibt, weil Projekte sie benutzen." : "Referenz gelöscht.");
      state.refSel = null;
      await refreshStyles();
      loadRefs();
    } catch (e) { toast(e.message, true); }
  });
}

async function refreshStyles() {
  state.styles = await api("/api/styles");
  if (state.detail) renderStyles();
}

async function saveRefStyle(r) {
  try {
    const res = await api(`/api/refs/${r.id}/style`, { method: "POST", body: {} });
    state.styles = res.styles;
    if (state.detail) renderStyles();
    toast("Vorlage gespeichert – du findest sie unter „Stil“.");
    loadRefs();
  } catch (e) { toast(e.message, true); }
}

async function applyRef(r) {
  if (!state.current) return;
  try {
    await api(`/api/projects/${state.current}/apply-ref`, { method: "POST", body: { ref: r.id, colors: $("#refColors")?.checked ?? true } });
    pollJobs();
  } catch (e) { toast(e.message, true); }
}

async function fetchRef() {
  const url = $("#refUrl").value.trim();
  if (!url) { toast("Bitte einen Link einfügen.", true); return; }
  try {
    await api("/api/refs/fetch", { method: "POST", body: { url } });
    $("#refUrl").value = "";
    toast("Referenz wird geladen und analysiert …");
    pollJobs();
  } catch (e) { toast(e.message, true); }
}

async function uploadRef() {
  const file = $("#refFile").files[0];
  if (!file) { toast("Bitte eine Videodatei auswählen.", true); return; }
  const fd = new FormData();
  fd.append("file", file);
  fd.append("title", $("#refTitle").value.trim());
  try {
    await api("/api/refs/upload", { method: "POST", body: fd });
    $("#refFile").value = "";
    $("#refTitle").value = "";
    toast("Referenz wird analysiert …");
    pollJobs();
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ Neues Projekt

let chosenRaw = null;
async function openNewDialog() {
  chosenRaw = null;
  $("#uploadInput").value = "";
  $("#newName").value = "";
  const list = await api("/api/raw");
  const box = $("#rawList");
  box.innerHTML = list.length ? "" : `<p class="hint">Der Ordner ist leer.</p>`;
  for (const f of list) {
    const el = document.createElement("label");
    el.className = "raw-item";
    el.innerHTML = `<input type="radio" name="raw"> <span>${f.file}</span>
      <small>${de(f.size_mb)} MB${f.project ? ` · schon Projekt „${f.project}“` : ""}</small>`;
    el.querySelector("input").addEventListener("change", () => {
      chosenRaw = f.file;
      $("#uploadInput").value = "";
      $("#newName").value = f.project ? `${f.suggested}-2` : f.suggested;
    });
    box.appendChild(el);
  }
  $("#newDialog").showModal();
}

async function startNewProject(e) {
  e.preventDefault();
  const file = $("#uploadInput").files[0];
  const name = $("#newName").value.trim();
  try {
    if (file) {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("name", name);
      toast("Video wird hochgeladen …");
      await api("/api/upload", { method: "POST", body: fd });
    } else if (chosenRaw) {
      await api("/api/projects", { method: "POST", body: { file: chosenRaw, name } });
    } else {
      toast("Bitte ein Video auswählen oder hochladen.", true);
      return;
    }
    $("#newDialog").close();
    toast("Projekt wird vorbereitet – Fortschritt oben rechts.");
    await loadProjects();
    pollJobs();
  } catch (err) { toast(err.message, true); }
}

// ------------------------------------------------------------------ Ereignisse

const pausenNeu = debounce(() => Streifen.neu(), 150);

function bindEvents() {
  Streifen.start();
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => {
    $$("#tabs button").forEach((x) => x.classList.toggle("active", x === b));
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${b.dataset.tab}`));
    if (b.dataset.tab === "filter" && state.detail) loadLooks();
    if (b.dataset.tab === "ref" && !state.refs) loadRefs();
    fitFrames();
  }));
  $("#refForm").addEventListener("submit", fetchRef);
  $("#refFileForm").addEventListener("submit", uploadRef);
  $("#gradeAutoBtn").addEventListener("click", autoGrade);
  $("#lutUpload").addEventListener("click", uploadLut);
  $("#bgUpload").addEventListener("click", uploadBackground);
  const cc = $("#cineCompare");  // gedrückt halten: ohne Cinematic Effects
  const cineOrig = (on) => { state.cineOriginal = on; cc.classList.toggle("on", on); updateCinemaStill(true); };
  cc.addEventListener("pointerdown", () => { P.pause(); cineOrig(true); });
  ["pointerup", "pointerleave"].forEach((ev) => cc.addEventListener(ev, () => cc.classList.contains("on") && cineOrig(false)));
  const cmp = $("#compareBtn");  // gedrückt halten: Original
  const showOriginal = (on) => { applyGrading(on ? null : state.detail.grading); cmp.classList.toggle("on", on); };
  cmp.addEventListener("pointerdown", () => showOriginal(true));
  ["pointerup", "pointerleave"].forEach((ev) => cmp.addEventListener(ev, () => cmp.classList.contains("on") && showOriginal(false)));
  $("#projectSelect").addEventListener("change", (e) => e.target.value && openProject(e.target.value));
  $("#newProjectBtn").addEventListener("click", openNewDialog);
  $("#emptyNewBtn").addEventListener("click", openNewDialog);
  $("#newForm").addEventListener("submit", (e) => { if (e.submitter?.value !== "cancel") startNewProject(e); });
  $("#uploadInput").addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (!f) return;
    chosenRaw = null;
    $$("#rawList input").forEach((r) => (r.checked = false));
    $("#newName").value = f.name.replace(/\.[^.]+$/, "").toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe")
      .replace(/ü/g, "ue").replace(/ß/g, "ss").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  });

  $("#playBtn").addEventListener("click", togglePlay);
  const scrub = $("#scrub");
  scrub.addEventListener("input", () => {
    state.scrubbing = true;
    P.seek(Number(scrub.value));
  });
  scrub.addEventListener("change", () => (state.scrubbing = false));
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && !["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(document.activeElement.tagName)) {
      e.preventDefault();
      togglePlay();
    }
  });
  $("#safeToggle").addEventListener("change", (e) => ($("#safeGuide").hidden = !e.target.checked));

  $("#hlAutoBtn").addEventListener("click", autoHighlights);
  $("#hookTitle").addEventListener("input", saveHook);
  $("#hookSub").addEventListener("input", saveHook);
  $("#hookDur").addEventListener("change", saveHook);
  $("#hookPlay").addEventListener("click", () => P.seek(0));
  $("#hookDel").addEventListener("click", () => {
    $("#hookTitle").value = ""; $("#hookSub").value = ""; $("#hookDur").value = "";
    saveHook();
  });
  $("#hlBrollAuto").addEventListener("click", async () => {
    try {
      await api(`/api/projects/${state.current}/broll/auto`, { method: "POST" });
      toast("Clips werden gesucht – Fortschritt oben rechts.");
      pollJobs();
    } catch (e) { toast(e.message, true); }
  });
  $("#brSearch").addEventListener("click", () => searchBroll());
  $("#brQuery").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); searchBroll(); } });
  $("#brLang").addEventListener("change", () => searchBroll());
  $("#brMore").addEventListener("click", () => searchBroll(true));
  $("#brollDialog .close").addEventListener("click", () => $("#brollDialog").close());  // das Formular selbst sendet nie
  $("#brNone").addEventListener("click", () => chooseClip(null));
  $("#brollDialog").addEventListener("close", () => $$("#brollDialog video").forEach((v) => v.remove()));
  $$("#libTabs button").forEach((b) => b.addEventListener("click", () => { libKind = b.dataset.lib; renderLibrary(); }));
  $("#ovSearch").addEventListener("click", searchOv);
  $("#ovQuery").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); searchOv(); } });
  $("#ovKind").addEventListener("change", () => { $("#ovGroup").hidden = $("#ovKind").value !== "sfx"; });
  $("#ownKind").addEventListener("change", () => {
    const k = $("#ownKind").value;
    $("#ownGroup").hidden = k !== "sfx";
    $("#ownFile").accept = k === "broll" ? "video/*,image/*,.heic,.heif" : "audio/*";
    const lic = $("#ownLicense");  // Vorschlag nur für B-Roll, bei Musik/Effekten wieder entfernen
    if (k === "broll" && !lic.value.trim()) lic.value = "Eigene Aufnahme";
    else if (k !== "broll" && lic.value === "Eigene Aufnahme") lic.value = "";
  });
  $("#brOwnUpload").addEventListener("click", uploadOwnBroll);
  $("#ownUpload").addEventListener("click", uploadOwn);
  $$("#tab-hl [data-add]").forEach((b) => b.addEventListener("click", () => addHighlight(b.dataset.add)));
  $$("[data-reset]").forEach((b) => b.addEventListener("click", async () => {
    try {
      await updateDesign({ [`reset_${b.dataset.reset}`]: true });
      renderFine();
      renderLooks();
      renderSound();
      renderGrade();
      renderCinema();
      reloadPlayer(true);
      toast("Auf die Vorlage zurückgesetzt.");
    } catch (e) { toast(e.message, true); }
  }));

  $("#resetFine").addEventListener("click", async () => {
    try {
      await updateDesign({ reset_caption: true });
      renderFine();
      reloadPlayer(true);
      toast("Feinschliff auf die Vorlage zurückgesetzt.");
    } catch (e) { toast(e.message, true); }
  });

  $("#gapSlider").addEventListener("input", (e) => {
    $("#gapValue").textContent = de(Number(e.target.value), 2) + " s";
    pausenNeu();
  });
  $("#applyCutBtn").addEventListener("click", async () => {
    try {
      await api(`/api/projects/${state.current}/apply-cut`, { method: "POST", body: { max_gap: Number($("#gapSlider").value) } });
      $("#applyCutBtn").disabled = true;
      pollJobs();
    } catch (e) { toast(e.message, true); }
  });

  $("#renderBtn").addEventListener("click", async () => {
    try {
      await api(`/api/projects/${state.current}/render`, { method: "POST", body: { quality: $("#qualitySelect").value } });
      toast("Rendern gestartet – Fortschritt oben rechts.");
      pollJobs();
    } catch (e) { toast(e.message, true); }
  });
}


// ------------------------------------------------------------------ Cinematic Effects
// Eine Bildverarbeitung für Vorschau und Export: Das angehaltene Bild kommt sofort vom Server (cinema.jpg),
// beim Abspielen läuft die fertig gerechnete Fassung. Die Filter (HyperFrames) liegen in beiden Fällen darüber.

function renderCinema() {
  if (!state.detail?.resolved) return;
  CONTROLS.cinema = (state.cinemaFx || []).flatMap((e) => [
    { group: e.name },
    { key: e.id, label: e.description, type: "check" },
    { key: `${e.id}_amount`, label: "Intensität", type: "range", min: 0, max: 1, step: 0.01, fmt: pct },
  ]);
  buildControls($("#look-cinema"), "cinema");
  renderCinemaRows();
}

function renderCinemaRows() {  // Intensität nur bei eingeschaltetem Effekt bedienbar
  const C = state.detail.resolved.cinema || {};
  for (const e of state.cinemaFx || []) {
    const row = $(`#look-cinema .row[data-key="${e.id}_amount"]`);
    if (row) row.classList.toggle("off", !C[e.id]);
  }
}

const cinemaActive = () => !!state.detail?.cinema?.active;

function setCinemaStatus(st) {
  if (!state.detail) return;
  const was = state.detail.cinema;
  state.detail.cinema = st;
  const box = $("#cineStatus"), badge = $("#cineBadge");
  let text = "", cls = "";
  if (!st || !st.active) {
    text = "Keine Cinematic Effects eingeschaltet.";
  } else if (st.ready) {
    text = "✓ Aktuell – Vorschau beim Abspielen und Export zeigen die Effekte.";
    cls = "ok";
  } else if (st.error) {
    text = "Berechnung fehlgeschlagen: " + st.error;
    cls = "err";
  } else {
    const eta = st.eta != null ? ` · noch ca. ${st.eta < 60 ? st.eta + " s" : Math.round(st.eta / 60) + " min"}` : "";
    text = `Effekte werden fürs Abspielen berechnet … ${Math.round((st.progress || 0) * 100)} %${eta}.
      Im angehaltenen Bild sind sie schon zu sehen.`;
    cls = "busy";
  }
  box.textContent = text;
  box.className = "cine-status " + cls;
  badge.hidden = !(st && st.active && !st.ready);
  badge.textContent = st && st.active && !st.ready ? `Cinematic Effects: ${Math.round((st.progress || 0) * 100)} % berechnet` : "";
  // fertig gerechnet: Vorschau lädt die neue Fassung
  if (st?.active && st.ready && was && was.sig === st.sig && !was.ready) reloadPlayer(true);
  clearTimeout(state.cinePoll);
  if (st && st.active && !st.ready && !st.error) {
    state.cinePoll = setTimeout(async () => {
      if (!state.current) return;
      try { setCinemaStatus(await api(`/api/projects/${state.current}/cinema`)); } catch { /* nächster Versuch */ }
    }, 1500);
  }
  updateCinemaStill(true);
}

// Standbild über dem Video im angehaltenen Player: zeigt die Effekte sofort (oder beim Vergleich das Original).
// Die Farbkorrektur von HyperFrames zeichnet es wie das Video (eigene Zeichenfläche). Ein-/Ausblenden daher durch
// Einsetzen/Entfernen des Elements – nur so verschwindet auch die Zeichenfläche zuverlässig.
let cineTimer = null;
function updateCinemaStill(force = false) {
  const doc = P.doc;
  const base = doc?.getElementById("base");
  if (!base || !P.api) return;
  const st = state.detail?.cinema;
  const want = !P.playing() && (state.cineOriginal ? !!st?.active : !!(st?.active && !st.ready));
  const cur = doc.getElementById("cine-still");
  if (!want) {
    clearTimeout(cineTimer);
    cur?.remove();
    state.cineKey = null;
    return;
  }
  const t = P.time();
  const key = `${t.toFixed(2)}|${st?.sig}|${state.cineOriginal ? 1 : 0}`;
  if (!force && key === state.cineKey && cur) return;
  state.cineKey = key;
  clearTimeout(cineTimer);
  cineTimer = setTimeout(() => {
    const src = `/p/${state.current}/cinema.jpg?t=${t.toFixed(2)}${state.cineOriginal ? "&original=1" : ""}&k=${encodeURIComponent(key)}`;
    const pre = new Image();
    pre.onload = () => {
      if (state.cineKey !== key || P.doc !== doc || P.playing()) return;
      doc.getElementById("cine-still")?.remove();
      const img = doc.createElement("img");
      img.id = "cine-still";
      img.alt = "";
      img.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:2";
      const grading = base.getAttribute("data-color-grading");  // Filter wirken auch auf das Standbild
      if (grading) img.setAttribute("data-color-grading", grading);
      img.src = src;
      base.insertAdjacentElement("afterend", img);
    };
    pre.src = src;
  }, force ? 60 : 180);
}

// ------------------------------------------------------------------ Start

async function init() {
  bindEvents();
  [state.styles, state.fonts, state.media, state.effects, state.cinemaFx, state.anims] = await Promise.all(
    [api("/api/styles"), api("/api/fonts"), api("/api/media"), api("/api/effects"), api("/api/cinema"), api("/api/animations")]);
  injectFontFaces();
  fillGroupSelect($("#ovGroup"));
  fillGroupSelect($("#ownGroup"));
  $("#ownGroup").hidden = true;
  renderLibrary();
  await loadProjects();
  const last = localStorage.getItem("board.project");
  const pick = state.projects.find((p) => p.name === last && p.ready) || state.projects.find((p) => p.ready);
  if (pick) await openProject(pick.name);
  else showEmpty();
  requestAnimationFrame(transportLoop);
  setInterval(pollJobs, 1000);
  pollJobs();
}

init().catch((e) => toast("Board konnte nicht starten: " + e.message, true));
