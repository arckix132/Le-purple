"""Connecteurs de statistiques, un fichier par plateforme.

Interface commune (voir base.Connector) : fetch_snapshot(account) -> dict, fetch_posts(account) -> list[dict].
YouTube et Instagram passent par leur API ; les autres plateformes sont alimentées par import CSV / saisie.
"""
from __future__ import annotations

from typing import Any

from ..constants import PLATFORMS
from .base import Connector, ConnectorError, clean_handle
from .instagram import InstagramConnector
from .manual import make as _manual
from .youtube import YouTubeConnector

REGISTRY: dict[str, type[Connector]] = {
    "youtube": YouTubeConnector,
    "instagram": InstagramConnector,
}
for _p in PLATFORMS:
    REGISTRY.setdefault(_p, _manual(_p))


def get(platform: str, settings: dict[str, Any] | None = None, client=None) -> Connector:
    cls = REGISTRY.get(platform) or REGISTRY["autre"]
    return cls(client=client, settings=settings)


__all__ = ["Connector", "ConnectorError", "REGISTRY", "get", "clean_handle"]
