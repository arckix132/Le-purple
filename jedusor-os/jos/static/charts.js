/* Graphiques SVG sans dépendance : Charts.line(el, {labels, series:[{name, values, color}]}), Charts.bar(...).
   Couleurs par défaut : accent puis une suite sobre. Survol = infobulle avec toutes les séries. */
(() => {
  "use strict";
  const PALETTE = ["var(--accent)", "#3B7DD8", "#2BA371", "#B06AD9", "#D9A23B", "#7A7A80"];
  const NS = "http://www.w3.org/2000/svg";
  const fmtDefault = v => (window.OS ? OS.compact(v) : String(v));

  /** Plus petit maximum >= v dont le quart est un pas « rond » (1, 2, 2,5, 5 × 10^n) : graduations lisibles. */
  function niceMax(v) {
    if (v <= 0) return 4;
    const raw = v / 4, p = Math.pow(10, Math.floor(Math.log10(raw)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw) return m * p * 4;
    return 40 * p;
  }

  function frame(el, { height = 220, labels, series, format = fmtDefault, minZero = true }) {
    el.classList.add("chart");
    el.innerHTML = "";
    const W = Math.max(el.clientWidth || 600, 240), H = height;
    const pad = { l: 44, r: 12, t: 12, b: 26 };
    const all = series.flatMap(s => s.values.filter(v => v != null));
    let max = niceMax(Math.max(0, ...all));
    let min = minZero ? 0 : Math.min(...all);
    if (!minZero && min > 0) min = Math.floor(min * 0.95);
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("height", H);
    const x = i => pad.l + (labels.length <= 1 ? (W - pad.l - pad.r) / 2 : (i * (W - pad.l - pad.r)) / (labels.length - 1));
    const y = v => pad.t + (1 - (v - min) / (max - min || 1)) * (H - pad.t - pad.b);
    let g = "";
    for (let k = 0; k <= 4; k++) {
      const v = min + ((max - min) * k) / 4, yy = y(v);
      g += `<line class="grid-line" x1="${pad.l}" x2="${W - pad.r}" y1="${yy}" y2="${yy}"/>`;
      g += `<text class="axis" x="${pad.l - 8}" y="${yy + 4}" text-anchor="end">${format(v)}</text>`;
    }
    const step = Math.ceil(labels.length / Math.max(1, Math.floor((W - pad.l) / 70)));
    labels.forEach((l, i) => { if (i % step === 0 || i === labels.length - 1) g += `<text class="axis" x="${x(i)}" y="${H - 6}" text-anchor="middle">${l}</text>`; });
    svg.innerHTML = g;
    el.appendChild(svg);
    return { svg, W, H, pad, x, y, min, max };
  }

  function tooltip(el, f, labels, series, format, xAt) {
    const tip = document.createElement("div");
    tip.className = "tip hidden";
    el.appendChild(tip);
    const cursor = document.createElementNS(NS, "line");
    cursor.setAttribute("class", "grid-line");
    cursor.setAttribute("y1", f.pad.t); cursor.setAttribute("y2", f.H - f.pad.b);
    cursor.style.display = "none";
    f.svg.appendChild(cursor);
    f.svg.addEventListener("mousemove", e => {
      const r = f.svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * f.W;
      const i = xAt(px);
      if (i < 0 || i >= labels.length) return;
      const cx = f.x(i);
      cursor.setAttribute("x1", cx); cursor.setAttribute("x2", cx); cursor.style.display = "";
      tip.innerHTML = `<div>${labels[i]}</div>` + series.map((s, k) => `<div><span style="color:${s.color || PALETTE[k]}">●</span> ${s.name ? s.name + " " : ""}<b>${s.values[i] == null ? "—" : format(s.values[i])}</b></div>`).join("");
      tip.classList.remove("hidden");
      const maxY = Math.min(...series.map(s => s.values[i] ?? f.max).map(f.y));
      tip.style.left = `${(cx / f.W) * 100}%`;
      tip.style.top = `${(maxY / f.H) * r.height}px`;
    });
    f.svg.addEventListener("mouseleave", () => { tip.classList.add("hidden"); cursor.style.display = "none"; });
  }

  function line(el, opts) {
    const { labels, series, format = fmtDefault, area = true } = opts;
    if (!labels.length) { el.innerHTML = '<div class="empty small">Pas encore de données</div>'; return; }
    const f = frame(el, opts);
    series.forEach((s, k) => {
      const color = s.color || PALETTE[k % PALETTE.length];
      const pts = s.values.map((v, i) => (v == null ? null : [f.x(i), f.y(v)]));
      const segs = []; let cur = [];
      pts.forEach(p => { if (p) cur.push(p); else if (cur.length) { segs.push(cur); cur = []; } });
      if (cur.length) segs.push(cur);
      segs.forEach(seg => {
        const d = seg.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
        if (area && k === 0 && seg.length > 1) {
          const a = document.createElementNS(NS, "path");
          a.setAttribute("d", `${d}L${seg.at(-1)[0]},${f.y(f.min)}L${seg[0][0]},${f.y(f.min)}Z`);
          a.setAttribute("fill", color); a.setAttribute("opacity", ".09");
          f.svg.appendChild(a);
        }
        const p = document.createElementNS(NS, "path");
        p.setAttribute("d", d); p.setAttribute("fill", "none"); p.setAttribute("stroke", color);
        p.setAttribute("stroke-width", "2"); p.setAttribute("stroke-linejoin", "round"); p.setAttribute("stroke-linecap", "round");
        f.svg.appendChild(p);
        if (seg.length === 1) {
          const c = document.createElementNS(NS, "circle");
          c.setAttribute("cx", seg[0][0]); c.setAttribute("cy", seg[0][1]); c.setAttribute("r", 3); c.setAttribute("fill", color);
          f.svg.appendChild(c);
        }
      });
    });
    const xAt = px => Math.round(((px - f.pad.l) / (f.W - f.pad.l - f.pad.r)) * (labels.length - 1));
    tooltip(el, f, labels, series, format, xAt);
    legend(el, series);
  }

  function bar(el, opts) {
    const { labels, series, format = fmtDefault, stacked = false } = opts;
    if (!labels.length) { el.innerHTML = '<div class="empty small">Pas encore de données</div>'; return; }
    const sums = labels.map((_, i) => series.reduce((s, ser) => s + (ser.values[i] || 0), 0));
    const f = frame(el, stacked ? { ...opts, series: [{ values: sums }] } : opts);
    const slot = (f.W - f.pad.l - f.pad.r) / labels.length;
    const xs = i => f.pad.l + slot * i + slot / 2;
    f.x = xs;
    const bw = Math.min(28, slot * 0.7) / (stacked ? 1 : series.length);
    labels.forEach((_, i) => {
      let base = 0;
      series.forEach((s, k) => {
        const v = s.values[i] || 0;
        const color = s.color || PALETTE[k % PALETTE.length];
        const r = document.createElementNS(NS, "rect");
        const x0 = stacked ? xs(i) - bw / 2 : xs(i) - (bw * series.length) / 2 + k * bw;
        const top = f.y(stacked ? base + v : v), bottom = f.y(stacked ? base : 0);
        r.setAttribute("x", x0 + 1); r.setAttribute("width", Math.max(1, bw - 2));
        r.setAttribute("y", top); r.setAttribute("height", Math.max(0, bottom - top));
        r.setAttribute("rx", 3); r.setAttribute("fill", color);
        f.svg.appendChild(r);
        base += v;
      });
    });
    // libellés recalés au centre des barres
    [...f.svg.querySelectorAll("text.axis[text-anchor=middle]")].forEach(t => t.remove());
    const step = Math.ceil(labels.length / Math.max(1, Math.floor((f.W - f.pad.l) / 56)));
    labels.forEach((l, i) => {
      if (i % step) return;
      const t = document.createElementNS(NS, "text");
      t.setAttribute("class", "axis"); t.setAttribute("x", xs(i)); t.setAttribute("y", f.H - 6); t.setAttribute("text-anchor", "middle");
      t.textContent = l; f.svg.appendChild(t);
    });
    const xAt = px => Math.floor((px - f.pad.l) / slot);
    tooltip(el, f, labels, series, format, xAt);
    legend(el, series);
  }

  function legend(el, series) {
    if (series.length < 2) return;
    const lg = document.createElement("div");
    lg.className = "legend";
    lg.innerHTML = series.map((s, k) => `<span><i style="background:${s.color || PALETTE[k % PALETTE.length]}"></i>${s.name || ""}</span>`).join("");
    el.appendChild(lg);
  }

  /** Mini courbe pour une cellule ou une tuile. */
  function spark(el, values, { color = "var(--accent)", height = 28 } = {}) {
    const v = values.filter(x => x != null);
    if (v.length < 2) { el.innerHTML = ""; return; }
    const W = 100, H = height, min = Math.min(...v), max = Math.max(...v);
    const d = v.map((n, i) => `${i ? "L" : "M"}${((i / (v.length - 1)) * W).toFixed(1)},${(H - 2 - ((n - min) / (max - min || 1)) * (H - 4)).toFixed(1)}`).join("");
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="width:100%;height:${H}px;display:block"><path d="${d}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
  }

  window.Charts = { line, bar, spark, PALETTE };
})();
