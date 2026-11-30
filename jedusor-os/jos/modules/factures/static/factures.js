/* Module Factures — éditeur de documents, paiements, clients, catalogue, réglages, graphique URSSAF. */
const { $, $$, api, toast, formData, fillForm, busy, eur, html, copy } = window.OS;
const root = $("#fac");
const DATA = JSON.parse($("#fac-data")?.textContent || "{}");
const page = root?.dataset.page;

const num = v => { const n = parseFloat(String(v ?? "").replace(/[\s €%]/g, "").replace(",", ".")); return isFinite(n) ? n : 0; };
const roundHalfUp = x => Math.sign(x) * Math.round(Math.abs(x) + 1e-9);
const frNum = v => (v === "" || v == null ? "" : String(v).replace(".", ","));

/* =========================================================== éditeur */
function editor() {
  const doc = DATA.doc;
  const franchise = DATA.regime === "franchise";
  const form = $("#doc-form");
  const tbody = $("#lines tbody");
  let id = doc.id, dirty = false;
  if (franchise) $("#lines").classList.add("franchise");

  const clientSel = $("#client-select");
  const drawClients = (selected) => {
    clientSel.innerHTML = '<option value="">— Choisir un client —</option>' +
      DATA.clients.map(c => html`<option value="${c.id}">${c.name}${c.kind === "pro" ? " (pro)" : ""}</option>`).join("");
    clientSel.value = selected ?? "";
  };
  drawClients(doc.client_id);
  fillForm(form, { ...doc, client_id: doc.client_id ?? "" });
  for (const name of ["notes", "delivery_address"]) $(`[name=${name}]`).value = doc[name] || "";

  const pick = $("#catalog-pick");
  pick.innerHTML += DATA.catalog.map(c => html`<option value="${c.id}">${c.name}${c.unit_price_cents ? " — " + eur(c.unit_price_cents / 100) : ""}</option>`).join("");

  const natureOpts = sel => Object.entries(DATA.natures_short).map(([k, l]) => `<option value="${k}" title="${OS.esc(DATA.natures[k])}" ${k === sel ? "selected" : ""}>${OS.esc(l)}</option>`).join("");
  const vatOpts = sel => DATA.vat_rates.map(r => `<option value="${r}" ${r === String(sel) ? "selected" : ""}>${frNum(r)} %</option>`).join("");

  function rowHtml(ln = {}) {
    return html`<tr>
      <td><input class="input" data-f="label" value="${ln.label || ""}" placeholder="Désignation">
          <input class="input desc" data-f="description" value="${ln.description || ""}" placeholder="Description (optionnelle)">
          <input type="hidden" data-f="catalog_id" value="${ln.catalog_id || ""}"></td>
      <td><input class="input n" data-f="quantity" inputmode="decimal" value="${frNum(ln.quantity ?? "1")}"></td>
      <td><input class="input u" data-f="unit" list="fac-units" value="${ln.unit || ""}"></td>
      <td><input class="input pu" data-f="unit_price" inputmode="decimal" value="${frNum(ln.unit_price ?? "")}" placeholder="0,00"></td>
      <td><input class="input n" data-f="discount_pct" inputmode="decimal" value="${ln.discount_pct && ln.discount_pct !== "0" ? frNum(ln.discount_pct) : ""}" placeholder="0"></td>
      <td class="vat-col"><select class="select" data-f="vat_rate">${OS.raw(vatOpts(ln.vat_rate ?? "20"))}</select></td>
      <td><select class="select" data-f="nature">${OS.raw(natureOpts(ln.nature || DATA.default_nature))}</select></td>
      <td class="tot">—</td>
      <td><button class="icon-btn" type="button" data-del title="Supprimer la ligne">✕</button></td></tr>`;
  }
  function addLine(ln, focus = true) {
    tbody.insertAdjacentHTML("beforeend", rowHtml(ln));
    if (focus) tbody.lastElementChild.querySelector("[data-f=label]").focus();
    recompute(); dirty = true;
  }
  const readLines = () => $$("tr", tbody).map(tr => Object.fromEntries($$("[data-f]", tr).map(el => [el.dataset.f, el.value.trim()])));

  function recompute() {
    let ht = 0, discount = 0; const bases = {}, natures = {};
    $$("tr", tbody).forEach(tr => {
      const get = f => tr.querySelector(`[data-f=${f}]`).value;
      const q = num(get("quantity")), pu = roundHalfUp(num(get("unit_price")) * 100), d = num(get("discount_pct"));
      const total = roundHalfUp(q * pu * (100 - d) / 100);
      discount += roundHalfUp(q * pu) - total;
      tr.querySelector(".tot").textContent = eur(total / 100);
      ht += total;
      const rate = franchise ? "0" : get("vat_rate");
      bases[rate] = (bases[rate] || 0) + total;
      natures[get("nature")] = (natures[get("nature")] || 0) + total;
    });
    let tva = 0; const vatRows = [];
    if (!franchise) for (const [r, b] of Object.entries(bases).sort((a, b) => num(b[0]) - num(a[0]))) {
      const a = roundHalfUp(b * num(r) / 100); tva += a; vatRows.push([`TVA ${frNum(r)} %`, a]);
    }
    const rows = [];
    if (discount > 0) rows.push(["Remises", -discount]);
    rows.push(["Total HT", ht], ...vatRows);
    $("#totals").innerHTML = rows.map(([k, v]) => html`<dt>${k}</dt><dd>${eur(v / 100)}</dd>`).join("") +
      html`<dt class="grand">${franchise ? "Total" : "Total TTC"}</dt><dd class="grand">${eur((ht + tva) / 100)}</dd>` +
      Object.entries(natures).filter(([, v]) => v).map(([k, v]) => html`<dt class="small">${DATA.natures[k]}</dt><dd class="small muted">${eur(v / 100)}</dd>`).join("");
  }

  (doc.lines.length ? doc.lines : [{}]).forEach(ln => addLine(ln, false));
  dirty = false;
  document.body.insertAdjacentHTML("beforeend", `<datalist id="fac-units">${DATA.units.map(u => `<option value="${u}">`).join("")}</datalist>`);

  tbody.addEventListener("input", () => { recompute(); dirty = true; });
  tbody.addEventListener("change", () => { recompute(); dirty = true; });
  tbody.addEventListener("click", e => {
    if (e.target.closest("[data-del]")) { e.target.closest("tr").remove(); if (!tbody.rows.length) addLine({}, false); recompute(); dirty = true; }
  });
  tbody.addEventListener("keydown", e => {   // Entrée dans la dernière ligne = nouvelle ligne
    if (e.key === "Enter" && !e.metaKey && !e.ctrlKey && e.target.matches("input") && e.target.closest("tr") === tbody.lastElementChild) { e.preventDefault(); addLine({}); }
  });
  form.addEventListener("input", () => { dirty = true; });
  $$("textarea[form=doc-form]").forEach(t => t.addEventListener("input", () => { dirty = true; }));
  $("#btn-add-line").addEventListener("click", () => addLine({}));
  pick.addEventListener("change", () => {
    const c = DATA.catalog.find(x => String(x.id) === pick.value); pick.value = "";
    if (!c) return;
    const last = tbody.lastElementChild;
    if (last && !last.querySelector("[data-f=label]").value && !last.querySelector("[data-f=unit_price]").value) last.remove();
    addLine({ label: c.name, description: c.description, quantity: "1", unit: c.unit, unit_price: (c.unit_price_cents / 100).toFixed(2), nature: c.nature, vat_rate: c.vat_rate, catalog_id: c.id });
    if (!c.unit_price_cents) { tbody.lastElementChild.querySelector("[data-f=unit_price]").focus(); }
  });

  function payload() {
    const f = formData(form);
    return { ...f, client_id: f.client_id ? Number(f.client_id) : null, notes: $("[name=notes]").value, delivery_address: $("[name=delivery_address]").value, lines: readLines() };
  }
  async function save({ quiet = false } = {}) {
    const body = payload();
    const saved = id ? await api(`/api/factures/documents/${id}`, { method: "PUT", body }) : await api("/api/factures/documents", { method: "POST", body: { ...body, type: doc.type } });
    if (!id) { id = saved.id; history.replaceState(null, "", `/factures/doc/${id}`); $("#btn-preview").disabled = false; }
    dirty = false;
    if (!quiet) toast("Brouillon enregistré", "good");
    loadReadiness();
    return saved;
  }
  async function loadReadiness() {
    if (!id) return;
    const r = await api(`/api/factures/documents/${id}/readiness`, { quiet: true });
    $("#readiness").innerHTML = renderReadiness(r);
    return r;
  }
  const renderReadiness = r => (!r.errors.length && !r.warnings.length) ? '<span class="badge good">Prêt à valider</span>' :
    `<ul class="fac-check" style="margin:0;padding-left:16px">${r.errors.map(e => html`<li style="color:var(--bad)">${e}</li>`).join("")}${r.warnings.map(w => html`<li>${w}</li>`).join("")}</ul>`;

  $("#btn-save").addEventListener("click", e => busy(e.currentTarget, () => save()));
  $("#btn-preview").addEventListener("click", e => busy(e.currentTarget, async () => {
    if (dirty || !id) await save({ quiet: true });
    $("#preview-body").innerHTML = await (await fetch(`/factures/doc/${id}/papier`)).text();
    $("#preview-dialog").showModal();
  }));
  $("#btn-validate").addEventListener("click", e => busy(e.currentTarget, async () => {
    await save({ quiet: true });
    const r = await loadReadiness();
    $("#validate-check").innerHTML = renderReadiness(r);
    $("#btn-validate-confirm").disabled = r.errors.length > 0;
    $("#validate-dialog").showModal();
  }));
  $("#btn-validate-confirm").addEventListener("click", e => busy(e.currentTarget, async () => {
    const d = await api(`/api/factures/documents/${id}/valider`, { method: "POST", body: {} });
    toast(`${d.number} validé`, "good");
    location.href = `/factures/doc/${id}`;
  }));
  $("#btn-delete")?.addEventListener("click", async () => {
    if (!confirm("Supprimer ce brouillon ?")) return;
    await api(`/api/factures/documents/${id}`, { method: "DELETE" });
    location.href = "/factures";
  });
  document.addEventListener("keydown", e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); addLine({}); }
  });
  window.addEventListener("beforeunload", e => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
  clientDialog(c => { DATA.clients.push(c); drawClients(c.id); dirty = true; });
  recompute();
  loadReadiness();
}

