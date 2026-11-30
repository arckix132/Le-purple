"""Logique métier du module Clients : pipeline, historique, relances, jours ouvrés, stats.

Tout est testable sans HTTP. Les fonctions qui dépendent de la date acceptent `today` pour les tests.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any, Iterable

from jos import config, db

SLUG = "clients"

# ---------------------------------------------------------------- Référentiels

STAGES: list[tuple[str, str]] = [
    ("repere", "Repéré"),
    ("contacte", "Contacté"),
    ("discussion", "En discussion"),
    ("audit", "Audit offert"),
    ("proposition", "Proposition envoyée"),
    ("gagne", "Gagné"),
    ("livre", "Livré"),
    ("perdu", "Perdu"),
]
STAGE_LABELS = dict(STAGES)
STAGE_KEYS = [k for k, _ in STAGES]
FUNNEL_KEYS = STAGE_KEYS[:-1]  # « Perdu » n'est pas une étape du tunnel
OPEN_STAGES = ("repere", "contacte", "discussion", "audit", "proposition")
WON_STAGES = ("gagne", "livre")
# Probabilité de signer, utilisée pour le CA pondéré « en jeu ».
PROBABILITY = {"repere": .05, "contacte": .10, "discussion": .25, "audit": .40, "proposition": .60,
               "gagne": 1.0, "livre": 1.0, "perdu": 0.0}

MAIN_OFFER = "Vitrine Insta Premium"
UPSELL_OFFER = "Accompagnement Croissance Insta"
OFFERS: dict[str, float] = {MAIN_OFFER: 149, UPSELL_OFFER: 249, "Site web": 0, "Musique (prod / studio)": 0, "Autre": 0}
PLATFORMS = ["Instagram", "TikTok", "YouTube", "Site web", "Autre"]
SOURCES = ["DM", "Recommandation", "TikTok", "Inbound (il m'a écrit)", "Bouche-à-oreille", "Autre"]

BETA_SLOTS = 5
DELIVERY_BUSINESS_DAYS = 5
FOLLOWUP_AFTER_DAYS = 3
MAX_FOLLOWUPS = 2
AFTERCARE_DAYS = 7

EVENT_KINDS = {
    "creation": "Fiche créée",
    "dm": "DM envoyé",
    "reponse": "Réponse reçue",
    "appel": "Appel",
    "relance": "Relance",
    "email": "E-mail envoyé",
    "note": "Note",
    "etape": "Étape",
    "copie": "Message copié",
    "audit": "Audit",
    "livraison": "Livraison",
    "devis": "Devis",
}
MANUAL_KINDS = ("dm", "reponse", "appel", "relance", "email", "note")

FIELDS = ("name", "first_name", "handle", "platform", "niche", "followers", "source", "offer", "value", "notes",
          "strength", "problem", "email", "next_action", "next_action_date", "tags", "lost_reason")

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients_contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    first_name TEXT NOT NULL DEFAULT '',
    handle TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL DEFAULT 'Instagram',
    niche TEXT NOT NULL DEFAULT '',
    followers INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'DM',
    offer TEXT NOT NULL DEFAULT 'Vitrine Insta Premium',
    value REAL NOT NULL DEFAULT 149,
    stage TEXT NOT NULL DEFAULT 'repere',
    max_stage INTEGER NOT NULL DEFAULT 0,
    position REAL NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    strength TEXT NOT NULL DEFAULT '',
    problem TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    next_action TEXT NOT NULL DEFAULT '',
    next_action_date TEXT,
    tags TEXT NOT NULL DEFAULT '',
    lost_reason TEXT NOT NULL DEFAULT '',
    beta INTEGER NOT NULL DEFAULT 0,
    is_example INTEGER NOT NULL DEFAULT 0,
    stage_changed_at TEXT,
    contacted_at TEXT,
    replied_at TEXT,
    won_at TEXT,
    delivered_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS clients_contacts_stage ON clients_contacts(stage, position);
CREATE TABLE IF NOT EXISTS clients_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES clients_contacts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS clients_events_contact ON clients_events(contact_id, created_at);
CREATE TABLE IF NOT EXISTS clients_audits (
    contact_id INTEGER PRIMARY KEY REFERENCES clients_contacts(id) ON DELETE CASCADE,
    data TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clients_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""


class FollowupLimit(ValueError):
    """Levée quand on tente une 3e relance : au-delà de 2, on arrête."""


class NotFound(LookupError):
    pass


# ---------------------------------------------------------------- Dates et jours ouvrés

def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def to_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.fromisoformat(str(value)[:19]).date()
    except ValueError:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None


def to_stamp(value: Any = None) -> str:
    """Horodatage ISO. Une date seule ('2026-11-30') prend l'heure courante (ou midi si dans le passé)."""
    if value in (None, ""):
        return now_iso()
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        value = value.isoformat()
    text = str(value).strip()
    if len(text) == 10:
        d = to_date(text)
        if d is None:
            raise ValueError("Date invalide")
        now = datetime.now()
        when = datetime.combine(d, now.time().replace(microsecond=0)) if d == now.date() else datetime(d.year, d.month, d.day, 12)
        return when.isoformat(timespec="seconds")
    try:
        return datetime.fromisoformat(text[:19]).isoformat(timespec="seconds")
    except ValueError as exc:
        raise ValueError("Date invalide") from exc


