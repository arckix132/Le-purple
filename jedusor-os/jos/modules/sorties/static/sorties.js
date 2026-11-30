/* Module Sorties — comportements des pages (chargé en module sur chaque page Sorties). */
const { $, $$, api, toast, formData, busy, html } = window.OS;
const API = "/api/sorties";
const reload = (delay = 250) => setTimeout(() => location.reload(), delay);
const jsonData = id => { const el = document.getElementById(id); return el ? JSON.parse(el.textContent) : null; };

/* ---------- Commun ---------- */
document.addEventListener("click", e => {
  const tr = e.target.closest("tr[data-href]");
  if (tr && !e.target.closest("a, button, input, select")) location.href = tr.dataset.href;
});
$$("dialog[data-autoopen]").forEach(d => d.showModal());

$("form[data-new-track]")?.addEventListener("submit", async e => {
  e.preventDefault();
  const btn = e.submitter;
  await busy(btn, async () => {
    const t = await api(`${API}/tracks`, { method: "POST", body: formData(e.target) });
    location.href = `/sorties/morceaux/${t.id}`;
  }).catch(() => {});
});

$("form[data-new-project]")?.addEventListener("submit", async e => {
  e.preventDefault();
  await busy(e.submitter, async () => {
    const p = await api(`${API}/projects`, { method: "POST", body: formData(e.target) });
    location.href = `/sorties/projets/${p.id}`;
  }).catch(() => {});
});

$("[data-copy-webcal]")?.addEventListener("click", () => {
  OS.copy(`webcal://${location.host}/sorties/calendrier.ics`, "Adresse copiée : Calendrier → Fichier → Nouvel abonnement");
});

/* ---------- Vérification de date de sortie (formulaires de plan) ---------- */
function bindDateCheck(form) {
  const input = $("input[name=release_date]", form);
  const label = $("[data-date-label]", form);
  const box = $("[data-plan-warnings]", form);
  if (!input) return;
  const check = OS.debounce(async () => {
    if (!input.value) return;
    try {
      const r = await api(`${API}/plan-check?date=${input.value}`, { quiet: true });
      if (label) label.textContent = r.is_friday ? `${r.label} : vendredi, parfait.` : `${r.label} : pas un vendredi.`;
      if (box) box.innerHTML = r.warnings.map(w => html`<div class="callout ${w.level === "bad" ? "bad" : w.level === "warn" ? "warn" : ""}"><span>${w.text}</span>${
        w.code === "not_friday" ? OS.raw(html` <button type="button" class="btn sm" data-use-date="${r.next_friday}" style="margin-left:auto">Prendre le vendredi</button>`) : ""}</div>`).join("");
    } catch { /* date invalide : le serveur le dira à l'envoi */ }
  }, 200);
  input.addEventListener("input", check);
  box?.addEventListener("click", e => {
    const b = e.target.closest("[data-use-date]");
    if (b) { input.value = b.dataset.useDate; check(); }
  });
  check();
}

$$("form[data-plan-form]").forEach(form => {
  bindDateCheck(form);
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const d = formData(form);
    const body = { release_date: d.release_date, template_id: d.template_id ? Number(d.template_id) : null };
    if (d.track_id) body.track_id = Number(d.track_id);
    if (d.project_id) body.project_id = Number(d.project_id);
    if (d.subject) body[d.subject[0] === "t" ? "track_id" : "project_id"] = Number(d.subject.slice(1));
    await busy(e.submitter, async () => {
      const r = await api(`${API}/plans`, { method: "POST", body });
      toast(`Plan généré : ${r.tasks} tâches`, "good");
      location.href = r.url;
    }).catch(() => {});
  });
});

/* ---------- Tâches (cases à cocher partout) ---------- */
document.addEventListener("change", async e => {
  const box = e.target.closest("input[data-task-done]");
  if (!box) return;
  const id = box.dataset.taskDone;
  try {
    const r = await api(`${API}/tasks/${id}`, { method: "PUT", body: { status: box.checked ? "fait" : "a_faire" } });
    const li = box.closest(".s-task");
    li?.classList.toggle("done", box.checked);
    updateProgress(r.progress);
  } catch { box.checked = !box.checked; }
});

