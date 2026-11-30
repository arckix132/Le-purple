/* Réseaux — comportements partagés : comptes, actualisation, démo, import CSV, saisie rapide, filtres. */
const { $, $$, api, toast, formData, fillForm, busy, html } = window.OS;

export const readJSON = id => { try { return JSON.parse(document.getElementById(id)?.textContent || "null"); } catch { return null; } };
export const accounts = readJSON("social-accounts") || [];
const PLATFORM_COLORS = { instagram: "#D6457A", tiktok: "#1FA7A2", youtube: "#E5372B", spotify: "#1DB954", x: "#6E6E76", facebook: "#3B6FD8", autre: "#A08C6E" };
const PLATFORM_HELP = {
  instagram: "Actualisation automatique avec un token Graph API (Connexions). Sinon : import CSV ou saisie.",
  youtube: "Actualisation automatique avec une clé API YouTube (Connexions). Le @handle suffit.",
  tiktok: "Pas d'API ouverte : import des exports CSV de TikTok Studio ou saisie rapide.",
  spotify: "Import de l'export CSV de Spotify for Artists (auditeurs, streams, followers).",
  x: "Import CSV des statistiques X ou saisie rapide.", facebook: "Import CSV (Meta Business Suite) ou saisie rapide.", autre: "Saisie rapide ou import CSV.",
};
const reload = (ms = 500) => setTimeout(() => location.reload(), ms);

/* ---------- Comptes ---------- */
const accModal = $("#account-modal"), accForm = $("#account-form");
function syncPlatformUI(setColor) {
  if (!accForm) return;
  const p = accForm.platform.value;
  $("[data-platform-help]", accForm).textContent = PLATFORM_HELP[p] || "";
  $$("[data-only]", accForm).forEach(el => el.classList.toggle("hidden", el.dataset.only !== p));
  if (setColor) accForm.color.value = PLATFORM_COLORS[p] || "#A08C6E";
}
accForm?.platform.addEventListener("change", () => syncPlatformUI(!accForm.id.value));
function openAccount(acc) {
  accForm.reset();
  fillForm(accForm, acc ? { ...acc, token: "", color: acc.swatch } : { platform: "instagram", mode: "auto" });
  $("[data-title]", accModal).textContent = acc ? `Modifier ${acc.display}` : "Ajouter un compte";
  $("[data-delete-account]", accModal).classList.toggle("hidden", !acc);
  $("[data-archive-account]", accModal).classList.toggle("hidden", !acc);
  if (acc?.has_token) accForm.token.placeholder = "Token propre enregistré (laisser vide pour le garder)";
  syncPlatformUI(!acc);
  accModal.showModal();
}
document.addEventListener("click", e => {
  if (e.target.closest("[data-new-account]")) { e.preventDefault(); openAccount(null); }
  const ed = e.target.closest("[data-edit-account]");
  if (ed) {
    let acc = accounts.find(a => String(a.id) === ed.dataset.editAccount);
    if (acc) openAccount(acc);
  }
});
accForm?.addEventListener("submit", async e => {
  e.preventDefault();
  const data = formData(accForm), id = data.id; delete data.id;
  if (!data.token) delete data.token;
  const btn = $("button.primary", accForm);
  await busy(btn, async () => {
    const acc = await api(id ? `/api/social/accounts/${id}` : "/api/social/accounts", { method: id ? "PATCH" : "POST", body: data });
    toast(id ? "Compte mis à jour" : `${acc.display} ajouté`, "good");
    accModal.close();
    if (!id && acc.connected) {
      try { await api(`/api/social/accounts/${acc.id}/sync`, { method: "POST", quiet: true }); toast("Premières stats récupérées", "good"); }
      catch (err) { toast(err.message, "bad"); }
    }
    location.href = id ? location.href : `/social/comptes/${acc.id}`;
  });
});
$("[data-delete-account]", accModal || document)?.addEventListener("click", async () => {
  const id = accForm.id.value;
  if (!confirm("Supprimer ce compte et tout son historique (relevés, posts) ? C'est définitif.")) return;
  await api(`/api/social/accounts/${id}`, { method: "DELETE" });
  toast("Compte supprimé", "good"); location.href = "/social/comptes";
});
$("[data-archive-account]", accModal || document)?.addEventListener("click", async () => {
  await api(`/api/social/accounts/${accForm.id.value}`, { method: "PATCH", body: { archived: true } });
  toast("Compte archivé : il n'apparaît plus dans les stats", "good"); location.href = "/social/comptes";
});
document.addEventListener("click", async e => {
  const un = e.target.closest("[data-unarchive]");
  if (un) { await api(`/api/social/accounts/${un.dataset.unarchive}`, { method: "PATCH", body: { archived: false } }); reload(0); }
});