def _easter(year: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


@lru_cache(maxsize=64)
def french_holidays(year: int) -> frozenset[date]:
    easter = _easter(year)
    fixed = [(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)]
    days = {date(year, m, d) for m, d in fixed}
    days |= {easter + timedelta(days=1), easter + timedelta(days=39), easter + timedelta(days=50)}
    return frozenset(days)


def is_business_day(d: date, holidays: bool = True) -> bool:
    if d.weekday() >= 5:
        return False
    return not (holidays and d in french_holidays(d.year))


def add_business_days(start: date, n: int, holidays: bool = True) -> date:
    """n-ième jour ouvré après `start` (le jour de départ ne compte pas). Gagné un lundi -> lundi suivant."""
    d = start
    step = 1 if n >= 0 else -1
    remaining = abs(n)
    while remaining:
        d += timedelta(days=step)
        if is_business_day(d, holidays):
            remaining -= 1
    return d


def business_days_between(start: date, end: date, holidays: bool = True) -> int:
    """Jours ouvrés d dans ]start, end] ; négatif si end < start."""
    if end == start:
        return 0
    lo, hi, sign = (start, end, 1) if end > start else (end, start, -1)
    count, d = 0, lo
    while d < hi:
        d += timedelta(days=1)
        if is_business_day(d, holidays):
            count += 1
    return sign * count


DAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]


def day_fr(d: date | None) -> str:
    """'lundi 7 décembre'."""
    if not d:
        return ""
    return f"{DAYS_FR[d.weekday()]} {d.day} {MONTHS_FR[d.month - 1]}"


# ---------------------------------------------------------------- Normalisation

def split_tags(text: str | Iterable[str] | None) -> list[str]:
    if not text:
        return []
    parts = text.split(",") if isinstance(text, str) else list(text)
    out: list[str] = []
    for p in parts:
        t = str(p).strip().lower()
        if t and t not in out:
            out.append(t)
    return out


def normalize_handle(handle: str | None) -> str:
    h = (handle or "").strip()
    if not h:
        return ""
    for prefix in ("https://", "http://", "www.", "instagram.com/", "tiktok.com/"):
        if h.lower().startswith(prefix):
            h = h[len(prefix):]
    h = h.strip("/").split("?")[0].split("/")[0]
    if h and not h.startswith("@") and " " not in h:
        h = "@" + h
    return h