function updateProgress(p) {
  if (!p) return;
  const pct = $("[data-progress-pct]"), bar = $("[data-progress-bar]"), txt = $("[data-progress-text]");
  if (pct) pct.textContent = `${p.pct} %`;
  if (bar) bar.style.width = `${p.pct}%`;
  if (txt) txt.textContent = `${p.done} / ${p.total} tâches`;
}

/* ---------- Fiche morceau ---------- */
const trackEl = $("#track");
if (trackEl) {
  const id = trackEl.dataset.trackId;
  const showTab = key => {
    $$("[data-tab]").forEach(b => b.classList.toggle("on", b.dataset.tab === key));
    $$("[data-panel]").forEach(p => p.classList.toggle("hidden", p.dataset.panel !== key));
    const url = new URL(location.href); url.searchParams.set("tab", key); history.replaceState(null, "", url);
  };
  $$("[data-tab]").forEach(b => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $$("[data-goto-tab]").forEach(a => a.addEventListener("click", e => { e.preventDefault(); showTab(a.dataset.gotoTab); }));

  $$("[data-set-status]").forEach(b => b.addEventListener("click", async () => {
    await api(`${API}/tracks/${id}`, { method: "PUT", body: { status: b.dataset.setStatus } });
    toast(`Statut : ${b.textContent.trim()}`, "good"); reload();
  }));

  $$("form[data-track-form]").forEach(form => {
    const save = async btn => {
      const d = formData(form);
      if ("bpm" in d && d.bpm === null) d.bpm = "";
      await busy(btn, async () => {
        await api(`${API}/tracks/${id}`, { method: "PUT", body: d });
        toast("Enregistré", "good");
        if (form.dataset.trackForm !== "paroles") reload();
      }).catch(() => {});
    };
    form.addEventListener("submit", e => { e.preventDefault(); save(e.submitter); });
    if (form.dataset.trackForm === "paroles") {
      const ta = $("textarea", form), stats = $("[data-lyrics-stats]", form);
      const count = () => {
        const text = ta.value.trim();
        const lines = text ? text.split("\n").filter(l => l.trim()).length : 0;
        const words = text ? text.split(/\s+/).length : 0;
        stats.textContent = `${lines} ligne${lines > 1 ? "s" : ""} · ${words} mot${words > 1 ? "s" : ""}`;
      };
      ta.addEventListener("input", count); count();
      document.addEventListener("keydown", e => {
        if ((e.metaKey || e.ctrlKey) && e.key === "s" && !form.closest(".hidden")) { e.preventDefault(); save($("button[type=submit]", form)); }
      });
      $("[data-copy-lyrics]", form)?.addEventListener("click", () => OS.copy(ta.value, "Paroles copiées"));
    }
  });

  $("[data-delete-track]")?.addEventListener("click", async () => {
    if (!confirm("Supprimer ce morceau, ses splits et ses plans de sortie ?")) return;
    await api(`${API}/tracks/${id}`, { method: "DELETE" });
    location.href = "/sorties/catalogue";
  });

  $$("[data-reveal]").forEach(b => b.addEventListener("click", () =>
    api(`${API}/tracks/${id}/reveal?field=${b.dataset.reveal}`, { method: "POST" }).catch(() => {})));

  $("[data-cover-img]")?.addEventListener("load", e => {
    const img = e.target, out = $("[data-cover-size]");
    const ok = img.naturalWidth === img.naturalHeight && img.naturalWidth >= 3000;
    if (out) out.innerHTML = html`${img.naturalWidth} × ${img.naturalHeight} px · <span style="color:var(${ok ? "--good" : "--warn"})">${ok ? "conforme" : "3000 × 3000 px attendus"}</span>`;
  });

  initSplits(id);
}

/* ---------- Splits ---------- */
function initSplits(trackId) {
  const form = $("form[data-splits]");
  const data = jsonData("split-data");
  if (!form || !data) return;
  const rowsEl = $("[data-split-rows]", form);
  let rows = data.contributors.map(c => ({ ...c, roles: c.roles_list }));
  const SHARES = [["lyrics_share", "Paroles"], ["music_share", "Musique"], ["master_share", "Master"]];
  const instrumental = () => $("input[name=instrumental]", form).checked;
  const fmt = v => `${Number(v.toFixed(2)).toLocaleString("fr-FR")} %`;

  function draw() {
    $("[data-split-empty]", form).classList.toggle("hidden", rows.length > 0);
    rowsEl.innerHTML = rows.map((c, i) => html`
      <div class="s-contrib" data-i="${i}">
        <div class="s-contrib-grid">
          <label class="field"><span>Nom légal</span><input class="input sm" data-k="legal_name" value="${c.legal_name || ""}" placeholder="Prénom Nom"></label>
          <label class="field"><span>Nom d'artiste</span><input class="input sm" data-k="artist_name" value="${c.artist_name || ""}"></label>
          <label class="field"><span>E-mail</span><input class="input sm" type="email" data-k="email" value="${c.email || ""}"></label>
          <label class="field"><span>Société de gestion</span><input class="input sm" data-k="pro" value="${c.pro || ""}" list="s-pros" placeholder="SACEM"></label>
          <label class="field"><span>N° IPI (facultatif)</span><input class="input sm s-mono" data-k="ipi" value="${c.ipi || ""}"></label>
        </div>
        <div class="s-contrib-foot">
          <div class="s-roles">${data.roles.map(r => OS.raw(html`<button type="button" class="chip ${(c.roles || []).includes(r) ? "on" : ""}" data-role="${r}">${r}</button>`))}</div>
          ${SHARES.map(([k, label]) => OS.raw(html`<label class="field s-share ${k === "lyrics_share" && instrumental() ? "na" : ""}"><span>${label} %</span><input class="input sm" type="number" min="0" max="100" step="0.01" data-k="${k}" value="${c[k] ?? 0}" ${k === "lyrics_share" && instrumental() ? "disabled" : ""}></label>`))}
          <button type="button" class="icon-btn" data-remove title="Retirer">✕</button>
        </div>
      </div>`).join("");
    totals();
  }

  function totals() {
    const errors = [];
    $("[data-split-totals]").innerHTML = SHARES.map(([k, label]) => {
      const na = k === "lyrics_share" && instrumental();
      const total = rows.reduce((s, c) => s + (Number(c[k]) || 0), 0);
      const ok = na ? total === 0 : Math.abs(total - 100) < 0.005;
      if (!ok && rows.length) errors.push(na ? "Œuvre instrumentale : Paroles doit rester à 0 %." : `${label} : ${fmt(total)} au lieu de 100 %.`);
      return html`<div class="s-total ${na ? "na" : ok ? "ok" : "bad"}"><div class="label"><span class="label">${label}</span><span class="small muted">${na ? "non applicable" : ok ? "complet" : total > 100 ? "trop" : "incomplet"}</span></div>
        <b>${na ? "—" : fmt(total)}</b><div class="progress ${ok ? "good" : "bad"}"><i style="width:${Math.min(100, total)}%"></i></div></div>`;
    }).join("");
    $("[data-split-errors]").innerHTML = errors.length ? html`<div class="callout bad"><span>${errors.join(" ")}</span></div>` : "";
  }

  rowsEl.addEventListener("input", e => {
    const el = e.target.closest("[data-k]"); if (!el) return;
    const i = +el.closest("[data-i]").dataset.i;
    rows[i][el.dataset.k] = el.type === "number" ? (el.value === "" ? 0 : Number(el.value)) : el.value;
    if (el.type === "number") totals();
  });
  rowsEl.addEventListener("click", e => {
    const box = e.target.closest("[data-i]"); if (!box) return;
    const i = +box.dataset.i;
    const role = e.target.closest("[data-role]");
    if (role) {
      const set = new Set(rows[i].roles || []);
      set.has(role.dataset.role) ? set.delete(role.dataset.role) : set.add(role.dataset.role);
      rows[i].roles = [...set]; role.classList.toggle("on");
    }
    if (e.target.closest("[data-remove]")) { rows.splice(i, 1); draw(); }
  });
  const blank = () => ({ legal_name: "", artist_name: "", email: "", pro: "", ipi: "", roles: [], lyrics_share: 0, music_share: 0, master_share: 0 });
  $("[data-split-add]", form).addEventListener("click", () => { rows.push(blank()); draw(); });
  $("[data-split-me]", form).addEventListener("click", () => {
    rows.push({ ...blank(), ...data.me, roles: ["auteur", "compositeur", "interprète"] }); draw();
  });
  $("[data-split-even]", form).addEventListener("click", () => {
    if (!rows.length) return;
    SHARES.forEach(([k]) => {
      if (k === "lyrics_share" && instrumental()) { rows.forEach(c => (c[k] = 0)); return; }
      const base = Math.floor((100 / rows.length) * 100) / 100;
      rows.forEach((c, i) => (c[k] = i === 0 ? Number((100 - base * (rows.length - 1)).toFixed(2)) : base));
    });
    draw();
  });
  $("input[name=instrumental]", form).addEventListener("change", () => {
    if (instrumental()) rows.forEach(c => (c.lyrics_share = 0));
    draw();
  });
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const body = { contributors: rows, split_date: $("input[name=split_date]", form).value || null, instrumental: instrumental() };
    await busy(e.submitter, async () => {
      const r = await api(`${API}/tracks/${trackId}/splits`, { method: "PUT", body });
      toast(r.validation.ok ? "Répartition enregistrée : 100 % partout" : "Enregistré, mais les totaux ne sont pas à 100 %", r.validation.ok ? "good" : "bad");
    }).catch(() => {});
  });
  draw();
}

