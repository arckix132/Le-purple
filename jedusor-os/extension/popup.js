const $ = id => document.getElementById(id);
let page = null;

async function init() {
  const { port, history = [] } = await chrome.storage.local.get(["port", "history"]);
  $("port").value = port || "";
  renderHistory(history);

  const health = await chrome.runtime.sendMessage({ type: "health" });
  const st = $("status");
  st.className = `status ${health?.ok ? "on" : "off"}`;
  st.lastElementChild.textContent = health?.ok ? "connecté" : "hors ligne";
  if (!health?.ok) { $("msg").className = "msg bad"; $("msg").textContent = "Lance Jédusor OS (./start.sh) puis rouvre ce panneau."; }

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try { page = await chrome.tabs.sendMessage(tab.id, { type: "describe" }); } catch { page = null; }
  if (page) {
    const what = { youtube: "Vidéo YouTube", instagram: "Profil Instagram", tiktok: "Compte TikTok" }[page.kind];
    $("page-title").textContent = page.handle || page.title || what;
    $("page-sub").textContent = `${what}${page.followers ? ` · ${page.followers.toLocaleString("fr-FR")} abonnés` : ""}`;
    $("go").textContent = page.kind === "youtube" ? "Envoyer au Beat Digger" : "Ajouter aux prospects";
    $("go").disabled = !health?.ok;
  }
}

function renderHistory(items) {
  if (!items.length) return;
  $("history").innerHTML = "";
  for (const it of items.slice(0, 6)) {
    const li = document.createElement("li");
    const span = document.createElement("span"); span.textContent = it.handle || it.title || it.url;
    const small = document.createElement("small"); small.textContent = it.ok ? "ok" : "échec";
    li.append(span, small); $("history").appendChild(li);
  }
}

$("go").addEventListener("click", async () => {
  $("go").disabled = true;
  const r = await chrome.runtime.sendMessage({ type: "capture", payload: page });
  $("msg").className = `msg ${r.ok ? "good" : "bad"}`;
  $("msg").textContent = r.message;
  const { history = [] } = await chrome.storage.local.get("history");
  renderHistory(history);
  $("go").disabled = false;
});

$("port").addEventListener("change", async e => {
  const v = parseInt(e.target.value, 10);
  await chrome.storage.local.set({ port: Number.isFinite(v) ? v : null });
  location.reload();
});

$("open").addEventListener("click", async e => {
  e.preventDefault();
  const { port } = await chrome.storage.local.get("port");
  chrome.tabs.create({ url: `http://127.0.0.1:${port || 7777}/` });
});

init();
