"""Réseaux : statistiques de tous les comptes (Instagram, TikTok, YouTube, Spotify...), planning de contenu,
banque d'idées et rapports clients."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from jos import db

from . import metrics, planner, scheduler, service
from .router import router
from .schema import SCHEMA

log = logging.getLogger("jos.social")


def startup() -> None:
    planner.seed_ideas()
    scheduler.start()


def today_cards(today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    cards: list[dict[str, Any]] = []
    for p in planner.today_plans(today):
        who = p["account_label"] or (f"@{p['handle']}" if p["handle"] else "Sans compte")
        cards.append({"value": p["plan_time"] or "—", "title": p["title"] or p["hook"],
                      "subtitle": f"{who} · {p['format_label']}", "badge": p["status_label"],
                      "tone": "good" if p["status"] == "programme" else "warn" if p["status"] in ("idee", "a_tourner") else "",
                      "url": f"/social/planning?jour={today.isoformat()}"})

    accounts = service.list_accounts()
    if accounts:
        snaps = service.snapshots([a["id"] for a in accounts], start=today - timedelta(days=10))
        yesterday, before = today - timedelta(days=1), today - timedelta(days=2)
        delta, total, counted = 0, 0, 0
        for a in accounts:
            pts = metrics.points_from(snaps[a["id"]], "followers")
            y, b = pts.get(yesterday), metrics.value_on(pts, before)
            if y is not None and b is not None:
                delta += y - b
                total += y
                counted += 1
        if counted:
            cards.append({"value": metrics.fr_signed(delta), "title": "Abonnés gagnés hier",
                          "subtitle": f"{counted} compte{'s' if counted > 1 else ''} · {metrics.fr_num(total)} au total",
                          "tone": "good" if delta > 0 else "bad" if delta < 0 else "", "url": "/social"})
        for a in accounts:
            if a["is_demo"] or not a["stale"]:
                continue
            since = a["days_since_data"]
            cards.append({"value": f"{since} j" if since is not None else "—",
                          "title": f"{a['display']} à actualiser",
                          "subtitle": ("Jamais actualisé" if since is None else "Dernier relevé il y a " + str(since) + " jours")
                          + (" · bouton Actualiser" if a["connected"] else " · importe l'export CSV"),
                          "tone": "warn", "url": f"/social/comptes/{a['id']}"})

    s = service.public_settings()
    left = s.get("instagram_token_days_left")
    if s.get("has_instagram_token") and left is not None and left <= 7:
        cards.append({"value": f"{max(left, 0)} j", "title": "Token Instagram bientôt expiré",
                      "subtitle": "Génère un nouveau token dans Réseaux → Connexions", "tone": "bad",
                      "url": "/social/connexions"})

    idea = planner.idea_of_day(today)
    if idea:
        text = idea["text"]
        cards.append({"title": text if len(text) <= 90 else text[:89] + "…",
                      "subtitle": f"Idée du jour · {idea['pillar'] or 'sans pilier'}",
                      "badge": "Hook" if idea["kind"] == "hook" else "Idée", "tone": "accent",
                      "url": f"/social/idees#idee-{idea['id']}"})
    return cards


def search(q: str) -> list[dict[str, Any]]:
    like = f"%{q}%"
    out: list[dict[str, Any]] = []
    for a in db.rows("SELECT id, platform, handle, label, client_of FROM social_accounts "
                     "WHERE handle LIKE ? OR label LIKE ? OR client_of LIKE ? LIMIT 5", (like, like, like)):
        out.append({"title": a["label"] or f"@{a['handle']}", "subtitle": f"Compte {a['platform']}"
                    + (f" · client {a['client_of']}" if a["client_of"] else ""), "url": f"/social/comptes/{a['id']}"})
    for p in db.rows("SELECT p.id, p.caption, p.published_at, p.views, p.account_id, a.label, a.handle FROM social_posts p "
                     "JOIN social_accounts a ON a.id = p.account_id WHERE p.caption LIKE ? "
                     "ORDER BY p.published_at DESC LIMIT 6", (like,)):
        cap = " ".join(p["caption"].split())
        out.append({"title": cap[:80] + ("…" if len(cap) > 80 else ""),
                    "subtitle": f"Post · {p['label'] or '@' + p['handle']} · {(p['published_at'] or '')[:10]}"
                    + (f" · {metrics.fr_compact(p['views'])} vues" if p["views"] else ""),
                    "url": f"/social/comptes/{p['account_id']}#post-{p['id']}"})
    for i in db.rows("SELECT id, kind, text, pillar FROM social_ideas WHERE text LIKE ? OR notes LIKE ? LIMIT 5", (like, like)):
        out.append({"title": i["text"][:80] + ("…" if len(i["text"]) > 80 else ""),
                    "subtitle": f"{'Hook' if i['kind'] == 'hook' else 'Idée'} · {i['pillar']}", "url": f"/social/idees#idee-{i['id']}"})
    for p in db.rows("SELECT id, title, hook, plan_day FROM social_plans WHERE title LIKE ? OR hook LIKE ? OR caption LIKE ? "
                     "LIMIT 4", (like, like, like)):
        out.append({"title": p["title"] or p["hook"], "subtitle": f"Planning · {p['plan_day'] or 'non daté'}",
                    "url": f"/social/planning?jour={p['plan_day']}" if p["plan_day"] else "/social/planning"})
    return out


MODULE = {
    "slug": "social",
    "name": "Réseaux",
    "group": "Contenu",
    "icon": "chart",
    "order": 10,
    "router": router,
    "schema": SCHEMA,
    "today": today_cards,
    "search": search,
    "startup": startup,
}
