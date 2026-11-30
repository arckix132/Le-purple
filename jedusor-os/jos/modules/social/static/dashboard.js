/* Réseaux — graphiques du tableau de bord et des fiches compte, tri des top posts. */
import { readJSON } from "./common.js";
const { $, $$, html, compact, date } = window.OS;
const data = readJSON("social-data") || {};
const charts = data.charts || {};

function draw() {
  const f = $("#chart-followers");
  if (f && charts.followers) Charts.line(f, { ...charts.followers, height: 230, minZero: false, area: charts.followers.series.length === 1 });
  const v = $("#chart-views");
  if (v && charts.views) Charts.bar(v, { ...charts.views, height: 230, stacked: true });
  $$("[data-spark]").forEach(el => Charts.spark(el, data.sparks?.[el.dataset.spark] || [], { color: data.colors?.[el.dataset.spark] || "var(--accent)" }));
}
draw();
let t; window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(draw, 150); });

/* Top posts : vues, engagement, partages */
const body = $("#top-posts");
const pct = v => (v == null ? "—" : `${OS.num(v * 100, 1)} %`);
const n = v => (v == null ? "—" : compact(v));
$$("[data-top-sort]").forEach(btn => btn.addEventListener("click", () => {
  $$("[data-top-sort]").forEach(b => b.classList.toggle("on", b === btn));
  const key = btn.dataset.topSort;
  const rows = [...(data.top || [])].sort((a, b) => (b[key] ?? -1) - (a[key] ?? -1)).slice(0, 10);
  body.innerHTML = rows.length ? rows.map(p => html`<tr><td><div class="post-cell"><div><div class="cap">${p.url ? OS.raw(html`<a href="${p.url}" target="_blank" rel="noopener">${p.caption || "Post sans légende"}</a>`) : p.caption || "Post sans légende"}</div>
    <div class="meta"><span class="swatch" style="--c: ${p.swatch}"></span>${p.account} · ${p.kind_label} · ${date(p.published_at, false)}</div></div></div></td>
    <td class="num ${key === "views" ? "hot" : ""}">${n(p.views)}</td><td class="num">${n(p.likes)}</td><td class="num">${n(p.comments)}</td>
    <td class="num ${key === "shares" ? "hot" : ""}">${n(p.shares)}</td><td class="num">${n(p.saves)}</td><td class="num ${key === "engagement" ? "hot" : ""}">${pct(p.engagement)}</td></tr>`).join("")
    : `<tr><td colspan="7"><div class="empty small">Aucun post sur la période.</div></td></tr>`;
}));
