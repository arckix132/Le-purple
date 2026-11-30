/* Carnet — éditeur. Une <textarea> (saisie, sélection, annuler natif) recouverte d'un calque
   qui affiche le même texte avec les rimes colorées, la marge (mesure / syllabes) et les replis.
   Les deux couches partagent police, marges et retour à la ligne : elles restent alignées.
   La textarea grandit avec son contenu ; c'est le conteneur qui défile, donc pas de synchro de scroll. */
import { Metronome, barsDuration, formatDuration } from "./metronome.js";

const { $, $$, api, toast, html, raw, debounce, esc } = window.OS;

const FOLD = "⁣"; // séparateur invisible collé à la balise d'une section repliée
const SECTION_RE = /^\s*\[([^\]]{1,60})\]\s*$/;
const data = JSON.parse($("#text-data").textContent);
const ta = $("#ed-text");
const overlay = $("#ed-overlay");
const wrap = $("#ed-wrap");

const state = {
  folds: [],          // corps des sections repliées, dans l'ordre des balises marquées
  analysis: null,     // dernière analyse serveur
  analyzedLines: [],  // lignes (texte complet) telles qu'envoyées à l'analyse
  dirty: false,
  saving: false,
  pending: false,
  lastSaved: null,
};

/* ------------------------------------------------------------------ texte affiché / complet */
const displayLines = () => ta.value.split("\n");
const isFolded = line => line.endsWith(FOLD);
const sectionOf = line => { const m = SECTION_RE.exec(line.replace(FOLD, "")); return m ? m[1] : null; };

/** Texte complet (sections dépliées) + correspondance ligne affichée -> ligne complète. */
function expand() {
  const out = [], map = [];
  let k = 0;
  for (const line of displayLines()) {
    map.push(out.length);
    if (isFolded(line)) {
      out.push(line.replaceAll(FOLD, ""));
      const body = state.folds[k++];
      if (body !== undefined) out.push(...body.split("\n"));
    } else out.push(line.replaceAll(FOLD, ""));
  }
  // filet de sécurité : un repli orphelin n'est jamais perdu
  while (k < state.folds.length) out.push(...state.folds[k++].split("\n"));
  return { text: out.join("\n"), map, lines: out };
}
const fullText = () => expand().text;

function setValue(value, caret = null) {
  ta.value = value;
  if (caret !== null) ta.setSelectionRange(caret, caret);
  refresh();
}

function lineStart(lines, idx) {
  let pos = 0;
  for (let i = 0; i < idx; i++) pos += lines[i].length + 1;
  return pos;
}

function foldIndexAt(lines, idx) {
  let k = 0;
  for (let i = 0; i < idx; i++) if (isFolded(lines[i])) k++;
  return k;
}

function fold(idx) {
  const lines = displayLines();
  if (isFolded(lines[idx])) return unfold(idx);
  let end = idx + 1;
  while (end < lines.length && !sectionOf(lines[end])) end++;
  while (end > idx + 1 && !lines[end - 1].trim()) end--; // les lignes vides restent visibles
  if (end <= idx + 1) return;
  const body = lines.slice(idx + 1, end);
  const caret = ta.selectionStart;
  const start = lineStart(lines, idx + 1), stop = lineStart(lines, end) - 1;
  state.folds.splice(foldIndexAt(lines, idx), 0, body.join("\n"));
  lines.splice(idx, end - idx, lines[idx] + FOLD);
  const removed = stop - start + 1;
  setValue(lines.join("\n"), caret > stop ? caret - removed : Math.min(caret, start - 1));
}

/** Déplie la section affichée à la ligne idx. Renvoie le nombre de caractères insérés et leur position. */
function unfold(idx, keepSelection = true) {
  const lines = displayLines();
  if (!isFolded(lines[idx])) return { at: 0, added: 0 };
  const k = foldIndexAt(lines, idx);
  const body = state.folds.splice(k, 1)[0] ?? "";
  const at = lineStart(lines, idx) + lines[idx].length - 1; // fin de la balise, marqueur retiré
  lines[idx] = lines[idx].replaceAll(FOLD, "");
  lines.splice(idx + 1, 0, ...body.split("\n"));
  const [s, e] = [ta.selectionStart, ta.selectionEnd];
  const added = body.length + 1;
  ta.value = lines.join("\n");
  if (keepSelection) {
    const shift = p => (p > at ? p - 1 + added : p);
    ta.setSelectionRange(shift(s), shift(e));
  }
  refresh();
  return { at, added };
}

