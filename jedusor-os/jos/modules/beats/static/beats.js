/* Beat Digger : bibliothèque, lecteur, sources, téléchargements, réglages. Dépend de window.OS (os.js). */
(() => {
  "use strict";
  const { $, $$, api, toast, html, raw, formData, fillForm, busy, debounce, copy } = OS;
  const BOOT = JSON.parse($("#bd-boot").textContent);
  const API = "/api/beats";

  /* ---------- Icônes (mêmes tracés que jos/icons.py) ---------- */
  const PATHS = {
    play: '<path d="M7 4.5v15l12-7.5z"/>',
    pause: '<path d="M8 4v16M16 4v16"/>',
    star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z"/>',
    folder: '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>',
    copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V4H3v13h4"/>',
    trash: '<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 14h10l1-14M9 7V4h6v3"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5L20 16"/><path d="M20 20v-4h-4"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    youtube: '<rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="m10 9 5 3-5 3z"/>',
  };
  const svg = (name, size = 16) => `<svg class="i" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PATHS[name]}</svg>`;
  const ic = (name, size = 16) => raw(svg(name, size));
  const dur = s => { s = Math.max(0, Math.round(Number(s) || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  const STATUS_TONE = { a_ecouter: "", gardee: "good", ecartee: "", utilisee: "info" };

  /* ---------- État ---------- */
  const state = { items: [], sel: null, detail: null, playing: null, filters: { status: "", favorite: false, compat: "" } };
  const params = new URLSearchParams(location.search);
  if (params.get("status")) state.filters.status = params.get("status");

  /* ---------- Onglets ---------- */
  function showTab(name) {
    $$("#bd-tabs .tab").forEach(t => t.classList.toggle("on", t.dataset.tab === name));
    $$(".bd-panel").forEach(p => p.classList.toggle("hidden", p.dataset.panel !== name));
    if (name === "sources") loadSources();
    if (name === "telechargements") { loadJobs(); loadFolders(); }
    if (name === "reglages") fillForm($("#bd-settings"), BOOT.settings);
    history.replaceState(null, "", `${location.pathname}${location.search}${name === "bibliotheque" ? "" : "#" + name}`);
  }
  $("#bd-tabs").addEventListener("click", e => { const t = e.target.closest("[data-tab]"); if (t) showTab(t.dataset.tab); });
  document.addEventListener("click", e => {
    const go = e.target.closest("[data-tab-go]");
    if (go) { showTab(go.dataset.tabGo); $("#bd-tabs").scrollIntoView({ behavior: "smooth" }); }
    const href = e.target.closest("tr[data-href]");
    if (href) location.href = href.dataset.href;
  });

  /* ---------- Bibliothèque ---------- */
  const keySel = $("#f-key");
  keySel.insertAdjacentHTML("beforeend", BOOT.keys.map(k => html`<option value="${k.camelot}">${k.label}</option>`).join(""));

  function query() {
    const p = new URLSearchParams();
    const v = id => $(id).value.trim();
    if (v("#f-q")) p.set("q", v("#f-q"));
    if (v("#f-bpm-min")) p.set("bpm_min", v("#f-bpm-min"));
    if (v("#f-bpm-max")) p.set("bpm_max", v("#f-bpm-max"));
    if ($("#f-halftime").checked) p.set("halftime", "true");
    if (keySel.value) p.set("key", keySel.value);
    if (v("#f-origin")) p.set("origin", v("#f-origin"));
    if (v("#f-rating") !== "0") p.set("min_rating", v("#f-rating"));
    if (v("#f-tag")) p.set("tag", v("#f-tag"));
    if (state.filters.status) p.set("status", state.filters.status);
    if (state.filters.favorite) p.set("favorite", "true");
    if (state.filters.compat) p.set("compat", state.filters.compat);
    return p;
  }

  async function loadTracks() {
    const p = query();
    $("#bd-csv").href = `${API}/export.csv?${p}`;
    $("#f-reset").classList.toggle("hidden", [...p.keys()].length === 0);
    let data;
    try { data = await api(`${API}/tracks?${p}`); } catch { return; }
    state.items = data.items;
    $("#bd-lib-count").textContent = data.stats.total;
    $("#bd-tags").innerHTML = data.tags.map(t => html`<option value="${t}">`).join("");
    $("#bd-count").textContent = `${data.items.length} prod${data.items.length > 1 ? "s" : ""}`;
    $("#bd-lib-empty").classList.toggle("hidden", data.stats.total > 0);
    $("#bd-lib-nomatch").classList.toggle("hidden", !(data.stats.total > 0 && !data.items.length));
    $("#bd-table").classList.toggle("hidden", !data.items.length);
    renderRows();
  }
  const reload = debounce(loadTracks, 200);

  const stars = t => raw(`<span class="bd-stars" data-id="${t.id}">${[1, 2, 3, 4, 5].map(n =>
    `<button type="button" class="${n <= t.rating ? "on" : ""}" data-rate="${n}" title="${n} / 5">${svg("star", 13)}</button>`).join("")}</span>`);

  function row(t) {
    const playing = state.playing && state.playing.id === t.id;
    const key = t.key_en ? html`<span title="${t.key_fr} · confiance ${Math.round((t.key_confidence || 0) * 100)} %" class="${t.key_confidence < 0.3 ? "bd-low" : ""}">${t.key_en}</span>` : raw('<span class="faint">—</span>');
    let bpm = raw('<span class="faint">—</span>');
    if (t.analysis_status === "pending") bpm = raw('<span class="badge info">analyse</span>');
    else if (t.analysis_status === "error") bpm = raw(html`<span class="badge warn" title="${t.analysis_error}">erreur</span>`);
    else if (t.bpm) bpm = raw(html`<span title="${t.bpm_alt ? (t.bpm_alt < t.bpm ? "Half-time " : "Double-time ") + Math.round(t.bpm_alt) : ""} · confiance ${Math.round((t.bpm_confidence || 0) * 100)} %" class="${t.bpm_confidence < 0.3 ? "bd-low" : ""}">${Math.round(t.bpm)}</span>`);
    return html`<tr data-id="${t.id}" class="${state.sel === t.id ? "sel" : ""} ${t.status === "ecartee" ? "out" : ""}">
      <td><button class="icon-btn bd-rowbtn ${playing ? "playing" : ""}" type="button" data-play="${t.id}" aria-label="Écouter" ${t.file_exists ? "" : "disabled"}>${ic(playing && !audio.paused ? "pause" : "play", 14)}</button></td>
      <td class="bd-title"><b class="bd-ellipsis" title="${t.title}">${t.title}</b><small class="bd-ellipsis">${t.channel || t.origin_label}${t.file_exists ? "" : " · fichier introuvable"}</small></td>
      <td class="num" data-value="${t.bpm || 0}">${bpm}</td>
      <td data-value="${t.key_en || ""}">${key}</td>
      <td data-value="${t.camelot ? t.camelot.padStart(3, "0") : ""}">${t.camelot ? raw(html`<span class="badge accent">${t.camelot}</span>`) : ""}</td>
      <td class="num" data-value="${t.duration || 0}">${t.duration ? dur(t.duration) : "—"}</td>
      <td class="num" data-value="${t.loudness ?? -99}">${t.loudness != null ? String(t.loudness).replace(".", ",") : "—"}</td>
      <td class="num" data-value="${t.energy ?? 0}">${t.energy ?? "—"}</td>
      <td data-value="${t.rating}">${stars(t)}</td>
      <td data-value="${t.status}"><span class="badge ${STATUS_TONE[t.status] || ""}">${t.status_label}</span></td>
      <td class="nowrap muted small" data-value="${t.added_at}">${OS.date(t.added_at, false)}</td>
      <td class="actions"><button class="icon-btn ${t.favorite ? "on" : ""}" type="button" data-fav="${t.id}" title="Favori (F)">${ic("star", 15)}</button></td>
    </tr>`;
  }
  function renderRows() { $("#bd-rows").innerHTML = state.items.map(row).join(""); }
  function updateItem(t) {
    const i = state.items.findIndex(x => x.id === t.id);
    if (i >= 0) {
      state.items[i] = { ...state.items[i], ...t };
      const tr = $(`#bd-rows tr[data-id="${t.id}"]`);
      if (tr) tr.outerHTML = row(state.items[i]);
    }
    if (state.detail && state.detail.id === t.id) renderDetail({ ...state.detail, ...t });
  }

  async function patch(id, body, msg) {
    try {
      const t = await api(`${API}/tracks/${id}`, { method: "PATCH", body });
      updateItem(t);
      if (state.playing && state.playing.id === id) { state.playing = { ...state.playing, ...t }; syncPlayer(); }
      if (msg) toast(msg, "good");
      syncCards(t);
      return t;
    } catch { return null; }
  }

  function select(id, { scroll = false } = {}) {
    state.sel = id;
    $$("#bd-rows tr").forEach(tr => tr.classList.toggle("sel", +tr.dataset.id === id));
    if (scroll) $(`#bd-rows tr[data-id="${id}"]`)?.scrollIntoView({ block: "nearest" });
    loadDetail(id);
    const t = state.items.find(x => x.id === id);
    const chip = $("#f-compat");
    if (t && t.camelot) {
      chip.classList.remove("hidden");
      chip.innerHTML = html`Compatible avec ${t.camelot}`;
      chip.dataset.id = id;
    } else if (!state.filters.compat) chip.classList.add("hidden");
  }

  $("#bd-rows").addEventListener("click", e => {
    const tr = e.target.closest("tr[data-id]"); if (!tr) return;
    const id = +tr.dataset.id;
    const play = e.target.closest("[data-play]");
    const fav = e.target.closest("[data-fav]");
    const rate = e.target.closest("[data-rate]");
    if (play) { togglePlay(id); return; }
    if (fav) { const t = state.items.find(x => x.id === id); patch(id, { favorite: !t.favorite }); return; }
    if (rate) { const t = state.items.find(x => x.id === id); const n = +rate.dataset.rate; patch(id, { rating: t.rating === n ? 0 : n }); return; }
    select(id);
  });
  $("#bd-rows").addEventListener("dblclick", e => { const tr = e.target.closest("tr[data-id]"); if (tr) play(+tr.dataset.id); });

  // Filtres
  ["#f-q", "#f-bpm-min", "#f-bpm-max", "#f-tag"].forEach(s => $(s).addEventListener("input", reload));
  ["#f-halftime", "#f-key", "#f-origin", "#f-rating"].forEach(s => $(s).addEventListener("change", reload));
  $("#f-status").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    state.filters.status = b.dataset.v;
    $$("#f-status button").forEach(x => x.classList.toggle("on", x === b));
    loadTracks();
  });
  $$("#f-status button").forEach(x => x.classList.toggle("on", x.dataset.v === state.filters.status));
  $("#f-fav").addEventListener("click", e => { state.filters.favorite = !state.filters.favorite; e.currentTarget.classList.toggle("on", state.filters.favorite); loadTracks(); });
  $("#f-compat").addEventListener("click", e => {
    const chip = e.currentTarget;
    state.filters.compat = state.filters.compat ? "" : chip.dataset.id;
    chip.classList.toggle("on", !!state.filters.compat);
    loadTracks();
  });
  $("#f-reset").addEventListener("click", () => {
    ["#f-q", "#f-bpm-min", "#f-bpm-max", "#f-tag"].forEach(s => { $(s).value = ""; });
    $("#f-halftime").checked = false; keySel.value = ""; $("#f-origin").value = ""; $("#f-rating").value = "0";
    state.filters = { status: "", favorite: false, compat: "" };
    $$("#f-status button").forEach(x => x.classList.toggle("on", x.dataset.v === ""));
    $("#f-fav").classList.remove("on"); $("#f-compat").classList.remove("on");
    loadTracks();
  });

  $("#bd-export-fav").addEventListener("click", e => busy(e.currentTarget, async () => {
    try {
      const r = await api(`${API}/export/favorites`, { method: "POST" });
      toast(`${r.copied} favori${r.copied > 1 ? "s" : ""} copié${r.copied > 1 ? "s" : ""} dans ${r.path}`, "good");
      if (r.missing.length) toast(`${r.missing.length} fichier(s) introuvable(s)`, "bad");
    } catch { /* toast déjà affiché */ }
  }));

  /* ---------- Détail ---------- */
  async function loadDetail(id) {
    try { renderDetail(await api(`${API}/tracks/${id}`)); } catch { /* */ }
  }
  const conf = v => raw(`<span class="bd-conf" title="Confiance ${Math.round((v || 0) * 100)} %"><i style="width:${Math.round((v || 0) * 100)}%"></i></span>`);
  function renderDetail(t) {
    state.detail = t;
    const box = $("#bd-detail");
    const statusSeg = Object.entries(BOOT.statuses).map(([k, v]) => html`<button type="button" class="${t.status === k ? "on" : ""}" data-status="${k}">${v}</button>`).join("");
    box.innerHTML = html`
      <div><h3>${t.title}</h3><div class="muted small">${t.channel ? (t.channel_url ? raw(html`<a class="link" href="${t.channel_url}" target="_blank" rel="noopener">${t.channel}</a>`) : t.channel) : t.origin_label}${t.views ? ` · ${OS.compact(t.views)} vues` : ""}</div></div>
      <canvas class="bd-detail-wave" id="bd-d-wave" height="56"></canvas>
      <div class="row" style="gap:6px">
        <button class="btn sm primary" type="button" data-d="play" ${t.file_exists ? "" : "disabled"}>${ic("play", 13)} Écouter</button>
        <button class="btn sm" type="button" data-d="reveal" title="Ouvrir dans le Finder">${ic("folder", 13)} Finder</button>
        <button class="btn sm" type="button" data-d="copy" title="Copier le chemin du fichier">${ic("copy", 13)} Chemin</button>
        ${t.url ? raw(html`<a class="btn sm" href="${t.url}" target="_blank" rel="noopener" title="Vidéo d'origine : licence / lien d'achat en description">${ic("youtube", 13)}</a>`) : ""}
      </div>
      <dl class="kv">
        <dt>BPM</dt><dd>${t.bpm ? raw(html`<b class="num">${t.bpm.toString().replace(".", ",")}</b>${conf(t.bpm_confidence)}${t.bpm_alt ? raw(html` <span class="muted small">· ${t.bpm_alt < t.bpm ? "half-time" : "double-time"} ${Math.round(t.bpm_alt)}</span>`) : ""}`) : "—"}</dd>
        <dt>Tonalité</dt><dd>${t.key_fr ? raw(html`<b>${t.key_label}</b>${conf(t.key_confidence)}`) : "—"}</dd>
        <dt>Camelot</dt><dd>${t.camelot ? raw(html`<span class="badge accent">${t.camelot}</span> <span class="muted small">s'enchaîne avec</span>`) : "—"}</dd>
      </dl>
      ${t.compatible.length ? raw(`<div class="bd-chips">${t.compatible.map(c => html`<button class="chip" type="button" data-camelot="${c}" title="Filtrer sur ${c}">${c}</button>`).join("")}</div>`) : ""}
      <dl class="kv">
        <dt>Durée</dt><dd class="num">${t.duration ? dur(t.duration) : "—"}</dd>
        <dt>Loudness</dt><dd class="num">${t.loudness != null ? `${String(t.loudness).replace(".", ",")} ${t.loudness_unit}` : "—"}</dd>
        <dt>Énergie</dt><dd class="num">${t.energy ?? "—"}${t.energy != null ? " / 100" : ""}</dd>
        <dt>Source</dt><dd>${t.origin_label}${t.upload_date ? ` · publiée le ${OS.date(t.upload_date)}` : ""}</dd>
        <dt>Fichier</dt><dd class="small mono" title="${t.path}">${t.filename}${t.file_exists ? "" : raw(' <span class="badge bad">introuvable</span>')}</dd>
        ${t.analysis_status === "error" ? raw(html`<dt>Analyse</dt><dd><span class="badge warn">${t.analysis_error}</span></dd>`) : ""}
      </dl>
      <div class="seg" id="bd-d-status">${raw(statusSeg)}</div>
      <div class="row between"><span class="label">Note</span>${stars(t)}</div>
      <label class="field"><span>Tags</span><input class="input sm" id="bd-d-tags" value="${t.tags}" placeholder="dark, piano, à proposer" list="bd-tags"></label>
      <label class="field"><span>Notes</span><textarea class="textarea small" id="bd-d-notes" rows="3" placeholder="Idée de thème, couplet, à qui l'envoyer…">${t.notes}</textarea></label>
      <div class="row">
        <button class="btn sm ghost" type="button" data-d="analyze">${ic("refresh", 13)} Réanalyser</button>
        <span class="spacer"></span>
        <button class="btn sm ghost danger" type="button" data-d="delete">${ic("trash", 13)} Retirer</button>
      </div>`;
    drawWave($("#bd-d-wave"), t.peaks || [], state.playing && state.playing.id === t.id && audio.duration ? audio.currentTime / audio.duration : 0);
  }

  $("#bd-detail").addEventListener("click", async e => {
    const t = state.detail; if (!t) return;
    const act = e.target.closest("[data-d]")?.dataset.d;
    const st = e.target.closest("[data-status]");
    const rate = e.target.closest("[data-rate]");
    const cam = e.target.closest("[data-camelot]");
    if (st) patch(t.id, { status: st.dataset.status });
    if (rate) patch(t.id, { rating: t.rating === +rate.dataset.rate ? 0 : +rate.dataset.rate });
    if (cam) { keySel.value = cam.dataset.camelot; loadTracks(); }
    if (e.target.id === "bd-d-wave" && t.file_exists) {
      const frac = e.offsetX / e.target.clientWidth;
      if (!state.playing || state.playing.id !== t.id) await play(t.id);
      seek(frac);
    }
    if (act === "play") togglePlay(t.id);
    if (act === "copy") copy(t.path, "Chemin copié");
    if (act === "reveal") { try { const r = await api(`${API}/tracks/${t.id}/reveal`, { method: "POST" }); if (!r.ok) toast(r.detail); } catch { /* */ } }
    if (act === "analyze") { await api(`${API}/tracks/${t.id}/analyze`, { method: "POST" }); toast("Analyse relancée", "good"); updateItem({ id: t.id, analysis_status: "pending" }); pollJobs(true); }
    if (act === "delete") {
      $("#bd-del-text").textContent = `Retirer « ${t.title} » de la bibliothèque ?`;
      $("#bd-del-file-wrap").classList.toggle("hidden", !t.managed);
      $("#bd-del-file").checked = false;
      $("#bd-del").showModal();
    }
  });
  $("#bd-detail").addEventListener("change", e => {
    const t = state.detail; if (!t) return;
    if (e.target.id === "bd-d-tags") patch(t.id, { tags: e.target.value }, "Tags enregistrés");
    if (e.target.id === "bd-d-notes") patch(t.id, { notes: e.target.value }, "Notes enregistrées");
  });
  $("#bd-del-go").addEventListener("click", async () => {
    const t = state.detail;
    try {
      await api(`${API}/tracks/${t.id}?delete_file=${$("#bd-del-file").checked}`, { method: "DELETE" });
      $("#bd-del").close();
      if (state.playing && state.playing.id === t.id) { audio.pause(); $("#bd-player").classList.add("hidden"); state.playing = null; }
      state.detail = null; state.sel = null;
      $("#bd-detail").innerHTML = '<div class="muted small">Prod retirée.</div>';
      toast("Prod retirée", "good");
      loadTracks();
    } catch { /* */ }
  });

  /* ---------- Forme d'onde ---------- */
  function drawWave(canvas, peaks, progress = 0) {
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 300, h = canvas.clientHeight || 44;
    canvas.width = w * dpr; canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    const css = getComputedStyle(document.documentElement);
    const played = css.getPropertyValue("--accent").trim() || "#FF5A1F";
    const rest = css.getPropertyValue("--border-strong").trim() || "#ccc";
    if (!peaks.length) { ctx.fillStyle = rest; ctx.fillRect(0, h / 2 - 0.5, w, 1); return; }
    const bars = Math.max(1, Math.floor(w / 2));
    for (let i = 0; i < bars; i++) {
      const a = Math.floor((i / bars) * peaks.length), b = Math.max(a + 1, Math.floor(((i + 1) / bars) * peaks.length));
      let v = 0; for (let k = a; k < b; k++) v = Math.max(v, peaks[k] || 0);
      const bh = Math.max(1, v * (h - 4));
      ctx.fillStyle = i / bars < progress ? played : rest;
      ctx.fillRect(i * 2, (h - bh) / 2, 1.4, bh);
    }
  }

  /* ---------- Lecteur ---------- */
  const audio = $("#bd-audio");
  const playerWave = $("#bd-p-wave");

  async function trackFor(id) {
    if (state.detail && state.detail.id === id && state.detail.peaks) return state.detail;
    return api(`${API}/tracks/${id}`);
  }
  async function play(id) {
    let t;
    try { t = await trackFor(id); } catch { return; }
    if (!t.file_exists) { toast("Fichier introuvable sur le disque", "bad"); return; }
    state.playing = t;
    audio.src = `${API}/tracks/${id}/audio`;
    $("#bd-player").classList.remove("hidden");
    syncPlayer();
    try { await audio.play(); } catch { toast("Lecture impossible dans le navigateur (format ?)", "bad"); }
  }
  function togglePlay(id) {
    if (state.playing && state.playing.id === id) { audio.paused ? audio.play() : audio.pause(); return; }
    play(id);
  }
  function seek(frac) { if (audio.duration) audio.currentTime = Math.max(0, Math.min(1, frac)) * audio.duration; }
  function syncPlayer() {
    const t = state.playing; if (!t) return;
    $("#bd-p-title").textContent = t.title;
    const bits = [t.bpm ? `${Math.round(t.bpm)} BPM` : null, t.key_en ? `${t.key_en} · ${t.camelot}` : null, t.channel].filter(Boolean);
    $("#bd-p-sub").textContent = bits.join(" · ");
    $("#bd-p-fav").classList.toggle("on", !!t.favorite);
    $("#bd-pp").innerHTML = svg(audio.paused ? "play" : "pause", 18);
    $$("[data-play]").forEach(b => {
      const on = +b.dataset.play === t.id;
      b.classList.toggle("playing", on);
      if (b.classList.contains("bd-rowbtn")) b.innerHTML = svg(on && !audio.paused ? "pause" : "play", 14);
      if (b.classList.contains("bd-play")) b.innerHTML = svg(on && !audio.paused ? "pause" : "play", 18);
    });
    $$(".bd-pick").forEach(c => c.classList.toggle("playing", +c.dataset.track === t.id));
    drawProgress();
  }
  function drawProgress() {
    const t = state.playing; if (!t) return;
    const frac = audio.duration ? audio.currentTime / audio.duration : 0;
    drawWave(playerWave, t.peaks || [], frac);
    if (state.detail && state.detail.id === t.id) drawWave($("#bd-d-wave"), state.detail.peaks || [], frac);
    $("#bd-p-time").textContent = dur(audio.currentTime);
    $("#bd-p-dur").textContent = dur(audio.duration || t.duration);
  }
  let raf = 0;
  audio.addEventListener("timeupdate", () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(drawProgress); });
  ["play", "pause", "loadedmetadata"].forEach(ev => audio.addEventListener(ev, syncPlayer));
  audio.addEventListener("ended", () => step(1, true));
  audio.addEventListener("error", () => { if (audio.src) toast("Lecture impossible : fichier illisible ou déplacé", "bad"); });
  $("#bd-pp").addEventListener("click", () => { if (state.playing) togglePlay(state.playing.id); });
  playerWave.addEventListener("click", e => seek(e.offsetX / playerWave.clientWidth));
  $("#bd-p-fav").addEventListener("click", () => { const t = state.playing; if (t) patch(t.id, { favorite: !t.favorite }); });
  window.addEventListener("resize", debounce(drawProgress, 100));

  // Cartes de la sélection : lecture directe, garder / écarter
  $("#bd-selection").addEventListener("click", async e => {
    const p = e.target.closest("[data-play]");
    if (p) { togglePlay(+p.dataset.play); return; }
    const d = e.target.closest("[data-decide]");
    if (d) {
      const card = d.closest(".bd-pick");
      const already = (d.dataset.decide === "gardee" && card.classList.contains("is-kept")) || (d.dataset.decide === "ecartee" && card.classList.contains("is-out"));
      try {
        const it = await api(`${API}/selection-items/${card.dataset.item}/decision`, { method: "POST", body: { decision: already ? null : d.dataset.decide } });
        card.classList.toggle("is-kept", it.decision === "gardee");
        card.classList.toggle("is-out", it.decision === "ecartee");
        card.querySelector('[data-decide="gardee"]').classList.toggle("dark", it.decision === "gardee");
        if (it.track) updateItem(it.track);
      } catch { /* */ }
    }
  });
  function syncCards(t) {
    const card = $(`.bd-pick[data-track="${t.id}"]`); if (!card) return;
    card.classList.toggle("is-kept", t.status === "gardee");
    card.classList.toggle("is-out", t.status === "ecartee");
    card.querySelector('[data-decide="gardee"]')?.classList.toggle("dark", t.status === "gardee");
  }
  $("#bd-day")?.addEventListener("change", e => { location.href = `/beats?day=${e.target.value}`; });

  /* ---------- Raccourcis clavier ---------- */
  function step(dir, autoplay = false) {
    if (!state.items.length) return;
    const ref = autoplay && state.playing ? state.playing.id : (state.sel ?? state.playing?.id);
    let i = state.items.findIndex(x => x.id === ref);
    i = i < 0 ? 0 : Math.max(0, Math.min(state.items.length - 1, i + dir));
    const t = state.items[i];
    if (autoplay && t.id === ref) return;
    select(t.id, { scroll: true });
    if (autoplay || (state.playing && !audio.paused)) play(t.id);
  }
  document.addEventListener("keydown", e => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.target.closest("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
    const id = state.sel ?? state.playing?.id;
    const t = state.items.find(x => x.id === id) || (state.playing && state.playing.id === id ? state.playing : null);
    const k = e.key.toLowerCase();
    if (e.key === " ") {
      e.preventDefault();
      if (id) togglePlay(id); else if (state.items[0]) { select(state.items[0].id); play(state.items[0].id); }
    } else if (k === "j") { e.preventDefault(); step(-1); }
    else if (k === "k") { e.preventDefault(); step(1); }
    else if (!t) return;
    else if (k === "f") patch(t.id, { favorite: !t.favorite });
    else if (/^[1-5]$/.test(e.key)) patch(t.id, { rating: +e.key });
    else if (e.key === "0") patch(t.id, { rating: 0 });
    else if (k === "x") patch(t.id, { status: "ecartee" }, "Écartée");
    else if (k === "g") patch(t.id, { status: "gardee" }, "Gardée");
    else if (k === "u") patch(t.id, { status: "utilisee" }, "Marquée utilisée");
  });

  /* ---------- Import : bouton + glisser-déposer ---------- */
  async function upload(files) {
    files = [...files].filter(f => /\.(mp3|wav|aiff?|flac|m4a|aac|ogg|opus|caf)$/i.test(f.name));
    if (!files.length) { toast("Aucun fichier audio reconnu", "bad"); return; }
    const fd = new FormData(); files.forEach(f => fd.append("files", f));
    toast(`Import de ${files.length} fichier${files.length > 1 ? "s" : ""}…`);
    try {
      const r = await api(`${API}/import`, { method: "POST", form: fd });
      toast(`${r.added.length} prod${r.added.length > 1 ? "s" : ""} ajoutée${r.added.length > 1 ? "s" : ""}, analyse en cours`, "good");
      loadTracks(); pollJobs(true);
    } catch { /* */ }
  }
  $("#bd-file").addEventListener("change", e => { upload(e.target.files); e.target.value = ""; });
  let dragDepth = 0;
  const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
  document.addEventListener("dragenter", e => { if (hasFiles(e)) { dragDepth++; $("#bd-drop").classList.remove("hidden"); } });
  document.addEventListener("dragleave", e => { if (hasFiles(e) && --dragDepth <= 0) { dragDepth = 0; $("#bd-drop").classList.add("hidden"); } });
  document.addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
  document.addEventListener("drop", e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); dragDepth = 0; $("#bd-drop").classList.add("hidden");
    upload(e.dataTransfer.files);
  });

  /* ---------- Téléchargements ---------- */
  async function submitDownload(form) {
    const data = formData(form);
    try {
      const r = await api(`${API}/download`, { method: "POST", body: { urls: data.urls, format: data.format } });
      toast(`${r.count} lien${r.count > 1 ? "s" : ""} en file d'attente`, "good");
      if (!r.worker) toast("Tâches de fond arrêtées (JOS_SCHEDULER=0) : la file ne sera pas traitée", "bad");
      form.reset(); form.closest("dialog")?.close();
      pollJobs(true);
    } catch { /* */ }
  }
  $("#bd-dl-form").addEventListener("submit", e => { e.preventDefault(); busy(e.submitter, () => submitDownload(e.target)); });
  $("#bd-dl-inline").addEventListener("submit", e => { e.preventDefault(); busy(e.submitter, () => submitDownload(e.target)); });

  const JOB_LABEL = { queued: ["En attente", ""], running: ["En cours", "info"], done: ["Terminé", "good"], error: ["Erreur", "bad"], cancelled: ["Annulé", ""] };
  let jobsTimer = 0, lastActive = 0;
  async function loadJobs() {
    let data;
    try { data = await api(`${API}/jobs`, { quiet: true }); } catch { return 0; }
    const active = data.counts.queued + data.counts.running;
    const badge = $("#bd-jobs-badge");
    badge.textContent = active; badge.classList.toggle("hidden", !active);
    $("#bd-jobs-empty").classList.toggle("hidden", data.items.length > 0);
    $("#bd-jobs").innerHTML = data.items.map(j => {
      const [label, tone] = JOB_LABEL[j.status] || [j.status, ""];
      const pct = Math.round((j.progress || 0) * 100);
      return html`<tr>
        <td class="bd-title"><b class="bd-ellipsis" title="${j.title || j.target}">${j.title || j.target}</b><small class="bd-ellipsis">${j.kind === "download" ? "Téléchargement" : "Analyse"} · ${j.target}</small></td>
        <td><span class="badge ${tone}">${label}</span></td>
        <td>${j.status === "running" || j.status === "queued" ? raw(html`<div class="progress"><i style="width:${pct}%"></i></div><small class="muted">${j.message || ""}</small>`) : raw(html`<small class="${j.status === "error" ? "" : "muted"}">${j.message || ""}</small>`)}</td>
        <td class="nowrap muted small">${OS.ago(j.created_at)}</td>
        <td class="actions">${j.status === "error" || j.status === "cancelled" ? raw(html`<button class="btn sm" type="button" data-retry="${j.id}">Réessayer</button>`) : ""}${j.status === "queued" || j.status === "running" ? raw(html`<button class="icon-btn" type="button" data-cancel="${j.id}" title="Annuler">${ic("x", 14)}</button>`) : ""}</td>
      </tr>`;
    }).join("");
    // Quand des jobs se terminent, on rafraîchit la bibliothèque (nouvelles prods, analyses).
    if (active < lastActive) { loadTracks(); refreshSelection(); }
    lastActive = active;
    return active;
  }
  async function pollJobs() {
    clearTimeout(jobsTimer);
    const active = await loadJobs();
    jobsTimer = setTimeout(pollJobs, active ? 1500 : 10000);
  }
  $("#bd-jobs").addEventListener("click", async e => {
    const r = e.target.closest("[data-retry]"), c = e.target.closest("[data-cancel]");
    if (r) await api(`${API}/jobs/${r.dataset.retry}/retry`, { method: "POST" });
    if (c) await api(`${API}/jobs/${c.dataset.cancel}/cancel`, { method: "POST" });
    if (r || c) pollJobs(true);
  });
  $("#bd-jobs-clear").addEventListener("click", async () => { await api(`${API}/jobs/clear`, { method: "POST" }); pollJobs(true); });

  // Mise à jour légère des cartes de sélection (progression des téléchargements) sans recharger la page.
  let selSignature = "";
  async function refreshSelection() {
    const day = $("#bd-selection").dataset.day;
    if (day !== BOOT.today) return;
    let sel;
    try { sel = await api(`${API}/selection?day=${day}`, { quiet: true }); } catch { return; }
    if (!sel) return;
    const sig = sel.status + sel.items.map(i => `${i.id}:${i.track ? i.track.analysis_status : i.job?.status}`).join(",");
    if (selSignature && sig !== selSignature && !(state.playing && !audio.paused)) location.reload();
    selSignature = sig;
    sel.items.forEach(i => {
      const b = $(`[data-item-job="${i.id}"]`);
      if (b && i.job) b.textContent = `${i.job.message || "En file d'attente"} ${Math.round((i.job.progress || 0) * 100)} %`;
    });
  }

  /* ---------- Dossiers ---------- */
  async function loadFolders() {
    let list;
    try { list = await api(`${API}/folders`, { quiet: true }); } catch { return; }
    $("#bd-folders").innerHTML = list.length ? list.map(f => html`<tr>
      <td class="mono small">${f.path}${f.exists ? "" : raw(' <span class="badge bad">introuvable</span>')}</td>
      <td class="num">${f.tracks}</td>
      <td class="muted small">${f.last_scan_at ? OS.ago(f.last_scan_at) : "—"}</td>
      <td class="actions"><button class="btn sm" type="button" data-rescan="${f.id}">${ic("refresh", 13)} Rescanner</button><button class="icon-btn" type="button" data-unwatch="${f.id}" title="Ne plus surveiller">${ic("x", 14)}</button></td>
    </tr>`).join("") : '<tr><td colspan="4" class="muted small">Aucun dossier surveillé. Ajoute par exemple ~/Music/Prods pour analyser tes propres prods sans les copier.</td></tr>';
  }
  $("#bd-folders").addEventListener("click", async e => {
    const r = e.target.closest("[data-rescan]"), u = e.target.closest("[data-unwatch]");
    if (r) busy(r, async () => { const x = await api(`${API}/folders/${r.dataset.rescan}/rescan`, { method: "POST" }); toast(`${x.added} nouvelle(s) prod(s)`, "good"); loadFolders(); loadTracks(); pollJobs(true); });
    if (u) { await api(`${API}/folders/${u.dataset.unwatch}`, { method: "DELETE" }); loadFolders(); }
  });
  $("#bd-scan-form").addEventListener("submit", e => {
    e.preventDefault();
    busy(e.submitter, async () => {
      const d = formData(e.target);
      try {
        const r = await api(`${API}/scan`, { method: "POST", body: { path: d.path, watch: d.watch } });
        toast(`${r.added} prod${r.added > 1 ? "s" : ""} ajoutée${r.added > 1 ? "s" : ""} sur ${r.total} fichier${r.total > 1 ? "s" : ""}`, "good");
        e.target.closest("dialog").close(); loadTracks(); loadFolders(); pollJobs(true);
      } catch { /* */ }
    });
  });

  /* ---------- Sources ---------- */
  async function loadSources() {
    let list;
    try { list = await api(`${API}/sources`); } catch { return; }
    $("#bd-sources-empty").classList.toggle("hidden", list.length > 0);
    $("#bd-sources").innerHTML = list.map(s => html`<tr data-id="${s.id}">
      <td><span class="badge ${s.kind === "channel" ? "accent" : "outline"}">${s.kind === "channel" ? "Chaîne" : "Recherche"}</span></td>
      <td class="bd-title"><b class="bd-ellipsis">${s.label}</b>${s.label !== s.value ? raw(html`<small class="bd-ellipsis">${s.value}</small>`) : ""}</td>
      <td>${s.kind === "channel" ? raw(html`<label class="check"><input type="checkbox" data-src="favorite" ${s.favorite ? "checked" : ""}></label>`) : raw('<span class="faint">—</span>')}</td>
      <td><label class="check"><input type="checkbox" data-src="enabled" ${s.enabled ? "checked" : ""}></label></td>
      <td class="muted small nowrap">${s.last_run_at ? `${OS.ago(s.last_run_at)} · ${s.last_count ?? 0} résultats` : "jamais"}</td>
      <td class="actions"><button class="icon-btn" type="button" data-src-del title="Supprimer">${ic("trash", 14)}</button></td>
    </tr>`).join("");
  }
  $("#bd-sources").addEventListener("change", async e => {
    const cb = e.target.closest("[data-src]"); if (!cb) return;
    const id = cb.closest("tr").dataset.id;
    try { await api(`${API}/sources/${id}`, { method: "PATCH", body: { [cb.dataset.src]: cb.checked } }); } catch { cb.checked = !cb.checked; }
  });
  $("#bd-sources").addEventListener("click", async e => {
    const del = e.target.closest("[data-src-del]"); if (!del) return;
    await api(`${API}/sources/${del.closest("tr").dataset.id}`, { method: "DELETE" });
    loadSources();
  });
  const srcForm = $("#bd-source-form");
  $("#bd-source-kind").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    $$("#bd-source-kind button").forEach(x => x.classList.toggle("on", x === b));
    srcForm.elements.kind.value = b.dataset.v;
    const ch = b.dataset.v === "channel";
    $("#bd-source-label").textContent = ch ? "Chaîne YouTube" : "Recherche YouTube";
    srcForm.elements.value.placeholder = ch ? "https://www.youtube.com/@beatmaker ou @beatmaker" : "Ninho type beat";
    $("#bd-source-hint").textContent = ch ? "Ses derniers uploads sont examinés chaque jour." : "Les vidéos les plus récentes pour cette recherche.";
  });
  srcForm.addEventListener("submit", e => {
    e.preventDefault();
    busy(e.submitter, async () => {
      try {
        await api(`${API}/sources`, { method: "POST", body: formData(srcForm) });
        const kind = srcForm.elements.kind.value;
        srcForm.reset(); srcForm.elements.kind.value = kind;
        toast("Source ajoutée", "good"); loadSources();
      } catch { /* */ }
    });
  });

  /* ---------- Digger ---------- */
  async function dig(btn) {
    await busy(btn, async () => {
      try {
        await api(`${API}/dig`, { method: "POST" });
        toast("Digger lancé : recherche des prods…", "good");
        // On suit l'avancement, puis on recharge quand la sélection est prête.
        for (let i = 0; i < 120; i++) {
          await new Promise(r => setTimeout(r, 2500));
          const sel = await api(`${API}/selection`, { quiet: true }).catch(() => null);
          if (sel && sel.status !== "running") { location.href = "/beats"; return; }
        }
      } catch { /* */ }
    });
  }
  $("#bd-dig").addEventListener("click", e => dig(e.currentTarget));
  $$("[data-dig]").forEach(b => b.addEventListener("click", e => dig(e.currentTarget)));

  /* ---------- Réglages ---------- */
  $("#bd-settings").addEventListener("submit", e => {
    e.preventDefault();
    busy(e.submitter, async () => {
      try {
        const r = await api(`${API}/settings`, { method: "PUT", body: formData(e.target) });
        BOOT.settings = r.settings; fillForm(e.target, r.settings);
        toast("Réglages enregistrés", "good");
      } catch { /* */ }
    });
  });

  /* ---------- Démarrage ---------- */
  const hash = location.hash.slice(1);
  if (["sources", "telechargements", "reglages"].includes(hash)) showTab(hash);
  loadTracks().then(() => {
    const id = +params.get("track");
    if (id) {
      if (!state.items.some(x => x.id === id)) $("#f-reset").click();
      setTimeout(() => select(id, { scroll: true }), 300);
    }
  });
  pollJobs(true);
  setInterval(refreshSelection, 5000);
})();
