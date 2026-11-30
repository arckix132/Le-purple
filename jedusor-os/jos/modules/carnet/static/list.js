/* Carnet — liste des textes : filtres, création, import par glisser-déposer. */
const { $, $$, api, toast, debounce } = window.OS;

const form = $("#filters");
const cards = $("#cards");

async function reload() {
  const params = new URLSearchParams(new FormData(form));
  history.replaceState(null, "", `/carnet?${params}`);
  try {
    const res = await fetch(`/carnet/_cards?${params}`);
    cards.innerHTML = await res.text();
  } catch { toast("Impossible de charger les textes", "bad"); }
}
const reloadSoon = debounce(reload, 200);
form.addEventListener("input", reloadSoon);
form.addEventListener("submit", e => { e.preventDefault(); reload(); });
$$("#status-seg button").forEach(b => b.addEventListener("click", () => {
  $$("#status-seg button").forEach(x => x.classList.toggle("on", x === b));
  form.status.value = b.dataset.status; reload();
}));
$$("#tag-chips .chip").forEach(c => c.addEventListener("click", () => {
  const on = !c.classList.contains("on");
  $$("#tag-chips .chip").forEach(x => x.classList.remove("on"));
  c.classList.toggle("on", on);
  form.tag.value = on ? c.dataset.tag : ""; reload();
}));

async function newText() {
  const t = await api("/api/carnet/texts", { method: "POST", body: { title: "Sans titre", content: "[Couplet 1]\n" } });
  location.href = `/carnet/${t.id}`;
}
$("#new-text").addEventListener("click", newText);
document.addEventListener("click", e => { if (e.target.closest("[data-new-text]")) newText(); });

$("#remove-seed")?.addEventListener("click", async () => {
  await api("/api/carnet/seed", { method: "DELETE" });
  toast("Exemple supprimé", "good");
  $("#remove-seed").closest("p").remove();
  reload();
});

/* Import : bouton ou glisser-déposer de plusieurs .txt / .md */
async function importFiles(files) {
  files = [...files].filter(f => /\.(txt|md|markdown)$/i.test(f.name));
  if (!files.length) { toast("Seuls les fichiers .txt et .md sont acceptés", "bad"); return; }
  const fd = new FormData();
  files.forEach(f => fd.append("files", f));
  const res = await api("/api/carnet/import", { method: "POST", form: fd });
  res.errors.forEach(err => toast(err, "bad"));
  if (res.created.length) {
    const n = res.created.length;
    toast(`${n} texte${n > 1 ? "s" : ""} importé${n > 1 ? "s" : ""}`, "good");
    if (n === 1) location.href = `/carnet/${res.created[0].id}`; else reload();
  }
}
$("#import-input").addEventListener("change", e => { importFiles(e.target.files); e.target.value = ""; });
const drop = $("#drop");
let depth = 0;
const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
document.addEventListener("dragenter", e => { if (hasFiles(e)) { depth++; drop.hidden = false; } });
document.addEventListener("dragleave", e => { if (hasFiles(e) && --depth <= 0) { depth = 0; drop.hidden = true; } });
document.addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
document.addEventListener("drop", e => {
  if (!hasFiles(e)) return;
  e.preventDefault(); depth = 0; drop.hidden = true;
  importFiles(e.dataTransfer.files);
});