def first_name_of(contact: dict[str, Any]) -> str:
    if (contact.get("first_name") or "").strip():
        return contact["first_name"].strip()
    name = (contact.get("name") or "").strip()
    if name:
        return name.split()[0]
    return (contact.get("handle") or "").lstrip("@")


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in FIELDS:
        if key not in data:
            continue
        v = data[key]
        if key == "followers":
            try:
                v = max(0, int(float(v or 0)))
            except (TypeError, ValueError):
                raise ValueError("Abonnés : nombre attendu") from None
        elif key == "value":
            try:
                v = max(0.0, round(float(v or 0), 2))
            except (TypeError, ValueError):
                raise ValueError("Valeur estimée : montant attendu") from None
        elif key == "handle":
            v = normalize_handle(v)
        elif key == "tags":
            v = ", ".join(split_tags(v))
        elif key == "next_action_date":
            d = to_date(v)
            v = d.isoformat() if d else None
        else:
            v = ("" if v is None else str(v)).strip()
        out[key] = v
    if "name" in out and not out["name"]:
        raise ValueError("Le nom est obligatoire")
    return out


# ---------------------------------------------------------------- Contacts

def _event(conn, cid: int, kind: str, label: str = "", detail: str = "", at: str | None = None) -> int:
    cur = conn.execute("INSERT INTO clients_events (contact_id, kind, label, detail, created_at) VALUES (?,?,?,?,?)",
                       (cid, kind, label or EVENT_KINDS.get(kind, kind), detail or "", at or now_iso()))
    return cur.lastrowid


def create_contact(data: dict[str, Any], at: str | None = None, is_example: bool = False) -> int:
    clean = _clean(data)
    if not clean.get("name"):
        handle = normalize_handle(data.get("handle"))
        if not handle:
            raise ValueError("Le nom est obligatoire")
        clean["name"] = handle.lstrip("@")
    offer = clean.get("offer") or MAIN_OFFER
    clean["offer"] = offer
    if "value" not in clean or (data.get("value") in (None, "") and offer in OFFERS):
        clean["value"] = OFFERS.get(offer, 0)
    stage = data.get("stage") or "repere"
    if stage not in STAGE_LABELS:
        raise ValueError("Étape inconnue")
    stamp = to_stamp(at)
    clean.update(stage="repere", max_stage=0, stage_changed_at=stamp, created_at=stamp, updated_at=stamp,
                 is_example=1 if is_example else 0)
    cols = ", ".join(clean)
    with db.tx() as conn:
        pos = conn.execute("SELECT COALESCE(MIN(position), 0) - 1 FROM clients_contacts WHERE stage='repere'").fetchone()[0]
        clean["position"] = pos
        cols = ", ".join(clean)
        cur = conn.execute(f"INSERT INTO clients_contacts ({cols}) VALUES ({', '.join('?' * len(clean))})",
                           tuple(clean.values()))
        cid = cur.lastrowid
        _event(conn, cid, "creation", "Fiche créée", at=stamp)
    if stage != "repere":
        move(cid, stage, at=stamp)
    return cid


def _raw(cid: int) -> dict[str, Any]:
    c = db.row("SELECT * FROM clients_contacts WHERE id=?", (cid,))
    if not c:
        raise NotFound("Fiche introuvable")
    return c


def _aggregates(ids: Iterable[int] | None = None) -> dict[int, dict[str, Any]]:
    sql = ("SELECT contact_id, SUM(CASE WHEN kind='relance' THEN 1 ELSE 0 END) AS relances, "
           "MAX(CASE WHEN kind IN ('dm','relance') THEN created_at END) AS last_out, "
           "MAX(created_at) AS last_event, COUNT(*) AS n_events FROM clients_events")
    params: tuple = ()
    if ids is not None:
        ids = list(ids)
        if not ids:
            return {}
        sql += f" WHERE contact_id IN ({','.join('?' * len(ids))})"
        params = tuple(ids)
    sql += " GROUP BY contact_id"
    return {r["contact_id"]: r for r in db.rows(sql, params)}


def delivery_deadline(contact: dict[str, Any]) -> date | None:
    """Échéance de livraison d'une Vitrine : 5 jours ouvrés après le passage en Gagné."""
    won = to_date(contact.get("won_at"))
    if not won or contact.get("offer") != MAIN_OFFER:
        return None
    return add_business_days(won, DELIVERY_BUSINESS_DAYS)


