/* Carnet — banque d'idées et contrainte du jour. */
const { $, $$, api, toast, html, debounce } = window.OS;

const list = $("#ideas");
let kind = "";

async function reload() {
  const q = new URLSearchParams({ q: $("#idea-q").value, kind, favorite: $("#idea-fav").checked ? "true" : "false" });
  try { list.innerHTML = await (await fetch(`/carnet/_ideas?${q}`)).text(); }
  catch { toast("Impossible de charger les idées", "bad"); }
}

$("#capture").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target;
  const body = { kind: f.kind.value, content: f.content.value, tags: f.tags.value, favorite: f.favorite.checked };
  if (!body.content.trim()) return;
  await api("/api/carnet/ideas", { method: "POST", body });
  f.content.value = ""; f.favorite.checked = false;
  f.content.focus();
  toast("Idée notée", "good");
  reload();
});
$("#idea-q").addEventListener("input", debounce(reload, 200));
$("#idea-fav").addEventListener("change", reload);
$$("#kind-seg button").forEach(b => b.addEventListener("click", () => {
  $$("#kind-seg button").forEach(x => x.classList.toggle("on", x === b));
  kind = b.dataset.kind; reload();
}));

list.addEventListener("click", async e => {
  const li = e.target.closest("li[data-id]");
  if (!li) return;
  const id = li.dataset.id;
  const fav = e.target.closest("[data-fav]");
  if (fav) { await api(`/api/carnet/ideas/${id}`, { method: "PUT", body: { favorite: fav.dataset.fav === "1" } }); reload(); }
  if (e.target.closest("[data-delete]")) {
    if (!confirm("Supprimer cette idée ?")) return;
    await api(`/api/carnet/ideas/${id}`, { method: "DELETE" });
    li.remove();
  }
});

/* Contrainte du jour */
let current = null;
function show(c) {
  current = c;
  const body = $("#constraint-body");
  body.querySelector('[data-c="theme"]').textContent = c.theme;
  body.querySelector('[data-c="words"]').innerHTML = c.words.map(w => html`<span class="chip">${w}</span>`).join("");
  body.querySelector('[data-c="bpm"]').textContent = `${c.bpm} BPM · ${c.style}`;
  body.querySelector('[data-c="challenge"]').textContent = c.challenge;
}
api("/api/carnet/constraint", { quiet: true }).then(c => { current = c; }).catch(() => {});
$("#redraw").addEventListener("click", async () => show(await api("/api/carnet/constraint?random_draw=true")));
$("#write-constraint").addEventListener("click", async () => {
  const c = current || await api("/api/carnet/constraint");
  const content = `[Couplet 1]\n\n\n[Notes]\nThème : ${c.theme}\nMots imposés : ${c.words.join(", ")}\nDéfi : ${c.challenge}`;
  const t = await api("/api/carnet/texts", { method: "POST", body: { title: c.theme, content, bpm: c.bpm, tags: "contrainte" } });
  location.href = `/carnet/${t.id}`;
});