/* =========================================================== fiche client (dialog partagé) */
function clientDialog(onSaved) {
  const dlg = $("#client-dialog"), form = $("#client-form");
  if (!dlg) return () => {};
  const toggle = () => $$(".pro-only", form).forEach(el => el.classList.toggle("hidden", formData(form).kind !== "pro"));
  form.addEventListener("change", toggle);
  const open = (c = null) => {
    fillForm(form, c ? { ...c, siret: c.siret || c.siren } : { kind: "particulier", country: "France" });
    $("#client-dialog-title").textContent = c ? c.name : "Nouveau client";
    $("#client-delete").classList.toggle("hidden", !c);
    toggle(); dlg.showModal();
  };
  form.addEventListener("submit", () => busy($("#client-save"), async () => {
    const f = formData(form);
    const digits = (f.siret || "").replace(/\D/g, "");
    const body = { ...f, siret: digits.length === 14 ? digits : "", siren: digits.length === 9 ? digits : (digits.length === 14 ? digits.slice(0, 9) : "") };
    if (digits && ![9, 14].includes(digits.length)) return toast("SIRET (14 chiffres) ou SIREN (9 chiffres) attendu", "bad");
    delete body.id;
    const c = f.id ? await api(`/api/factures/clients/${f.id}`, { method: "PUT", body }) : await api("/api/factures/clients", { method: "POST", body });
    dlg.close(); toast("Client enregistré", "good"); onSaved(c);
  }));
  $("#client-delete").addEventListener("click", async () => {
    const f = formData(form);
    if (!confirm("Supprimer ce client ?")) return;
    await api(`/api/factures/clients/${f.id}`, { method: "DELETE" });
    location.reload();
  });
  if (page === "editor") $$("[data-new-client]").forEach(b => b.addEventListener("click", () => open()));
  return open;
}