def followup_for(contact: dict[str, Any], relances: int, last_out: str | None, today: date) -> dict[str, Any] | None:
    """Règle : en « Contacté » sans réponse depuis 3 jours -> relance suggérée. 2 relances maximum."""
    if contact.get("stage") != "contacte" or contact.get("replied_at"):
        return None
    last = to_date(last_out or contact.get("contacted_at") or contact.get("stage_changed_at"))
    if not last:
        return None
    days = (today - last).days
    due = last + timedelta(days=FOLLOWUP_AFTER_DAYS)
    if relances >= MAX_FOLLOWUPS:
        if days < FOLLOWUP_AFTER_DAYS:
            return None
        return {"type": "stop", "number": relances, "days": days, "due": due.isoformat(), "template": None,
                "label": f"{relances} relances sans réponse : on arrête là, passe en Perdu"}
    if days < FOLLOWUP_AFTER_DAYS:
        return {"type": "wait", "number": relances + 1, "days": days, "due": due.isoformat(), "template": None,
                "label": f"Relance {relances + 1} possible le {day_fr(due)}"}
    return {"type": "relance", "number": relances + 1, "days": days, "due": due.isoformat(),
            "template": f"relance_{relances + 1}",
            "label": f"Relance {relances + 1} à envoyer (sans réponse depuis {days} j)"}


def _enrich(c: dict[str, Any], agg: dict[str, Any] | None, today: date) -> dict[str, Any]:
    agg = agg or {}
    c = dict(c)
    c["stage_label"] = STAGE_LABELS.get(c["stage"], c["stage"])
    c["tags_list"] = split_tags(c.get("tags"))
    c["prenom"] = first_name_of(c)
    c["relances"] = int(agg.get("relances") or 0)
    c["last_out"] = agg.get("last_out") or c.get("contacted_at")
    c["last_event"] = agg.get("last_event") or c.get("updated_at")
    c["n_events"] = int(agg.get("n_events") or 0)
    c["followup"] = followup_for(c, c["relances"], agg.get("last_out"), today)
    c["probability"] = PROBABILITY.get(c["stage"], 0)
    c["weighted"] = round((c.get("value") or 0) * c["probability"], 2)
    nad = to_date(c.get("next_action_date"))
    c["action_status"] = None
    if nad and c["stage"] != "perdu":
        c["action_status"] = "overdue" if nad < today else "today" if nad == today else "later"
    deadline = delivery_deadline(c) if c["stage"] == "gagne" else None
    c["deadline"] = deadline.isoformat() if deadline else None
    c["deadline_left"] = business_days_between(today, deadline) if deadline else None
    c["initials"] = "".join(p[0] for p in c["name"].split()[:2]).upper() or "?"
    return c


def get_contact(cid: int, today: date | None = None, with_events: bool = True) -> dict[str, Any]:
    today = today or date.today()
    c = _enrich(_raw(cid), _aggregates([cid]).get(cid), today)
    if with_events:
        c["events"] = list_events(cid)
    return c


def list_contacts(q: str = "", stage: str | None = None, today: date | None = None,
                  include_examples: bool = True) -> list[dict[str, Any]]:
    today = today or date.today()
    sql, params = "SELECT * FROM clients_contacts WHERE 1=1", []
    if stage:
        sql += " AND stage=?"
        params.append(stage)
    if not include_examples:
        sql += " AND is_example=0"
    if q:
        like = f"%{q.strip().lower()}%"
        sql += (" AND (lower(name) LIKE ? OR lower(handle) LIKE ? OR lower(notes) LIKE ? OR lower(niche) LIKE ?"
                " OR lower(tags) LIKE ? OR lower(first_name) LIKE ?)")
        params += [like] * 6
    sql += " ORDER BY position, updated_at DESC"
    contacts = db.rows(sql, params)
    agg = _aggregates()
    return [_enrich(c, agg.get(c["id"]), today) for c in contacts]


def update_contact(cid: int, data: dict[str, Any]) -> dict[str, Any]:
    _raw(cid)
    clean = _clean(data)
    if clean:
        clean["updated_at"] = now_iso()
        sets = ", ".join(f"{k}=?" for k in clean)
        db.execute(f"UPDATE clients_contacts SET {sets} WHERE id=?", (*clean.values(), cid))
    if data.get("stage"):
        move(cid, data["stage"])
    return get_contact(cid)


