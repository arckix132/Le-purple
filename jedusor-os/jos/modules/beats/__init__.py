"""Beat Digger : télécharge, analyse (BPM, tonalité, Camelot) et trie les prods ; sélection quotidienne."""
from __future__ import annotations

from .router import router
from .schema import SCHEMA
from .service import search as _search
from .service import today_cards as _today


def _startup() -> None:
    from . import worker
    worker.start()


MODULE = {
    "slug": "beats",
    "name": "Beat Digger",
    "group": "Musique",
    "icon": "disc",
    "order": 10,
    "router": router,
    "schema": SCHEMA,
    "today": _today,
    "search": _search,
    "startup": _startup,
}