/* ---------- Projet ---------- */
const projectEl = $("#project");
if (projectEl) {
  const id = projectEl.dataset.projectId;
  const ids = () => $$("[data-tracklist] li").map(li => Number(li.dataset.id));
  const saveList = async list => { await api(`${API}/projects/${id}/tracks`, { method: "PUT", body: { track_ids: list } }); reload(0); };
  $("[data-tracklist]")?.addEventListener("click", e => {
    const li = e.target.closest("li"); if (!li) return;
    const list = ids(), i = list.indexOf(Number(li.dataset.id));
    const mv = e.target.closest("[data-move]");
    if (mv) { const j = i + Number(mv.dataset.move); [list[i], list[j]] = [list[j], list[i]]; saveList(list); }
    if (e.target.closest("[data-remove]")) { list.splice(i, 1); saveList(list); }
  });
  $("form[data-add-track]")?.addEventListener("submit", e => {
    e.preventDefault(); saveList([...ids(), Number(formData(e.target).track_id)]);
  });
  $("form[data-project-form]")?.addEventListener("submit", async e => {
    e.preventDefault();
    await busy(e.submitter, async () => { await api(`${API}/projects/${id}`, { method: "PUT", body: formData(e.target) }); toast("Enregistré", "good"); reload(); }).catch(() => {});
  });
  $("[data-delete-project]")?.addEventListener("click", async () => {
    if (!confirm("Supprimer ce projet ? Les morceaux restent dans le catalogue.")) return;
    await api(`${API}/projects/${id}`, { method: "DELETE" }); location.href = "/sorties/catalogue?vue=projets";
  });
}