def delete_contact(cid: int) -> None:
    _raw(cid)
    db.execute("DELETE FROM clients_contacts WHERE id=?", (cid,))


def move(cid: int, stage: str, order: list[int] | None = None, at: str | None = None) -> dict[str, Any]:
    """Change d'étape (avec effets de bord : dates clés, place bêta, prochaine action, historique)
    et, si `order` est fourni, réordonne la colonne."""
    if stage not in STAGE_LABELS:
        raise ValueError("Étape inconnue")
    c = _raw(cid)
    stamp = to_stamp(at)
    old = c["stage"]
    with db.tx() as conn:
        if stage != old:
            sets: dict[str, Any] = {"stage": stage, "stage_changed_at": stamp, "updated_at": stamp}
            idx = STAGE_KEYS.index(stage)
            if stage != "perdu":
                sets["max_stage"] = max(c["max_stage"] or 0, idx)
            if idx >= 1 and stage != "perdu" and not c["contacted_at"]:
                sets["contacted_at"] = stamp
            if stage == "gagne":
                sets["delivered_at"] = None
                if not c["won_at"]:
                    sets["won_at"] = stamp
                    if c["offer"] == MAIN_OFFER and not c["beta"]:
                        used = conn.execute("SELECT COUNT(*) FROM clients_contacts WHERE beta=1").fetchone()[0]
                        if used < BETA_SLOTS:
                            sets["beta"] = 1
                    deadline = delivery_deadline({**c, "won_at": stamp})
                    if deadline:
                        sets["next_action"] = "Livrer la Vitrine Insta Premium"
                        sets["next_action_date"] = deadline.isoformat()
            elif stage == "livre":
                if not c["won_at"]:
                    sets["won_at"] = stamp
                sets["delivered_at"] = stamp
                follow = (to_date(stamp) or date.today()) + timedelta(days=AFTERCARE_DAYS)
                sets["next_action"] = "Suivi J+7 : faire le point et demander un témoignage"
                sets["next_action_date"] = follow.isoformat()
            else:
                # Retour en arrière ou perte : la vente n'est plus acquise.
                sets.update(won_at=None, delivered_at=None, beta=0)
                if c["next_action"].startswith(("Livrer la Vitrine", "Suivi J+7")):
                    sets.update(next_action="", next_action_date=None)
            conn.execute(f"UPDATE clients_contacts SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?",
                         (*sets.values(), cid))
            _event(conn, cid, "etape", f"{STAGE_LABELS[old]} → {STAGE_LABELS[stage]}", at=stamp)
        if order:
            for i, other in enumerate(order):
                conn.execute("UPDATE clients_contacts SET position=? WHERE id=? AND stage=?", (i, int(other), stage))
    return get_contact(cid)


# ---------------------------------------------------------------- Historique

def list_events(cid: int) -> list[dict[str, Any]]:
    events = db.rows("SELECT * FROM clients_events WHERE contact_id=? ORDER BY created_at DESC, id DESC", (cid,))
    for e in events:
        e["kind_label"] = EVENT_KINDS.get(e["kind"], e["kind"])
    return events


