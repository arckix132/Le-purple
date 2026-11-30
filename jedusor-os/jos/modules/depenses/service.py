"""Logique des abonnements et dépenses. Montants stockés en centimes (entiers)."""
from __future__ import annotations

import calendar
import csv
import io
from datetime import date, timedelta
from typing import Any

from jos import config, db

SCHEMA = """
CREATE TABLE IF NOT EXISTS dep_subscriptions (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    amount_cents INTEGER NOT NULL DEFAULT 0,
    period TEXT NOT NULL DEFAULT 'month',         -- week | month | quarter | year
    next_renewal TEXT,                            -- AAAA-MM-JJ
    category TEXT NOT NULL DEFAULT 'Autre',
    scope TEXT NOT NULL DEFAULT 'pro',            -- pro | perso
    payment TEXT DEFAULT '',
    manage_url TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS dep_expenses (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    label TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    category TEXT NOT NULL DEFAULT 'Autre',
    scope TEXT NOT NULL DEFAULT 'pro',
    subscription_id INTEGER REFERENCES dep_subscriptions(id) ON DELETE SET NULL,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS dep_expenses_day ON dep_expenses(day);
"""

PERIODS = {"week": "semaine", "month": "mois", "quarter": "trimestre", "year": "an"}
MONTHLY_FACTOR = {"week": 52 / 12, "month": 1, "quarter": 1 / 3, "year": 1 / 12}
CATEGORIES = ["IA & logiciels", "Hébergement & domaines", "Musique & studio", "Matériel", "Stockage",
              "Pub & promo", "Formation", "Transport", "Banque & assurance", "Autre"]


def to_cents(value: Any) -> int:
    """'21,60' / 21.6 / '21.60 €' -> 2160. Lève ValueError si illisible."""
    if value is None or value == "":
        return 0
    if isinstance(value, int):
        return value * 100
    text = str(value).replace("€", "").replace(" ", "").replace(" ", "").replace(" ", "").replace(",", ".")
    return int(round(float(text) * 100))


def add_period(day: date, period: str) -> date:
    if period == "week":
        return day + timedelta(days=7)
    months = {"month": 1, "quarter": 3, "year": 12}.get(period, 1)
    m = day.month - 1 + months
    year, month = day.year + m // 12, m % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def roll_forward(next_renewal: str | None, period: str, today: date | None = None) -> str | None:
    """Avance la date de renouvellement tant qu'elle est passée (renouvellement automatique)."""
    if not next_renewal:
        return None
    today = today or date.today()
    d = date.fromisoformat(next_renewal)
    while d < today:
        d = add_period(d, period)
    return d.isoformat()


def monthly_cents(sub: dict[str, Any]) -> int:
    return round(sub["amount_cents"] * MONTHLY_FACTOR.get(sub["period"], 1))


def list_subscriptions(include_inactive: bool = True) -> list[dict[str, Any]]:
    subs = db.rows("SELECT * FROM dep_subscriptions" + ("" if include_inactive else " WHERE active = 1")
                   + " ORDER BY active DESC, next_renewal IS NULL, next_renewal, name")
    today = date.today()
    for s in subs:
        rolled = roll_forward(s["next_renewal"], s["period"], today)
        if rolled != s["next_renewal"]:
            db.execute("UPDATE dep_subscriptions SET next_renewal = ? WHERE id = ?", (rolled, s["id"]))
            s["next_renewal"] = rolled
        s["monthly_cents"] = monthly_cents(s)
        s["days_left"] = (date.fromisoformat(s["next_renewal"]) - today).days if s["next_renewal"] else None
        s["period_label"] = PERIODS.get(s["period"], s["period"])
    return subs


SUB_FIELDS = ("name", "amount_cents", "period", "next_renewal", "category", "scope", "payment", "manage_url", "notes", "active")


