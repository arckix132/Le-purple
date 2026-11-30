"""Logique métier du module Factures : clients, catalogue, devis / factures / avoirs, paiements.

Règles clés :
- montants en centimes entiers, calculs en Decimal, arrondi commercial (demi supérieur) ;
- numérotation chronologique continue par type et par année (D-2026-001, F-2026-001, A-2026-001),
  attribuée à la validation dans une transaction `BEGIN IMMEDIATE` (pas de trou, pas de doublon) ;
- un document validé est figé (contrôlé ici ET par des triggers SQLite) : on le corrige par un avoir.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Iterable

from jos import db

from . import settings as st
from .money import HUNDRED, dec, fmt_eur, fmt_pct, norm_dec_str, round_int, to_cents

log = logging.getLogger("jos.factures")

PREFIX = {"devis": "D", "facture": "F", "avoir": "A"}
TYPE_LABELS = {"devis": "Devis", "facture": "Facture", "avoir": "Avoir"}
TYPES = tuple(PREFIX)


class FacturesError(ValueError):
    status = 400


class NotFound(FacturesError):
    status = 404


class Locked(FacturesError):
    status = 409


def today() -> date:
    return date.today()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _date(value: Any, label: str = "date") -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError as exc:
        raise FacturesError(f"{label.capitalize()} invalide : {value}") from exc


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


# --------------------------------------------------------------------------------------------- clients

CLIENT_FIELDS = ["kind", "name", "contact", "email", "phone", "address", "postcode", "city", "country",
                 "siren", "siret", "vat_number", "delivery_address", "notes", "external_ref"]


def _clean_client(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in CLIENT_FIELDS:
        if key not in data:
            continue
        value = data[key]
        if key == "external_ref":
            out[key] = str(value).strip() if value not in (None, "") else None
        else:
            out[key] = str(value if value is not None else "").strip()
    if "kind" in out and out["kind"] not in ("particulier", "pro"):
        raise FacturesError("Type de client inconnu (particulier ou pro)")
    if not partial or "name" in out:
        if not out.get("name"):
            raise FacturesError("Le nom du client est obligatoire")
    if out.get("siret"):
        out["siret"] = _digits(out["siret"])
        if len(out["siret"]) != 14:
            raise FacturesError("Le SIRET du client doit comporter 14 chiffres")
    if out.get("siren"):
        out["siren"] = _digits(out["siren"])
        if len(out["siren"]) != 9:
            raise FacturesError("Le SIREN du client doit comporter 9 chiffres")
    if out.get("siret") and not out.get("siren"):
        out["siren"] = out["siret"][:9]
    if out.get("vat_number"):
        out["vat_number"] = re.sub(r"\s+", "", out["vat_number"]).upper()
    if out.get("email") and "@" not in out["email"]:
        raise FacturesError("Adresse e-mail du client invalide")
    return out


def list_clients(q: str = "") -> list[dict[str, Any]]:
    sql = """
      SELECT c.*,
        (SELECT COUNT(*) FROM factures_documents d WHERE d.client_id = c.id) AS doc_count,
        (SELECT COALESCE(SUM(d.total_ttc_cents), 0) FROM factures_documents d
          WHERE d.client_id = c.id AND d.type = 'facture' AND d.number IS NOT NULL) AS invoiced_cents,
        (SELECT MAX(d.issue_date) FROM factures_documents d WHERE d.client_id = c.id AND d.number IS NOT NULL) AS last_doc
      FROM factures_clients c"""
    params: list[Any] = []
    if q:
        sql += " WHERE c.name LIKE ? OR c.email LIKE ? OR c.contact LIKE ? OR c.siren LIKE ?"
        params = [f"%{q}%"] * 4
    sql += " ORDER BY c.name COLLATE NOCASE"
    return db.rows(sql, params)


def get_client(client_id: int) -> dict[str, Any]:
    found = db.row("SELECT * FROM factures_clients WHERE id = ?", [client_id])
    if not found:
        raise NotFound("Client introuvable")
    return found


def create_client(data: dict[str, Any]) -> dict[str, Any]:
    clean = _clean_client({"kind": "particulier", **data})
    cols = list(clean)
    cid = db.execute(f"INSERT INTO factures_clients ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [clean[c] for c in cols])
    return get_client(cid)


def update_client(client_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_client(client_id)
    clean = _clean_client(data, partial=True)
    if clean:
        sets = ", ".join(f"{c} = ?" for c in clean)
        db.execute(f"UPDATE factures_clients SET {sets}, updated_at = datetime('now', 'localtime') WHERE id = ?",
                   [*clean.values(), client_id])
    return get_client(client_id)


def delete_client(client_id: int) -> None:
    get_client(client_id)
    used = db.row("SELECT COUNT(*) AS n FROM factures_documents WHERE client_id = ?", [client_id])
    if used and used["n"]:
        raise Locked("Ce client a des documents : impossible de le supprimer")
    db.execute("DELETE FROM factures_clients WHERE id = ?", [client_id])


def get_or_create_client(name: str, *, kind: str | None = None, email: str = "", siren: str = "",
                         siret: str = "", vat_number: str = "", address: str = "", postcode: str = "",
                         city: str = "", country: str = "France", contact: str = "", phone: str = "",
                         delivery_address: str = "", external_ref: str | None = None,
                         update: bool = False) -> dict[str, Any]:
    """Point d'entrée pour les autres modules (CRM) : retrouve un client ou le crée.

    Recherche, dans l'ordre : `external_ref` (ex. "clients:12"), SIRET, SIREN, e-mail, nom exact
    (sans casse). Si `update=True`, complète la fiche trouvée avec les valeurs non vides fournies.
    Renvoie la fiche client (dict avec `id`).
    """
    name = (name or "").strip()
    if not name:
        raise FacturesError("Le nom du client est obligatoire")
    siret_d, siren_d = _digits(siret), _digits(siren) or _digits(siret)[:9]
    found = None
    probes = [
        ("external_ref = ?", external_ref),
        ("siret = ?", siret_d if len(siret_d) == 14 else None),
        ("siren = ?", siren_d if len(siren_d) == 9 else None),
        ("lower(email) = lower(?)", email.strip() or None),
        ("lower(name) = lower(?)", name),
    ]
    for where, value in probes:
        if value:
            found = db.row(f"SELECT * FROM factures_clients WHERE {where} ORDER BY id LIMIT 1", [value])
            if found:
                break
    given = {"name": name, "kind": kind or ("pro" if (siret_d or siren_d or vat_number) else "particulier"),
             "email": email, "siren": siren_d, "siret": siret_d, "vat_number": vat_number, "address": address,
             "postcode": postcode, "city": city, "country": country, "contact": contact, "phone": phone,
             "delivery_address": delivery_address, "external_ref": external_ref}
    if not found:
        return create_client({k: v for k, v in given.items() if v not in (None, "")})
    if update:
        patch = {k: v for k, v in given.items() if v not in (None, "") and k != "name"}
        if kind is None:
            patch.pop("kind", None)
        if patch:
            return update_client(found["id"], patch)
    elif external_ref and not found.get("external_ref"):
        return update_client(found["id"], {"external_ref": external_ref})
    return found


def client_lines(c: dict[str, Any]) -> list[str]:
    """Bloc d'adresse du client (nom, contact, adresse)."""
    lines = [c.get("name") or ""]
    if c.get("kind") == "pro" and c.get("contact"):
        lines.append(f"À l'attention de {c['contact']}")
    lines += [ln.strip() for ln in (c.get("address") or "").splitlines() if ln.strip()]
    city = " ".join(x for x in (c.get("postcode"), c.get("city")) if x)
    if city:
        lines.append(city)
    if c.get("country") and c["country"].lower() not in ("france", "fr"):
        lines.append(c["country"])
    return [ln for ln in lines if ln]


