/* Réseaux — calendrier de contenu (mois / semaine), glisser-déposer, fiche d'un post prévu. */
const { $, $$, api, toast, formData, fillForm, busy, html, isoDay } = window.OS;
const root = $("#planner");
const MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const DOW = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];
const state = { view: root.dataset.view, anchor: new Date(`${root.dataset.anchor}T12:00:00`), account: root.dataset.account, data: null };
const today = isoDay();
const iso = d => isoDay(d);
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const monday = d => addDays(d, -((d.getDay() + 6) % 7));

function range() {
  if (state.view === "semaine") { const s = monday(state.anchor); return [s, addDays(s, 6)]; }
  const first = new Date(state.anchor.getFullYear(), state.anchor.getMonth(), 1, 12);
  const last = new Date(state.anchor.getFullYear(), state.anchor.getMonth() + 1, 0, 12);
  return [monday(first), addDays(monday(last), 6)];
}

async function load() {
  const [s, e] = range();
  const q = new URLSearchParams({ start: iso(s), end: iso(e) });
  if (state.account) q.set("compte", state.account);
  state.data = await api(`/api/social/calendar?${q}`);
  render();
  const u = new URL(location.href);
  u.searchParams.set("vue", state.view); u.searchParams.set("jour", iso(state.anchor));
  state.account ? u.searchParams.set("compte", state.account) : u.searchParams.delete("compte");
  history.replaceState(null, "", u);
}

const color = p => (p.account_color || state.data.accounts[p.account_id]?.swatch || "var(--border-strong)");
const who = p => state.data.accounts[p.account_id]?.display || "Sans compte";
const stats = p => (p.post_id && p.post_views != null ? `${OS.compact(p.post_views)} vues · ${OS.compact(p.post_likes || 0)} likes` : "");

function item(p) {
  return html`<div class="cal-item is-${p.status}" draggable="true" data-plan="${p.id}" style="--c:${color(p)}" title="${p.title || p.hook} — ${p.status_label}">
    <i class="st ${p.status}"></i>${p.plan_time ? OS.raw(html`<span class="t">${p.plan_time}</span>`) : ""}<span class="x">${p.title || p.hook}</span></div>`;
}
function pub(p) {
  return html`<a class="cal-item pub" href="${p.url || "#"}" target="_blank" rel="noopener" style="--c:${p.swatch}" title="Publié : ${p.caption}${p.views != null ? ` — ${OS.num(p.views)} vues` : ""}">
    ${p.time && p.time !== "00:00" ? OS.raw(html`<span class="t">${p.time}</span>`) : ""}<span class="x">${p.caption || p.kind_label}</span>${p.views != null ? OS.raw(html`<span class="t">${OS.compact(p.views)}</span>`) : ""}</a>`;
}
function card(p) {
  return html`<div class="plan-card" draggable="true" data-plan="${p.id}" style="--c:${color(p)}">
    <div class="meta"><i class="st ${p.status}"></i>${p.plan_time || ""} ${p.status_label} · ${p.format_label}</div>
    <h4>${p.title || p.hook}</h4>${p.hook && p.title ? OS.raw(html`<div class="hook">« ${p.hook} »</div>`) : ""}
    <div class="meta">${who(p)}</div>${stats(p) ? OS.raw(html`<div class="stats">${stats(p)}</div>`) : ""}</div>`;
}