/* ---------- Catalogue ---------- */
$$("[data-view]").forEach(b => b.addEventListener("click", () => {
  $$("[data-view]").forEach(x => x.classList.toggle("on", x === b));
  $$("[data-pane]").forEach(p => p.classList.toggle("hidden", p.dataset.pane !== b.dataset.view));
  const url = new URL(location.href); url.searchParams.set("vue", b.dataset.view); history.replaceState(null, "", url);
}));
$("[data-filter-input]")?.addEventListener("input", e => {
  const q = e.target.value.trim().toLowerCase();
  $$("[data-filter-table] tbody tr").forEach(tr => tr.classList.toggle("hidden", q && !tr.textContent.toLowerCase().includes(q)));
});

/* ---------- Plan de sortie ---------- */
const planEl = $("#plan");
if (planEl) {
  const id = planEl.dataset.planId;
  const data = jsonData("plan-data");
  const modal = $("#task-modal"), tform = $("form[data-task-form]");
  const release = new Date(`${data.release}T12:00:00`);
  const jOf = v => { const n = Math.round((new Date(`${v}T12:00:00`) - release) / 86400000); return n === 0 ? "Jour J" : `J${n > 0 ? "+" : ""}${n}`; };
  $("input[name=due_date]", tform).addEventListener("input", e => { $("[data-task-j]").textContent = e.target.value ? jOf(e.target.value) : ""; });

  $$("[data-plan-view]").forEach(b => b.addEventListener("click", () => {
    $$("[data-plan-view]").forEach(x => x.classList.toggle("on", x === b));
    $$("[data-plan-pane]").forEach(p => (p.hidden = p.dataset.planPane !== b.dataset.planView));
    const url = new URL(location.href); url.searchParams.set("vue", b.dataset.planView); history.replaceState(null, "", url);
  }));

  const openTask = task => {
    OS.fillForm(tform, task || { status: "a_faire", category: "Promo", span_days: 1, due_date: OS.isoDay() });
    $("[data-task-modal-title]").textContent = task ? "Modifier la tâche" : "Nouvelle tâche";
    $("[data-task-delete]").classList.toggle("hidden", !task);
    $("[data-task-j]").textContent = jOf($("input[name=due_date]", tform).value);
    modal.showModal();
  };
  document.addEventListener("click", e => {
    const ed = e.target.closest("[data-task-edit]");
    if (ed) openTask(data.tasks.find(t => String(t.id) === ed.dataset.taskEdit));
    if (e.target.closest("[data-task-new]")) openTask(null);
  });
  tform.addEventListener("submit", async e => {
    e.preventDefault();
    const d = formData(tform); const tid = d.id; delete d.id;
    await busy(e.submitter, async () => {
      if (tid) await api(`${API}/tasks/${tid}`, { method: "PUT", body: d });
      else await api(`${API}/plans/${id}/tasks`, { method: "POST", body: d });
      modal.close(); reload(0);
    }).catch(() => {});
  });
  $("[data-task-delete]").addEventListener("click", async () => {
    const tid = $("input[name=id]", tform).value;
    if (!tid || !confirm("Supprimer cette tâche ?")) return;
    await api(`${API}/tasks/${tid}`, { method: "DELETE" }); modal.close(); reload(0);
  });

  const move = $("form[data-move-plan]");
  bindDateCheck(move);
  move.addEventListener("submit", async e => {
    e.preventDefault();
    await busy(e.submitter, async () => {
      await api(`${API}/plans/${id}`, { method: "PUT", body: formData(move) });
      toast("Sortie décalée, tâches recalées", "good"); reload();
    }).catch(() => {});
  });

  const notes = $("[data-plan-notes]");
  notes?.addEventListener("change", () => api(`${API}/plans/${id}`, { method: "PUT", body: { notes: notes.value } }).then(() => toast("Notes enregistrées", "good")).catch(() => {}));

  $("[data-plan-delete]")?.addEventListener("click", async () => {
    if (!confirm("Supprimer ce plan et toutes ses tâches ?")) return;
    await api(`${API}/plans/${id}`, { method: "DELETE" }); location.href = "/sorties/plans";
  });
  $("[data-plan-to-template]")?.addEventListener("click", async () => {
    const name = prompt("Nom du nouveau modèle :", `Modèle — ${document.querySelector("h1").textContent.trim()}`);
    if (!name) return;
    const r = await api(`${API}/plans/${id}/template?name=${encodeURIComponent(name)}`, { method: "POST" });
    toast("Modèle créé", "good"); location.href = r.url;
  });
}

