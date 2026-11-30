"""Instagram Graph API (compte pro ou créateur).

Deux types de tokens sont acceptés :
- token Facebook (« EAA… ») : compte Instagram relié à une Page Facebook, API sur graph.facebook.com ;
- token Instagram (« IG… ») : « API Instagram avec connexion Instagram », API sur graph.instagram.com.
L'identifiant du compte Instagram est retrouvé tout seul à partir du @handle (ou saisi à la main).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .base import Connector, ConnectorError, clean_handle, iso_local, to_int

DEFAULT_VERSION = "v23.0"
SERVICE = "Instagram"
MAX_MEDIA = 100
INSIGHTS_FOR = 30  # insights demandés pour les N médias les plus récents (1 appel par média)
MEDIA_FIELDS = ("id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count,"
                "thumbnail_url,media_url")
METRIC_SETS = {
    "reel": ["views,reach,saved,shares,ig_reels_avg_watch_time", "views,reach,saved,shares", "reach,saved,shares", "reach"],
    "story": ["views,reach,shares", "reach"],
    "default": ["views,reach,saved,shares", "reach,saved,shares", "reach,saved", "reach"],
}


def media_kind(media_type: str | None, product: str | None) -> str:
    product = (product or "").upper()
    media_type = (media_type or "").upper()
    if product == "REELS":
        return "reel"
    if product == "STORY":
        return "story"
    if media_type == "CAROUSEL_ALBUM":
        return "carrousel"
    if media_type == "VIDEO":
        return "reel"
    return "photo"


def is_instagram_login_token(token: str) -> bool:
    return token.strip().startswith("IG")


class InstagramConnector(Connector):
    platform = "instagram"
    auto = True
    label = "Instagram"

    def token_for(self, account: dict | None = None) -> str:
        return ((account or {}).get("token") or self.settings.get("instagram_token") or "").strip()

    def configured(self, account: dict | None = None) -> bool:
        return bool(self.token_for(account))

    def base(self, token: str) -> str:
        version = (self.settings.get("graph_version") or DEFAULT_VERSION).strip()
        host = "https://graph.instagram.com" if is_instagram_login_token(token) else "https://graph.facebook.com"
        return f"{host}/{version}"

    def translate_error(self, status: int, data: Any) -> ConnectorError:
        err = (data or {}).get("error", {}) if isinstance(data, dict) else {}
        code, sub = err.get("code"), err.get("error_subcode")
        message = err.get("error_user_msg") or err.get("message") or ""
        if code == 190:
            if sub == 463:
                return ConnectorError("auth", "Token Instagram expiré. Génère un nouveau token longue durée dans Réseaux → Connexions.")
            if sub == 460:
                return ConnectorError("auth", "Token Instagram invalidé (mot de passe Facebook changé). Génère un nouveau token.")
            return ConnectorError("auth", "Token Instagram invalide ou expiré. Génère un nouveau token dans Réseaux → Connexions.")
        if code in (4, 17, 32, 613) or sub == 2207051:
            return ConnectorError("quota", "Limite d'appels Meta atteinte. Les compteurs se libèrent en général en moins d'une heure.")
        if code == 10 or (isinstance(code, int) and 200 <= code <= 299):
            return ConnectorError("permission", "Permission manquante sur le token : il faut instagram_basic, "
                                                "instagram_manage_insights, pages_show_list et pages_read_engagement.")
        if code == 100 and ("does not exist" in message or "Unsupported get request" in message):
            return ConnectorError("not_found", "Compte ou média Instagram introuvable avec ce token. "
                                               "Vérifie l'identifiant du compte ou régénère le token.")
        if status in (401, 403):
            return ConnectorError("auth", f"Accès refusé par Instagram : {message or status}.")
        return ConnectorError("api", f"Instagram a renvoyé une erreur{' (' + str(code) + ')' if code else ''}"
                                     f"{' : ' + message if message else ''}.")

    def _call(self, path: str, token: str, **params: Any) -> dict:
        if not token:
            raise ConnectorError("config", "Aucun token Instagram : ajoute-le dans Réseaux → Connexions, "
                                           "ou importe tes stats en CSV.")
        url = path if path.startswith("http") else f"{self.base(token)}/{path.lstrip('/')}"
        if path.startswith("http"):
            return self.get(url, {}, SERVICE)
        return self.get(url, {**params, "access_token": token}, SERVICE)

    # ---- découverte ----
    def discover(self, token: str | None = None) -> list[dict]:
        """Comptes Instagram pro accessibles avec ce token : [{id, username, followers, page}]."""
        token = token or self.token_for()
        if is_instagram_login_token(token):
            me = self._call("me", token, fields="user_id,username,followers_count")
            return [{"id": me.get("user_id") or me.get("id"), "username": me.get("username", ""),
                     "followers": to_int(me.get("followers_count")), "page": ""}]
        data = self._call("me/accounts", token,
                          fields="name,instagram_business_account{id,username,followers_count}", limit=100)
        found = []
        for page in data.get("data", []):
            ig = page.get("instagram_business_account")
            if ig:
                found.append({"id": ig.get("id"), "username": ig.get("username", ""),
                              "followers": to_int(ig.get("followers_count")), "page": page.get("name", "")})
        return found

    def user_id(self, account: dict) -> str:
        if "uid" in self._cache:
            return self._cache["uid"]
        token = self.token_for(account)
        uid = (account.get("external_id") or "").strip()
        if not uid:
            handle = clean_handle(account.get("handle", "")).lower()
            candidates = self.discover(token)
            match = [c for c in candidates if c["username"].lower() == handle]
            if match:
                uid = match[0]["id"]
            elif len(candidates) == 1 and is_instagram_login_token(token):
                uid = candidates[0]["id"]
            else:
                names = ", ".join("@" + c["username"] for c in candidates) or "aucun"
                raise ConnectorError("not_found", f"@{handle} n'est pas accessible avec ce token (comptes trouvés : {names}). "
                                                  "Le compte doit être en mode Pro et relié à une Page Facebook que tu gères.")
        self._cache["uid"] = uid
        return uid

    def _node(self, account: dict) -> str:
        """Chemin du compte : « me » avec un token Instagram (un token = un compte), sinon l'ID du compte pro."""
        token = self.token_for(account)
        if is_instagram_login_token(token):
            self._cache.setdefault("uid", "me")
            return "me"
        return self.user_id(account)

    # ---- interface commune ----
    def fetch_snapshot(self, account: dict) -> dict:
        token = self.token_for(account)
        node = self._node(account)
        fields = "id,username,followers_count,follows_count,media_count"
        if is_instagram_login_token(token):
            fields += ",user_id"
        data = self._call(node, token, fields=fields)
        return {
            "external_id": str(data.get("user_id") or data.get("id") or ""),
            "title": data.get("username", ""),
            "followers": to_int(data.get("followers_count")),
            "total_views": None,
            "posts_count": to_int(data.get("media_count")),
        }

    def fetch_posts(self, account: dict) -> list[dict]:
        token = self.token_for(account)
        node = self._node(account)
        media: list[dict] = []
        data = self._call(f"{node}/media", token, fields=MEDIA_FIELDS, limit=50)
        while True:
            media += data.get("data", [])
            nxt = (data.get("paging") or {}).get("next")
            if not nxt or len(media) >= MAX_MEDIA:
                break
            data = self._call(nxt, token)
        posts = []
        for i, md in enumerate(media[:MAX_MEDIA]):
            kind = media_kind(md.get("media_type"), md.get("media_product_type"))
            post = {
                "external_id": str(md["id"]),
                "published_at": iso_local(md.get("timestamp")),
                "kind": kind,
                "caption": md.get("caption") or "",
                "url": md.get("permalink") or "",
                "thumbnail": md.get("thumbnail_url") or (md.get("media_url") if md.get("media_type") == "IMAGE" else "") or "",
                "views": None,
                "likes": to_int(md.get("like_count")),
                "comments": to_int(md.get("comments_count")),
                "shares": None,
                "saves": None,
                "reach": None,
            }
            if i < INSIGHTS_FOR:
                post.update(self.media_insights(str(md["id"]), kind, token))
            posts.append(post)
        return posts

    def media_insights(self, media_id: str, kind: str, token: str) -> dict:
        """Insights d'un média ; certaines métriques n'existent pas pour tous les formats : on dégrade."""
        for metrics in METRIC_SETS.get(kind, METRIC_SETS["default"]):
            try:
                data = self._call(f"{media_id}/insights", token, metric=metrics)
            except ConnectorError as e:
                if e.code in ("auth", "quota"):
                    raise
                continue
            values: dict[str, Any] = {}
            for item in data.get("data", []):
                if item.get("values"):
                    values[item["name"]] = item["values"][0].get("value")
                elif "total_value" in item:
                    values[item["name"]] = (item["total_value"] or {}).get("value")
            out: dict[str, Any] = {}
            if values.get("views") is not None:
                out["views"] = to_int(values["views"])
            if values.get("reach") is not None:
                out["reach"] = to_int(values["reach"])
            if values.get("saved") is not None:
                out["saves"] = to_int(values["saved"])
            if values.get("shares") is not None:
                out["shares"] = to_int(values["shares"])
            if values.get("ig_reels_avg_watch_time") is not None:
                out["avg_watch_s"] = round(float(values["ig_reels_avg_watch_time"]) / 1000, 1)
            return out
        return {}

    # ---- tokens ----
    def exchange(self, short_token: str, app_id: str = "", app_secret: str = "") -> dict:
        """Échange un token court (1 h) contre un token longue durée (60 jours)."""
        short_token = short_token.strip()
        if not app_secret:
            raise ConnectorError("config", "Renseigne la clé secrète de l'app Meta (Paramètres de l'app → Général).")
        if is_instagram_login_token(short_token):
            data = self.get("https://graph.instagram.com/access_token",
                            {"grant_type": "ig_exchange_token", "client_secret": app_secret, "access_token": short_token}, SERVICE)
        else:
            if not app_id:
                raise ConnectorError("config", "Renseigne l'ID de l'app Meta (Paramètres de l'app → Général).")
            data = self.get(f"{self.base(short_token)}/oauth/access_token",
                            {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
                             "fb_exchange_token": short_token}, SERVICE)
        return self._token_result(data)

    def refresh(self, token: str) -> dict:
        """Prolonge un token Instagram (« IG… ») de 60 jours. Les tokens Facebook ne se prolongent pas ainsi."""
        if not is_instagram_login_token(token):
            raise ConnectorError("config", "Seuls les tokens Instagram (IG…) se prolongent automatiquement ; "
                                           "pour un token Facebook, refais l'échange.")
        data = self.get("https://graph.instagram.com/refresh_access_token",
                        {"grant_type": "ig_refresh_token", "access_token": token}, SERVICE)
        return self._token_result(data)

    @staticmethod
    def _token_result(data: dict) -> dict:
        token = data.get("access_token")
        if not token:
            raise ConnectorError("api", "Meta n'a pas renvoyé de token.")
        expires_in = to_int(data.get("expires_in")) or 60 * 86400
        return {"token": token, "expires_at": (datetime.now() + timedelta(seconds=expires_in)).isoformat(timespec="seconds")}

    def test(self, token: str | None = None) -> dict:
        found = self.discover(token)
        if not found:
            return {"ok": False, "accounts": [], "message": "Token valide, mais aucun compte Instagram pro relié à une Page Facebook."}
        names = ", ".join(f"@{c['username']}" for c in found)
        return {"ok": True, "accounts": found, "message": f"Token valide. Comptes trouvés : {names}."}
