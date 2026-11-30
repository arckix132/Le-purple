/* Bouton flottant sur YouTube (vidéo), Instagram (profil) et TikTok (profil/vidéo).
   Rendu dans un Shadow DOM pour ne jamais hériter du CSS du site. */
(() => {
  if (window.__josClipper) return;
  window.__josClipper = true;

  const IG_RESERVED = new Set(["p", "reel", "reels", "explore", "stories", "direct", "accounts", "about", "developer", "legal", "tv"]);
  function parseCount(text) {
    if (!text) return null;
    const t = text.replace(/[\s ]/g, "").replace(",", ".");
    const n = parseFloat(t);
    if (Number.isNaN(n)) return null;
    if (/k$/i.test(t)) return Math.round(n * 1e3);
    if (/m$/i.test(t)) return Math.round(n * 1e6);
    return Math.round(parseFloat(text.replace(/[^\d]/g, "")));
  }
  function describe() {
    const url = new URL(location.href), host = url.hostname.replace(/^www\./, "");
    const parts = url.pathname.split("/").filter(Boolean);
    if (host === "youtube.com" && (url.pathname === "/watch" || parts[0] === "shorts")) {
      const id = url.searchParams.get("v") || parts[1];
      return id && { kind: "youtube", url: `https://www.youtube.com/watch?v=${id}`, title: document.title.replace(/ - YouTube$/, ""), label: "Beat Digger" };
    }
    if (host === "instagram.com" && parts.length === 1 && !IG_RESERVED.has(parts[0])) {
      const desc = document.querySelector('meta[property="og:description"]')?.content || "";
      const followers = parseCount((desc.match(/^([\d.,\s ]+[KkMm]?)\s*(followers|abonnés)/i) || [])[1]);
      return { kind: "instagram", url: `https://www.instagram.com/${parts[0]}/`, handle: `@${parts[0]}`, followers,
               title: document.title.split("•")[0].trim(), label: "Prospect" };
    }
    if (host === "tiktok.com" && parts[0]?.startsWith("@")) {
      return { kind: "tiktok", url: `https://www.tiktok.com/${parts[0]}`, handle: parts[0], title: document.title, label: "Prospect" };
    }
    return null;
  }

  const host = document.createElement("div");
  host.style.cssText = "position:fixed;left:18px;bottom:18px;z-index:2147483646;";
  const root = host.attachShadow({ mode: "closed" });
  root.innerHTML = `
    <style>
      :host { all: initial; }
      .wrap { font: 600 13px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; display: flex; flex-direction: column; gap: 8px; align-items: flex-start; }
      button { all: unset; cursor: pointer; display: inline-flex; align-items: center; gap: 8px; height: 36px; padding: 0 14px 0 10px;
        border-radius: 999px; background: #17171A; color: #F6F5F2; box-shadow: 0 6px 24px rgba(0,0,0,.28); transition: transform .12s, background .12s; }
      button:hover { background: #FF5A1F; transform: translateY(-1px); }
      button[disabled] { opacity: .6; pointer-events: none; }
      .mark { width: 18px; height: 18px; border-radius: 5px; background: #FF5A1F; display: grid; place-items: center; color: #fff; font-size: 11px; font-weight: 800; }
      button:hover .mark { background: #17171A; }
      .toast { max-width: 320px; padding: 10px 12px; border-radius: 10px; background: #17171A; color: #F6F5F2; font-weight: 500; line-height: 1.4;
        box-shadow: 0 6px 24px rgba(0,0,0,.28); opacity: 0; transform: translateY(6px); transition: opacity .2s, transform .2s; }
      .toast.show { opacity: 1; transform: none; }
      .toast.bad { background: #D02F35; }
    </style>
    <div class="wrap"><div class="toast" role="status"></div><button type="button"><span class="mark">J</span><span class="label"></span></button></div>`;
  const btn = root.querySelector("button"), label = root.querySelector(".label"), toastEl = root.querySelector(".toast");
  let current = null, hideTimer;

  function toast(message, ok) {
    toastEl.textContent = message;
    toastEl.classList.toggle("bad", !ok);
    toastEl.classList.add("show");
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => toastEl.classList.remove("show"), ok ? 3500 : 6000);
  }

  function refresh() {
    current = describe();
    if (!current) { host.remove(); return; }
    label.textContent = current.label;
    if (!host.isConnected) document.documentElement.appendChild(host);
  }

  btn.addEventListener("click", async () => {
    if (!current) return;
    btn.disabled = true;
    try {
      const fresh = describe() || current; // titre à jour après navigation SPA
      const r = await chrome.runtime.sendMessage({ type: "capture", payload: fresh });
      toast(r?.message || "Envoyé", r?.ok);
    } finally { btn.disabled = false; }
  });

  chrome.runtime.onMessage.addListener((msg, _s, reply) => {
    if (msg.type === "toast") toast(msg.message, msg.ok);
    if (msg.type === "describe") reply(describe());
  });

  // Les trois sites sont des SPA : on suit les changements d'URL.
  let last = "";
  setInterval(() => { if (location.href !== last) { last = location.href; setTimeout(refresh, 600); } }, 500);
  refresh();
})();
