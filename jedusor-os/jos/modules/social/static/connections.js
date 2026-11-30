/* Réseaux — réglages des connexions (clé YouTube, token Instagram). */
import "./common.js";
const { $, $$, api, toast, busy, html } = window.OS;

const result = (platform, ok, message, extra = "") => {
  $(`[data-test-result="${platform}"]`).innerHTML = html`<div class="callout ${ok ? "" : "bad"}"><div>${message}${OS.raw(extra)}</div></div>`;
};

$("[data-settings-form]").addEventListener("submit", async e => {
  e.preventDefault();
  const key = e.target.youtube_api_key.value.trim();
  if (!key) return toast("Colle la clé API d'abord", "bad");
  await api("/api/social/settings", { method: "PUT", body: { youtube_api_key: key } });
  toast("Clé YouTube enregistrée", "good"); setTimeout(() => location.reload(), 400);
});

$$("[data-test]").forEach(btn => btn.addEventListener("click", () => busy(btn, async () => {
  const platform = btn.dataset.test;
  const body = platform === "youtube" ? { handle: $("[data-yt-handle]").value.trim() || null } : { token: $("[data-exchange-form]").short_token.value.trim() || null };
  try {
    const r = await api(`/api/social/settings/test/${platform}`, { method: "POST", body, quiet: true });
    const list = r.accounts?.length ? `<ul class="ig-found">${r.accounts.map(a => html`<li>@${a.username} — ${OS.num(a.followers || 0)} abonnés${a.page ? ` · Page ${a.page}` : ""}</li>`).join("")}</ul>` : "";
    result(platform, r.ok, r.message, list);
  } catch (err) { result(platform, false, err.message); }
})));

const ex = $("[data-exchange-form]");
ex.addEventListener("submit", e => {
  e.preventDefault();
  busy($("[data-exchange]"), async () => {
    const body = { short_token: ex.short_token.value.trim(), app_id: ex.app_id.value.trim() || null, app_secret: ex.app_secret.value.trim() || null };
    if (!body.short_token) return toast("Colle le token généré dans l'Explorateur", "bad");
    try { const r = await api("/api/social/instagram/exchange", { method: "POST", body, quiet: true }); result("instagram", true, r.message); setTimeout(() => location.reload(), 1500); }
    catch (err) { result("instagram", false, err.message); }
  });
});
$("[data-save-token]").addEventListener("click", async () => {
  const token = ex.short_token.value.trim();
  if (!token) return toast("Colle le token d'abord", "bad");
  await api("/api/social/settings", { method: "PUT", body: { instagram_token: token, instagram_app_id: ex.app_id.value.trim() || undefined } });
  toast("Token enregistré", "good"); setTimeout(() => location.reload(), 400);
});
$$("[data-clear]").forEach(b => b.addEventListener("click", async () => {
  if (!confirm("Retirer cette clé ? Les actualisations automatiques s'arrêteront pour cette plateforme.")) return;
  await api("/api/social/settings", { method: "PUT", body: { [b.dataset.clear]: "" } });
  location.reload();
}));
