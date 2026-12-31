"use strict";
/* Einfacher Modus des Content Studios. Baut auf app.js auf (gleiche Daten, gleiche Schnittstellen) und zeigt nur
   fünf Schritte: Video, Aussehen, Schneiden, Extras, Fertig. Alles Weitere erledigt Claude auf Zuruf. */
(() => {
  const STILE = ["default", "karaoke-pille", "minimal", "editorial", "rosa-beige", "wort-fuer-wort"];
  const SCHRITTE = [["video", "Video"], ["stil", "Aussehen"], ["schnitt", "Schneiden"], ["extras", "Extras"], ["fertig", "Fertig"]];
  const ART = { bullet: "Textkarte", keyword: "Betontes Wort", zoom: "Zoom", broll: "Zwischenbild", animation: "Animation" };
  const SCHRITT_TEXT = {  // Arbeitsschritte des Servers in einfachen Worten
    "Rohvideo einlesen": "Video wird gelesen", "Transkript mit Parakeet": "Gesprochener Text wird erkannt",
    "Versprecher prüfen": "Versprecher werden gesucht", "Grobschnitt und 9:16-Zuschnitt": "Pausen werden gekürzt",
    "Schnitt berechnen und Basisvideo erzeugen": "Video wird neu geschnitten", "Komposition": "Untertitel werden gesetzt",
    "Bilder rendern": "Bilder werden berechnet", "Kodieren": "Video wird gespeichert", "Zusammensetzen": "Video wird gespeichert",
  };
  const einfachText = (s) => SCHRITT_TEXT[s] || s;
  let schritt = "video";
  const html = (s) => { const t = document.createElement("template"); t.innerHTML = s.trim(); return t.content.firstElementChild; };
  const kopf = (titel, text) => `<div class="e-kopf"><h2>${titel}</h2><p>${text}</p></div>`;
  const claude = (text) => `<div class="e-claude"><b>Anderer Wunsch?</b> Schreib es Claude, zum Beispiel: ${text}</div>`;

  // ---------------------------------------------------------------- Aufbau
  const panel = $(".panel");
  const leiste = html(`<nav class="schritte" aria-label="Schritte"></nav>`);
  SCHRITTE.forEach(([id, name], n) => {
    const b = html(`<button data-schritt="${id}"><b>${n + 1}</b>${name}</button>`);
    b.addEventListener("click", () => geheZu(id));
    leiste.append(b);
  });
  panel.prepend(leiste);

  const tabVideo = html(`<div class="tab" id="tab-video">${kopf("Welches Video soll es werden?",
    "Sprichst du in die Kamera, werden Pausen und Versprecher automatisch gekürzt. Ein Video ohne Sprache geht auch, das schneidest du in Bildern.")}
    <div id="eArbeit" class="e-arbeit" hidden><strong id="eArbeitTitel"></strong><div class="bar"><i id="eArbeitBalken"></i></div><span id="eArbeitText"></span></div>
    <button type="button" class="e-drop" id="eDrop"><strong>Video hierher ziehen</strong><span>oder klicken und auswählen</span></button>
    <input type="file" id="eDatei" accept="video/*,.mp4,.mov,.mkv,.webm,.m4v,.avi" hidden>
    <div id="eProjekte"></div></div>`);
  const tabExtras = html(`<div class="tab" id="tab-extras">${kopf("Extras",
    "Alles hier ist freiwillig. Du kannst den Schritt auch überspringen.")}
    <h3 class="e-sec">Titel am Anfang</h3><div id="eHook"></div><p class="e-klein">Ein Wort zwischen *Sternchen* wird farbig.</p>
    <h3 class="e-sec">Musik</h3><div id="eMusik" class="e-liste"></div>
    <details class="lib-add"><summary>Eigene Musik hinzufügen</summary><form class="own-form" id="eMusikForm" onsubmit="return false">
      <input type="file" id="eMusikDatei" accept="audio/*">
      <input type="text" id="eMusikLizenz" placeholder="Woher ist die Musik? z. B. „selbst gemacht“ oder „Epidemic Sound, Abo“">
      <p class="hint">Nur Musik, die du auch kommerziell nutzen darfst.</p>
      <button class="btn primary" id="eMusikPlus">Hinzufügen</button></form></details>
    <h3 class="e-sec">Eingeblendete Hervorhebungen</h3><div id="eHl" class="e-liste"></div>
    ${claude("„Blende passende Zwischenbilder ein“ oder „Such mir ruhige Musik“.")}</div>`);
  const tabFertig = html(`<div class="tab e-fertig" id="tab-fertig">${kopf("Fertiges Video erstellen",
    "Sieh dir links noch einmal die Vorschau an. Das Erstellen dauert ein paar Minuten, das Fenster kann offen bleiben.")}
    <div class="reihe" id="eRender"></div><div id="eStand" class="e-arbeit" hidden><strong id="eStandText"></strong><div class="bar"><i id="eStandBalken"></i></div></div>
    <div id="eExport"></div></div>`);
  $("#tab-stil").before(tabVideo);
  $("#tab-schnitt").after(tabExtras, tabFertig);
  $("#tab-stil").prepend(html(kopf("Wie soll es aussehen?", "Klick auf einen Stil. Die Vorschau links zeigt ihn sofort.")));
  $("#tab-stil").append(html(claude("„Mach die Schrift größer“ oder „Es soll aussehen wie dieses Reel“ mit dem Link dazu.")));
  $("#tab-schnitt").prepend(html(kopf("Was soll raus?", "")));
  $("#tab-schnitt").append(html(`<div class="e-streifen"><b>So geht der Bilderstreifen unten</b><ul>
    <li>Ziehe mit der Maus über eine Stelle und drücke „Entfernen“.</li><li>Ziehe am Rand, um Anfang oder Ende zu kürzen.</li>
    <li>Klick auf eine graue Stelle holt sie zurück.</li><li>Mit + siehst du mehr Einzelheiten.</li></ul></div>`));
  $("#tab-schnitt").append(html(claude("„Es heißt Meyer, nicht Maier“. Schreibfehler in den Untertiteln verbessert Claude für dich.")));
  $("#applyCutBtn").textContent = "Änderungen übernehmen";
  $("#eHook").append($("#hookForm"));
  $("#hookTitle").placeholder = "z. B. 3 Tipps für mehr *Reichweite*";
  $("#eRender").append($("#renderBtn"));
  $("#renderBtn").textContent = "Video erstellen";
  $("#brollDialog h2").textContent = "Zwischenbild wählen";
  $("#emptyState p").textContent = "Hier erscheint gleich dein Video.";
  const fuss = html(`<div class="e-fuss"><button class="btn ghost" id="eZurueck">Zurück</button>
    <a class="e-voll" href="/?modus=voll">Alle Einstellungen anzeigen</a><button class="btn primary" id="eWeiter">Weiter</button></div>`);
  panel.append(fuss);

  // ---------------------------------------------------------------- Schritte
  const nr = (id) => SCHRITTE.findIndex((s) => s[0] === id);
  function geheZu(id) {
    if (id !== "video" && !state.detail) return;
    if (schritt === "schnitt" && id !== "schnitt" && state.cutDirty) $("#applyCutBtn").click();  // nie vergessen lassen
    stopSound();
    schritt = id;
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${id}`));
    if (id === "video") zeigeProjekte();
    zeigeLeiste();
    fitFrames();
  }
  function zeigeLeiste() {
    const ohne = !state.detail;
    $$("button", leiste).forEach((b) => {
      const an = b.dataset.schritt === schritt;
      b.classList.toggle("active", an);
      if (an) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
      b.disabled = ohne && b.dataset.schritt !== "video";
    });
    $("#eZurueck").style.visibility = nr(schritt) ? "visible" : "hidden";
    $("#eWeiter").style.visibility = schritt === "fertig" ? "hidden" : "visible";
    $("#eWeiter").disabled = ohne;
  }
  $("#eWeiter").addEventListener("click", () => geheZu(SCHRITTE[nr(schritt) + 1][0]));
  $("#eZurueck").addEventListener("click", () => geheZu(SCHRITTE[nr(schritt) - 1][0]));

  // ---------------------------------------------------------------- 1. Video
  async function zeigeProjekte() {
    const roh = (await api("/api/raw")).filter((f) => !f.project);
    const box = $("#eProjekte");
    box.innerHTML = "";
    const liste = (titel, zeilen) => {
      if (!zeilen.length) return;
      const l = html(`<div class="e-liste"></div>`);
      l.append(...zeilen);
      box.append(html(`<h3 class="e-sec">${titel}</h3>`), l);
    };
    liste("Neue Videos in deinem Ordner", roh.map((f) => {
      const b = html(`<button class="e-proj"><span></span><small>${de(f.size_mb)} MB</small></button>`);
      b.firstElementChild.textContent = f.file;
      b.addEventListener("click", async () => {
        try { await api("/api/projects", { method: "POST", body: { file: f.file, name: freierName(f.suggested) } }); pollJobs(); }
        catch (e) { toast(e.message, true); }
      });
      return b;
    }));
    liste("Weiterarbeiten", state.projects.filter((p) => p.ready).map((p) => {
      const b = html(`<button class="e-proj${p.name === state.current ? " aktiv" : ""}"><span></span><small>${fmtDur(p.duration)}${p.export ? " · schon erstellt" : ""}</small></button>`);
      b.firstElementChild.textContent = p.name;
      b.addEventListener("click", async () => {
        try { if (p.name !== state.current) await openProject(p.name); geheZu("stil"); } catch (e) { toast(e.message, true); }
      });
      return b;
    }));
  }
  function freierName(wunsch, belegt = []) {
    const weg = new Set([...state.projects.map((p) => p.name), ...belegt]);
    let name = wunsch || "video";
    for (let n = 2; weg.has(name); n++) name = `${wunsch || "video"}-${n}`;
    return name;
  }
  async function neuesVideo(file) {
    if (!file) return;
    const endung = (file.name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
    if (![".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"].includes(endung)) {
      toast("Das ist kein Video, das ich öffnen kann. Bitte mp4 oder mov nehmen.", true);
      return;
    }
    const roh = (await api("/api/raw")).map((f) => f.file.replace(/\.[^.]+$/, "").toLowerCase());
    const wunsch = file.name.replace(/\.[^.]+$/, "").toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue")
      .replace(/ß/g, "ss").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    const name = freierName(wunsch, roh);  // auch der Dateiname muss frei sein: Originale nie überschreiben
    const fd = new FormData();
    fd.append("file", file, name + endung);
    fd.append("name", name);
    arbeit("Dein Video wird geladen …", 0, "Einen Moment bitte.");
    laedt = true;
    try { await api("/api/upload", { method: "POST", body: fd }); }
    catch (e) { toast(e.message, true); }
    laedt = false;
    pollJobs();
  }
  let laedt = false;
  function arbeit(titel, prozent, text) {
    $("#eArbeit").hidden = false;
    $("#eArbeitTitel").textContent = titel;
    $("#eArbeitText").textContent = text;
    $("#eArbeitBalken").style.width = `${prozent}%`;
  }
  const drop = $("#eDrop");
  drop.addEventListener("click", () => $("#eDatei").click());
  $("#eDatei").addEventListener("change", (e) => { neuesVideo(e.target.files[0]); e.target.value = ""; });
  window.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("ueber"); });
  window.addEventListener("dragleave", (e) => { if (!e.relatedTarget) drop.classList.remove("ueber"); });
  window.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("ueber");
    const f = e.dataTransfer?.files[0];
    if (!f) return;
    geheZu("video");
    neuesVideo(f);
  });

  // ---------------------------------------------------------------- 4. Extras
  function zeigeMusik() {
    if (!state.detail || !state.media) return;
    const box = $("#eMusik"), jetzt = state.detail.resolved?.sound?.music || "";
    box.innerHTML = "";
    for (const m of [{ id: "", title: "Keine Musik" }, ...state.media.music]) {
      const el = html(`<div class="e-zeile${m.id === jetzt ? " aktiv" : ""}">${m.id ? `<button class="icon play" title="Anhören">▶</button>` : "<span></span>"}
        <label><input type="radio" name="eMusik"><span class="text"></span></label><small>${m.id ? fmtDur(m.duration) : ""}</small></div>`);
      $(".text", el).textContent = m.title;
      const r = $("input", el);
      r.checked = m.id === jetzt;
      r.addEventListener("change", () => {
        queueDesign("sound", "music", m.id || null);
        $$(".e-zeile", box).forEach((z) => z.classList.toggle("aktiv", z === el));
      });
      $(".play", el)?.addEventListener("click", (e) => playUrl(m.url, e.currentTarget));
      box.append(el);
    }
  }
  $("#eMusikPlus").addEventListener("click", async () => {
    const file = $("#eMusikDatei").files[0];
    if (!file) { toast("Bitte erst eine Musikdatei auswählen.", true); return; }
    const fd = new FormData();
    fd.append("file", file);
    fd.append("kind", "music");
    fd.append("title", file.name.replace(/\.[^.]+$/, ""));
    fd.append("license", $("#eMusikLizenz").value.trim());
    try {
      const m = await api("/api/media/upload", { method: "POST", body: fd });
      $("#eMusikForm").reset();
      await updateDesign({ sound: { music: m.id } });
      await refreshMedia();
      reloadPlayer(true);
      toast("Musik hinzugefügt und ausgewählt.");
    } catch (e) { toast(e.message, true); }
  });
  function zeigeHervorhebungen() {
    const box = $("#eHl"), alle = [...(state.detail?.highlights || [])].filter((h) => h.t != null && (h.type !== "broll" || h.clip))
      .sort((a, b) => a.t - b.t);
    box.innerHTML = alle.length ? "" : `<p class="hint">Noch keine. Claude kann passende Stellen für dich aussuchen.</p>`;
    for (const h of alle) {
      const el = html(`<div class="e-zeile"><button class="icon" title="In der Vorschau zeigen">▶</button>
        <span class="text"><b>${ART[h.type]}</b> <small>${fmtTime(h.t)}</small> <span></span></span><button class="btn ghost">Entfernen</button></div>`);
      $(".text > span", el).textContent = h.type === "bullet" || h.type === "animation" ? h.text || "" : h.type === "broll" ? h.clip.title : `„${h.spoken}“`;
      $(".icon", el).addEventListener("click", () => P.seek(h.t + 0.3));
      $(".btn", el).addEventListener("click", () => saveHighlights(state.detail.highlights.filter((x) => x.id !== h.id)));
      box.append(el);
    }
  }

  // ---------------------------------------------------------------- 5. Fertig
  function zeigeExport() {
    const d = state.detail, box = $("#eExport");
    if (!d?.export) { box.innerHTML = ""; return; }
    const url = `${d.export}?v=${d.export_mtime}`;
    if (box.dataset.url === url && box.firstChild) return;
    box.dataset.url = url;
    box.innerHTML = `<h3 class="e-sec">Dein Video vom ${new Date(d.export_mtime * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })}</h3>
      <div class="reihe"><a class="btn primary" href="${url}" download="${esc(d.name)}.mp4">Video speichern</a>
      <span>Es liegt auch im Ordner „export“.</span></div>
      <video controls preload="metadata" src="${url}"></video>`;
  }
  function zeigeAuftraege() {
    const alle = Object.values(state.jobs), neu = alle.find((j) => j.kind === "new" && j.status === "running");
    const fehler = alle.find((j) => j.kind === "new" && j.status === "error");
    if (neu) arbeit("Dein Video wird vorbereitet", neu.progress, `${einfachText(neu.step)} · etwa eine Minute pro Minute Video`);
    else if (!laedt && fehler) arbeit("Das hat nicht geklappt", 0, "Schreib Claude: „Das Video lässt sich nicht vorbereiten“. Claude sieht nach, woran es liegt.");
    else if (!laedt) $("#eArbeit").hidden = true;
    drop.hidden = !!neu || laedt;
    const j = state.jobs[state.current], laeuft = j?.status === "running";
    $("#eStand").hidden = !laeuft;
    if (laeuft) {
      $("#eStandText").textContent = `${j.kind === "render" ? "Dein Video wird erstellt" : j.kind === "cut" ? "Deine Änderungen werden übernommen" : j.title} · ${einfachText(j.step)} · ${Math.round(j.progress)} %`;
      $("#eStandBalken").style.width = `${j.progress}%`;
    }
  }

  // ---------------------------------------------------------------- an app.js anschließen
  const danach = (fn, nach) => async function (...a) { const r = await fn.apply(this, a); nach(...a); return r; };
  renderCut = ((alt) => function () {
    alt();
    $("#tab-schnitt .e-kopf p").textContent = state.detail.words.length
      ? "Klick auf ein Wort, um es herauszunehmen, oder auf ein durchgestrichenes, um es zurückzuholen. Stellen ohne Text schneidest du unten in den Bildern."
      : "In deinem Video spricht niemand. Es bleibt erst einmal ganz, und du schneidest es unten in den Bildern.";
  })(renderCut);
  function allesZeigen() {
    if (state.detail) { zeigeMusik(); zeigeHervorhebungen(); zeigeExport(); }
    zeigeLeiste();
  }
  renderStyles = ((alt) => function () {  // wenige Vorlagen; der gerade benutzte Stil ist immer dabei
    const alle = state.styles, jetzt = state.detail.design.style;
    state.styles = alle.filter((s) => STILE.includes(s.id) || s.id === jetzt)
      .sort((a, b) => STILE.indexOf(a.id) - STILE.indexOf(b.id));
    try { alt(); } finally { state.styles = alle; }
  })(renderStyles);
  openProject = danach(openProject, allesZeigen);
  loadProjects = danach(loadProjects, () => { if (schritt === "video") zeigeProjekte().catch(() => {}); });
  refreshMedia = danach(refreshMedia, zeigeMusik);
  pollJobs = danach(pollJobs, zeigeAuftraege);
  renderHl = ((alt) => function () { alt(); zeigeHervorhebungen(); })(renderHl);
  renderExport = ((alt) => function () { alt(); zeigeExport(); })(renderExport);
  jobFinished = danach(jobFinished, (j) => {
    if (j.kind === "new" && j.status !== "error") geheZu("stil");
  });

  if (state.detail) { renderStyles(); renderCut(); allesZeigen(); }  // app.js war schneller
  geheZu("video");
})();