function unfoldAll() {
  const lines = displayLines();
  for (let i = lines.length - 1; i >= 0; i--) if (isFolded(lines[i])) unfold(i);
}

/* Toute modification qui touche une balise repliée la déplie d'abord, puis rejoue la frappe :
   aucun texte caché ne peut être effacé ou dupliqué. */
ta.addEventListener("beforeinput", e => {
  if (!state.folds.length) return;
  let s = ta.selectionStart, en = ta.selectionEnd;
  if (e.inputType.startsWith("deleteContentBackward") || e.inputType.startsWith("deleteWordBackward") || e.inputType.startsWith("deleteSoftLineBackward")) s = Math.max(0, s - 1);
  if (e.inputType.startsWith("delete") && e.inputType.includes("Forward")) en += 1;
  const lines = displayLines();
  const first = ta.value.slice(0, s).split("\n").length - 1;
  const last = ta.value.slice(0, en).split("\n").length - 1;
  const hit = [];
  for (let i = first; i <= Math.min(last, lines.length - 1); i++) if (isFolded(lines[i])) hit.push(i);
  if (!hit.length) return;
  e.preventDefault();
  for (const i of hit.reverse()) unfold(i);
  const replay = {
    insertText: () => document.execCommand("insertText", false, e.data ?? ""),
    insertReplacementText: () => document.execCommand("insertText", false, e.data ?? ""),
    insertLineBreak: () => document.execCommand("insertText", false, "\n"),
    insertParagraph: () => document.execCommand("insertText", false, "\n"),
    deleteContentBackward: () => document.execCommand("delete"),
    deleteContentForward: () => document.execCommand("forwardDelete"),
  }[e.inputType];
  if (replay) replay(); else toast("Section dépliée : recommence l'action.");
});
ta.addEventListener("paste", e => {
  const text = e.clipboardData?.getData("text/plain");
  if (text && text.includes(FOLD)) { e.preventDefault(); document.execCommand("insertText", false, text.replaceAll(FOLD, "")); }
});
for (const evt of ["copy", "cut"]) {
  ta.addEventListener(evt, e => {
    if (ta.value.slice(ta.selectionStart, ta.selectionEnd).includes(FOLD)) {
      e.preventDefault(); unfoldAll(); toast("Sections dépliées : recommence la sélection.");
    }
  });
}

/* ------------------------------------------------------------------ rendu du calque */
function analysisFor(fullIdx, fullLine) {
  const a = state.analysis;
  if (!a || state.analyzedLines[fullIdx] !== fullLine) return null;
  return a.lines[fullIdx] || null;
}

function renderLine(line, d, map, full) {
  const fi = map[d];
  const title = sectionOf(line);
  if (title !== null) {
    const folded = isFolded(line);
    let count = "";
    if (folded) {
      const body = state.folds[foldIndexAt(displayLines(), d)] || "";
      const n = body.split("\n").filter(l => l.trim()).length;
      count = html`<span class="fold-n">${n} ligne${n > 1 ? "s" : ""} repliée${n > 1 ? "s" : ""}</span>`;
    }
    return html`<div class="l sec"><button type="button" class="fold ${folded ? "closed" : ""}" data-line="${d}" title="${folded ? "Déplier" : "Replier"} la section">▾</button>${line.replaceAll(FOLD, "")}${raw(count)}</div>`;
  }
  if (!line.trim()) return `<div class="l">​</div>`;
  const a = analysisFor(fi, full[fi]);
  let body = esc(line);
  let gut = "", syl = "";
  if (a && a.kind === "lyric") {
    gut = a.bar;
    syl = a.syllables;
    const r = a.rhyme;
    if (r && r.end > r.start) {
      body = esc(line.slice(0, r.start)) +
        `<mark class="c${r.color} d${r.depth}${r.exact ? " x" : ""}" title="${r.exact ? "Rime" : "Assonance"} sur ${r.depth} syllabe${r.depth > 1 ? "s" : ""}">` +
        esc(line.slice(r.start, r.end)) + "</mark>" + esc(line.slice(r.end));
    }
  }
  const hi = state.analysis && syl && Math.abs(syl - avgOfSection(a)) >= 4 ? " hi" : "";
  return `<div class="l"><span class="g">${gut}</span>${body}<span class="s${hi}">${syl}</span></div>`;
}

