"""Actualisation automatique une fois par jour (thread lancé au démarrage, coupé si JOS_SCHEDULER=0)."""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime

from . import service

log = logging.getLogger("jos.social")

CHECK_EVERY = 30 * 60   # secondes entre deux vérifications
FIRST_DELAY = 90        # laisse l'app démarrer avant la première passe
EARLIEST_HOUR = 6       # pas d'appel API avant 6 h du matin

_thread: threading.Thread | None = None
_stop = threading.Event()


def enabled() -> bool:
    return os.environ.get("JOS_SCHEDULER", "1") != "0"


def run_if_due(now: datetime | None = None) -> bool:
    """Lance l'actualisation de tous les comptes branchés si elle n'a pas encore eu lieu aujourd'hui."""
    now = now or datetime.now()
    today = now.date().isoformat()
    if now.hour < EARLIEST_HOUR or service.meta_get("auto_sync_day") == today:
        return False
    service.meta_set("auto_sync_day", today)  # posé avant : une API en panne ne déclenche pas une boucle d'appels
    try:
        service.maybe_refresh_instagram_token()
    except Exception:
        log.exception("Prolongation du token Instagram en échec")
    results = service.sync_all(trigger="auto")
    ok = sum(1 for r in results if r.get("ok"))
    service.meta_set("auto_sync_at", now.isoformat(timespec="seconds"))
    service.meta_set("auto_sync_summary", f"{ok}/{len(results)} comptes actualisés")
    log.info("Réseaux : actualisation automatique, %s/%s comptes", ok, len(results))
    return True


def _loop() -> None:
    if _stop.wait(FIRST_DELAY):
        return
    while not _stop.is_set():
        try:
            run_if_due()
        except Exception:
            log.exception("Actualisation automatique des réseaux en échec")
        _stop.wait(CHECK_EVERY)


def start() -> bool:
    global _thread
    if not enabled():
        return False
    if _thread and _thread.is_alive():
        return True
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="social-scheduler", daemon=True)
    _thread.start()
    return True


def stop() -> None:
    _stop.set()


def status() -> dict:
    return {
        "enabled": enabled(),
        "running": bool(_thread and _thread.is_alive()),
        "last_day": service.meta_get("auto_sync_day"),
        "last_at": service.meta_get("auto_sync_at"),
        "summary": service.meta_get("auto_sync_summary"),
    }