def add_event(cid: int, kind: str, label: str = "", detail: str = "", at: str | None = None) -> dict[str, Any]:
    """Ajoute une interaction. Effets : un DM fait passer « Repéré » en « Contacté », une réponse fait passer
    en « En discussion ». Une 3e relance est refusée."""
    if kind not in EVENT_KINDS:
        raise ValueError("Type d'interaction inconnu")
    c = _raw(cid)
    stamp = to_stamp(at)
    if kind == "relance":
        done = db.row("SELECT COUNT(*) AS n FROM clients_events WHERE contact_id=? AND kind='relance'", (cid,))["n"]
        if done >= MAX_FOLLOWUPS:
            raise FollowupLimit(f"Déjà {done} relances sans réponse. On arrête là : pas de harcèlement.")
        label = label or f"Relance {done + 1}"
    with db.tx() as conn:
        eid = _event(conn, cid, kind, label, detail, stamp)
        conn.execute("UPDATE clients_contacts SET updated_at=? WHERE id=?", (now_iso(), cid))
        if kind in ("dm", "relance", "email") and not c["contacted_at"]:
            conn.execute("UPDATE clients_contacts SET contacted_at=? WHERE id=?", (stamp, cid))
        if kind in ("reponse", "appel") and not c["replied_at"]:
            conn.execute("UPDATE clients_contacts SET replied_at=? WHERE id=?", (stamp, cid))
    moved = None
    if kind in ("dm", "email") and c["stage"] == "repere":
        moved = "contacte"
    elif kind in ("reponse", "appel") and c["stage"] in ("repere", "contacte"):
        moved = "discussion"
    if moved:
        move(cid, moved, at=stamp)
    return {"id": eid, "moved_to": moved, "contact": get_contact(cid)}


def delete_event(eid: int) -> None:
    if not db.row("SELECT id FROM clients_events WHERE id=?", (eid,)):
        raise NotFound("Interaction introuvable")
    db.execute("DELETE FROM clients_events WHERE id=?", (eid,))


# ---------------------------------------------------------------- Agenda (relances, échéances)

def agenda(today: date | None = None, horizon_days: int = 7) -> dict[str, list[dict[str, Any]]]:
    today = today or date.today()
    contacts = [c for c in list_contacts(today=today) if c["stage"] != "perdu"]
    overdue = sorted((c for c in contacts if c["action_status"] == "overdue"), key=lambda c: c["next_action_date"])
    due_today = [c for c in contacts if c["action_status"] == "today"]
    limit = today + timedelta(days=horizon_days)
    upcoming = sorted((c for c in contacts if c["action_status"] == "later" and to_date(c["next_action_date"]) <= limit),
                      key=lambda c: c["next_action_date"])
    followups = sorted((c for c in contacts if c["followup"] and c["followup"]["type"] in ("relance", "stop")),
                       key=lambda c: -c["followup"]["days"])
    deliveries = sorted((c for c in contacts if c["deadline"]), key=lambda c: c["deadline"])
    return {"overdue": overdue, "today": due_today, "followups": followups, "deliveries": deliveries,
            "upcoming": upcoming}


def beta_remaining() -> int:
    used = db.row("SELECT COUNT(*) AS n FROM clients_contacts WHERE beta=1")["n"]
    return max(0, BETA_SLOTS - used)


# ---------------------------------------------------------------- Stats