function avgOfSection(a) {
  if (!a || !state.analysis) return 0;
  const s = state.analysis.sections.find(sec => sec.index === a.section);
  return s ? s.avg_syllables : 0;
}

function render() {
  const { map, lines: full } = expand();
  overlay.innerHTML = displayLines().map((l, d) => renderLine(l, d, map, full)).join("");
  ta.style.height = "auto";
  ta.style.height = `${Math.max(ta.scrollHeight, overlay.scrollHeight)}px`;
}

overlay.addEventListener("mousedown", e => {
  const b = e.target.closest(".fold");
  if (!b) return;
  e.preventDefault();
  fold(+b.dataset.line);
  markDirty();
});

/* ------------------------------------------------------------------ analyse */
const analyze = debounce(async () => {
  const { text, lines } = expand();
  try {
    const res = await api("/api/carnet/analyze", { method: "POST", body: { text, bpm: bpm() }, quiet: true });
    state.analysis = res;
    state.analyzedLines = lines;
    render();
    renderStats();
    renderFlow();
  } catch { /* l'éditeur reste utilisable sans analyse */ }
}, 160);

function refresh() { render(); analyze(); }

function renderStats() {
  const a = state.analysis;
  if (!a) return;
  const parts = [`${a.bars} mesure${a.bars > 1 ? "s" : ""}`, `${a.avg_syllables} syl./mesure`];
  if (a.seconds) parts.push(formatDuration(a.seconds));
  $("#ed-stats").textContent = parts.join(" · ");
}

function renderFlow() {
  const a = state.analysis;
  const out = $("#flow-out");
  if (!a || !a.sections.length || !a.bars) { out.innerHTML = '<p class="small muted">Écris quelques lignes pour voir ton flow.</p>'; return; }
  const rows = a.sections.map(s => html`<tr><td>${s.title || "Début"}</td><td class="num">${s.bars}</td><td class="num">${s.avg_syllables}</td><td class="num">${s.seconds ? formatDuration(s.seconds) : "—"}</td><td class="num">${s.syllables_per_second ?? "—"}</td></tr>`);
  out.innerHTML = html`<table class="table ed-flow"><thead><tr><th>Section</th><th class="num">Mes.</th><th class="num">Syl./mes.</th><th class="num">Durée</th><th class="num">Syl./s</th></tr></thead><tbody>${rows.map(raw)}</tbody></table>
    <p class="small muted">${bpm() ? "" : "Indique le BPM du texte pour la durée et le débit."}</p>`;
}

/* ------------------------------------------------------------------ sauvegarde */
const saveState = $("#save-state");
function setSaveState(text, cls = "") { saveState.textContent = text; saveState.className = `ed-save small ${cls || "muted"}`; }
const bpm = () => { const v = parseFloat($("#ed-bpm").value); return v >= 30 && v <= 300 ? v : null; };

function payload() {
  return { title: $("#ed-title").value, content: fullText(), status: $("#ed-status").value, bpm: bpm(), tags: $("#ed-tags").value, beat_ref: data.beat_ref || null };
}

async function save() {
  if (state.saving) { state.pending = true; return; }
  state.saving = true; state.dirty = false;
  setSaveState("Enregistrement…");
  try {
    const res = await api(`/api/carnet/texts/${data.id}`, { method: "PUT", body: payload(), quiet: true });
    state.lastSaved = new Date();
    document.title = `${res.title} · Jédusor OS`;
    setSaveState(state.dirty ? "Modifié" : `Enregistré ${state.lastSaved.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`, state.dirty ? "dirty" : "");
  } catch (e) {
    state.dirty = true;
    setSaveState("Non enregistré, nouvel essai…", "err");
    setTimeout(save, 5000);
  } finally {
    state.saving = false;
    if (state.pending) { state.pending = false; save(); }
  }
}
const saveSoon = debounce(save, 900);
function markDirty() { state.dirty = true; setSaveState("Modifié", "dirty"); saveSoon(); }

