/* Réseaux — banque d'idées et de hooks. */
const { $, api, toast, formData, fillForm, busy } = window.OS;
const modal = $("#idea-modal"), form = $("#idea-form"), pm = $("#plan-idea-modal"), pf = $("#plan-idea-form");
const ideaOf = id => JSON.parse(document.getElementById(`idee-${id}`)?.dataset.idea || "null");

function open(idea) {
  form.reset(); fillForm(form, idea || { kind: "idee", target: "" });
  $("[data-title]", modal).textContent = idea ? "Modifier" : "Nouvelle idée";
  $("[data-delete-idea]", modal).classList.toggle("hidden", !idea);
  modal.showModal();
}
document.addEventListener("click", async e => {
  if (e.target.closest("[data-new-idea]")) open(null);
  const ed = e.target.closest("[data-edit-idea]");
  if (ed) open(ideaOf(ed.dataset.editIdea));
  const fav = e.target.closest("[data-fav]");
  if (fav) {
    const on = !fav.classList.contains("on");
    await api(`/api/social/ideas/${fav.dataset.fav}`, { method: "PATCH", body: { favorite: on } });
    fav.classList.toggle("on", on);
  }
  const pl = e.target.closest("[data-plan-idea]");
  if (pl) {
    const idea = ideaOf(pl.dataset.planIdea);
    pf.reset(); pf.idea_id.value = idea.id; $("[data-idea-text]", pm).textContent = idea.text;
    pf.format.value = idea.target === "musique" ? "video" : "reel";
    pm.showModal();
  }
});
form.addEventListener("submit", async e => {
  e.preventDefault();
  const d = formData(form), id = d.id; delete d.id;
  await busy($("button.primary", form), async () => {
    await api(id ? `/api/social/ideas/${id}` : "/api/social/ideas", { method: id ? "PATCH" : "POST", body: d });
    toast("Idée enregistrée", "good"); location.reload();
  }).catch(() => {});
});
$("[data-delete-idea]", modal).addEventListener("click", async () => {
  if (!confirm("Supprimer cette idée ?")) return;
  await api(`/api/social/ideas/${form.id.value}`, { method: "DELETE" }); location.reload();
});
pf.addEventListener("submit", async e => {
  e.preventDefault();
  const d = formData(pf), id = d.idea_id; delete d.idea_id;
  d.account_id = d.account_id ? Number(d.account_id) : null;
  await busy($("button.primary", pf), async () => {
    const plan = await api(`/api/social/ideas/${id}/plan`, { method: "POST", body: d });
    toast("Ajoutée au planning", "good");
    location.href = `/social/planning${plan.plan_day ? `?jour=${plan.plan_day}` : ""}`;
  }).catch(() => {});
});
