"""Carnet : atelier d'écriture (textes, rimes, syllabes, métronome, banque d'idées)."""
from __future__ import annotations

import logging
import threading

from . import service
from .router import router

log = logging.getLogger("jos.carnet")


def _startup() -> None:
    service.fts_available()
    try:
        service.seed()
    except Exception:
        log.exception("Seed du carnet en échec")

    def warm() -> None:  # construit l'index de rimes en arrière-plan (≈ 1 s)
        try:
            from .rhymes import index
            index()
        except Exception:
            log.exception("Index de rimes indisponible")

    threading.Thread(target=warm, name="carnet-rimes", daemon=True).start()


MODULE = {
    "slug": "carnet",
    "name": "Carnet",
    "group": "Musique",
    "icon": "pen",
    "order": 30,
    "router": router,
    "schema": service.SCHEMA,
    "today": service.today,
    "search": service.search,
    "startup": _startup,
}