/* ---------- Modèles ---------- */
const tplForm = $("form[data-tpl-form]");
if (tplForm) {
  const body = $("[data-tpl-rows]", tplForm), rowTpl = $("template[data-tpl-row]", tplForm);
  const addRow = () => { body.appendChild(rowTpl.content.cloneNode(true)); $("tr:last-child input[name=title]", body).focus(); };
  $("[data-row-add]", tplForm).addEventListener("click", addRow);
  body.addEventListener("click", e => { if (e.target.closest("[data-row-remove]")) e.target.closest("tr").remove(); });
  $$("[data-tpl-new]").forEach(b => b.addEventListener("click", () => {
    tplForm.dataset.tplId = ""; tplForm.classList.remove("hidden");
    $("input[name=name]", tplForm).value = "Nouveau modèle"; $("input[name=description]", tplForm).value = "";
    $("input[name=is_default]", tplForm).checked = false;
    body.innerHTML = ""; addRow(); $("input[name=name]", tplForm).select();
  }));
  tplForm.addEventListener("submit", async e => {
    e.preventDefault();
    const tasks = $$("tr", body).map(tr => ({
      offset_days: Number($("[name=offset_days]", tr).value || 0), span_days: Number($("[name=span_days]", tr).value || 1),
      category: $("[name=category]", tr).value, title: $("[name=title]", tr).value.trim(), note: $("[name=note]", tr).value,
    }));
    const payload = { name: $("input[name=name]", tplForm).value, description: $("input[name=description]", tplForm).value,
      is_default: $("input[name=is_default]", tplForm).checked, tasks };
    const tid = tplForm.dataset.tplId;
    await busy(e.submitter, async () => {
      if (tid) { await api(`${API}/templates/${tid}`, { method: "PUT", body: payload }); toast("Modèle enregistré", "good"); reload(); }
      else { const r = await api(`${API}/templates`, { method: "POST", body: payload }); location.href = `/sorties/modeles?id=${r.id}`; }
    }).catch(() => {});
  });
  $("[data-tpl-duplicate]", tplForm)?.addEventListener("click", async () => {
    const r = await api(`${API}/templates/${tplForm.dataset.tplId}/duplicate`, { method: "POST" });
    location.href = `/sorties/modeles?id=${r.id}`;
  });
  $("[data-tpl-delete]", tplForm)?.addEventListener("click", async () => {
    if (!confirm("Supprimer ce modèle ? Les plans déjà générés sont conservés.")) return;
    await api(`${API}/templates/${tplForm.dataset.tplId}`, { method: "DELETE" }); location.href = "/sorties/modeles";
  });
}

