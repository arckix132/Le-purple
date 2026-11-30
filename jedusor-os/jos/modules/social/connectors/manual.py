"""Plateformes sans API ouverte (TikTok, Spotify for Artists, X, Facebook...) : import CSV et saisie rapide."""
from __future__ import annotations

from ..constants import PLATFORMS
from .base import Connector


def make(platform: str) -> type[Connector]:
    class Manual(Connector):
        pass

    Manual.platform = platform
    Manual.auto = False
    Manual.label = PLATFORMS.get(platform, PLATFORMS["autre"])["name"]
    Manual.__name__ = f"Manual{platform.title()}Connector"
    return Manual
