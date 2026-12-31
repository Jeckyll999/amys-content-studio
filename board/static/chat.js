"use strict";
/* Chat mit Claude, durchgehend neben allen Schritten. Baut auf app.js auf; der Server (board/chat.py) startet dafür
   das installierte Claude Code. Wird nur geladen, wenn der Chat in studio.json eingeschaltet ist. */
(() => {
  const TOKEN = $('meta[name="studio-chat"]').content;
  const C = { rev: 0, laeuft: false, liste: [], geaendert: null, konto: null, sendet: false };
  const einfach = document.documentElement.dataset.modus === "einfach";

  const knopf = document.createElement("button");
  knopf.className = "btn chat-knopf";
  knopf.textContent = "Chat mit Claude";
  $(".topbar").append(knopf);
  const box = document.createElement("aside");
  box.className = "chat";
  box.hidden = true;
  box.setAttribute("aria-label", "Chat mit Claude");
  box.innerHTML = `
    <div class="chat-kopf"><h2>Chat mit Claude</h2>
      <button class="btn ghost" id="cNeu" title="Verlauf leeren und neu anfangen">Neues Gespräch</button>
      <button class="btn ghost" id="cZu" aria-label="Chat einklappen" title="Einklappen">✕</button></div>
    <div class="chat-liste" role="log" aria-live="polite" tabindex="-1"></div>
    <div class="chat-fuss"><div class="chat-bezug" id="cBezug"></div>
      <form><textarea id="cText" rows="1" maxlength="8000" aria-label="Nachricht an Claude" placeholder="Was soll Claude tun?"></textarea>
      <button class="btn primary" id="cSenden">Senden</button></form></div>`;
  document.body.append(box);
  const liste = $(".chat-liste", box), feld = $("#cText"), senden = $("#cSenden");

  async function ruf(pfad, body) {
    const res = await fetch("/api/chat" + pfad, {
      method: body ? "POST" : "GET", body: body && JSON.stringify(body),
      headers: { "X-Studio-Chat": TOKEN, ...(body ? { "Content-Type": "application/json" } : {}) },
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    return res.json();
  }

  // ---------------------------------------------------------------- Auf und zu
  function zeige(offen, fokus = true) {
    box.hidden = !offen;
    document.body.classList.toggle("chat-offen", offen);
    localStorage.setItem("board.chat", offen ? "1" : "0");
    window.dispatchEvent(new Event("resize"));  // Vorschau und Streifen passen sich an
    if (offen) { unten(); hole(); if (!C.konto?.angemeldet) pruefeKonto(); }
    if (fokus) (offen ? feld : knopf).focus();
  }
  knopf.addEventListener("click", () => zeige(true));
  $("#cZu").addEventListener("click", () => zeige(false));

  // ---------------------------------------------------------------- Darstellung
  const zeile = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "$1");
  function text(t) {  // Absätze, Listen, fett – mehr schreibt Claude hier nicht
    let html = "", art = null;
    const zu = () => { if (art) html += `</${art}>`; art = null; };
    for (const block of t.trim().split(/\n{2,}/)) {
      let absatz = [];
      const fertig = () => { if (absatz.length) html += `<p>${absatz.join("<br>")}</p>`; absatz = []; };
      for (const z of block.split("\n")) {
        const p = z.match(/^\s*(?:([-*•])|\d+[.)])\s+(.*)/);
        if (p) {
          fertig();
          const a = p[1] ? "ul" : "ol";
          if (art !== a) { zu(); html += `<${a}>`; art = a; }
          html += `<li>${zeile(p[2])}</li>`;
        } else { zu(); absatz.push(zeile(z.replace(/^#+\s*/, ""))); }
      }
      fertig();
    }
    zu();
    return html;
  }
  const ZEICHEN = { laeuft: "", fertig: "✓", fehler: "!", abgebrochen: "–" };
  const ANTWORT = { ja: "Erlaubt", nein: "Abgelehnt", abgelaufen: "Keine Antwort, nicht ausgeführt", abgebrochen: "Nicht mehr offen" };
  function inhalt(n) {
    switch (n.art) {
      case "claude": return text(n.text);
      case "aktion": return `<i aria-hidden="true">${ZEICHEN[n.stand] ?? ""}</i><span>${esc(n.text)}${n.mal > 1 ? ` (${n.mal}×)` : ""}${n.stand === "fehler" ? " – hat nicht geklappt" : ""}</span>`;
      case "frage": return `<p>${esc(n.text)}</p>` + (n.stand === "offen"
        ? `<div class="row"><button class="btn primary" data-ja="1">Erlauben</button><button class="btn" data-ja="">Ablehnen</button></div>` : `<b>${ANTWORT[n.stand] || ""}</b>`);
      case "anmelden": return `<p>${esc(n.text)}</p><div class="row"><button class="btn primary" data-anmelden>${C.konto?.befehl ? "Ich bin angemeldet" : "Claude Code zum Anmelden öffnen"}</button></div>`;
      default: return esc(n.text);
    }
  }
  function zeichne() {
    const zeigen = [];
    for (const n of C.liste) {  // gleiche Schritte hintereinander zusammenfassen
      const vor = zeigen.at(-1);
      if (n.art === "aktion" && vor?.art === "aktion" && vor.text === n.text && vor.stand === n.stand) vor.mal = (vor.mal || 1) + 1;
      else if (n.art !== "claude" || n.text.trim()) zeigen.push({ ...n });
    }
    if (!C.liste.length) zeigen.push({ id: "start", art: "start" });
    if (C.konto?.fehlt) zeigen.push({ id: "konto", art: "hinweis", text: `Für den Chat fehlt noch ${C.konto.fehlt}. Schreib in der Claude-App: „Richte den Chat im Content Studio ein.“ Danach lädst du diese Seite neu.` });
    else if (C.konto && !C.konto.angemeldet && C.liste.at(-1)?.art !== "anmelden") zeigen.push({ id: "konto", art: "anmelden", text: C.konto.befehl ? `Einmal anmelden, dann kann Claude hier mitarbeiten. Öffne das Programm „Terminal“, gib diese Zeile ein und melde dich mit deinem eigenen Claude-Konto an:\n${C.konto.befehl}`
      : C.wartet ? "Melde dich im neuen Fenster an. Danach geht es hier von selbst weiter." : "Einmal anmelden, dann kann Claude hier mitarbeiten. Du meldest dich in Claude Code mit deinem eigenen Claude-Konto an." });
    const letzte = zeigen.at(-1);
    if (C.laeuft && !(letzte.stand === "laeuft" || letzte.stand === "offen")) zeigen.push({ id: "arbeitet", art: "arbeitet" });
    const amEnde = liste.scrollHeight - liste.scrollTop - liste.clientHeight < 60;
    const alt = new Map([...liste.children].map((e) => [e.dataset.id, e]));
    zeigen.forEach((n, i) => {
      const stand = JSON.stringify(n);
      let el = alt.get(String(n.id));
      if (!el || el.dataset.art !== n.art) { el?.remove(); el = document.createElement("div"); el.dataset.id = n.id; el.dataset.art = n.art; }
      alt.delete(String(n.id));
      if (el.stand !== stand) {
        el.stand = stand;
        el.className = `c-${n.art} ${n.stand || ""}`;
        if (n.art === "frage" || n.art === "anmelden") el.className = "c-karte" + (n.stand && n.stand !== "offen" ? " erledigt" : "");
        if (n.art === "start") start(el);
        else if (n.art === "arbeitet") el.innerHTML = `<i aria-hidden="true"></i><span>Claude arbeitet …</span>`;
        else el.innerHTML = inhalt(n);
        el.schluessel = n.schluessel;
      }
      if (liste.children[i] !== el) liste.insertBefore(el, liste.children[i] || null);
    });
    alt.forEach((e) => e.remove());
    if (amEnde) unten();
    senden.textContent = C.laeuft ? "Stopp" : "Senden";
    senden.classList.toggle("primary", !C.laeuft);
    $("#cNeu").disabled = C.laeuft || !C.liste.length;
  }
  const unten = () => { liste.scrollTop = liste.scrollHeight; };
  function start(el) {
    el.innerHTML = `<p>Schreib, was am Video anders werden soll. Claude ändert es und du siehst das Ergebnis links in der Vorschau.</p>`;
    for (const t of ["Such Versprecher und nimm sie raus.", "Setz passende Hervorhebungen und Zooms.", "Mach die Untertitel größer und besser lesbar."]) {
      const b = document.createElement("button");
      b.textContent = t;
      b.addEventListener("click", () => { feld.value = t; hoehe(); feld.focus(); });
      el.append(b);
    }
  }
  liste.addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    try {
      if (b.dataset.ja !== undefined) {
        $$("button", b.parentElement).forEach((x) => (x.disabled = true));
        nimm(await ruf("/antwort", { schluessel: b.closest("[data-id]").schluessel, ja: b.dataset.ja === "1" }));
        feld.focus();
      } else if ("anmelden" in b.dataset) {
        if (!C.konto?.befehl) await ruf("/anmelden", {});
        C.wartet = Date.now();
        pruefeKonto();
      }
    } catch (err) { toast(err.message, true); }
  });

  // ---------------------------------------------------------------- Was ist im Studio gerade offen?
  function bezug() {
    if (!state.detail) return { einfach };
    const s = Streifen.stelle(), w = $("#tab-hl").classList.contains("active") ? state.hlSel : null;
    return { projekt: state.current, einfach, bereich: ($("#tabs .active") && !einfach ? $("#tabs .active").textContent : $(".schritte .active")?.lastChild.textContent) || "",
      markiert: s.markiert, position: s.position == null ? null : [s.position], woerter: w ? [w.a, w.b] : null, schnitt_offen: !!state.cutDirty };
  }
  function zeigeBezug() {
    const b = bezug();
    $("#cBezug").textContent = !b.projekt ? "Kein Projekt offen" : `Projekt ${b.projekt}`
      + (b.markiert ? ` · markiert ${de(b.markiert[0])}–${de(b.markiert[1])} s` : b.woerter ? ` · ${b.woerter[1] - b.woerter[0] + 1} Wörter markiert` : b.position ? ` · bei ${de(b.position[0])} s` : "");
  }

  // ---------------------------------------------------------------- Senden
  function hoehe() { feld.style.height = "auto"; feld.style.height = Math.min(160, feld.scrollHeight + 2) + "px"; }
  feld.addEventListener("input", hoehe);
  feld.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!C.laeuft) schicke(); }
  });
  $("form", box).addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!C.laeuft) return schicke();
    try { await ruf("/stopp", {}); hole(); } catch (err) { toast(err.message, true); }
  });
  async function schicke() {
    const t = feld.value.trim();
    if (!t || C.sendet) return;
    C.sendet = true;
    try {
      if (Object.keys(pendingPatch).length) await new Promise((r) => setTimeout(r, 600));  // gerade bewegte Regler erst speichern
      const st = await ruf("", { text: t, studio: bezug() });
      feld.value = "";
      hoehe();
      nimm(st);
      unten();
    } catch (err) { toast(err.message, true); }
    C.sendet = false;
  }
  $("#cNeu").addEventListener("click", async () => {
    try { nimm(await ruf("/leeren", {})); feld.focus(); } catch (err) { toast(err.message, true); }
  });

  // ---------------------------------------------------------------- Stand holen
  function nimm(st) {
    if (st.nachrichten) C.liste = st.nachrichten;
    C.rev = st.rev;
    C.laeuft = st.laeuft;
    if (C.geaendert !== null && st.geaendert !== C.geaendert) C.neuLaden = true;
    C.geaendert = st.geaendert;
    if (C.konto?.angemeldet && C.liste.at(-1)?.art === "anmelden") C.konto = null;
    zeichne();
  }
  let holt = false, uhr;
  async function hole() {
    clearTimeout(uhr);
    if (!holt) {
      holt = true;
      try { nimm(await ruf(`?rev=${C.rev}`)); } catch { /* Studio startet neu oder ist beendet */ }
      holt = false;
    }
    if (C.neuLaden) aktualisiere();
    clearTimeout(uhr);
    uhr = setTimeout(hole, C.laeuft ? 600 : 4000);
  }
  async function aktualisiere() {  // Claude hat etwas geändert – Eingaben der Person dabei nicht überschreiben
    const el = document.activeElement;
    const tippt = el?.closest(".panel") && (el.tagName === "TEXTAREA" || el.tagName === "INPUT" && !["checkbox", "radio", "button"].includes(el.type));
    if (tippt || Object.keys(pendingPatch).length || $("dialog[open]")) return;  // nächste Runde
    C.neuLaden = false;
    try {
      const vorher = new Set(state.projects.map((p) => p.name));
      await loadProjects();
      await Promise.all([refreshMedia(), refreshStyles()]);
      const neu = state.projects.find((p) => p.ready && !vorher.has(p.name));
      const name = neu && (!state.current || C.liste.length) ? neu.name : state.current;
      if (!name) return;
      const t = name === state.current ? P.time() : 0, spielt = P.playing();
      await openProject(name);
      if (t) $("#player").src = `/p/${name}/preview.html?t=${t.toFixed(2)}&n=${Date.now()}`;
      if (spielt) P.pause();
    } catch (e) { toast(e.message, true); }
  }
  async function pruefeKonto() {
    clearTimeout(C.kontoUhr);
    try { C.konto = await ruf("/konto"); } catch { return; }
    if (C.konto.angemeldet) {
      if (C.wartet) toast("Claude ist angemeldet.");
      C.wartet = 0;
    } else if (C.wartet && Date.now() - C.wartet < 600000) C.kontoUhr = setTimeout(pruefeKonto, 3000);
    else C.wartet = 0;
    zeichne();
  }

  setInterval(() => { if (!box.hidden) zeigeBezug(); }, 400);
  zeichne();
  if ((localStorage.getItem("board.chat") ?? "1") === "1" && innerWidth >= 700) zeige(true, false);
  else hole();
})();