function flush() {
  if (!state.dirty) return;
  const blob = new Blob([JSON.stringify(payload())], { type: "application/json" });
  navigator.sendBeacon?.(`/api/carnet/texts/${data.id}/save`, blob);
  state.dirty = false;
}
window.addEventListener("pagehide", flush);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
window.addEventListener("beforeunload", e => { if (state.dirty || state.saving) { flush(); } });

ta.addEventListener("input", () => { refresh(); markDirty(); });
$("#ed-title").addEventListener("input", markDirty);
$("#ed-title").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); ta.focus(); } });
$("#ed-status").addEventListener("change", markDirty);
$("#ed-tags").addEventListener("input", markDirty);
$("#ed-bpm").addEventListener("input", () => { markDirty(); analyze(); if (bpm()) { setMetroBpm(bpm()); $("#d-bpm").value = bpm(); updateDuration(); } });
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
  if (e.key === "Escape" && document.body.classList.contains("carnet-focus")) toggleFocus(false);
});

/* ------------------------------------------------------------------ préférences d'affichage */
const pref = (k, v) => { try { if (v === undefined) return localStorage.getItem(`carnet.${k}`); localStorage.setItem(`carnet.${k}`, v); } catch { return null; } };
function setMono(on) { wrap.classList.toggle("mono", on); $("#toggle-mono").classList.toggle("on", on); pref("mono", on ? "1" : "0"); render(); }
function toggleFocus(on = !document.body.classList.contains("carnet-focus")) {
  document.body.classList.toggle("carnet-focus", on); $("#toggle-focus").classList.toggle("on", on); render(); ta.focus();
}
$("#toggle-mono").addEventListener("click", () => setMono(!wrap.classList.contains("mono")));
$("#toggle-focus").addEventListener("click", () => toggleFocus());
new ResizeObserver(() => render()).observe(wrap);

/* ------------------------------------------------------------------ panneau : onglets */
$$(".ed-tabs .tab").forEach(t => t.addEventListener("click", () => {
  $$(".ed-tabs .tab").forEach(x => x.classList.toggle("on", x === t));
  $$(".ed-pane").forEach(p => { p.hidden = p.dataset.pane !== t.dataset.tab; });
  pref("tab", t.dataset.tab);
}));

/* ------------------------------------------------------------------ dictionnaire de rimes */
const LEVELS = [["riche", "Riches", "3 syllabes"], ["suffisante", "Suffisantes", "2 syllabes"], ["pauvre", "Pauvres", "1 syllabe"], ["assonance", "Assonances", "même voyelle"]];
let rhymeSyl = "";
let lastWord = "";
const rhymeOut = $("#rhyme-out");

const lookup = debounce(async word => {
  word = word.trim();
  if (!word || word.length > 60) return;
  lastWord = word;
  rhymeOut.innerHTML = '<div class="skeleton" style="height:80px"></div>';
  try {
    const q = new URLSearchParams({ word, limit: "40" });
    if (rhymeSyl) q.set("syllables", rhymeSyl);
    const r = await api(`/api/carnet/rhymes?${q}`, { quiet: true });
    if (word !== lastWord) return;
    const groups = LEVELS.map(([k, label, hint]) => {
      const items = r.groups[k] || [];
      if (!items.length) return "";
      return html`<h4>${label} <span>${hint} · ${items.length}</span></h4><div class="words">${items.map(it => raw(html`<button type="button" data-word="${it.word}" title="/${it.phonetic}/ — cliquer pour copier">${it.word}<small>${it.syllables}</small></button>`))}</div>`;
    }).join("");
    rhymeOut.innerHTML = html`<p class="small"><b>${r.word}</b> <span class="phon">/${r.phonetic}/</span> · ${r.syllables} syllabe${r.syllables > 1 ? "s" : ""}</p>` +
      (groups || '<p class="small muted">Aucune rime trouvée dans le dictionnaire.</p>');
  } catch { rhymeOut.innerHTML = '<p class="small muted">Dictionnaire indisponible pour le moment.</p>'; }
}, 140);

