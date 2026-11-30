"""Découverte des modules.

Chaque sous-dossier de `jos/modules/` qui expose une variable `MODULE` dans son `__init__.py`
est branché automatiquement. Contrat :

    MODULE = {
        "slug": "beats",                 # préfixe d'URL : /beats (pages) et /api/beats (JSON)
        "name": "Beat Digger",           # nom dans la barre latérale
        "group": "Musique",              # Musique | Business | Contenu | Outils
        "icon": "disc",                  # clé de jos/icons.py
        "order": 10,                     # tri dans le groupe
        "router": router,                # fastapi.APIRouter
        "schema": SCHEMA,                # SQL (CREATE TABLE IF NOT EXISTS ...), optionnel
        "today": fn() -> list[dict],     # cartes de l'accueil, optionnel
        "search": fn(q) -> list[dict],   # palette ⌘K : {"title","subtitle","url"}, optionnel
        "startup": fn() -> None,         # au démarrage (planificateur...), optionnel
        "capture": {"youtube": fn(payload) -> {"ok", "message", "url"}},  # extension Chrome, optionnel
    }
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from pathlib import Path
from typing import Any

log = logging.getLogger("jos")
GROUP_ORDER = ["Musique", "Contenu", "Business", "Outils"]


def discover() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for info in pkgutil.iter_modules([str(Path(__file__).parent)]):
        if not info.ispkg or info.name.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"{__name__}.{info.name}")
        except Exception:  # un module cassé ne doit pas empêcher les autres de tourner
            log.exception("Module %s ignoré : erreur à l'import", info.name)
            continue
        meta = getattr(mod, "MODULE", None)
        if isinstance(meta, dict) and meta.get("router") is not None:
            meta = {**meta, "path": Path(mod.__file__).parent}
            found.append(meta)
    found.sort(key=lambda m: (GROUP_ORDER.index(m.get("group", "Outils")) if m.get("group") in GROUP_ORDER else 99,
                              m.get("order", 50), m["name"]))
    return found