function clientsPage() {
  const open = clientDialog(() => location.reload());
  const byId = id => DATA.clients.find(c => String(c.id) === String(id));
  $$("[data-client]").forEach(tr => tr.addEventListener("click", () => open(byId(tr.dataset.client))));
  $$("#btn-new-client, [data-new-client]").forEach(b => b.addEventListener("click", () => open()));
  if (root.dataset.openId && byId(root.dataset.openId)) open(byId(root.dataset.openId));
}

/* =========================================================== document validé */
function viewPage() {
  const id = DATA.id;
  const post = (path, body = {}) => api(`/api/factures/documents/${id}/${path}`, { method: "POST", body });
  const actions = {
    sent: () => post("envoye").then(() => location.reload()),
    accept: () => post("decision", { decision: "accepte" }).then(() => location.reload()),
    refuse: () => post("decision", { decision: "refuse" }).then(() => location.reload()),
    undecide: () => post("decision", { decision: null }).then(() => location.reload()),
    credit: () => confirm("Créer un brouillon d'avoir reprenant toute la facture ? (modifiable avant validation pour un avoir partiel)") &&
      post("avoir").then(d => { location.href = `/factures/doc/${d.id}`; }),
    duplicate: () => post("dupliquer").then(d => { location.href = `/factures/doc/${d.id}`; }),
  };
  $$("[data-act]").forEach(b => b.addEventListener("click", e => busy(e.currentTarget, async () => actions[b.dataset.act]())));
  $("#btn-mail")?.addEventListener("click", () => { api(`/api/factures/documents/${id}/envoye`, { method: "POST", quiet: true }).catch(() => {}); });
  const pf = $("#payment-form");
  if (pf) {
    pf.paid_on.value = OS.isoDay();
    pf.addEventListener("submit", () => busy(pf.querySelector("[type=submit]"), async () => {
      await api(`/api/factures/documents/${id}/paiements`, { method: "POST", body: formData(pf) });
      toast("Paiement enregistré", "good"); location.reload();
    }));
  }
  $$("[data-del-payment]").forEach(b => b.addEventListener("click", async () => {
    if (!confirm("Supprimer ce paiement ? Il disparaîtra du livre des recettes.")) return;
    await api(`/api/factures/paiements/${b.dataset.delPayment}`, { method: "DELETE" });
    location.reload();
  }));
  const inf = $("#invoice-form");
  inf?.addEventListener("submit", () => busy(inf.querySelector("[type=submit]"), async () => {
    const f = formData(inf);
    const d = await post("facturer", { mode: f.mode, pct: f.pct });
    location.href = `/factures/doc/${d.id}`;
  }));
}

