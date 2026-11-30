"""Dépenses : abonnements récurrents et dépenses ponctuelles, perso et pro."""
from .router import router
from .service import SCHEMA, search, seed, today_cards

MODULE = {
    "slug": "depenses",
    "name": "Dépenses",
    "group": "Business",
    "icon": "euro",
    "order": 30,
    "router": router,
    "schema": SCHEMA,
    "today": today_cards,
    "search": search,
    "startup": seed,
}