function render() {
  const [s, e] = range(), box = $("[data-cal]"), { plans, published } = state.data;
  const byDay = {};
  plans.forEach(p => (byDay[p.plan_day] ||= { plans: [], pub: [] }).plans.push(p));
  published.forEach(p => (byDay[p.day] ||= { plans: [], pub: [] }).pub.push(p));
  if (state.view === "semaine") {
    $("[data-cal-title]").textContent = `Semaine du ${s.getDate()} ${MONTHS[s.getMonth()]}`;
    let out = "";
    for (let i = 0; i < 7; i++) {
      const d = addDays(s, i), k = iso(d), day = byDay[k] || { plans: [], pub: [] };
      out += html`<div class="week-col ${k === today ? "today" : ""}" data-day="${k}"><div class="week-head"><span><b>${d.getDate()}</b>${DOW[i]}</span><button class="cal-add" data-add="${k}" title="Ajouter">+</button></div>
        ${OS.raw(day.plans.map(card).join(""))}${OS.raw(day.pub.map(pub).join(""))}</div>`;
    }
    box.innerHTML = `<div class="week">${out}</div>`;
  } else {
    $("[data-cal-title]").textContent = `${MONTHS[state.anchor.getMonth()]} ${state.anchor.getFullYear()}`;
    let out = DOW.map(d => `<div class="cal-dow">${d}</div>`).join("");
    for (let d = new Date(s); d <= e; d = addDays(d, 1)) {
      const k = iso(d), day = byDay[k] || { plans: [], pub: [] };
      const cls = [d.getMonth() !== state.anchor.getMonth() ? "out" : "", k === today ? "today" : "", k < today ? "past" : ""].join(" ");
      const items = day.plans.map(item).concat(day.pub.map(pub));
      const shown = items.slice(0, 4).join(""), more = items.length - 4;
      out += html`<div class="cal-cell ${cls}" data-day="${k}"><div class="cal-day"><span class="n">${d.getDate()}</span><button class="cal-add" data-add="${k}" title="Ajouter un post">+</button></div>
        ${OS.raw(shown)}${more > 0 ? OS.raw(html`<span class="cal-more" data-week="${k}">+ ${more} autre${more > 1 ? "s" : ""}</span>`) : ""}</div>`;
    }
    box.innerHTML = `<div class="cal">${out}</div>`;
  }
  const backlog = $("[data-backlog]");
  backlog.innerHTML = state.data.unscheduled.length ? state.data.unscheduled.map(card).join("") : `<p class="small muted" style="margin:0">Aucune carte en attente.</p>`;
}

/* Navigation */
document.addEventListener("click", e => {
  const nav = e.target.closest("[data-nav]");
  if (nav) {
    const n = Number(nav.dataset.nav);
    if (n === 0) state.anchor = new Date();
    else if (state.view === "semaine") state.anchor = addDays(state.anchor, 7 * n);
    else state.anchor = new Date(state.anchor.getFullYear(), state.anchor.getMonth() + n, 1, 12);
    load();
  }
  const v = e.target.closest("[data-view-btn]");
  if (v) { state.view = v.dataset.viewBtn; $$("[data-view-btn]").forEach(b => b.classList.toggle("on", b === v)); load(); }
  const more = e.target.closest("[data-week]");
  if (more) { state.view = "semaine"; state.anchor = new Date(`${more.dataset.week}T12:00:00`); $$("[data-view-btn]").forEach(b => b.classList.toggle("on", b.dataset.viewBtn === "semaine")); load(); }
  const add = e.target.closest("[data-add]");
  if (add) openPlan({ plan_day: add.dataset.add, status: "idee" });
  const np = e.target.closest("[data-new-plan]");
  if (np) openPlan({ plan_day: np.hasAttribute("data-undated") ? "" : "", status: "idee", account_id: state.account || "" });
  const pl = e.target.closest("[data-plan]");
  if (pl && !e.target.closest("a")) openPlan(findPlan(pl.dataset.plan));
});
document.addEventListener("dblclick", e => {
  const cell = e.target.closest("[data-day]");
  if (cell && !e.target.closest("[data-plan]")) openPlan({ plan_day: cell.dataset.day, status: "idee" });
});
$("[data-plan-account]").addEventListener("change", e => { state.account = e.target.value; load(); });
const findPlan = id => [...state.data.plans, ...state.data.unscheduled].find(p => String(p.id) === String(id));