def clean_subscription(data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Le nom est obligatoire.")
    period = data.get("period") or "month"
    if period not in PERIODS:
        raise ValueError("Période inconnue.")
    renewal = (data.get("next_renewal") or "").strip() or None
    if renewal:
        date.fromisoformat(renewal)
    amount = data["amount_cents"] if "amount_cents" in data and data.get("amount") is None else to_cents(data.get("amount"))
    if amount < 0:
        raise ValueError("Le montant doit être positif.")
    return {
        "name": name, "amount_cents": int(amount), "period": period, "next_renewal": renewal,
        "category": data.get("category") or "Autre", "scope": "perso" if data.get("scope") == "perso" else "pro",
        "payment": (data.get("payment") or "").strip(), "manage_url": (data.get("manage_url") or "").strip(),
        "notes": (data.get("notes") or "").strip(), "active": 1 if data.get("active", True) else 0,
    }


def save_subscription(data: dict[str, Any], sub_id: int | None = None) -> int:
    values = clean_subscription(data)
    if sub_id:
        db.execute(f"UPDATE dep_subscriptions SET {', '.join(f'{k} = ?' for k in SUB_FIELDS)} WHERE id = ?",
                   [values[k] for k in SUB_FIELDS] + [sub_id])
        return sub_id
    return db.execute(f"INSERT INTO dep_subscriptions ({', '.join(SUB_FIELDS)}) VALUES ({', '.join('?' for _ in SUB_FIELDS)})",
                      [values[k] for k in SUB_FIELDS])


def mark_paid(sub_id: int) -> dict[str, Any]:
    """Enregistre le prélèvement comme dépense et passe à l'échéance suivante."""
    sub = db.row("SELECT * FROM dep_subscriptions WHERE id = ?", (sub_id,))
    if not sub:
        raise LookupError("Abonnement introuvable.")
    day = sub["next_renewal"] or date.today().isoformat()
    db.execute("INSERT INTO dep_expenses (day, label, amount_cents, category, scope, subscription_id) VALUES (?, ?, ?, ?, ?, ?)",
               (day, sub["name"], sub["amount_cents"], sub["category"], sub["scope"], sub_id))
    nxt = add_period(date.fromisoformat(day), sub["period"]).isoformat()
    db.execute("UPDATE dep_subscriptions SET next_renewal = ? WHERE id = ?", (nxt, sub_id))
    return {"paid_on": day, "next_renewal": nxt}


def save_expense(data: dict[str, Any], exp_id: int | None = None) -> int:
    label = str(data.get("label") or "").strip()
    if not label:
        raise ValueError("Le libellé est obligatoire.")
    day = (data.get("day") or date.today().isoformat()).strip()
    date.fromisoformat(day)
    amount = to_cents(data.get("amount"))
    if amount <= 0:
        raise ValueError("Le montant doit être supérieur à zéro.")
    values = (day, label, amount, data.get("category") or "Autre", "perso" if data.get("scope") == "perso" else "pro",
              (data.get("notes") or "").strip())
    if exp_id:
        db.execute("UPDATE dep_expenses SET day=?, label=?, amount_cents=?, category=?, scope=?, notes=? WHERE id=?", (*values, exp_id))
        return exp_id
    return db.execute("INSERT INTO dep_expenses (day, label, amount_cents, category, scope, notes) VALUES (?, ?, ?, ?, ?, ?)", values)


def list_expenses(year: int | None = None, scope: str | None = None) -> list[dict[str, Any]]:
    sql, params = "SELECT * FROM dep_expenses WHERE 1=1", []
    if year:
        sql += " AND substr(day, 1, 4) = ?"
        params.append(str(year))
    if scope in ("pro", "perso"):
        sql += " AND scope = ?"
        params.append(scope)
    return db.rows(sql + " ORDER BY day DESC, id DESC", params)


def summary(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    subs = [s for s in list_subscriptions() if s["active"]]
    monthly = sum(s["monthly_cents"] for s in subs)
    monthly_pro = sum(s["monthly_cents"] for s in subs if s["scope"] == "pro")
    soon = [s for s in subs if s["days_left"] is not None and s["days_left"] <= 14]
    by_cat: dict[str, int] = {}
    for s in subs:
        by_cat[s["category"]] = by_cat.get(s["category"], 0) + s["monthly_cents"]
    # 12 derniers mois de dépenses réelles
    months = []
    for i in range(11, -1, -1):
        y, m = today.year, today.month - i
        while m <= 0:
            y, m = y - 1, m + 12
        months.append(f"{y}-{m:02d}")
    spent = {r["ym"]: r for r in db.rows(
        "SELECT substr(day,1,7) AS ym, SUM(CASE WHEN scope='pro' THEN amount_cents ELSE 0 END) AS pro, "
        "SUM(CASE WHEN scope='perso' THEN amount_cents ELSE 0 END) AS perso FROM dep_expenses "
        "WHERE day >= ? GROUP BY ym", (months[0] + "-01",))}
    this_month = spent.get(months[-1], {"pro": 0, "perso": 0})
    return {
        "monthly_cents": monthly, "yearly_cents": monthly * 12, "monthly_pro_cents": monthly_pro,
        "count": len(subs), "soon": soon, "by_category": sorted(by_cat.items(), key=lambda kv: -kv[1]),
        "months": months, "spent_pro": [(spent.get(m) or {}).get("pro") or 0 for m in months],
        "spent_perso": [(spent.get(m) or {}).get("perso") or 0 for m in months],
        "this_month_cents": (this_month["pro"] or 0) + (this_month["perso"] or 0),
    }


def expenses_csv(year: int | None = None) -> str:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Date", "Libellé", "Montant (€)", "Catégorie", "Pro/Perso", "Notes"])
    for e in reversed(list_expenses(year)):
        w.writerow([e["day"], e["label"], f"{e['amount_cents'] / 100:.2f}".replace(".", ","), e["category"], e["scope"], e["notes"]])
    return "﻿" + out.getvalue()  # BOM : Excel/Numbers ouvrent l'UTF-8 correctement


def today_cards() -> list[dict[str, Any]]:
    from jos.ui import eur
    s = summary()
    cards = []
    for sub in s["soon"][:4]:
        when = "aujourd'hui" if sub["days_left"] == 0 else "demain" if sub["days_left"] == 1 else f"dans {sub['days_left']} j"
        cards.append({"title": f"{sub['name']} se renouvelle {when}", "subtitle": f"{eur(sub['amount_cents'] / 100)} / {sub['period_label']}",
                      "value": eur(sub["amount_cents"] / 100, 0), "tone": "warn" if sub["days_left"] <= 3 else "", "url": "/depenses"})
    if s["count"]:
        cards.append({"title": "Abonnements actifs", "subtitle": f"{s['count']} abonnements · {eur(s['yearly_cents'] / 100, 0)} par an",
                      "value": eur(s["monthly_cents"] / 100, 0), "url": "/depenses"})
    return cards


def search(q: str) -> list[dict[str, Any]]:
    like = f"%{q}%"
    out = [{"title": s["name"], "subtitle": f"Abonnement · {s['category']}", "url": "/depenses"}
           for s in db.rows("SELECT name, category FROM dep_subscriptions WHERE name LIKE ? OR notes LIKE ? LIMIT 5", (like, like))]
    out += [{"title": e["label"], "subtitle": f"Dépense du {e['day']}", "url": "/depenses?tab=depenses"}
            for e in db.rows("SELECT label, day FROM dep_expenses WHERE label LIKE ? ORDER BY day DESC LIMIT 5", (like,))]
    return out


# Abonnements repérés dans la boîte mail de Loïs le 30/11/2026 (reçus Stripe/Hostinger).
SEED = [
    {"name": "Claude Pro", "amount": "21,60", "period": "month", "next_renewal": "2026-12-18", "category": "IA & logiciels",
     "scope": "pro", "payment": "Carte •••• 8516", "manage_url": "https://claude.ai/settings/billing",
     "notes": "18 € HT + TVA 20 %. Reçu Anthropic du 18/11/2026."},
    {"name": "Hostinger VPS KVM 2", "amount": "25,79", "period": "month", "next_renewal": "2026-12-29", "category": "Hébergement & domaines",
     "scope": "pro", "manage_url": "https://hpanel.hostinger.com/billing",
     "notes": "Serveur srv1715716.hstgr.cloud. 21,49 € + 4,30 € de taxes. Renouvelé le 29/11/2026."},
]


def seed() -> None:
    """Pré-remplit une seule fois (réglage depenses.seeded)."""
    if config.get_setting("depenses", "seeded"):
        return
    if not db.row("SELECT id FROM dep_subscriptions LIMIT 1"):
        for item in SEED:
            save_subscription(item)
    config.save_settings("depenses", {"seeded": True})
