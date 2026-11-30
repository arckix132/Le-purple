"""Beat Digger : télécharge, analyse (BPM, tonalité, Camelot) et trie les prods ; sélection quotidienne."""
from __future__ import annotations

from .router import router
from .schema import SCHEMA
from .service import search as _search
from .service import today_cards as _today


def _startup() -> None:
    from . import worker
    worker.start()


def _capture_youtube(payload: dict) -> dict:
    """Extension Chrome : met la vidéo en file de téléchargement + analyse."""
    from . import worker
    url = str(payload.get("url") or "").strip()
    if "youtube.com/" not in url and "youtu.be/" not in url:
        return {"ok": False, "message": "Ce n'est pas une vidéo YouTube."}
    job_id = worker.enqueue_download(url, title=payload.get("title") or None)
    return {"ok": True, "message": "Prod envoyée au Beat Digger : téléchargement et analyse en cours.",
            "url": "/beats?tab=telechargements", "job_id": job_id}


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
    "capture": {"youtube": _capture_youtube},
}