/* Glisser-déposer : sur un jour (garde l'heure) ou dans « Non datés » */
let dragId = null;
document.addEventListener("dragstart", e => {
  const el = e.target.closest?.("[data-plan]");
  if (!el) return;
  dragId = el.dataset.plan; el.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", dragId);
});
document.addEventListener("dragend", e => { e.target.closest?.("[data-plan]")?.classList.remove("dragging"); $$(".drop").forEach(x => x.classList.remove("drop")); });
const target = e => e.target.closest?.("[data-day], [data-backlog]");
document.addEventListener("dragover", e => { const t = target(e); if (t && dragId) { e.preventDefault(); $$(".drop").forEach(x => x !== t && x.classList.remove("drop")); t.classList.add("drop"); } });
document.addEventListener("drop", async e => {
  const t = target(e);
  if (!t || !dragId) return;
  e.preventDefault(); t.classList.remove("drop");
  const day = t.dataset.day || null, plan = findPlan(dragId);
  dragId = null;
  if (!plan || plan.plan_day === day) return;
  plan.plan_day = day;
  if (!day) { state.data.plans = state.data.plans.filter(p => p !== plan); state.data.unscheduled.push(plan); }
  else if (!state.data.plans.includes(plan)) { state.data.unscheduled = state.data.unscheduled.filter(p => p !== plan); state.data.plans.push(plan); }
  render();
  try { await api(`/api/social/plans/${plan.id}`, { method: "PATCH", body: { plan_day: day } }); toast(day ? `Déplacé au ${OS.date(day)}` : "Retiré du calendrier", "good"); }
  catch { load(); }
});

/* Fiche d'un post prévu */
const modal = $("#plan-modal"), form = $("#plan-form");
function counts() {
  $$("[data-count]", form).forEach(el => {
    const v = form[el.dataset.count].value, max = Number(el.dataset.max || 0);
    if (el.dataset.count === "hashtags") { const n = (v.match(/#\w+/gu) || []).length; el.textContent = n ? `${n} hashtag${n > 1 ? "s" : ""}${n > 30 ? " (30 max sur Instagram)" : ""}` : ""; el.classList.toggle("over", n > 30); }
    else { el.textContent = `${v.length}${max ? ` / ${max}` : ""}`; el.classList.toggle("over", max && v.length > max); }
  });
}
form.addEventListener("input", counts);
function openPlan(p) {
  if (!p) return;
  form.reset(); fillForm(form, { format: "reel", ...p, account_id: p.account_id ?? "" });
  $("[data-title]", modal).textContent = p.id ? "Post prévu" : "Nouveau post";
  $("[data-delete-plan]", modal).classList.toggle("hidden", !p.id);
  $("[data-linked]", modal).textContent = p.post_id ? `Rattaché aux stats : ${stats(p) || "en attente de chiffres"}.`
    : p.post_url ? "URL enregistrée : les stats seront rattachées à la prochaine actualisation ou au prochain import."
    : "Une fois en ligne, colle l'URL : le post passe en « Publié » et ses stats sont rattachées.";
  counts(); modal.showModal();
}
form.addEventListener("submit", async e => {
  e.preventDefault();
  const d = formData(form), id = d.id; delete d.id;
  d.account_id = d.account_id ? Number(d.account_id) : null;
  await busy($("button.primary", form), async () => {
    const r = await api(id ? `/api/social/plans/${id}` : "/api/social/plans", { method: id ? "PATCH" : "POST", body: d });
    toast(r.post_id && d.post_url ? "Enregistré et rattaché au post publié" : "Enregistré", "good");
    modal.close(); load();
  }).catch(() => {});
});
$("[data-delete-plan]", modal).addEventListener("click", async () => {
  if (!confirm("Supprimer cette carte ?")) return;
  await api(`/api/social/plans/${form.id.value}`, { method: "DELETE" });
  modal.close(); toast("Carte supprimée", "good"); load();
});

load();