# --------------------------------------------------------------------------------------------- catalogue

DEFAULT_CATALOG = [
    ("Vitrine Insta Premium", "Refonte du profil Instagram : bio, stories à la une, visuels de grille, ligne éditoriale.",
     14900, "forfait", "bnc"),
    ("Accompagnement Croissance Insta", "Stratégie de contenu, calendrier éditorial, bilan mensuel des statistiques.",
     24900, "mois", "bnc"),
    ("Création site vitrine", "Site vitrine responsive, mise en ligne et prise en main.", 0, "forfait", "bnc"),
    ("Prod / beat (licence non exclusive)", "Licence d'exploitation non exclusive de l'instrumental, selon contrat de licence.",
     0, "titre", "bnc"),
    ("Prod / beat (licence exclusive)", "Licence d'exploitation exclusive de l'instrumental, selon contrat de licence.",
     0, "titre", "bnc"),
    ("Session studio (heure)", "Enregistrement en studio avec ingénieur du son.", 0, "heure", "bic"),
    ("Mix", "Mixage d'un titre (stems fournis par le client).", 0, "titre", "bnc"),
    ("Mix + master", "Mixage et mastering d'un titre.", 0, "titre", "bnc"),
]


def seed_catalog() -> None:
    """Pré-remplit le catalogue une seule fois (si l'utilisateur le vide ensuite, on ne le recrée pas)."""
    s = st.load()
    if s.get("catalog_seeded"):
        return
    existing = db.row("SELECT COUNT(*) AS n FROM factures_catalog")
    if existing and existing["n"] == 0:
        with db.tx() as conn:
            for i, (name, desc, price, unit, nature) in enumerate(DEFAULT_CATALOG):
                conn.execute("INSERT INTO factures_catalog (name, description, unit_price_cents, unit, nature, "
                             "vat_rate, position) VALUES (?, ?, ?, ?, ?, '20', ?)",
                             (name, desc, price, unit, nature, i))
    st.save({"catalog_seeded": True})


