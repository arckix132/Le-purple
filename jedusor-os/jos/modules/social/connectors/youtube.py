"""YouTube Data API v3 avec une simple clé API (lecture des données publiques de la chaîne).

Coût en quota par actualisation : channels (1) + playlistItems (1 par page de 50) + videos (1 par lot de 50),
soit ~3 unités sur les 10 000 offertes chaque jour.
"""
from __future__ import annotations

import re
from typing import Any

from .base import Connector, ConnectorError, clean_handle, iso_local, to_int

API = "https://www.googleapis.com/youtube/v3"
SERVICE = "YouTube"
MAX_VIDEOS = 100


def parse_duration(value: str | None) -> int | None:
    """ISO 8601 'PT1H2M3S' -> 3723 secondes."""
    if not value:
        return None
    match = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value)
    if not match:
        return None
    d, h, mi, s = (int(x or 0) for x in match.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def is_short(duration_s: int | None, title: str, description: str) -> bool:
    """Les Shorts font jusqu'à 3 min ; sous 60 s c'est presque toujours un Short, au-delà on se fie au #shorts."""
    if duration_s is None:
        return False
    if duration_s <= 60:
        return True
    return duration_s <= 180 and "#short" in f"{title} {description}".lower()


class YouTubeConnector(Connector):
    platform = "youtube"
    auto = True
    label = "YouTube"

    @property
    def key(self) -> str:
        return (self.settings.get("youtube_api_key") or "").strip()

    def configured(self, account: dict | None = None) -> bool:
        return bool(self.key)

    def translate_error(self, status: int, data: Any) -> ConnectorError:
        err = (data or {}).get("error", {}) if isinstance(data, dict) else {}
        reasons = {e.get("reason") for e in err.get("errors", []) if isinstance(e, dict)}
        message = err.get("message", "")
        if reasons & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"}:
            return ConnectorError("quota", "Quota YouTube du jour épuisé. Il se recharge à 9 h (heure de Paris) ; réessaie demain.")
        if "keyInvalid" in reasons or "API key not valid" in message or "API_KEY_INVALID" in str(data):
            return ConnectorError("auth", "Clé API YouTube refusée : vérifie-la dans Connexions (copie complète, sans espace).")
        if "accessNotConfigured" in reasons or "SERVICE_DISABLED" in str(data) or "has not been used" in message:
            return ConnectorError("config", "« YouTube Data API v3 » n'est pas activée sur ton projet Google Cloud : "
                                            "Bibliothèque → YouTube Data API v3 → Activer.")
        if "keyExpired" in reasons or "API_KEY_EXPIRED" in str(data):
            return ConnectorError("auth", "Clé API YouTube expirée : crée une nouvelle clé dans Google Cloud.")
        if status in (401, 403):
            return ConnectorError("auth", f"Accès refusé par YouTube ({message or status}). Vérifie les restrictions de la clé API.")
        if status == 404:
            return ConnectorError("not_found", "Chaîne ou vidéos introuvables sur YouTube.")
        return ConnectorError("api", f"YouTube a renvoyé une erreur {status}{' : ' + message if message else ''}.")

    def _call(self, endpoint: str, **params: Any) -> dict:
        if not self.key:
            raise ConnectorError("config", "Aucune clé API YouTube : ajoute-la dans Réseaux → Connexions.")
        return self.get(f"{API}/{endpoint}", {**params, "key": self.key}, SERVICE)

    def channel(self, account: dict) -> dict:
        if "channel" in self._cache:
            return self._cache["channel"]
        ident = (account.get("external_id") or "").strip() or clean_handle(account.get("handle", ""))
        if not ident:
            raise ConnectorError("config", "Renseigne le @handle ou l'identifiant (UC…) de la chaîne.")
        params: dict[str, Any] = {"part": "statistics,snippet,contentDetails"}
        if re.fullmatch(r"UC[\w-]{22}", ident):
            params["id"] = ident
        else:
            params["forHandle"] = "@" + ident.lstrip("@")
        data = self._call("channels", **params)
        items = data.get("items") or []
        if not items:
            raise ConnectorError("not_found", f"Aucune chaîne YouTube trouvée pour « {ident} ». "
                                              "Vérifie le @handle (visible dans l'URL de la chaîne) ou colle l'ID UC….")
        self._cache["channel"] = items[0]
        return items[0]

    def fetch_snapshot(self, account: dict) -> dict:
        ch = self.channel(account)
        stats = ch.get("statistics", {})
        hidden = stats.get("hiddenSubscriberCount")
        return {
            "external_id": ch.get("id", ""),
            "title": (ch.get("snippet") or {}).get("title", ""),
            "followers": None if hidden else to_int(stats.get("subscriberCount")),
            "total_views": to_int(stats.get("viewCount")),
            "posts_count": to_int(stats.get("videoCount")),
        }

    def fetch_posts(self, account: dict) -> list[dict]:
        ch = self.channel(account)
        uploads = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        if not uploads:
            return []
        ids: list[str] = []
        page_token = None
        while len(ids) < MAX_VIDEOS:
            params: dict[str, Any] = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            try:
                data = self._call("playlistItems", **params)
            except ConnectorError as e:
                if e.code == "not_found":  # chaîne sans vidéo publique
                    return []
                raise
            ids += [it["contentDetails"]["videoId"] for it in data.get("items", []) if it.get("contentDetails")]
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        posts: list[dict] = []
        for i in range(0, len(ids), 50):
            batch = ids[i:i + 50]
            data = self._call("videos", part="snippet,statistics,contentDetails", id=",".join(batch), maxResults=50)
            for v in data.get("items", []):
                sn, st = v.get("snippet", {}), v.get("statistics", {})
                dur = parse_duration((v.get("contentDetails") or {}).get("duration"))
                short = is_short(dur, sn.get("title", ""), sn.get("description", ""))
                thumbs = sn.get("thumbnails") or {}
                thumb = (thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
                posts.append({
                    "external_id": v["id"],
                    "published_at": iso_local(sn.get("publishedAt")),
                    "kind": "short" if short else "video",
                    "caption": sn.get("title", ""),
                    "url": f"https://www.youtube.com/shorts/{v['id']}" if short else f"https://www.youtube.com/watch?v={v['id']}",
                    "thumbnail": thumb,
                    "views": to_int(st.get("viewCount")),
                    "likes": to_int(st.get("likeCount")),
                    "comments": to_int(st.get("commentCount")),
                    "shares": None,
                    "saves": None,
                    "duration_s": dur,
                })
        return posts

    def test(self, handle: str | None = None) -> dict:
        """Vérifie la clé (et la chaîne si fournie)."""
        if handle:
            snap = self.fetch_snapshot({"handle": handle})
            return {"ok": True, "message": f"Clé valide. Chaîne trouvée : {snap['title']} ({snap['followers'] or 0} abonnés)."}
        self._call("videos", part="id", chart="mostPopular", maxResults=1, regionCode="FR")
        return {"ok": True, "message": "Clé API YouTube valide."}