/* =========================================================== catalogue */
function catalogPage() {
  const dlg = $("#item-dialog"), form = $("#item-form");
  const open = (it = null) => {
    fillForm(form, it ? { ...it, unit_price: frNum((it.unit_price_cents / 100).toFixed(2)), active: !!it.active } : { unit: "forfait", nature: "bnc", vat_rate: "20", active: true });
    $("#item-delete").classList.toggle("hidden", !it); dlg.showModal();
  };
  $$("[data-item]").forEach(tr => tr.addEventListener("click", () => open(DATA.items.find(i => String(i.id) === tr.dataset.item))));
  $$("#btn-new-item, [data-new-item]").forEach(b => b.addEventListener("click", () => open()));
  form.addEventListener("submit", () => busy(form.querySelector("[type=submit]"), async () => {
    const f = formData(form); const iid = f.id; delete f.id;
    await api(iid ? `/api/factures/catalogue/${iid}` : "/api/factures/catalogue", { method: iid ? "PUT" : "POST", body: f });
    location.reload();
  }));
  $("#item-delete").addEventListener("click", async () => {
    if (!confirm("Supprimer cet article ? (les documents existants ne changent pas)")) return;
    await api(`/api/factures/catalogue/${formData(form).id}`, { method: "DELETE" }); location.reload();
  });
}

/* =========================================================== réglages */
function settingsPage() {
  const form = $("#settings-form");
  fillForm(form, DATA.settings);
  form.addEventListener("submit", () => busy($("button[form=settings-form]"), async () => {
    const f = formData(form);
    await api("/api/factures/settings", { method: "PUT", body: f });
    toast("Réglages enregistrés", "good"); setTimeout(() => location.reload(), 500);
  }));
  const input = $("#logo-input");
  $("#logo-btn").addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    if (!input.files[0]) return;
    const fd = new FormData(); fd.append("file", input.files[0]);
    await api("/api/factures/settings/logo", { method: "POST", form: fd });
    location.reload();
  });
  $("#logo-del")?.addEventListener("click", async () => { await api("/api/factures/settings/logo", { method: "DELETE" }); location.reload(); });
}

/* =========================================================== URSSAF */
function urssafPage() {
  const el = $("#ca-chart");
  if (el && window.Charts) Charts.bar(el, { ...DATA.chart, stacked: true, format: v => OS.compact(v) + " €" });
  const form = $("#rates-form");
  const send = async (rates, thresholds) => { await api("/api/factures/settings", { method: "PUT", body: { rates, thresholds } }); location.reload(); };
  form.addEventListener("submit", () => {
    const rates = { social: {}, cfp: {}, vl: {} }, thresholds = {};
    for (const el of form.elements) {
      if (!el.name) continue;
      const [a, b] = el.name.split(".");
      if (a === "th") thresholds[b] = el.value.replace(/\s/g, "");
      else if (rates[a]) rates[a][b] = el.value.replace(",", ".").trim();
    }
    send(rates, thresholds);
  });
  $("#rates-reset").addEventListener("click", () => send({}, {}));
}

({ editor, view: viewPage, clients: clientsPage, catalogue: catalogPage, reglages: settingsPage, urssaf: urssafPage }[page] || (() => {}))();