/* ---------- Actualisation ---------- */
document.addEventListener("click", async e => {
  const one = e.target.closest("[data-sync]");
  if (one) {
    await busy(one, async () => {
      try { const r = await api(`/api/social/accounts/${one.dataset.sync}/sync`, { method: "POST" }); toast(r.message, "good"); }
      finally { reload(900); }
    }).catch(() => {});
  }
  const all = e.target.closest("[data-sync-all]");
  if (all) {
    await busy(all, async () => {
      const r = await api("/api/social/sync", { method: "POST" });
      if (!r.total) { toast("Aucun compte branché à une API. Ajoute une clé YouTube ou un token Instagram dans Connexions."); return; }
      const failed = r.results.filter(x => !x.ok);
      failed.forEach(f => toast(f.message, "bad"));
      toast(`${r.ok} / ${r.total} compte${r.total > 1 ? "s" : ""} actualisé${r.ok > 1 ? "s" : ""}`, failed.length ? "" : "good");
      reload(1200);
    }).catch(() => {});
  }
});

/* ---------- Démo ---------- */
document.addEventListener("click", async e => {
  const load = e.target.closest("[data-demo-load]");
  if (load) await busy(load, async () => { await api("/api/social/demo", { method: "POST" }); toast("Données de démo chargées", "good"); location.href = "/social"; }).catch(() => {});
  const clear = e.target.closest("[data-demo-clear]");
  if (clear && confirm("Supprimer tous les comptes, posts et cartes de démo ?")) {
    await api("/api/social/demo", { method: "DELETE" }); toast("Données de démo supprimées", "good"); reload(300);
  }
});

/* ---------- Filtres (période, compte) ---------- */
document.addEventListener("click", e => {
  const b = e.target.closest("[data-period]");
  if (!b) return;
  const u = new URL(location.href); u.searchParams.set("periode", b.dataset.period); location.href = u;
});
$("[data-account-filter]")?.addEventListener("change", e => {
  const u = new URL(location.href);
  e.target.value ? u.searchParams.set("compte", e.target.value) : u.searchParams.delete("compte");
  location.href = u;
});

/* ---------- Suppression posts / relevés ---------- */
document.addEventListener("click", async e => {
  const p = e.target.closest("[data-delete-post]");
  if (p && confirm("Supprimer ce post et son historique ?")) { await api(`/api/social/posts/${p.dataset.deletePost}`, { method: "DELETE" }); p.closest("tr").remove(); toast("Post supprimé", "good"); }
  const s = e.target.closest("[data-delete-snapshot]");
  if (s && confirm("Supprimer ce relevé ?")) { await api(`/api/social/snapshots/${s.dataset.deleteSnapshot}`, { method: "DELETE" }); s.closest("tr").remove(); }
});