def stats(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    contacts = db.rows("SELECT * FROM clients_contacts")
    reached_idx = STAGE_KEYS.index("contacte")
    discussion_idx = STAGE_KEYS.index("discussion")

    funnel = []
    prev = None
    for i, key in enumerate(FUNNEL_KEYS):
        n = sum(1 for c in contacts if (c["max_stage"] or 0) >= i)
        rate = (n / prev) if prev else None
        funnel.append({"stage": key, "label": STAGE_LABELS[key], "count": n,
                       "rate": round(rate, 4) if rate is not None else None})
        prev = n
    top = funnel[0]["count"] or 0
    for f in funnel:
        f["share"] = round(f["count"] / top, 4) if top else 0

    reached = [c for c in contacts if (c["max_stage"] or 0) >= reached_idx or c["contacted_at"]]
    replied = [c for c in reached if c["replied_at"] or (c["max_stage"] or 0) >= discussion_idx]
    won = [c for c in contacts if c["stage"] in WON_STAGES]
    open_ = [c for c in contacts if c["stage"] in OPEN_STAGES]

    delays = [business_days_between(to_date(c["won_at"]), to_date(c["delivered_at"]))
              for c in contacts if c["won_at"] and c["delivered_at"]]

    by_source: dict[str, dict[str, Any]] = {}
    for c in contacts:
        s = by_source.setdefault(c["source"] or "Autre", {"source": c["source"] or "Autre", "total": 0, "won": 0,
                                                          "revenue": 0.0})
        s["total"] += 1
        if c["stage"] in WON_STAGES:
            s["won"] += 1
            s["revenue"] += c["value"] or 0
    sources = sorted(by_source.values(), key=lambda s: (-s["won"], -s["total"]))
    for s in sources:
        s["rate"] = round(s["won"] / s["total"], 4) if s["total"] else 0

    closed = len(won) + sum(1 for c in contacts if c["stage"] == "perdu")
    return {
        "total": len(contacts),
        "reached": len(reached),
        "replied": len(replied),
        "response_rate": round(len(replied) / len(reached), 4) if reached else None,
        "won_count": len(won),
        "win_rate": round(len(won) / closed, 4) if closed else None,
        "revenue_won": round(sum(c["value"] or 0 for c in won), 2),
        "pipeline_raw": round(sum(c["value"] or 0 for c in open_), 2),
        "pipeline_weighted": round(sum((c["value"] or 0) * PROBABILITY[c["stage"]] for c in open_), 2),
        "open_count": len(open_),
        "beta_remaining": beta_remaining(),
        "beta_slots": BETA_SLOTS,
        "avg_delivery_days": round(sum(delays) / len(delays), 1) if delays else None,
        "delivered_count": len(delays),
        "funnel": funnel,
        "sources": sources,
        "by_stage": [{"stage": k, "label": STAGE_LABELS[k], "count": sum(1 for c in contacts if c["stage"] == k),
                      "value": round(sum(c["value"] or 0 for c in contacts if c["stage"] == k), 2),
                      "probability": PROBABILITY[k]} for k in STAGE_KEYS],
    }


# ---------------------------------------------------------------- Méta (seed)

def meta_get(key: str) -> str | None:
    r = db.row("SELECT value FROM clients_meta WHERE key=?", (key,))
    return r["value"] if r else None


def meta_set(key: str, value: str) -> None:
    db.execute("INSERT INTO clients_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, value))


def seed_enabled() -> bool:
    env = os.environ.get("JOS_CLIENTS_SEED")
    if env is not None:
        return env.strip().lower() not in ("0", "false", "non", "no", "off")
    return bool(config.get_setting(SLUG, "seed", True))


# ---------------------------------------------------------------- Capture (extension Chrome)

def capture(platform: str, payload: dict[str, Any] | None) -> dict[str, Any]:
    """Crée un prospect « Repéré » depuis l'extension Chrome ({url, handle, followers, title}).
    Si le handle existe déjà, ne crée rien et renvoie la fiche existante."""
    payload = payload or {}
    url = str(payload.get("url") or "").strip()
    handle = normalize_handle(payload.get("handle") or url)
    if not handle:
        return {"ok": False, "message": "Impossible de trouver le handle du profil.", "url": "/clients"}
    existing = db.row("SELECT id, name, stage FROM clients_contacts WHERE lower(handle)=lower(?)", (handle,))
    if existing:
        return {"ok": True, "existing": True, "id": existing["id"], "url": f"/clients/{existing['id']}",
                "message": f"{handle} est déjà dans le pipeline ({STAGE_LABELS.get(existing['stage'], existing['stage'])})."}
    try:
        followers = max(0, int(float(str(payload.get("followers") or 0).replace(" ", "").replace(",", "."))))
    except ValueError:
        followers = 0
    title = str(payload.get("title") or "").strip()
    name = title.split("(")[0].split("•")[0].split("|")[0].strip() or handle.lstrip("@")
    label = "Instagram" if platform == "instagram" else "TikTok" if platform == "tiktok" else "Autre"
    cid = create_contact({
        "name": name[:80], "handle": handle, "platform": label, "followers": followers,
        "source": "DM" if label == "Instagram" else "TikTok",
        "notes": f"Capturé depuis {label}" + (f" : {url}" if url else "."),
        "next_action": "Préparer le premier DM", "next_action_date": date.today().isoformat(),
    })
    return {"ok": True, "existing": False, "id": cid, "url": f"/clients/{cid}",
            "message": f"{handle} ajouté au pipeline (Repéré)."}
