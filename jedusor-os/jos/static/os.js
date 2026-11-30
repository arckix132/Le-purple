/* Jédusor OS — utilitaires partagés par toutes les pages (exposés sur window.OS). */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  /** fetch JSON avec gestion d'erreur : lève une Error dont .message vient de {detail}. */
  async function api(path, { method = "GET", body, form, headers = {}, quiet = false } = {}) {
    const opts = { method, headers: { Accept: "application/json", ...headers } };
    if (form) opts.body = form; // FormData : laisse le navigateur poser le Content-Type
    else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
    let res;
    try { res = await fetch(path, opts); }
    catch (e) { if (!quiet) toast("Serveur injoignable. Jédusor OS tourne-t-il encore ?", "bad"); throw e; }
    const type = res.headers.get("content-type") || "";
    const data = type.includes("json") ? await res.json() : await res.text();
    if (!res.ok) {
      let msg = (data && data.detail) || `Erreur ${res.status}`;
      if (Array.isArray(msg)) msg = msg.map(d => `${(d.loc || []).slice(1).join(".")} : ${d.msg}`).join(" · ");
      if (!quiet) toast(msg, "bad");
      const err = new Error(msg); err.status = res.status; err.data = data; throw err;
    }
    return data;
  }

  function toast(message, kind = "") {
    const box = $("#toasts");
    if (!box) return;
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.innerHTML = `${kind === "good" ? '<span class="dot"></span>' : ""}<span></span>`;
    el.lastChild.textContent = message;
    box.appendChild(el);
    setTimeout(() => { el.style.transition = "opacity .3s"; el.style.opacity = "0"; setTimeout(() => el.remove(), 300); }, kind === "bad" ? 6000 : 3200);
  }

  /** Sérialise un <form> en objet : nombres pour type=number, booléens pour checkbox. */
  function formData(form) {
    const out = {};
    for (const el of form.elements) {
      if (!el.name || el.disabled) continue;
      if (el.type === "checkbox") out[el.name] = el.checked;
      else if (el.type === "radio") { if (el.checked) out[el.name] = el.value; }
      else if (el.type === "number") out[el.name] = el.value === "" ? null : Number(el.value);
      else if (el.multiple) out[el.name] = [...el.selectedOptions].map(o => o.value);
      else out[el.name] = el.value;
    }
    return out;
  }

  /** Remplit un <form> depuis un objet. */
  function fillForm(form, data = {}) {
    for (const el of form.elements) {
      if (!el.name) continue;
      const v = data[el.name];
      if (el.type === "checkbox") el.checked = !!v;
      else if (el.type === "radio") el.checked = String(v) === el.value;
      else el.value = v ?? "";
    }
  }

  /** Bouton en attente pendant une promesse. */
  async function busy(btn, fn) {
    if (!btn) return fn();
    btn.classList.add("busy"); btn.disabled = true;
    try { return await fn(); } finally { btn.classList.remove("busy"); btn.disabled = false; }
  }

  const nf = (d = 0) => new Intl.NumberFormat("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  const eur = (v, d = 2) => `${nf(d).format(Number(v) || 0)} €`;
  const num = (v, d = 0) => nf(d).format(Number(v) || 0);
  function compact(v) {
    const n = Number(v) || 0, a = Math.abs(n);
    if (a >= 1e6) return `${nf(1).format(n / 1e6).replace(/,0$/, "")} M`;
    if (a >= 1e3) return `${nf(1).format(n / 1e3).replace(/,0$/, "")} k`;
    return nf(0).format(n);
  }
  const MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
  function date(v, withYear = true) {
    if (!v) return "—";
    const d = v instanceof Date ? v : new Date(String(v).length === 10 ? `${v}T12:00:00` : v);
    if (isNaN(d)) return "—";
    return `${d.getDate()} ${MONTHS[d.getMonth()]}${withYear ? ` ${d.getFullYear()}` : ""}`;
  }
  function ago(v) {
    const d = new Date(v); if (isNaN(d)) return "—";
    const s = (Date.now() - d) / 1000;
    if (s < 60) return "à l'instant";
    if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
    if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
    if (s < 86400 * 7) return `il y a ${Math.floor(s / 86400)} j`;
    return date(d);
  }
  const isoDay = (d = new Date()) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  /** Gabarit HTML échappé : html`<b>${nom}</b>` ; raw(x) pour injecter du HTML de confiance. */
  const RAW = Symbol("raw");
  const raw = s => ({ [RAW]: String(s) });
  function html(strings, ...values) {
    return strings.reduce((out, s, i) => {
      if (i >= values.length) return out + s;
      const v = values[i];
      const str = Array.isArray(v) ? v.map(x => (x && x[RAW] !== undefined ? x[RAW] : esc(x))).join("")
        : v && v[RAW] !== undefined ? v[RAW] : esc(v);
      return out + s + str;
    }, "");
  }
  const initials = name => String(name || "?").trim().split(/\s+/).slice(0, 2).map(p => p[0]).join("").toUpperCase();

  function copy(text, label = "Copié") {
    navigator.clipboard.writeText(text).then(() => toast(label, "good"), () => toast("Copie impossible", "bad"));
  }

  function debounce(fn, ms = 250) {
    let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  }

  /** Dialogs : <dialog class="modal" id="x"> ; data-open="x" et data-close sur les boutons. */
  document.addEventListener("click", e => {
    const opener = e.target.closest("[data-open]");
    if (opener) { const d = document.getElementById(opener.dataset.open); if (d) d.showModal(); }
    const closer = e.target.closest("[data-close]");
    if (closer) closer.closest("dialog")?.close();
    const cp = e.target.closest("[data-copy]");
    if (cp) copy(cp.dataset.copy);
  });
  document.addEventListener("mousedown", e => { if (e.target.tagName === "DIALOG" && e.target.classList.contains("modal")) e.target.close(); });

  /** Tri des tables : <th data-sort="num|text|date"> */
  document.addEventListener("click", e => {
    const th = e.target.closest("th[data-sort]");
    if (!th) return;
    const table = th.closest("table"), tbody = table.tBodies[0];
    const idx = [...th.parentNode.children].indexOf(th);
    const dir = th.classList.contains("sorted-asc") ? -1 : 1;
    $$("th", table).forEach(h => h.classList.remove("sorted-asc", "sorted-desc"));
    th.classList.add(dir === 1 ? "sorted-asc" : "sorted-desc");
    const kind = th.dataset.sort;
    const val = tr => {
      const td = tr.children[idx]; const v = td?.dataset.value ?? td?.textContent.trim() ?? "";
      if (kind === "num") return parseFloat(String(v).replace(/[^\d,.-]/g, "").replace(",", ".")) || 0;
      return v.toLowerCase();
    };
    [...tbody.rows].sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * dir).forEach(r => tbody.appendChild(r));
  });

  /* ---------- Palette ⌘K ---------- */
  const palette = $("#palette");
  if (palette) {
    const input = $("input", palette), list = $(".palette-list", palette);
    let items = [], sel = 0;
    const draw = () => {
      list.innerHTML = items.length ? items.map((it, i) => html`<li class="${i === sel ? "on" : ""}" data-i="${i}"><b>${it.title}</b><small>${it.subtitle || ""}</small><span class="badge">${it.module || ""}</span></li>`).join("")
        : '<li class="none">Aucun résultat</li>';
      list.querySelector(".on")?.scrollIntoView({ block: "nearest" });
    };
    const load = debounce(async q => {
      try { items = await api(`/api/search?q=${encodeURIComponent(q)}`, { quiet: true }); } catch { items = []; }
      sel = 0; draw();
    }, 120);
    const open = () => { input.value = ""; palette.showModal(); load(""); setTimeout(() => input.focus(), 10); };
    const go = i => { const it = items[i]; if (it) location.href = it.url; };
    document.addEventListener("keydown", e => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette.open ? palette.close() : open(); }
    });
    $$("[data-palette]").forEach(b => b.addEventListener("click", open));
    input.addEventListener("input", () => load(input.value));
    input.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); draw(); e.preventDefault(); }
      if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); draw(); e.preventDefault(); }
      if (e.key === "Enter") go(sel);
    });
    list.addEventListener("click", e => { const li = e.target.closest("li[data-i]"); if (li) go(+li.dataset.i); });
    palette.addEventListener("mousedown", e => { if (e.target === palette) palette.close(); });
  }

  window.OS = { $, $$, api, toast, formData, fillForm, busy, eur, num, compact, date, ago, isoDay, esc, html, raw, initials, copy, debounce };
})();
