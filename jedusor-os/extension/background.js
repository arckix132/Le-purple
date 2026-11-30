/* Service worker : seul endroit qui parle au serveur local (évite les blocages CORS des pages). */
const DEFAULT_PORT = 7777;

async function base() {
  const { port } = await chrome.storage.local.get("port");
  return `http://127.0.0.1:${port || DEFAULT_PORT}`;
}

async function call(path, options = {}) {
  const res = await fetch(`${await base()}${path}`, {
    ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Erreur ${res.status}`);
  return data;
}

async function capture(payload) {
  try {
    const data = await call("/api/capture", { method: "POST", body: JSON.stringify(payload) });
    const msg = data.results.map(r => r.message || `${r.module} : ajouté`).join(" · ");
    await remember({ ...payload, ok: data.ok, message: msg, at: Date.now() });
    return { ok: data.ok, message: msg, results: data.results };
  } catch (e) {
    const offline = e instanceof TypeError;
    const message = offline ? "Jédusor OS n'est pas lancé sur ce Mac." : e.message;
    return { ok: false, message };
  }
}

async function remember(item) {
  const { history = [] } = await chrome.storage.local.get("history");
  history.unshift(item);
  await chrome.storage.local.set({ history: history.slice(0, 20) });
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.type === "capture") capture(msg.payload).then(reply);
  if (msg.type === "health") call("/api/health").then(d => reply({ ok: true, ...d }), () => reply({ ok: false }));
  if (msg.type === "kinds") call("/api/capture/kinds").then(reply, () => reply([]));
  return true; // réponse asynchrone
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "jos-yt", title: "Envoyer au Beat Digger", contexts: ["link"],
    targetUrlPatterns: ["https://www.youtube.com/watch*", "https://youtu.be/*", "https://www.youtube.com/shorts/*"] });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "jos-yt") return;
  const r = await capture({ kind: "youtube", url: info.linkUrl, title: "" });
  if (tab?.id) chrome.tabs.sendMessage(tab.id, { type: "toast", ...r }).catch(() => {});
});