/* ---------- Import CSV ---------- */
const imp = $("#import-modal");
if (imp) {
  let text = "", preview = null;
  const accSel = $("[data-import-account]", imp), kindSel = $("[data-import-kind]", imp), fileIn = $("[data-file]", imp),
    drop = $("[data-drop]", imp), mapBox = $("[data-mapping]", imp), resBox = $("[data-result]", imp), runBtn = $("[data-run-import]", imp);
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-import-for]");
    if (b) accSel.value = b.dataset.importFor;
    if (e.target.closest('[data-open="import-modal"]')) { resBox.classList.add("hidden"); }
  });
  const showMapping = () => {
    const fields = preview.fields[preview.kind];
    const opts = sel => `<option value="">Ignorer</option>` + fields.map(f => `<option value="${f.key}" ${f.key === sel ? "selected" : ""}>${OS.esc(f.label)}</option>`).join("");
    $("tbody", mapBox).innerHTML = preview.headers.map((h, i) => html`<tr><td><b>${h}</b></td><td class="sample">${preview.rows.slice(0, 3).map(r => r[i]).filter(Boolean).join(" · ")}</td>
      <td><select class="select" data-col="${h}">${OS.raw(opts(preview.mapping[h]))}</select></td></tr>`).join("");
    $("[data-summary]", mapBox).textContent = `${preview.count} ligne${preview.count > 1 ? "s" : ""} · séparateur ${preview.delimiter} · reconnu comme ${preview.kind === "posts" ? "une liste de posts" : "des statistiques par jour"}. Vérifie les correspondances :`;
    kindSel.value = preview.kind;
    mapBox.classList.remove("hidden"); runBtn.disabled = false;
  };
  const loadPreview = async () => {
    preview = await api("/api/social/import/preview", { method: "POST", body: { text, kind: kindSel.value || null } });
    showMapping();
  };
  const readFile = file => {
    if (!file) return;
    const r = new FileReader();
    r.onload = async () => { text = String(r.result); $("b", drop).textContent = file.name; resBox.classList.add("hidden"); await loadPreview().catch(() => {}); };
    r.readAsText(file);
  };
  fileIn.addEventListener("change", () => readFile(fileIn.files[0]));
  ["dragenter", "dragover"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove("drag"); }));
  drop.addEventListener("drop", e => readFile(e.dataTransfer.files[0]));
  kindSel.addEventListener("change", () => { if (text) loadPreview().catch(() => {}); });
  runBtn.addEventListener("click", () => busy(runBtn, async () => {
    const mapping = {};
    $$("[data-col]", mapBox).forEach(s => { mapping[s.dataset.col] = s.value; });
    const r = await api("/api/social/import", { method: "POST", body: { account_id: Number(accSel.value), text, kind: preview.kind, mapping } });
    resBox.innerHTML = html`<div class="callout ${r.imported ? "" : "warn"}">${OS.raw(r.imported ? "" : "")}<div><b>${r.imported} ligne${r.imported > 1 ? "s" : ""} importée${r.imported > 1 ? "s" : ""}</b>${r.first ? ` (du ${OS.date(r.first)} au ${OS.date(r.last)})` : ""}${r.skipped ? `, ${r.skipped} ignorée${r.skipped > 1 ? "s" : ""}` : ""}.</div></div>
      ${r.warnings.map(w => html`<div class="callout warn"><div>${w}</div></div>`)}
      ${r.errors.length ? html`<ul class="small muted" style="margin:0">${r.errors.map(x => html`<li>${x}</li>`)}</ul>` : ""}`;
    resBox.classList.remove("hidden");
    if (r.imported) { toast("Import terminé", "good"); imp.addEventListener("close", () => location.reload(), { once: true }); }
  }).catch(() => {}));
}

/* ---------- Saisie rapide ---------- */
const entry = $("#entry-modal");
if (entry) {
  const accSel = $("[data-entry-account]", entry), snapF = $("#snap-form"), postF = $("#post-form");
  const tab = which => {
    $$("[data-entry-tab]", entry).forEach(b => b.classList.toggle("on", b.dataset.entryTab === which));
    snapF.classList.toggle("hidden", which !== "snap"); postF.classList.toggle("hidden", which !== "post");
  };
  $$("[data-entry-tab]", entry).forEach(b => b.addEventListener("click", () => tab(b.dataset.entryTab)));
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-entry-for]");
    if (b) { accSel.value = b.dataset.entryFor; tab(b.dataset.entryTabOpen || "snap"); }
  });
  snapF.addEventListener("submit", async e => {
    e.preventDefault();
    await busy($("button", snapF), async () => {
      await api(`/api/social/accounts/${accSel.value}/snapshots`, { method: "POST", body: formData(snapF) });
      toast("Relevé enregistré", "good"); entry.close(); reload(300);
    }).catch(() => {});
  });
  postF.addEventListener("submit", async e => {
    e.preventDefault();
    await busy($("button.primary", postF), async () => {
      await api(`/api/social/accounts/${accSel.value}/posts`, { method: "POST", body: formData(postF) });
      toast("Post enregistré", "good"); entry.close(); reload(300);
    }).catch(() => {});
  });
}