$("#rhyme-q").addEventListener("input", e => lookup(e.target.value));
$$("#rhyme-syl button").forEach(b => b.addEventListener("click", () => {
  $$("#rhyme-syl button").forEach(x => x.classList.toggle("on", x === b));
  rhymeSyl = b.dataset.syl; if (lastWord) lookup(lastWord);
}));
rhymeOut.addEventListener("click", e => { const b = e.target.closest("button[data-word]"); if (b) window.OS.copy(b.dataset.word, `« ${b.dataset.word} » copié`); });

const WORD_CHAR = /[A-Za-zÀ-ÖØ-öø-ÿœŒæÆ'’-]/;
function wordAtCaret() {
  const v = ta.value, s = ta.selectionStart, e = ta.selectionEnd;
  if (e > s && e - s < 50) return v.slice(s, e).replaceAll(FOLD, "").trim();
  let a = s, b = s;
  while (a > 0 && WORD_CHAR.test(v[a - 1])) a--;
  while (b < v.length && WORD_CHAR.test(v[b])) b++;
  let w = v.slice(a, b).replace(/^[-'’]+|[-'’]+$/g, "");
  const ap = w.search(/['’][^'’]*$/); // « j'fais » -> « fais »
  if (ap >= 0) w = w.slice(ap + 1);
  return w;
}
function caretLookup() {
  const w = wordAtCaret();
  if (w && w !== lastWord && !/^\[/.test(w)) { $("#rhyme-q").value = w; lookup(w); }
}
ta.addEventListener("mouseup", caretLookup);
ta.addEventListener("keyup", e => { if (e.key.startsWith("Arrow") || e.key === "Home" || e.key === "End") caretLookup(); });
ta.addEventListener("select", caretLookup);

/* ------------------------------------------------------------------ métronome & prod */
const metro = new Metronome({
  onBeat: (beat, bar) => {
    $$("#m-beats i").forEach((d, i) => d.classList.toggle("on", i === beat));
    $("#m-status").textContent = metro.bars ? `Mesure ${bar} / ${metro.bars}` : `Mesure ${bar}`;
  },
  onStop: () => { $$("#m-beats i").forEach(d => d.classList.remove("on")); $("#m-play").innerHTML = "Métronome"; $("#m-status").textContent = "Arrêté."; },
});
function setMetroBpm(v) { v = Math.round(v); metro.bpm = v; $("#m-bpm").value = v; $("#m-bpm-view").textContent = v; }
$("#m-bpm").addEventListener("input", e => setMetroBpm(+e.target.value));
$("#m-play").addEventListener("click", () => {
  try { const on = metro.toggle(); $("#m-play").textContent = on ? "Stop" : "Métronome"; }
  catch (err) { toast(err.message, "bad"); }
});
$("#m-tap").addEventListener("click", () => { const v = metro.tap(); if (v) setMetroBpm(v); });
$("#m-bars").addEventListener("input", e => { metro.bars = Math.max(0, parseInt(e.target.value, 10) || 0); });
$("#m-loop").addEventListener("change", e => { metro.loop = e.target.checked; });

function updateDuration() {
  const s = barsDuration(+$("#d-bars").value, +$("#d-bpm").value);
  $("#d-out").textContent = s ? `${formatDuration(s)} (${s.toFixed(1).replace(".", ",")} s)` : "—";
}
$("#d-bars").addEventListener("input", updateDuration);
$("#d-bpm").addEventListener("input", updateDuration);

const audio = $("#beat-audio");
function playBeat(src, label, beatBpm) {
  audio.src = src; audio.hidden = false;
  $("#beat-now").hidden = false;
  $("#beat-now").innerHTML = html`En boucle : <b>${label}</b>${beatBpm ? ` · ${beatBpm} BPM` : ""}`;
  if (beatBpm) { setMetroBpm(beatBpm); $("#d-bpm").value = beatBpm; updateDuration(); if (!bpm()) { $("#ed-bpm").value = beatBpm; markDirty(); analyze(); } }
  audio.play().catch(() => {});
}
$("#beat-file").addEventListener("change", e => {
  const f = e.target.files[0];
  if (!f) return;
  playBeat(URL.createObjectURL(f), f.name, null);
  data.beat_ref = `fichier:${f.name}`; markDirty();
});
async function loadLibrary() {
  const box = $("#beat-library");
  try {
    const lib = await api("/api/carnet/beats", { quiet: true });
    if (!lib.available) { box.textContent = "Bibliothèque Beat Digger absente : choisis un fichier audio local."; return; }
    if (!lib.items.length) { box.textContent = "Aucune prod dans la bibliothèque Beat Digger pour l'instant."; return; }
    box.innerHTML = html`<select class="select sm" id="beat-select"><option value="">Choisir une prod de la bibliothèque…</option>${lib.items.map(it => raw(html`<option value="${it.id}" data-bpm="${it.bpm || ""}" ${it.exists ? "" : "disabled"}>${it.title}${it.bpm ? ` · ${it.bpm} BPM` : ""}${it.exists ? "" : " (fichier absent)"}</option>`))}</select>`;
    const sel = $("#beat-select");
    const current = (data.beat_ref || "").startsWith("beats:") ? data.beat_ref.slice(6) : "";
    if (current) sel.value = current;
    sel.addEventListener("change", () => {
      const opt = sel.selectedOptions[0];
      if (!sel.value) return;
      playBeat(`/api/carnet/beats/${sel.value}/audio`, opt.textContent, +opt.dataset.bpm || null);
      data.beat_ref = `beats:${sel.value}`; markDirty();
    });
  } catch { box.textContent = "Bibliothèque de prods indisponible : choisis un fichier local."; }
}

/* ------------------------------------------------------------------ versions */
let selectedVersion = null;
async function openVersions() {
  if (state.dirty) await save();
  $("#versions").showModal();
  selectedVersion = null; $("#v-restore").disabled = true;
  $("#v-preview").textContent = "Choisis une version à gauche.";
  const list = await api(`/api/carnet/texts/${data.id}/versions`);
  const reasons = { creation: "Création", auto: "Auto", manuel: "Manuelle", "avant restauration": "Avant restauration" };
  $("#v-list").innerHTML = list.length ? list.map(v => html`<li data-id="${v.id}"><b>${new Date(v.created_at).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" })}</b><small>${reasons[v.reason] || v.reason} · ${v.bars} mesures</small></li>`).join("")
    : '<li class="muted">Pas encore de version.</li>';
}
$("#open-versions").addEventListener("click", openVersions);
$("#v-list").addEventListener("click", async e => {
  const li = e.target.closest("li[data-id]");
  if (!li) return;
  $$("#v-list li").forEach(x => x.classList.toggle("on", x === li));
  const v = await api(`/api/carnet/versions/${li.dataset.id}`);
  selectedVersion = v.id;
  $("#v-preview").textContent = v.content;
  $("#v-restore").disabled = false;
});
$("#v-restore").addEventListener("click", async () => {
  if (!selectedVersion) return;
  if (state.dirty) await save();
  const t = await api(`/api/carnet/texts/${data.id}/versions/${selectedVersion}/restore`, { method: "POST" });
  state.folds = [];
  setValue(t.content, 0);
  setSaveState("Version restaurée");
  $("#versions").close();
  toast("Version restaurée. L'état précédent reste dans l'historique.", "good");
});
$("#v-snapshot").addEventListener("click", async () => {
  if (state.dirty) await save();
  await api(`/api/carnet/texts/${data.id}/versions`, { method: "POST" });
  toast("Version créée", "good");
  openVersions();
});
$("#export-txt").addEventListener("click", async e => { if (state.dirty) { e.preventDefault(); await save(); location.href = e.currentTarget.href; } });

/* ------------------------------------------------------------------ démarrage */
ta.value = data.content || "";
setMono(pref("mono") === "1");
const tab = pref("tab");
if (tab) $(`.ed-tabs .tab[data-tab="${tab}"]`)?.click();
setMetroBpm(data.bpm || 90);
$("#d-bpm").value = Math.round(data.bpm || 140);
updateDuration();
loadLibrary();
refresh();
setSaveState("Enregistré");
ta.focus();
ta.setSelectionRange(ta.value.length, ta.value.length);
