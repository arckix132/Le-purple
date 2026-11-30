/* Réseaux — rapport client mensuel (graphiques + textes éditables). */
const { $, $$, api, toast, busy } = window.OS;
const data = JSON.parse($("#social-data").textContent);
const root = $("#report");
const draw = () => {
  Charts.line($("#report-chart"), { ...data.chart, height: 200, minZero: false });
  Charts.bar($("#report-views"), { ...data.views, height: 200 });
};
draw();
window.addEventListener("beforeprint", draw);
$$("[data-field]").forEach(t => t.addEventListener("input", () => { $(`[data-print="${t.dataset.field}"]`).textContent = t.value; }));
$("[data-month]").addEventListener("change", e => { location.href = `?mois=${e.target.value}`; });
$("[data-save-report]").addEventListener("click", e => busy(e.currentTarget, async () => {
  const body = {};
  $$("[data-field]").forEach(t => { body[t.dataset.field] = t.value; });
  await api(`/api/social/reports/${root.dataset.account}/${root.dataset.month}`, { method: "PUT", body });
  toast("Rapport enregistré", "good");
}));
