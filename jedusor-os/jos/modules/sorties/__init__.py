"""Sorties : catalogue, plans de sortie, split sheets, licences de beats et kit presse de Jédusor."""
from __future__ import annotations

import logging

from .router import router
from .schema import SCHEMA

log = logging.getLogger("jos.sorties")


def _startup() -> None:
    from .seed import seed
    seed()


def _today():
    from .service import today_cards
    return today_cards()


def _search(q: str):
    from .service import search
    return search(q)


MODULE = {
    "slug": "sorties",
    "name": "Sorties",
    "group": "Musique",
    "icon": "rocket",
    "order": 20,
    "router": router,
    "schema": SCHEMA,
    "today": _today,
    "search": _search,
    "startup": _startup,
}