def _clean_catalog(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "name" in data or not partial:
        out["name"] = str(data.get("name") or "").strip()
        if not out["name"]:
            raise FacturesError("La désignation est obligatoire")
    for key in ("description", "unit"):
        if key in data:
            out[key] = str(data[key] or "").strip()
    if "unit_price" in data:
        try:
            out["unit_price_cents"] = to_cents(data["unit_price"])
        except ValueError as exc:
            raise FacturesError("Prix unitaire illisible") from exc
    if "nature" in data:
        if data["nature"] not in st.NATURES:
            raise FacturesError("Nature URSSAF inconnue")
        out["nature"] = data["nature"]
    if "vat_rate" in data:
        rate = norm_dec_str(data["vat_rate"] or "0", 2)
        if rate not in st.VAT_RATES:
            raise FacturesError("Taux de TVA non pris en charge")
        out["vat_rate"] = rate
    if "active" in data:
        out["active"] = 1 if data["active"] else 0
    return out


def list_catalog(active_only: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM factures_catalog"
    if active_only:
        sql += " WHERE active = 1"
    return db.rows(sql + " ORDER BY position, name COLLATE NOCASE")


def get_catalog_item(item_id: int) -> dict[str, Any]:
    found = db.row("SELECT * FROM factures_catalog WHERE id = ?", [item_id])
    if not found:
        raise NotFound("Article introuvable")
    return found


def create_catalog_item(data: dict[str, Any]) -> dict[str, Any]:
    clean = _clean_catalog(data)
    pos = db.row("SELECT COALESCE(MAX(position), 0) + 1 AS p FROM factures_catalog")["p"]
    clean.setdefault("position", pos)
    cols = list(clean)
    iid = db.execute(f"INSERT INTO factures_catalog ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [clean[c] for c in cols])
    return get_catalog_item(iid)


def update_catalog_item(item_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_catalog_item(item_id)
    clean = _clean_catalog(data, partial=True)
    if clean:
        db.execute(f"UPDATE factures_catalog SET {', '.join(f'{c} = ?' for c in clean)} WHERE id = ?",
                   [*clean.values(), item_id])
    return get_catalog_item(item_id)


def delete_catalog_item(item_id: int) -> None:
    get_catalog_item(item_id)
    db.execute("DELETE FROM factures_catalog WHERE id = ?", [item_id])


# --------------------------------------------------------------------------------------------- calculs

def line_total_cents(quantity: Any, unit_price_cents: int, discount_pct: Any = 0) -> int:
    """Total HT d'une ligne = arrondi(quantité × PU × (1 − remise)), au centime, demi supérieur."""
    q, d = dec(quantity), dec(discount_pct or 0)
    return round_int(q * Decimal(int(unit_price_cents)) * (HUNDRED - d) / HUNDRED)


def compute_totals(lines: Iterable[dict[str, Any]], regime: str) -> dict[str, Any]:
    """Totaux du document. La TVA est calculée par taux sur la base cumulée (puis arrondie)."""
    ht = 0
    bases: dict[str, int] = {}
    natures: dict[str, int] = {}
    discount = 0
    for ln in lines:
        total = int(ln["total_ht_cents"])
        ht += total
        rate = "0" if regime == "franchise" else norm_dec_str(ln.get("vat_rate") or "0", 2)
        bases[rate] = bases.get(rate, 0) + total
        natures[ln.get("nature") or "bnc"] = natures.get(ln.get("nature") or "bnc", 0) + total
        gross = round_int(dec(ln.get("quantity") or 1) * Decimal(int(ln["unit_price_cents"])))
        discount += gross - total
    vat = []
    for rate in sorted(bases, key=lambda r: dec(r), reverse=True):
        amount = 0 if regime == "franchise" else round_int(Decimal(bases[rate]) * dec(rate) / HUNDRED)
        vat.append({"rate": rate, "base_cents": bases[rate], "amount_cents": amount})
    tva = sum(v["amount_cents"] for v in vat)
    return {"ht_cents": ht, "tva_cents": tva, "ttc_cents": ht + tva, "vat": vat, "natures": natures,
            "discount_cents": discount}


def _clean_lines(raw_lines: list[dict[str, Any]], regime: str, default_nature: str) -> list[dict[str, Any]]:
    out = []
    for i, raw in enumerate(raw_lines or [], start=1):
        label = str(raw.get("label") or "").strip()
        has_price = raw.get("unit_price") not in (None, "", 0, "0") or raw.get("unit_price_cents")
        if not label and not has_price and not str(raw.get("description") or "").strip():
            continue  # ligne vide laissée dans l'éditeur
        if not label:
            raise FacturesError(f"Ligne {i} : désignation manquante")
        try:
            qty = dec(raw.get("quantity"), "1")
            if "unit_price_cents" in raw and raw.get("unit_price") in (None, ""):
                pu = int(raw["unit_price_cents"])
            else:
                pu = to_cents(raw.get("unit_price") or 0)
            disc = dec(raw.get("discount_pct") or 0)
            rate = norm_dec_str(raw.get("vat_rate") or "0", 2)
        except (ValueError, TypeError) as exc:
            raise FacturesError(f"Ligne {i} : {exc}") from exc
        if qty <= 0:
            raise FacturesError(f"Ligne {i} : la quantité doit être positive")
        if qty != qty.quantize(Decimal("0.001")):
            raise FacturesError(f"Ligne {i} : 3 décimales maximum pour la quantité")
        if not Decimal(0) <= disc <= HUNDRED:
            raise FacturesError(f"Ligne {i} : remise entre 0 et 100 %")
        if regime == "franchise":
            rate = "0"
        elif rate not in st.VAT_RATES:
            raise FacturesError(f"Ligne {i} : taux de TVA {rate} % non pris en charge")
        nature = raw.get("nature") or default_nature
        if nature not in st.NATURES:
            raise FacturesError(f"Ligne {i} : nature URSSAF inconnue")
        catalog_id = raw.get("catalog_id")
        out.append({
            "position": len(out),
            "catalog_id": int(catalog_id) if str(catalog_id or "").isdigit() else None,
            "label": label,
            "description": str(raw.get("description") or "").strip(),
            "quantity": norm_dec_str(qty),
            "unit": str(raw.get("unit") or "").strip(),
            "unit_price_cents": pu,
            "discount_pct": norm_dec_str(disc, 2),
            "vat_rate": rate,
            "nature": nature,
            "total_ht_cents": line_total_cents(qty, pu, disc),
        })
    return out


# --------------------------------------------------------------------------------------------- documents

DOC_TEXT_FIELDS = ["subject", "delivery_address", "notes"]
DOC_DATE_FIELDS = {"issue_date": "date d'émission", "due_date": "date d'échéance", "valid_until": "date de validité",
                   "service_date": "date de prestation", "service_end": "fin de prestation"}

_ENRICH = """
  SELECT d.*,
    c.name AS client_name, c.email AS client_email, c.kind AS client_kind,
    s.number AS source_number, s.type AS source_type, s.issue_date AS source_issue_date,
    COALESCE((SELECT SUM(p.amount_cents) FROM factures_payments p WHERE p.document_id = d.id), 0) AS paid_cents,
    COALESCE((SELECT SUM(a.total_ttc_cents) FROM factures_documents a
              WHERE a.source_id = d.id AND a.type = 'avoir' AND a.number IS NOT NULL), 0) AS credited_cents,
    COALESCE((SELECT SUM(p.amount_cents) FROM factures_payments p JOIN factures_documents a ON a.id = p.document_id
              WHERE a.source_id = d.id AND a.type = 'avoir'), 0) AS refunded_cents,
    EXISTS(SELECT 1 FROM factures_documents f WHERE f.source_id = d.id AND f.type = 'facture'
           AND f.kind IN ('standard', 'solde') AND f.number IS NOT NULL) AS has_final_invoice
  FROM factures_documents d
  LEFT JOIN factures_clients c ON c.id = d.client_id
  LEFT JOIN factures_documents s ON s.id = d.source_id
"""


def _enrich(d: dict[str, Any], ref: date | None = None) -> dict[str, Any]:
    ref = ref or today()
    if d.get("client_json"):
        snap = json.loads(d["client_json"])
        d["client_name"] = snap.get("name") or d.get("client_name")
        d["client_kind"] = snap.get("kind") or d.get("client_kind")
    ttc = d["total_ttc_cents"]
    net_paid = d["paid_cents"] - d["refunded_cents"]
    if d["type"] == "facture":
        d["remaining_cents"] = ttc - d["credited_cents"] - net_paid
    elif d["type"] == "avoir":
        d["remaining_cents"] = ttc - d["paid_cents"]  # reste à rembourser
    else:
        d["remaining_cents"] = 0
    d["net_paid_cents"] = net_paid
    code, label, tone = _status(d, ref)
    d.update(status=code, status_label=label, status_tone=tone)
    d["overdue_days"] = 0
    if code == "en_retard" and d.get("due_date"):
        d["overdue_days"] = (ref - date.fromisoformat(d["due_date"])).days
    d["type_label"] = doc_title(d)
    d["display_number"] = d["number"] or "Brouillon"
    return d


def _status(d: dict[str, Any], ref: date) -> tuple[str, str, str]:
    if not d.get("number"):
        return "brouillon", "Brouillon", "outline"
    iso = ref.isoformat()
    if d["type"] == "devis":
        if d.get("decision") == "refuse":
            return "refuse", "Refusé", "bad"
        if d.get("decision") == "accepte":
            return ("facture", "Facturé", "good") if d.get("has_final_invoice") else ("accepte", "Accepté", "good")
        if d.get("valid_until") and d["valid_until"] < iso:
            return "expire", "Expiré", "warn"
        if d.get("sent_at"):
            return "envoye", "Envoyé", "info"
        return "emis", "À envoyer", "accent"
    if d["type"] == "avoir":
        if d["paid_cents"] >= d["total_ttc_cents"] > 0:
            return "rembourse", "Remboursé", "good"
        if d["paid_cents"] > 0:
            return "partiel", "Remboursement partiel", "warn"
        return "emis", "Émis", "info"
    remaining = d["remaining_cents"]
    if remaining < 0:
        return "trop_percu", "Trop-perçu à rembourser", "warn"
    if remaining == 0:
        if d["credited_cents"] >= d["total_ttc_cents"] and d["net_paid_cents"] == 0:
            return "annulee", "Annulée par avoir", "outline"
        return "payee", "Payée", "good"
    if d.get("due_date") and d["due_date"] < iso:
        return "en_retard", "En retard", "bad"
    if d["net_paid_cents"] > 0:
        return "partielle", "Partiellement payée", "warn"
    if d.get("sent_at"):
        return "envoyee", "Envoyée", "info"
    return "emise", "À envoyer", "accent"


def doc_title(d: dict[str, Any]) -> str:
    if d["type"] == "facture" and d.get("kind") == "acompte":
        return "Facture d'acompte"
    if d["type"] == "facture" and d.get("kind") == "solde":
        return "Facture de solde"
    return TYPE_LABELS[d["type"]]


def _raw_doc(doc_id: int, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    if conn is not None:
        r = conn.execute("SELECT * FROM factures_documents WHERE id = ?", (doc_id,)).fetchone()
        found = dict(r) if r else None
    else:
        found = db.row("SELECT * FROM factures_documents WHERE id = ?", [doc_id])
    if not found:
        raise NotFound("Document introuvable")
    return found


def get_lines(doc_id: int) -> list[dict[str, Any]]:
    return db.rows("SELECT * FROM factures_lines WHERE document_id = ? ORDER BY position, id", [doc_id])


def get_document(doc_id: int, ref: date | None = None) -> dict[str, Any]:
    found = db.row(_ENRICH + " WHERE d.id = ?", [doc_id])
    if not found:
        raise NotFound("Document introuvable")
    d = _enrich(found, ref)
    d["lines"] = get_lines(doc_id)
    d["totals"] = compute_totals(d["lines"], d["vat_regime"])
    d["payments"] = db.rows("SELECT * FROM factures_payments WHERE document_id = ? ORDER BY paid_on, id", [doc_id])
    d["children"] = [_enrich(c, ref) for c in db.rows(_ENRICH + " WHERE d.source_id = ? ORDER BY d.id", [doc_id])]
    d["client"] = json.loads(d["client_json"]) if d.get("client_json") else (
        db.row("SELECT * FROM factures_clients WHERE id = ?", [d["client_id"]]) if d.get("client_id") else None)
    d["issuer"] = json.loads(d["issuer_json"]) if d.get("issuer_json") else st.issuer_snapshot()
    return d


def list_documents(type: str | None = None, status: str | None = None, q: str = "", client_id: int | None = None,
                   year: int | None = None, ref: date | None = None) -> list[dict[str, Any]]:
    where, params = [], []
    if type:
        where.append("d.type = ?")
        params.append(type)
    if client_id:
        where.append("d.client_id = ?")
        params.append(client_id)
    if year:
        where.append("(d.year = ? OR (d.number IS NULL AND substr(d.created_at, 1, 4) = ?))")
        params += [year, str(year)]
    if q:
        where.append("(d.number LIKE ? OR d.subject LIKE ? OR c.name LIKE ? OR d.client_json LIKE ?)")
        params += [f"%{q}%"] * 4
    sql = _ENRICH + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY (d.number IS NOT NULL), COALESCE(d.issue_date, d.created_at) DESC, d.id DESC"
    docs = [_enrich(r, ref) for r in db.rows(sql, params)]
    if status:
        wanted = set(status.split(","))
        docs = [d for d in docs if d["status"] in wanted]
    return docs


def _clean_doc_fields(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in DOC_TEXT_FIELDS:
        if key in data:
            out[key] = str(data[key] or "").strip()
    for key, label in DOC_DATE_FIELDS.items():
        if key in data:
            out[key] = _date(data[key], label)
    if "client_id" in data:
        cid = data["client_id"]
        if cid in (None, "", 0):
            out["client_id"] = None
        else:
            try:
                out["client_id"] = int(cid)
            except (TypeError, ValueError) as exc:
                raise FacturesError("Client invalide") from exc
            if not db.row("SELECT id FROM factures_clients WHERE id = ?", [out["client_id"]]):
                raise FacturesError("Client introuvable")
    return out


def _write_lines(conn: sqlite3.Connection, doc_id: int, lines: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM factures_lines WHERE document_id = ?", (doc_id,))
    for ln in lines:
        cols = list(ln)
        conn.execute(f"INSERT INTO factures_lines (document_id, {', '.join(cols)}) VALUES (?, {', '.join('?' * len(cols))})",
                     (doc_id, *[ln[c] for c in cols]))


def _store_totals(conn: sqlite3.Connection, doc_id: int, regime: str) -> dict[str, Any]:
    lines = [dict(r) for r in conn.execute("SELECT * FROM factures_lines WHERE document_id = ?", (doc_id,))]
    totals = compute_totals(lines, regime)
    conn.execute("UPDATE factures_documents SET total_ht_cents = ?, total_tva_cents = ?, total_ttc_cents = ?, "
                 "vat_regime = ?, updated_at = datetime('now', 'localtime') WHERE id = ?",
                 (totals["ht_cents"], totals["tva_cents"], totals["ttc_cents"], regime, doc_id))
    return totals


def create_document(type: str, data: dict[str, Any] | None = None, *, kind: str = "standard",
                    source_id: int | None = None, deposit_pct: str | None = None) -> dict[str, Any]:
    if type not in TYPES:
        raise FacturesError("Type de document inconnu")
    data = dict(data or {})
    s = st.load()
    regime = s["vat_regime"]
    fields = _clean_doc_fields(data)
    lines = _clean_lines(data.get("lines") or [], regime, s["default_nature"])
    with db.tx() as conn:
        cur = conn.execute("INSERT INTO factures_documents (type, kind, source_id, deposit_pct, vat_regime) "
                           "VALUES (?, ?, ?, ?, ?)", (type, kind, source_id, deposit_pct, regime))
        doc_id = cur.lastrowid
        if fields:
            conn.execute(f"UPDATE factures_documents SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                         (*fields.values(), doc_id))
        _write_lines(conn, doc_id, lines)
        _store_totals(conn, doc_id, regime)
    return get_document(doc_id)


def update_document(doc_id: int, data: dict[str, Any]) -> dict[str, Any]:
    doc = _raw_doc(doc_id)
    if doc["number"]:
        raise Locked(f"{doc['number']} est validé : il n'est plus modifiable. Corrige-le par un avoir.")
    s = st.load()
    regime = s["vat_regime"]
    fields = _clean_doc_fields(data)
    lines = _clean_lines(data["lines"], regime, s["default_nature"]) if "lines" in data else None
    with db.tx() as conn:
        if fields:
            conn.execute(f"UPDATE factures_documents SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                         (*fields.values(), doc_id))
        if lines is not None:
            _write_lines(conn, doc_id, lines)
        elif regime != doc["vat_regime"]:
            # le régime a changé dans les réglages : on recalcule les lignes du brouillon
            current = [dict(r) for r in conn.execute("SELECT * FROM factures_lines WHERE document_id = ?", (doc_id,))]
            _write_lines(conn, doc_id, _clean_lines(current, regime, s["default_nature"]))
        _store_totals(conn, doc_id, regime)
    return get_document(doc_id)


def delete_document(doc_id: int) -> None:
    doc = _raw_doc(doc_id)
    if doc["number"]:
        raise Locked(f"{doc['number']} est validé : la numérotation doit rester continue, il ne peut pas être supprimé.")
    with db.tx() as conn:
        conn.execute("UPDATE factures_documents SET source_id = NULL WHERE source_id = ? AND number IS NULL", (doc_id,))
        conn.execute("DELETE FROM factures_documents WHERE id = ?", (doc_id,))


def readiness(doc_id: int) -> dict[str, list[str]]:
    """Ce qui bloque (errors) ou mérite attention (warnings) avant validation."""
    d = get_document(doc_id)
    s = st.load()
    errors, warns = [], []
    missing = st.missing_for_validation(s)
    if missing:
        errors.append("Réglages émetteur incomplets : " + ", ".join(missing) + ".")
    if not d["client_id"]:
        errors.append("Choisis un client.")
    if not d["lines"]:
        errors.append("Ajoute au moins une ligne.")
    if d["type"] == "avoir":
        if d["total_ttc_cents"] <= 0:
            errors.append("Le montant d'un avoir doit être positif.")
        if d["source_id"]:
            src = get_document(d["source_id"])
            room = src["total_ttc_cents"] - src["credited_cents"]
            if d["total_ttc_cents"] > room:
                errors.append(f"L'avoir dépasse le montant restant à créditer sur {src['number']} ({fmt_eur(room)}).")
        else:
            errors.append("Un avoir doit être rattaché à une facture.")
    elif d["total_ttc_cents"] < 0:
        errors.append("Le total ne peut pas être négatif (utilise un avoir).")
    if d["type"] == "facture" and d["total_ttc_cents"] == 0 and d["lines"]:
        warns.append("Le total de la facture est nul.")
    for key in ("issue_date",):
        if d.get(key) and d[key] > today().isoformat():
            errors.append("La date d'émission ne peut pas être dans le futur.")
    if d.get("due_date") and d.get("issue_date") and d["due_date"] < d["issue_date"]:
        errors.append("L'échéance est antérieure à la date d'émission.")
    c = d.get("client") or {}
    if c.get("kind") == "pro" and d["type"] != "devis":
        if not c.get("siren"):
            warns.append("Client professionnel sans SIREN : mention obligatoire sur les factures depuis la réforme 2026.")
        if not (c.get("address") and c.get("city")):
            warns.append("Adresse de facturation du client incomplète.")
    if any(ln["unit_price_cents"] == 0 for ln in d["lines"]):
        warns.append("Une ligne a un prix unitaire à 0.")
    return {"errors": errors, "warnings": warns + st.warnings(s)}


def validate_document(doc_id: int, issue_date: Any = None, archive: bool = True) -> dict[str, Any]:
    """Attribue le numéro définitif et fige le document. Transaction sérialisée (BEGIN IMMEDIATE)."""
    pre = _raw_doc(doc_id)
    if pre["number"]:
        raise Locked(f"Déjà validé sous le numéro {pre['number']}")
    if issue_date not in (None, ""):
        update_document(doc_id, {"issue_date": issue_date})
    problems = readiness(doc_id)["errors"]
    if problems:
        raise FacturesError(" ".join(problems))
    s = st.load()
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        doc = _raw_doc(doc_id, conn)
        if doc["number"]:
            raise Locked(f"Déjà validé sous le numéro {doc['number']}")
        issue = date.fromisoformat(doc["issue_date"]) if doc["issue_date"] else today()
        if issue > today():
            raise FacturesError("La date d'émission ne peut pas être dans le futur.")
        last = conn.execute("SELECT MAX(issue_date) FROM factures_documents WHERE type = ? AND number IS NOT NULL",
                            (doc["type"],)).fetchone()[0]
        if last and issue.isoformat() < last:
            raise FacturesError(f"Numérotation chronologique : la date d'émission ne peut pas précéder celle du "
                                f"dernier document validé ({date.fromisoformat(last).strftime('%d/%m/%Y')}).")
        seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM factures_documents WHERE type = ? AND year = ?",
                           (doc["type"], issue.year)).fetchone()[0]
        number = f"{PREFIX[doc['type']]}-{issue.year}-{seq:03d}"
        due, valid_until, service_date = doc["due_date"], doc["valid_until"], doc["service_date"]
        if doc["type"] == "facture" and not due:
            due = (issue + timedelta(days=int(s["payment_days"]))).isoformat()
        if doc["type"] == "devis" and not valid_until:
            valid_until = (issue + timedelta(days=int(s["quote_validity_days"]))).isoformat()
        if doc["type"] != "devis" and not service_date:
            service_date = issue.isoformat()
        if doc["type"] == "avoir":
            due = None
        # lignes et totaux recalculés une dernière fois avant de figer
        lines = [dict(r) for r in conn.execute("SELECT * FROM factures_lines WHERE document_id = ?", (doc_id,))]
        _write_lines(conn, doc_id, _clean_lines(lines, s["vat_regime"], s["default_nature"]))
        _store_totals(conn, doc_id, s["vat_regime"])
        client = conn.execute("SELECT * FROM factures_clients WHERE id = ?", (doc["client_id"],)).fetchone()
        client_snap = {k: dict(client)[k] for k in CLIENT_FIELDS if k not in ("notes", "external_ref")}
        client_snap["id"] = client["id"]
        if not doc["delivery_address"] and client_snap.get("delivery_address"):
            delivery = client_snap["delivery_address"]
        else:
            delivery = doc["delivery_address"]
        conn.execute(
            "UPDATE factures_documents SET number = ?, year = ?, seq = ?, issue_date = ?, due_date = ?, "
            "valid_until = ?, service_date = ?, delivery_address = ?, issuer_json = ?, client_json = ?, "
            "validated_at = ?, updated_at = datetime('now', 'localtime') WHERE id = ?",
            (number, issue.year, seq, issue.isoformat(), due, valid_until, service_date, delivery,
             json.dumps(st.issuer_snapshot(s), ensure_ascii=False), json.dumps(client_snap, ensure_ascii=False),
             _now(), doc_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    if archive:
        try:
            from . import export
            export.archive(doc_id)
        except Exception:  # l'archive PDF ne doit jamais bloquer la validation
            log.exception("Archivage PDF impossible pour le document %s", doc_id)
    return get_document(doc_id)


def mark_sent(doc_id: int) -> dict[str, Any]:
    doc = _raw_doc(doc_id)
    if not doc["number"]:
        raise FacturesError("Valide le document avant de l'envoyer.")
    if not doc["sent_at"]:
        db.execute("UPDATE factures_documents SET sent_at = ? WHERE id = ?", [_now(), doc_id])
    return get_document(doc_id)


def set_decision(doc_id: int, decision: str | None) -> dict[str, Any]:
    doc = _raw_doc(doc_id)
    if doc["type"] != "devis":
        raise FacturesError("Seul un devis s'accepte ou se refuse.")
    if not doc["number"]:
        raise FacturesError("Valide le devis avant d'enregistrer la réponse du client.")
    if decision not in ("accepte", "refuse", None, ""):
        raise FacturesError("Décision inconnue")
    if not decision:
        linked = db.row("SELECT COUNT(*) AS n FROM factures_documents WHERE source_id = ? AND number IS NOT NULL",
                        [doc_id])
        if linked and linked["n"]:
            raise Locked("Ce devis a déjà été facturé.")
    db.execute("UPDATE factures_documents SET decision = ?, decided_at = ?, sent_at = COALESCE(sent_at, ?) WHERE id = ?",
               [decision or None, _now() if decision else None, _now(), doc_id])
    return get_document(doc_id)


def _copy_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = ("catalog_id", "label", "description", "quantity", "unit", "unit_price_cents", "discount_pct",
            "vat_rate", "nature")
    return [{k: ln[k] for k in keys} for ln in lines]


def invoice_from_quote(doc_id: int, mode: str = "total", pct: Any = None) -> dict[str, Any]:
    """Devis accepté -> facture (copie des lignes), facture d'acompte (x %) ou facture de solde."""
    q = get_document(doc_id)
    if q["type"] != "devis" or not q["number"]:
        raise FacturesError("Seul un devis validé peut être facturé.")
    if q["decision"] != "accepte":
        raise FacturesError("Le devis doit d'abord être marqué comme accepté.")
    if q["has_final_invoice"]:
        raise Locked("Ce devis a déjà une facture finale.")
    base = {"client_id": q["client_id"], "subject": q["subject"], "delivery_address": q["delivery_address"],
            "notes": q["notes"], "service_date": q["service_date"], "service_end": q["service_end"]}
    deposits = [c for c in q["children"] if c["type"] == "facture" and c["kind"] == "acompte" and c["number"]]
    if mode == "acompte":
        try:
            p = dec(pct)
        except ValueError as exc:
            raise FacturesError("Pourcentage d'acompte illisible") from exc
        if not Decimal(0) < p < HUNDRED:
            raise FacturesError("L'acompte doit être compris entre 0 et 100 %.")
        groups: dict[tuple[str, str], int] = {}
        for ln in q["lines"]:
            key = (ln["nature"], ln["vat_rate"])
            groups[key] = groups.get(key, 0) + ln["total_ht_cents"]
        lines = []
        for (nature, rate), ht in groups.items():
            suffix = f" (TVA {fmt_pct(rate)})" if q["vat_regime"] == "assujetti" and len(groups) > 1 else ""
            lines.append({"label": f"Acompte de {fmt_pct(p)} sur le devis {q['number']}{suffix}",
                          "description": q["subject"], "quantity": "1", "unit": "forfait",
                          "unit_price_cents": round_int(Decimal(ht) * p / HUNDRED), "discount_pct": "0",
                          "vat_rate": rate, "nature": nature})
        return create_document("facture", {**base, "lines": lines}, kind="acompte", source_id=doc_id,
                               deposit_pct=norm_dec_str(p, 2))
    if mode not in ("total", "solde"):
        raise FacturesError("Mode de facturation inconnu")
    lines = _copy_lines(q["lines"])
    kind = "standard"
    if deposits:
        kind = "solde"
        for dep in deposits:
            for ln in get_lines(dep["id"]):
                lines.append({"label": f"Acompte déjà facturé ({dep['number']} du {date.fromisoformat(dep['issue_date']).strftime('%d/%m/%Y')})",
                              "description": "", "quantity": "1", "unit": "", "discount_pct": "0",
                              "unit_price_cents": -ln["total_ht_cents"], "vat_rate": ln["vat_rate"],
                              "nature": ln["nature"]})
    return create_document("facture", {**base, "lines": lines}, kind=kind, source_id=doc_id)


def credit_note(doc_id: int) -> dict[str, Any]:
    """Facture validée -> brouillon d'avoir (copie intégrale des lignes, à ajuster pour un avoir partiel)."""
    inv = get_document(doc_id)
    if inv["type"] != "facture" or not inv["number"]:
        raise FacturesError("Un avoir se crée à partir d'une facture validée.")
    if inv["credited_cents"] >= inv["total_ttc_cents"]:
        raise Locked("Cette facture est déjà entièrement créditée.")
    lines = _copy_lines(inv["lines"])
    data = {"client_id": inv["client_id"], "subject": f"Avoir sur la facture {inv['number']}",
            "service_date": inv["service_date"], "service_end": inv["service_end"],
            "delivery_address": inv["delivery_address"], "lines": lines}
    return create_document("avoir", data, source_id=doc_id)


def duplicate(doc_id: int) -> dict[str, Any]:
    d = get_document(doc_id)
    if d["type"] == "avoir":
        raise FacturesError("Un avoir ne se duplique pas : crée-le depuis la facture concernée.")
    data = {"client_id": d["client_id"], "subject": d["subject"], "notes": d["notes"],
            "delivery_address": "" if d["number"] else d["delivery_address"], "lines": _copy_lines(d["lines"])}
    return create_document(d["type"], data)


# --------------------------------------------------------------------------------------------- paiements

def add_payment(doc_id: int, amount: Any, paid_on: Any = None, method: str = "virement", reference: str = "",
                note: str = "") -> dict[str, Any]:
    d = get_document(doc_id)
    if not d["number"]:
        raise FacturesError("Valide le document avant d'enregistrer un paiement.")
    if d["type"] == "devis":
        raise FacturesError("Un devis ne reçoit pas de paiement : émets une facture (ou une facture d'acompte).")
    try:
        cents = to_cents(amount)
    except ValueError as exc:
        raise FacturesError("Montant illisible") from exc
    if cents <= 0:
        raise FacturesError("Le montant doit être positif.")
    if method not in st.PAYMENT_METHODS:
        raise FacturesError("Moyen de paiement inconnu")
    when = _date(paid_on, "date de paiement") or today().isoformat()
    if when > today().isoformat():
        raise FacturesError("La date d'encaissement ne peut pas être dans le futur.")
    room = d["remaining_cents"]
    if cents > room:
        what = "reste à rembourser" if d["type"] == "avoir" else "reste à payer"
        raise FacturesError(f"Montant supérieur au {what} ({fmt_eur(max(room, 0))}).")
    db.execute("INSERT INTO factures_payments (document_id, paid_on, amount_cents, method, reference, note) "
               "VALUES (?, ?, ?, ?, ?, ?)", [doc_id, when, cents, method, str(reference or "").strip(),
                                             str(note or "").strip()])
    return get_document(doc_id)


def delete_payment(payment_id: int) -> dict[str, Any]:
    p = db.row("SELECT * FROM factures_payments WHERE id = ?", [payment_id])
    if not p:
        raise NotFound("Paiement introuvable")
    db.execute("DELETE FROM factures_payments WHERE id = ?", [payment_id])
    return get_document(p["document_id"])


# --------------------------------------------------------------------------------------------- vues agrégées

def overdue_invoices(ref: date | None = None) -> list[dict[str, Any]]:
    return [d for d in list_documents(type="facture", ref=ref) if d["status"] == "en_retard"]


def pending_quotes(ref: date | None = None) -> list[dict[str, Any]]:
    return [d for d in list_documents(type="devis", ref=ref) if d["status"] in ("emis", "envoye")]


def overview(ref: date | None = None) -> dict[str, Any]:
    ref = ref or today()
    invoices = [d for d in list_documents(type="facture", ref=ref) if d["number"]]
    open_ = [d for d in invoices if d["remaining_cents"] > 0]
    overdue = [d for d in open_ if d["status"] == "en_retard"]
    quotes = pending_quotes(ref)
    return {
        "receivable_cents": sum(d["remaining_cents"] for d in open_),
        "receivable_count": len(open_),
        "overdue_cents": sum(d["remaining_cents"] for d in overdue),
        "overdue_count": len(overdue),
        "quotes_cents": sum(d["total_ttc_cents"] for d in quotes),
        "quotes_count": len(quotes),
        "drafts_count": db.row("SELECT COUNT(*) AS n FROM factures_documents WHERE number IS NULL")["n"],
    }


def search(q: str) -> list[dict[str, Any]]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    out = []
    for d in list_documents(q=q)[:8]:
        out.append({"title": f"{d['type_label']} {d['display_number']}",
                    "subtitle": " · ".join(x for x in (d.get("client_name") or "Sans client",
                                                        fmt_eur(d["total_ttc_cents"]), d["status_label"]) if x),
                    "url": f"/factures/doc/{d['id']}"})
    for c in list_clients(q)[:5]:
        out.append({"title": c["name"], "subtitle": f"Client · {c['doc_count']} document(s)",
                    "url": f"/factures/clients?id={c['id']}"})
    return out
