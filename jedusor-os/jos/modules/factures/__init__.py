"""Module Factures : devis, factures, avoirs, Factur-X, tableau de bord URSSAF."""
from __future__ import annotations

from datetime import date
from typing import Any

from .money import fmt_eur
from .router import router
from .schema import SCHEMA


def _today() -> list[dict[str, Any]]:
    from . import service, urssaf
    from . import settings as st
    cards: list[dict[str, Any]] = []
    overdue = service.overdue_invoices()
    if overdue:
        total = sum(d["remaining_cents"] for d in overdue)
        cards.append({"value": str(len(overdue)), "tone": "bad",
                      "title": f"{'Facture' if len(overdue) == 1 else 'Factures'} en retard",
                      "subtitle": f"{fmt_eur(total)} à encaisser", "url": "/factures?status=en_retard"})
    quotes = service.pending_quotes()
    if quotes:
        cards.append({"value": str(len(quotes)), "tone": "warn", "title": "Devis en attente de réponse",
                      "subtitle": fmt_eur(sum(d["total_ttc_cents"] for d in quotes)),
                      "url": "/factures?type=devis&status=emis,envoye"})
    t = date.today()
    prev = (t.year - 1, 12) if t.month == 1 else (t.year, t.month - 1)
    cur, last = urssaf.month_ca(t.year, t.month), urssaf.month_ca(*prev)
    if cur or last:
        cards.append({"value": fmt_eur(cur).replace(",00", ""), "tone": "good" if cur >= last else "",
                      "title": "CA encaissé ce mois", "subtitle": f"{fmt_eur(last)} le mois dernier",
                      "url": "/factures/urssaf"})
    has_docs = service.list_documents(type="facture")
    if has_docs or cur or last:
        nxt = urssaf.next_declaration(t, st.load().get("declaration_frequency") or "trimestrielle")
        cards.append({"title": f"Déclaration URSSAF {nxt['label']}",
                      "subtitle": f"avant le {nxt['deadline'].strftime('%d/%m/%Y')}",
                      "badge": "aujourd'hui" if nxt["days_left"] == 0 else f"J-{nxt['days_left']}",
                      "tone": "warn" if nxt["days_left"] <= 7 and not nxt["open"] else "",
                      "url": "/factures/urssaf"})
    return cards


def _search(q: str) -> list[dict[str, Any]]:
    from . import service
    return service.search(q)


def _startup() -> None:
    from . import service
    service.seed_catalog()


MODULE = {
    "slug": "factures",
    "name": "Factures",
    "group": "Business",
    "icon": "invoice",
    "order": 10,
    "router": router,
    "schema": SCHEMA,
    "today": _today,
    "search": _search,
    "startup": _startup,
}