/* ---------- Licences ---------- */
const licForm = $("form[data-license-form]");
if (licForm) {
  const lid = licForm.dataset.licenseId;
  const applyDefaults = async () => {
    const d = formData(licForm);
    const def = await api(`${API}/licenses/defaults?type=${d.license_type}&direction=${d.direction}`);
    for (const k of ["price", "stream_limit", "sales_limit", "video_limit", "duration_years", "producer_music_share", "producer_publishing_share", "producer_master_share"]) {
      const el = licForm.elements[k]; if (el) el.value = def[k] ?? "";
    }
    licForm.elements.radio.checked = !!def.radio;
  };
  licForm.elements.license_type.addEventListener("change", applyDefaults);
  $$("[data-direction]", licForm).forEach(b => b.addEventListener("click", async () => {
    $$("[data-direction]", licForm).forEach(x => x.classList.toggle("on", x === b));
    licForm.elements.direction.value = b.dataset.direction;
    const def = await api(`${API}/licenses/defaults?type=${licForm.elements.license_type.value}&direction=${b.dataset.direction}`);
    for (const side of ["producer", "licensee"]) for (const f of ["legal", "artist", "email", "address"]) licForm.elements[`${side}_${f}`].value = def[`${side}_${f}`] || "";
    licForm.elements.credit_text.value = def.credit_text || "";
  }));
  licForm.elements.beat_title.addEventListener("change", e => {
    const opt = $$("#s-tracks option").find(o => o.value === e.target.value);
    licForm.elements.track_id.value = opt ? opt.dataset.id : "";
  });
  licForm.addEventListener("submit", async e => {
    e.preventDefault();
    const d = formData(licForm);
    for (const k of ["stream_limit", "sales_limit", "video_limit", "duration_years", "track_id", "effective_date"]) if (d[k] === "" || d[k] === null) d[k] = null;
    if (d.track_id) d.track_id = Number(d.track_id);
    await busy(e.submitter, async () => {
      const r = await api(lid ? `${API}/licenses/${lid}` : `${API}/licenses`, { method: lid ? "PUT" : "POST", body: d });
      toast("Contrat enregistré", "good"); location.href = r.url;
    }).catch(() => {});
  });
  $("[data-license-delete]")?.addEventListener("click", async () => {
    if (!confirm("Supprimer ce contrat ?")) return;
    await api(`${API}/licenses/${lid}`, { method: "DELETE" }); location.href = "/sorties/licences";
  });
}

/* ---------- Kit presse ---------- */
const setForm = $("form[data-settings-form]");
if (setForm) {
  setForm.addEventListener("submit", async e => {
    e.preventDefault();
    const d = formData(setForm);
    await busy(e.submitter, async () => {
      await api(`${API}/settings`, { method: "PUT", body: d });
      toast("Kit presse enregistré", "good");
      $("[data-epk-frame]")?.contentWindow.location.reload();
    }).catch(() => {});
  });
  $$("[data-epk-track]").forEach(box => box.addEventListener("change", async () => {
    await api(`${API}/tracks/${box.dataset.epkTrack}`, { method: "PUT", body: { epk_hidden: !box.checked } });
    $("[data-epk-frame]")?.contentWindow.location.reload();
  }));
}
