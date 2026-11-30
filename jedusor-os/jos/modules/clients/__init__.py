"""Clients : CRM de prospection (pipeline, relances, modèles de DM) et production des livrables
Vitrine Insta Premium (audit, radar, PDF imprimable, version message)."""
from __future__ import annotations

from datetime import date
from typing import Any

from . import seed, service
from .router import router


def today_cards() -> list[dict[str, Any]]:
    """Cartes de l'accueil : actions en retard / du jour, relances suggérées, livrables à rendre, places bêta."""
    ag = service.agenda()
    cards: list[dict[str, Any]] = []
    for c in ag["overdue"]:
        late = (date.today() - service.to_date(c["next_action_date"])).days
        cards.append({"title": c["next_action"] or "Action prévue", "subtitle": f"{c['name']} · {c['stage_label']}",
                      "url": f"/clients/{c['id']}", "value": f"J+{late}", "tone": "bad", "badge": "En retard"})
    for c in ag["today"]:
        cards.append({"title": c["next_action"] or "Action prévue", "subtitle": f"{c['name']} · {c['stage_label']}",
                      "url": f"/clients/{c['id']}", "value": "Auj.", "tone": "accent"})
    for c in ag["followups"]:
        fu = c["followup"]
        if fu["type"] == "relance":
            cards.append({"title": f"Relance {fu['number']} : {c['name']}",
                          "subtitle": f"Sans réponse depuis {fu['days']} jours", "url": f"/clients/{c['id']}",
                          "value": f"{fu['days']} j", "tone": "warn", "badge": "Relance"})
        else:
            cards.append({"title": f"Clore {c['name']}", "subtitle": fu["label"], "url": f"/clients/{c['id']}",
                          "value": f"{fu['number']}/2", "tone": "warn"})
    for c in ag["deliveries"]:
        left = c["deadline_left"]
        tone = "bad" if left < 0 else "warn" if left <= 1 else ""
        value = f"{left} j" if left >= 0 else f"{-left} j"
        cards.append({"title": f"Livrer la Vitrine de {c['name']}",
                      "subtitle": f"Échéance {service.day_fr(service.to_date(c['deadline']))} (5 jours ouvrés)",
                      "url": f"/clients/{c['id']}/audit", "value": value, "tone": tone,
                      "badge": "En retard" if left < 0 else "Livrable"})
    cards = cards[:9]
    left = service.beta_remaining()
    cards.append({"title": "Places bêta restantes", "subtitle": "Vitrine Insta Premium à 149 €, prix de lancement",
                  "url": "/clients/stats", "value": f"{left}/{service.BETA_SLOTS}",
                  "tone": "accent" if left else "good"})
    return cards


def search(q: str) -> list[dict[str, Any]]:
    out = []
    for c in service.list_contacts(q=q)[:8]:
        sub = " · ".join(x for x in (c["handle"], c["stage_label"], c["niche"]) if x)
        out.append({"title": c["name"], "subtitle": sub, "url": f"/clients/{c['id']}"})
    return out


def startup() -> None:
    seed.seed_initial()


def capture_instagram(payload: dict[str, Any]) -> dict[str, Any]:
    return service.capture("instagram", payload)


def capture_tiktok(payload: dict[str, Any]) -> dict[str, Any]:
    return service.capture("tiktok", payload)


MODULE = {
    "slug": "clients",
    "name": "Clients",
    "group": "Business",
    "icon": "users",
    "order": 20,
    "router": router,
    "schema": service.SCHEMA,
    "today": today_cards,
    "search": search,
    "startup": startup,
    "capture": {"instagram": capture_instagram, "tiktok": capture_tiktok},
}
