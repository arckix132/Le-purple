/* Module Clients : pipeline (glisser-déposer), fiche, relances, modèles, mini-audit, éditeur d'audit. */
(() => {
  "use strict";
  const { $, $$, api, toast, formData, busy, html, copy, debounce, isoDay } = OS;

  const page = name => document.querySelector(`[data-page="${name}"]`);
  const isTyping = el => !!el && el.matches("input, textarea, select, [contenteditable=true]");
  const addDays = (iso, n) => {
    const d = iso ? new Date(`${iso}T12:00:00`) : new Date();
    d.setDate(d.getDate() + n);
    return isoDay(d);
  };
  const reloadSoon = (ms = 500) => setTimeout(() => location.reload(), ms);
  const STAGE_LABELS = { repere: "Repéré", contacte: "Contacté", discussion: "En discussion", audit: "Audit offert",
    proposition: "Proposition envoyée", gagne: "Gagné", livre: "Livré", perdu: "Perdu" };

  /* ---------- Raccourcis : N = nouveau prospect, / = filtrer ou rechercher ---------- */
  document.addEventListener("keydown", e => {
    if (e.metaKey || e.ctrlKey || e.altKey || isTyping(document.activeElement) || $("dialog[open]")) return;
    if (e.key === "n" || e.key === "N") {
      const dlg = $("#cl-new");
      if (!dlg) return;
      e.preventDefault();
      dlg.showModal();
      setTimeout(() => $("[name=name]", dlg)?.focus(), 20);
    } else if (e.key === "/") {
      e.preventDefault();
      const q = $("#cl-q");
      if (q) q.focus(); else $("[data-palette]")?.click();
    }
  });

  /* ---------- Nouveau prospect ---------- */
  const newForm = $("#cl-new-form");
  if (newForm) {
    const offer = $("[data-offer-select]", newForm), value = $("[name=value]", newForm);
    offer?.addEventListener("change", () => {
      const v = Number(offer.selectedOptions[0]?.dataset.value || 0);
      value.value = v || "";
    });
    newForm.addEventListener("submit", async e => {
      e.preventDefault();
      const btn = $("button[type=submit]", newForm);
      const data = formData(newForm);
      if (!data.next_action) data.next_action_date = null;
      try {
        const c = await busy(btn, () => api("/api/clients/contacts", { method: "POST", body: data }));
        location.href = `/clients/${c.id}`;
      } catch { /* toast déjà affiché */ }
    });
  }

  /* ---------- Exemple ---------- */
  document.addEventListener("click", async e => {
    const b = e.target.closest("[data-example]");
    if (!b) return;
    const clear = b.dataset.example === "clear";
    if (clear && !confirm("Supprimer toutes les fiches d'exemple ? Tes vraies fiches ne sont pas touchées.")) return;
    try {
      const r = await busy(b, () => api("/api/clients/example", { method: clear ? "DELETE" : "POST" }));
      toast(r.message, "good");
      reloadSoon(400);
    } catch { /* toast déjà affiché */ }
  });

  /* ---------- Checklist de livraison (fiche + éditeur) ---------- */
  document.addEventListener("change", async e => {
    const box = e.target.closest("[data-check]");
    if (!box) return;
    const root = $("[data-page][data-id]");
    if (!root) return;
    try {
      await api(`/api/clients/contacts/${root.dataset.id}/checklist`, { method: "POST", body: { key: box.dataset.check, done: box.checked } });
      box.closest(".check")?.classList.toggle("done", box.checked);
      if (box.checked) toast("Noté dans l'historique", "good");
    } catch { box.checked = !box.checked; }
  });

  /* ================================================================ Pipeline */
  const pipe = page("pipeline");
  if (pipe) {
    const kanban = $("#cl-kanban"), list = $("#cl-list");
    const q = $("#cl-q"), src = $("#cl-source"), off = $("#cl-offer");
    const activeTags = new Set();

    const setView = v => {
      if (!kanban) return;
      kanban.hidden = v !== "kanban";
      list.hidden = v !== "liste";
      $$("[data-view]").forEach(b => b.classList.toggle("on", b.dataset.view === v));
      try { localStorage.setItem("clients.view", v); } catch { /* stockage indisponible */ }
      const url = new URL(location.href);
      url.searchParams.set("vue", v);
      history.replaceState(null, "", url);
    };
    $$("[data-view]").forEach(b => b.addEventListener("click", () => setView(b.dataset.view)));
    if (!new URL(location.href).searchParams.get("vue")) {
      try { const v = localStorage.getItem("clients.view"); if (v && v !== pipe.dataset.view) setView(v); } catch { /* rien */ }
    }

    const laneStats = () => {
      $$(".lane", kanban || document).forEach(lane => {
        const visible = $$(".ticket", lane).filter(t => !t.hidden);
        $(".count", lane).textContent = visible.length;
        const total = visible.reduce((s, t) => s + Number(t.dataset.value || 0), 0);
        let v = $(".lane-value", lane);
        if (!v && total) { v = document.createElement("span"); v.className = "lane-value"; $(".lane-head", lane).appendChild(v); }
        if (v) v.textContent = total ? OS.eur(total, 0) : "";
        const body = $(".lane-body", lane);
        let empty = $(".lane-empty", body);
        if (!visible.length && !empty) { body.insertAdjacentHTML("beforeend", '<div class="lane-empty">Glisse une carte ici</div>'); }
        if (visible.length && empty) empty.remove();
      });
    };

    const applyFilters = () => {
      const text = (q?.value || "").trim().toLowerCase();
      const s = src?.value || "", o = off?.value || "";
      let shown = 0;
      $$(".ticket, #cl-list tbody tr").forEach(el => {
        const tags = (el.dataset.tags || "").split(",").filter(Boolean);
        const ok = (!text || el.dataset.search.includes(text)) && (!s || el.dataset.source === s) &&
          (!o || el.dataset.offer === o) && [...activeTags].every(t => tags.includes(t));
        el.hidden = !ok;
        if (ok && el.classList.contains("ticket")) shown++;
      });
      const count = $("#cl-count");
      if (count) count.textContent = text || s || o || activeTags.size ? `${shown} fiche${shown > 1 ? "s" : ""}` : "";
      laneStats();
    };
    q?.addEventListener("input", applyFilters);
    q?.addEventListener("keydown", e => { if (e.key === "Escape") { q.value = ""; applyFilters(); q.blur(); } });
    src?.addEventListener("change", applyFilters);
    off?.addEventListener("change", applyFilters);
    $$("[data-tag]").forEach(chip => chip.addEventListener("click", () => {
      const t = chip.dataset.tag;
      activeTags.has(t) ? activeTags.delete(t) : activeTags.add(t);
      chip.classList.toggle("on", activeTags.has(t));
      applyFilters();
    }));

    // Lignes de la vue liste cliquables
    list?.addEventListener("click", e => {
      const tr = e.target.closest("tr[data-href]");
      if (tr && !e.target.closest("a, button")) location.href = tr.dataset.href;
    });

    // Glisser-déposer
    let dragged = null;
    $$(".ticket", kanban || document).forEach(t => {
      t.addEventListener("dragstart", e => {
        dragged = t; t.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", t.dataset.id);
      });
      t.addEventListener("dragend", () => { t.classList.remove("dragging"); $$(".lane.drop").forEach(l => l.classList.remove("drop")); });
    });
    const afterElement = (body, y) => {
      const items = $$(".ticket:not(.dragging)", body).filter(t => !t.hidden);
      return items.find(t => { const r = t.getBoundingClientRect(); return y < r.top + r.height / 2; }) || null;
    };
    $$(".lane", kanban || document).forEach(lane => {
      const body = $(".lane-body", lane);
      lane.addEventListener("dragover", e => {
        if (!dragged) return;
        e.preventDefault();
        lane.classList.add("drop");
        const after = afterElement(body, e.clientY);
        if (after) body.insertBefore(dragged, after); else body.appendChild(dragged);
      });
      lane.addEventListener("dragleave", e => { if (!lane.contains(e.relatedTarget)) lane.classList.remove("drop"); });
      lane.addEventListener("drop", async e => {
        e.preventDefault();
        lane.classList.remove("drop");
        if (!dragged) return;
        const t = dragged; dragged = null;
        const stage = body.dataset.stage;
        const order = $$(".ticket", body).map(x => Number(x.dataset.id));
        laneStats();
        try {
          const c = await api(`/api/clients/contacts/${t.dataset.id}/move`, { method: "POST", body: { stage, order } });
          if (t.dataset.stage !== stage) {
            t.dataset.stage = stage;
            if (stage === "gagne" && c.deadline) toast(`Gagné. Livraison au plus tard le ${OS.date(c.deadline)}.`, "good");
            else if (stage === "livre") toast("Livré. Suivi J+7 programmé.", "good");
            else toast(`${c.name} : ${STAGE_LABELS[stage]}`, "good");
          }
        } catch { reloadSoon(800); }
      });
    });
    $$(".ticket", kanban || document).forEach(t => { t.dataset.stage = t.closest(".lane-body")?.dataset.stage || ""; });
    applyFilters();
  }

  /* ================================================================ Fiche */
  const fiche = page("fiche");
  if (fiche) {
    const id = fiche.dataset.id;
    const base = `/api/clients/contacts/${id}`;

    // Enregistrement automatique de la fiche
    const form = $("#cl-form"), state = $("#cl-save-state");
    const save = debounce(async () => {
      const data = formData(form);
      if (!data.name?.trim()) { state.textContent = "Le nom est obligatoire"; state.className = "save-state err"; return; }
      state.textContent = "Enregistrement…"; state.className = "save-state dirty";
      try {
        await api(base, { method: "PATCH", body: data });
        state.textContent = `Enregistré à ${new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`;
        state.className = "save-state";
        refreshTemplates();
      } catch { state.textContent = "Échec de l'enregistrement"; state.className = "save-state err"; }
    }, 600);
    form.addEventListener("input", () => { state.textContent = "Modifié"; state.className = "save-state dirty"; save(); });

    // Historique
    const evForm = $("#cl-event-form"), timeline = $("#cl-timeline");
    $$("[data-kind]", evForm).forEach(chip => chip.addEventListener("click", () => {
      $$("[data-kind]", evForm).forEach(c => c.classList.toggle("on", c === chip));
      evForm.elements.kind.value = chip.dataset.kind;
    }));
    const drawTimeline = events => {
      timeline.innerHTML = events.length ? events.map(e => html`
        <li class="k-${e.kind}" data-id="${e.id}"><span class="tl-dot"></span>
          <div><div class="tl-label">${e.label}</div>${e.detail ? OS.raw(html`<div class="tl-detail">${e.detail}</div>`) : ""}</div>
          <div class="row" style="gap:4px;align-items:flex-start"><span class="tl-time">${OS.date(e.created_at, false)} · ${e.created_at.slice(11, 16)}</span>
          <button type="button" class="icon-btn tl-del" data-del-event="${e.id}" aria-label="Supprimer" style="width:22px;height:22px">×</button></div>
        </li>`).join("") : '<li class="muted small">Aucune interaction.</li>';
    };
    const afterEvent = (r, msg) => {
      toast(r.moved_to ? `${msg} · passé en « ${STAGE_LABELS[r.moved_to]} »` : msg, "good");
      if (r.moved_to) reloadSoon(700); else drawTimeline(r.contact.events || []);
    };
    evForm.addEventListener("submit", async e => {
      e.preventDefault();
      const data = formData(evForm);
      try {
        const r = await busy($("button[type=submit]", evForm), () => api(`${base}/events`, { method: "POST", body: data }));
        evForm.elements.detail.value = "";
        afterEvent(r, "Interaction ajoutée");
      } catch { /* toast déjà affiché */ }
    });
    timeline.addEventListener("click", async e => {
      const b = e.target.closest("[data-del-event]");
      if (!b || !confirm("Supprimer cette interaction de l'historique ?")) return;
      try { await api(`/api/clients/events/${b.dataset.delEvent}`, { method: "DELETE" }); b.closest("li").remove(); } catch { /* toast */ }
    });

    // Étape
    const moveTo = async stage => {
      try {
        const c = await api(`${base}/move`, { method: "POST", body: { stage } });
        toast(`Étape : ${c.stage_label}`, "good");
        reloadSoon(400);
      } catch { /* toast */ }
    };
    $("#cl-stage").addEventListener("change", e => moveTo(e.target.value));
    $$(".stepper [data-stage], [data-move]").forEach(b => b.addEventListener("click", () => moveTo(b.dataset.stage || b.dataset.move)));

    // Prochaine action
    const next = $("#cl-next-form");
    next.addEventListener("submit", async e => {
      e.preventDefault();
      const d = formData(next);
      try { await api(base, { method: "PATCH", body: { next_action: d.next_action, next_action_date: d.next_action_date || null } }); toast("Prochaine action enregistrée", "good"); reloadSoon(500); } catch { /* toast */ }
    });
    $$("[data-shift]", next).forEach(b => b.addEventListener("click", () => {
      const input = next.elements.next_action_date;
      const from = input.value && input.value >= isoDay() ? input.value : isoDay();
      input.value = addDays(from, Number(b.dataset.shift));
    }));
    $("[data-action-done]", next)?.addEventListener("click", async () => {
      const label = next.elements.next_action.value.trim();
      try {
        await api(`${base}/events`, { method: "POST", body: { kind: "note", label: `Fait : ${label}` } });
        await api(base, { method: "PATCH", body: { next_action: "", next_action_date: null } });
        toast("Action terminée", "good");
        reloadSoon(400);
      } catch { /* toast */ }
    });

    // Modèles de messages
    let templates = JSON.parse($("#cl-templates").textContent);
    const sel = $("#cl-tpl"), text = $("#cl-tpl-text"), missing = $("#cl-tpl-missing");
    const showTemplate = () => {
      const t = templates.find(x => x.key === sel.value);
      if (!t) return;
      text.value = t.subject ? `Objet : ${t.subject}\n\n${t.text}` : t.text;
      missing.classList.toggle("hidden", !t.missing.length);
      $("span", missing).textContent = t.missing.length ? `À compléter dans la fiche : ${t.missing_labels.join(", ")}.` : "";
    };
    async function refreshTemplates() {
      try { templates = await api(`/api/clients/templates?contact=${id}`, { quiet: true }); showTemplate(); } catch { /* garde l'existant */ }
    }
    sel.addEventListener("change", showTemplate);
    showTemplate();
    $$("[data-use-template]").forEach(b => b.addEventListener("click", () => {
      sel.value = b.dataset.useTemplate; showTemplate();
      text.scrollIntoView({ behavior: "smooth", block: "center" }); text.focus();
    }));
    $("#cl-tpl-copy").addEventListener("click", async e => {
      copy(text.value, "Message copié");
      try {
        const r = await busy(e.currentTarget, () => api(`${base}/copied`, { method: "POST", body: { template: sel.value } }));
        afterEvent(r, "Noté dans l'historique");
      } catch { /* toast (ex. 3e relance refusée) */ }
    });

    // Suppression
    $("#cl-delete").addEventListener("click", async () => {
      if (!confirm("Supprimer définitivement cette fiche, son historique et son audit ?")) return;
      try { await api(base, { method: "DELETE" }); location.href = "/clients"; } catch { /* toast */ }
    });
  }

  /* ================================================================ Relances */
  const rel = page("relances");
  if (rel) {
    const texts = (() => { try { return JSON.parse($("#cl-followup-texts")?.textContent || "{}"); } catch { return {}; } })();
    rel.addEventListener("click", async e => {
      const tr = e.target.closest("tr[data-id]");
      if (!tr) return;
      const id = tr.dataset.id, base = `/api/clients/contacts/${id}`;
      const b = e.target.closest("button");
      if (!b) return;
      try {
        if (b.dataset.shift) {
          await api(base, { method: "PATCH", body: { next_action_date: addDays(isoDay(), Number(b.dataset.shift)) } });
          toast("Reporté", "good");
        } else if (b.dataset.done !== undefined) {
          const label = tr.children[1].textContent.trim();
          await api(`${base}/events`, { method: "POST", body: { kind: "note", label: `Fait : ${label}` } });
          await api(base, { method: "PATCH", body: { next_action: "", next_action_date: null } });
          toast("Action terminée", "good");
        } else if (b.dataset.copyTemplate) {
          copy(texts[id] || "", "Relance copiée");
          await api(`${base}/copied`, { method: "POST", body: { template: b.dataset.copyTemplate } });
        } else if (b.dataset.lost !== undefined) {
          await api(base, { method: "PATCH", body: { lost_reason: "Pas de réponse après 2 relances" } });
          await api(`${base}/move`, { method: "POST", body: { stage: "perdu" } });
          toast("Passé en Perdu", "good");
        } else return;
        reloadSoon(600);
      } catch { /* toast */ }
    });
  }

  /* ================================================================ Modèles */
  const mod = page("modeles");
  if (mod) {
    const templates = JSON.parse($("#cl-templates").textContent);
    const contact = mod.dataset.contact;
    const text = $("#tpl-text"), subject = $("#tpl-subject"), subjWrap = $("#tpl-subject-wrap"), missing = $("#tpl-missing");
    let current = $(".tpl-item.on")?.dataset.key || templates[0].key;
    const len = () => { $("#tpl-len").textContent = `${[...text.value].length} caractères`; };
    const show = key => {
      const t = templates.find(x => x.key === key);
      if (!t) return;
      current = key;
      $$(".tpl-item").forEach(b => b.classList.toggle("on", b.dataset.key === key));
      $("#tpl-title").textContent = t.label;
      text.value = t.text;
      subjWrap.classList.toggle("hidden", !t.subject);
      subject.value = t.subject || "";
      missing.classList.toggle("hidden", !(contact && t.missing.length));
      $("span", missing).textContent = t.missing.length ? `À compléter dans la fiche : ${t.missing_labels.join(", ")}.` : "";
      $("#tpl-hint").textContent = contact ? "Copier ajoute « DM copié » à l'historique de la fiche." : "Choisis une fiche pour remplir les variables.";
      len();
      const url = new URL(location.href); url.searchParams.set("modele", key); history.replaceState(null, "", url);
    };
    $$(".tpl-item").forEach(b => b.addEventListener("click", () => show(b.dataset.key)));
    text.addEventListener("input", len);
    $("#tpl-contact").addEventListener("change", e => {
      const url = new URL(location.href);
      if (e.target.value) url.searchParams.set("contact", e.target.value); else url.searchParams.delete("contact");
      url.searchParams.set("modele", current);
      location.href = url;
    });
    $("#tpl-copy").addEventListener("click", async e => {
      const full = subject.value ? `Objet : ${subject.value}\n\n${text.value}` : text.value;
      copy(full, "Message copié");
      if (!contact) return;
      try {
        const r = await busy(e.currentTarget, () => api(`/api/clients/contacts/${contact}/copied`, { method: "POST", body: { template: current } }));
        toast(r.moved_to ? `Noté · passé en « ${STAGE_LABELS[r.moved_to]} »` : "Noté dans l'historique", "good");
      } catch { /* toast */ }
    });
    show(current);
  }

  /* ================================================================ Mini-audit express */
  const mini = page("mini-audit");
  if (mini) {
    const form = $("#ma-form"), out = $("#ma-text");
    const payload = save => {
      const d = formData(form);
      const checks = {};
      $$("[data-check-key]", form).forEach(c => { checks[c.dataset.checkKey] = c.checked; });
      return { contact_id: d.contact_id ? Number(d.contact_id) : null, prenom: d.prenom, handle: d.handle, checks,
        point_fort: d.point_fort, probleme: d.probleme, save };
    };
    const generate = debounce(async () => {
      try {
        const r = await api("/api/clients/mini-audit", { method: "POST", body: payload(false), quiet: true });
        out.value = r.message;
        $("#ma-lines").textContent = `${r.lines} lignes`;
      } catch (err) { out.value = ""; $("#ma-lines").textContent = err.message; }
    }, 200);
    form.addEventListener("input", generate);
    form.elements.contact_id.addEventListener("change", e => {
      const o = e.target.selectedOptions[0];
      form.elements.prenom.value = o?.dataset.prenom || "";
      form.elements.handle.value = o?.dataset.handle || "";
      form.elements.point_fort.value = o?.dataset.strength || "";
      form.elements.probleme.value = o?.dataset.problem || "";
      generate();
    });
    $("#ma-copy").addEventListener("click", async e => {
      copy(out.value, "Mini-audit copié");
      const p = payload(true);
      if (!p.contact_id) return;
      try { await busy(e.currentTarget, () => api("/api/clients/mini-audit", { method: "POST", body: p })); toast("Noté dans l'historique de la fiche", "good"); } catch { /* toast */ }
    });
    generate();
  }

  /* ================================================================ Éditeur d'audit */
  const ed = page("audit");
  if (ed) {
    const id = ed.dataset.id, limit = Number(ed.dataset.bioLimit || 150);
    const form = $("#au-form"), state = $("#au-state");
    const AXES = ["bio", "photo", "highlights", "feed", "cta", "regularite"];
    const SHORT = { bio: "Bio", photo: "Photo", highlights: "Highlights", feed: "Feed", cta: "CTA / lien", regularite: "Régularité" };

    const setPath = (obj, path, val) => {
      const keys = path.split(".");
      let o = obj;
      keys.slice(0, -1).forEach((k, i) => {
        const nextIsIndex = /^\d+$/.test(keys[i + 1]);
        if (o[k] === undefined) o[k] = nextIsIndex ? [] : {};
        o = o[k];
      });
      o[keys[keys.length - 1]] = val;
    };
    const collect = () => {
      const data = {};
      $$("[data-k]", form).forEach(el => {
        let v;
        if (el.type === "checkbox") v = el.checked;
        else if (el.hasAttribute("data-lines")) v = el.value.split("\n").map(s => s.trim()).filter(Boolean);
        else if (el.hasAttribute("data-num")) v = el.value === "" ? null : Math.max(0, Math.min(10, Math.round(Number(el.value))));
        else v = el.value;
        setPath(data, el.dataset.k, v);
      });
      data.checklist = Object.fromEntries($$("[data-check]").map(c => [c.dataset.check, c.checked]));
      return data;
    };

    // Radar dessiné à la main (même géométrie que audit.radar_svg côté serveur)
    const radar = (scores, size = 340) => {
      const pad = 74, w = size + 2 * pad, h = size + 40, cx = w / 2, cy = h / 2, r = size / 2 - 8, n = AXES.length;
      const a = i => -Math.PI / 2 + 2 * Math.PI * i / n;
      const pt = (i, v) => `${(cx + r * v * Math.cos(a(i))).toFixed(2)},${(cy + r * v * Math.sin(a(i))).toFixed(2)}`;
      let s = `<svg class="radar" viewBox="0 0 ${w} ${h}" role="img" aria-label="Scores sur 10 par axe" xmlns="http://www.w3.org/2000/svg">`;
      [2, 4, 6, 8, 10].forEach(ring => { s += `<polygon class="radar-grid${ring === 10 ? " outer" : ""}" points="${AXES.map((_, i) => pt(i, ring / 10)).join(" ")}"/>`; });
      AXES.forEach((_, i) => { s += `<line class="radar-axis" x1="${cx}" y1="${cy}" x2="${(cx + r * Math.cos(a(i))).toFixed(2)}" y2="${(cy + r * Math.sin(a(i))).toFixed(2)}"/>`; });
      if (AXES.some(k => scores[k] !== null && scores[k] !== undefined)) {
        s += `<polygon class="radar-area" points="${AXES.map((k, i) => pt(i, (scores[k] || 0) / 10)).join(" ")}"/>`;
        AXES.forEach((k, i) => { const [x, y] = pt(i, (scores[k] || 0) / 10).split(","); s += `<circle class="radar-dot" cx="${x}" cy="${y}" r="3.5"/>`; });
      }
      AXES.forEach((k, i) => {
        const cos = Math.cos(a(i)), sin = Math.sin(a(i));
        const anchor = Math.abs(cos) < .3 ? "middle" : cos > 0 ? "start" : "end";
        const dy = sin < -.5 ? -6 : sin > .5 ? 14 : 4;
        const v = scores[k];
        s += `<text class="radar-label" x="${(cx + (r + 16) * cos).toFixed(1)}" y="${(cy + (r + 16) * sin + dy).toFixed(1)}" text-anchor="${anchor}">${SHORT[k]} <tspan class="radar-score">${v === null || v === undefined ? "—" : v}</tspan></text>`;
      });
      return s + "</svg>";
    };
    const drawRadar = () => {
      const scores = collect().scores || {};
      $("#au-radar").innerHTML = radar(scores);
      const vals = AXES.map(k => scores[k]).filter(v => v !== null && v !== undefined);
      $("#au-avg").textContent = vals.length ? `${(vals.reduce((x, y) => x + y, 0) / vals.length).toFixed(1).replace(".", ",")}/10` : "";
    };

    // Curseurs <-> champs numériques
    $$("[data-range]", form).forEach(range => {
      const num = $(`[data-k="scores.${range.dataset.range}"]`, form);
      range.addEventListener("input", () => { num.value = range.value; drawRadar(); });
      num.addEventListener("input", () => { if (num.value !== "") range.value = num.value; drawRadar(); });
    });

    // Compteurs de bio (limite Instagram)
    const counters = () => $$("[data-count]", form).forEach(t => {
      const n = [...t.value].length, el = t.parentElement.querySelector(".bio-count");
      el.textContent = `${n}/${limit}`;
      el.classList.toggle("over", n > limit);
    });

    // Enregistrement
    let dirty = false;
    const doSave = async () => {
      state.textContent = "Enregistrement…"; state.className = "save-state dirty";
      try {
        const r = await api(`/api/clients/contacts/${id}/audit`, { method: "PUT", body: collect() });
        dirty = false;
        $("#au-message").value = r.message;
        state.textContent = `Enregistré à ${new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })} · ${r.completion} % rempli`;
        state.className = "save-state";
      } catch { state.textContent = "Échec de l'enregistrement"; state.className = "save-state err"; }
    };
    const autosave = debounce(doSave, 1200);
    form.addEventListener("input", e => {
      dirty = true; state.textContent = "Modifié"; state.className = "save-state dirty";
      if (e.target.matches("[data-count]")) counters();
      autosave();
    });
    form.addEventListener("change", e => { if (e.target.type === "checkbox" || e.target.tagName === "SELECT") { dirty = true; autosave(); } });
    $("#au-save").addEventListener("click", e => busy(e.currentTarget, doSave));
    document.addEventListener("keydown", e => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); doSave(); } });
    window.addEventListener("beforeunload", e => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

    $("#au-default-followup").addEventListener("click", () => {
      const tasks = JSON.parse($("#au-default-followup-data").textContent);
      let filled = 0;
      tasks.forEach((t, i) => {
        const input = $(`[data-k="followup.${i}.task"]`, form);
        if (input && !input.value.trim()) { input.value = t; filled++; }
      });
      if (filled) { dirty = true; autosave(); toast(`${filled} jour${filled > 1 ? "s" : ""} pré-rempli${filled > 1 ? "s" : ""}`, "good"); }
      else toast("Le suivi est déjà rempli");
    });
    $("#au-copy-msg").addEventListener("click", () => copy($("#au-message").value, "Version message copiée"));

    counters();
    drawRadar();
  }
})();
