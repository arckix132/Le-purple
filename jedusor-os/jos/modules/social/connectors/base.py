"""Socle commun des connecteurs : erreurs lisibles, client HTTP remplaçable (tests), normalisation."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

TIMEOUT = httpx.Timeout(15.0, connect=8.0)
USER_AGENT = "JedusorOS-Reseaux/1.0"


class ConnectorError(Exception):
    """Erreur affichable telle quelle à l'utilisateur.

    code : config (réglage manquant), auth (clé/token refusé ou expiré), quota (limite atteinte),
           not_found (compte introuvable), permission, network, api (autre erreur de l'API), manual.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# Remplaçable par les tests : connectors.base.client_factory = lambda: httpx.Client(transport=MockTransport(...))
client_factory: Callable[[], httpx.Client] = lambda: httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT},
                                                                   follow_redirects=True)


def make_client() -> httpx.Client:
    return client_factory()


class Connector:
    """Interface commune : fetch_snapshot(account) -> dict, fetch_posts(account) -> list[dict].

    Snapshot : {followers, total_views, posts_count, reach?, external_id?}
    Post : {external_id, published_at (ISO local), kind, caption, url, thumbnail, views, likes, comments,
            shares, saves, reach, duration_s, avg_watch_s, retention_pct}
    """

    platform = ""
    auto = False
    label = ""

    def __init__(self, client: httpx.Client | None = None, settings: dict[str, Any] | None = None):
        self._client = client
        self.settings = settings if settings is not None else {}
        self._cache: dict[str, Any] = {}

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = make_client()
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def configured(self, account: dict | None = None) -> bool:
        return False

    def fetch_snapshot(self, account: dict) -> dict:
        raise ConnectorError("manual", f"{self.label or 'Cette plateforme'} n'a pas d'API branchée : importe un CSV ou saisis les chiffres.")

    def fetch_posts(self, account: dict) -> list[dict]:
        raise ConnectorError("manual", f"{self.label or 'Cette plateforme'} n'a pas d'API branchée : importe un CSV ou saisis les chiffres.")

    # ---- HTTP ----
    def get(self, url: str, params: dict[str, Any], service: str) -> Any:
        try:
            res = self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            raise ConnectorError("network", f"{service} ne répond pas (délai dépassé). Réessaie dans un moment.") from e
        except httpx.HTTPError as e:
            raise ConnectorError("network", f"Connexion impossible à {service} : vérifie ta connexion internet.") from e
        try:
            data = res.json()
        except ValueError:
            data = None
        if res.status_code >= 400 or (isinstance(data, dict) and "error" in data):
            raise self.translate_error(res.status_code, data)
        return data

    def translate_error(self, status: int, data: Any) -> ConnectorError:
        return ConnectorError("api", f"Erreur {status} renvoyée par l'API.")


def clean_handle(handle: str) -> str:
    """'https://www.instagram.com/lois.build/' -> 'lois.build' ; '@Jedusor' -> 'Jedusor'."""
    h = (handle or "").strip()
    h = re.sub(r"^https?://(www\.|m\.)?[^/]+/", "", h)
    h = h.split("?")[0].strip("/")
    if h.startswith("@"):
        h = h[1:]
    if "/" in h:  # youtube.com/channel/UC..., youtube.com/@x/videos, tiktok.com/@x
        parts = [p for p in h.split("/") if p]
        if parts[0] in ("channel", "c", "user") and len(parts) > 1:
            return parts[1]
        h = parts[0].lstrip("@")
    return h


def iso_local(value: str | None) -> str | None:
    """Horodatage API (UTC, '2026-11-03T17:00:05Z' ou '+0000') -> heure locale 'YYYY-MM-DDTHH:MM:SS'."""
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    if re.search(r"[+-]\d{4}$", text):
        text = text[:-2] + ":" + text[-2:]
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return value[:19]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().replace(tzinfo=None).isoformat(timespec="seconds")


def to_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None
