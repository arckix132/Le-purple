"""Modèle d'affichage d'un document : une seule source pour l'aperçu HTML et le PDF.

Les mentions obligatoires dépendent du type de document, du régime de TVA et du type de client
(professionnel : pénalités de retard + indemnité forfaitaire de 40 €).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import settings as st
from .money import dec, fmt_dec, fmt_eur, fmt_pct
from .service import client_lines, doc_title, today

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre"]


def date_long(value: Any) -> str:
    if not value:
        return "—"
    d = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    return f"{'1er' if d.day == 1 else d.day} {MONTHS[d.month - 1]} {d.year}"


def date_short(value: Any) -> str:
    if not value:
        return "—"
    d = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    return d.strftime("%d/%m/%Y")


def fmt_siret(s: str) -> str:
    s = "".join(ch for ch in (s or "") if ch.isdigit())
    if len(s) == 14:
        return f"{s[:3]} {s[3:6]} {s[6:9]} {s[9:]}"
    if len(s) == 9:
        return f"{s[:3]} {s[3:6]} {s[6:]}"
    return s


def fmt_iban(s: str) -> str:
    s = (s or "").replace(" ", "")
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


PLURALS = {"unité": "unités", "heure": "heures", "jour": "jours", "titre": "titres", "forfait": "forfaits",
           "lot": "lots", "séance": "séances", "page": "pages", "licence": "licences", "article": "articles"}


def qty_label(quantity: Any, unit: str) -> str:
    """'2,5' + 'heure' -> '2,5 heures' (pluriel à partir de 2, comme en français)."""
    text = fmt_dec(quantity)
    unit = (unit or "").strip()
    if not unit:
        return text
    try:
        plural = abs(dec(quantity)) >= 2
    except ValueError:
        plural = False
    return f"{text} {PLURALS.get(unit, unit) if plural else unit}"


def legal_name(issuer: dict[str, Any]) -> str:
    """Un entrepreneur individuel doit faire figurer « EI » à côté de son nom (loi du 14/02/2022)."""
    name = (issuer.get("name") or "").strip()
    if not name:
        return "Nom de l'émetteur à renseigner"
    upper = name.upper()
    if upper.endswith(" EI") or "ENTREPRENEUR INDIVIDUEL" in upper:
        return name
    return f"{name} EI"


def operation_category(natures: set[str]) -> str:
    goods, services = "vente" in natures, bool(natures & {"bic", "bnc"})
    if goods and services:
        return "mixte (livraison de biens et prestation de services)"
    return "livraison de biens" if goods else "prestation de services"


def provisional_dates(d: dict[str, Any], s: dict[str, Any]) -> dict[str, str | None]:
    """Pour un brouillon : dates telles qu'elles seront si on valide aujourd'hui."""
    issue = date.fromisoformat(d["issue_date"]) if d.get("issue_date") else today()
    due = d.get("due_date") or (
        (issue + timedelta(days=int(s["payment_days"]))).isoformat() if d["type"] == "facture" else None)
    valid = d.get("valid_until") or (
        (issue + timedelta(days=int(s["quote_validity_days"]))).isoformat() if d["type"] == "devis" else None)
    service = d.get("service_date") or (issue.isoformat() if d["type"] != "devis" else None)
    return {"issue": issue.isoformat(), "due": due, "valid": valid, "service": service}


def build_view(d: dict[str, Any]) -> dict[str, Any]:
    s = st.load()
    issuer = d["issuer"]
    client = d.get("client") or {}
    is_pro = client.get("kind") == "pro"
    franchise = d["vat_regime"] == "franchise"
    draft = not d.get("number")
    dates = provisional_dates(d, s)
    natures = {ln["nature"] for ln in d["lines"]} or {s["default_nature"]}
    totals = d["totals"]
    t = d["type"]

    # ---- émetteur
    brand = (issuer.get("trade_name") or "").strip()
    headline = brand or legal_name(issuer)
    issuer_lines = []
    if brand:
        issuer_lines.append(legal_name(issuer))
    issuer_lines += [ln.strip() for ln in (issuer.get("address") or "").splitlines() if ln.strip()]
    city = " ".join(x for x in (issuer.get("postcode"), issuer.get("city")) if x)
    if city:
        issuer_lines.append(city)
    contact = [x for x in (issuer.get("email"), issuer.get("phone"), issuer.get("website")) if x]
    ids = []
    if issuer.get("siret"):
        ids.append(f"SIRET {fmt_siret(issuer['siret'])}")
    if issuer.get("ape"):
        ids.append(f"APE {issuer['ape']}")
    if issuer.get("registration"):
        ids.append(issuer["registration"])
    if not franchise and issuer.get("vat_number"):
        ids.append(f"TVA {issuer['vat_number']}")

    # ---- client
    c_lines = client_lines(client) if client else ["Client à choisir"]
    c_ids = []
    if is_pro:
        if client.get("siret"):
            c_ids.append(f"SIRET {fmt_siret(client['siret'])}")
        elif client.get("siren"):
            c_ids.append(f"SIREN {fmt_siret(client['siren'])}")
        if client.get("vat_number"):
            c_ids.append(f"TVA {client['vat_number']}")
    delivery = (d.get("delivery_address") or client.get("delivery_address") or "").strip()
    delivery_lines = [ln.strip() for ln in delivery.splitlines() if ln.strip()] if delivery else []

    # ---- en-tête du document
    meta: list[tuple[str, str]] = [("Date d'émission", date_long(dates["issue"]))]
    if t == "facture":
        meta.append(("Échéance", date_long(dates["due"])))
    if t == "devis":
        meta.append(("Valable jusqu'au", date_long(dates["valid"])))
    if t != "devis" or d.get("service_date"):
        label = "Date de livraison" if natures == {"vente"} else "Date de la prestation"
        if d.get("service_end") and d["service_end"] != dates["service"]:
            meta.append(("Période", f"du {date_short(dates['service'])} au {date_short(d['service_end'])}"))
        elif dates["service"]:
            meta.append((label if t != "devis" else "Début prévu", date_long(dates["service"])))
    if d.get("source_number"):
        meta.append(("Facture d'origine" if t == "avoir" else "Devis", d["source_number"]))

    # ---- lignes
    show_discount = any(ln["discount_pct"] not in ("0", "") for ln in d["lines"])
    show_vat = not franchise
    lines = [{
        "label": ln["label"],
        "description": ln["description"],
        "qty": qty_label(ln["quantity"], ln["unit"]),
        "pu": fmt_eur(ln["unit_price_cents"]),
        "discount": fmt_pct(ln["discount_pct"]) if ln["discount_pct"] not in ("0", "") else "",
        "vat": fmt_pct(ln["vat_rate"]),
        "total": fmt_eur(ln["total_ht_cents"]),
    } for ln in d["lines"]]

    # ---- totaux
    rows: list[tuple[str, str]] = []
    if totals["discount_cents"] > 0:
        rows.append(("Total brut HT", fmt_eur(totals["ht_cents"] + totals["discount_cents"])))
        rows.append(("Remises", fmt_eur(-totals["discount_cents"])))
    rows.append(("Total HT", fmt_eur(totals["ht_cents"])))
    if franchise:
        rows.append(("TVA", "non applicable"))
    else:
        for v in totals["vat"]:
            rows.append((f"TVA {fmt_pct(v['rate'])}" + (f" sur {fmt_eur(v['base_cents'])}" if len(totals["vat"]) > 1 else ""),
                         fmt_eur(v["amount_cents"])))
    grand_label = {"devis": "Total TTC" if not franchise else "Total", "avoir": "Montant de l'avoir"}.get(
        t, "Net à payer")
    grand = (grand_label, fmt_eur(totals["ttc_cents"]))

    # ---- mentions
    mentions: list[str] = []
    if franchise:
        mentions.append("TVA non applicable, art. 293 B du CGI.")
    if t == "avoir" and d.get("source_number"):
        mentions.append(f"Avoir se rapportant à la facture {d['source_number']} du "
                        f"{date_short(d.get('source_issue_date'))}.")
    if t == "facture" and d.get("kind") == "acompte" and d.get("source_number"):
        mentions.append(f"Facture d'acompte de {fmt_pct(d.get('deposit_pct') or 0)} sur le devis {d['source_number']}.")
    if t == "facture" and d.get("kind") == "solde" and d.get("source_number"):
        mentions.append(f"Facture de solde du devis {d['source_number']}, déduction faite des acomptes facturés.")
    if t in ("facture", "avoir"):
        mentions.append(f"Catégorie de l'opération : {operation_category(natures)}.")
    if t == "devis":
        mentions.append(f"Devis gratuit, valable jusqu'au {date_long(dates['valid'])}. "
                        "Pour l'accepter : le retourner daté et signé avec la mention « Bon pour accord ».")
        mentions.append(f"Conditions de paiement : à {s['payment_days']} jours à compter de la date de facture."
                        if int(s["payment_days"]) else "Conditions de paiement : à réception de facture.")
    if t == "facture":
        if dates["due"] == dates["issue"]:
            mentions.append("Paiement à réception de facture.")
        else:
            mentions.append(f"Paiement au plus tard le {date_long(dates['due'])}.")
        if issuer.get("discount_text"):
            mentions.append(issuer["discount_text"])
    if t in ("facture", "devis"):
        if is_pro:
            mentions.append(issuer.get("penalties_text") or st.DEFAULT_PENALTIES)
            mentions.append(issuer.get("recovery_text") or st.DEFAULT_RECOVERY)
        elif t == "facture":
            mentions.append("En cas de retard de paiement, des intérêts au taux légal pourront être appliqués.")
        if not is_pro and issuer.get("mediator"):
            mentions.append(f"Médiateur de la consommation : {issuer['mediator']}.")
    if issuer.get("extra_mentions"):
        mentions += [ln.strip() for ln in issuer["extra_mentions"].splitlines() if ln.strip()]

    # ---- règlement
    payment: list[tuple[str, str]] = []
    if t == "facture":
        if issuer.get("iban"):
            payment.append(("IBAN", fmt_iban(issuer["iban"])))
        if issuer.get("bic"):
            payment.append(("BIC", issuer["bic"]))
        if issuer.get("bank"):
            payment.append(("Banque", issuer["bank"]))
        if d.get("number"):
            payment.append(("Référence", d["number"]))
        if issuer.get("payment_methods_text"):
            payment.append(("Moyens acceptés", issuer["payment_methods_text"]))

    footer = " · ".join(x for x in (legal_name(issuer), brand,
                                    f"SIRET {fmt_siret(issuer['siret'])}" if issuer.get("siret") else "",
                                    issuer.get("email")) if x)
    logo = st.logo_path({"logo": issuer.get("logo")}) if issuer.get("logo") else None

    return {
        "id": d["id"], "type": t, "title": doc_title(d), "number": d.get("number") or "Brouillon", "draft": draft,
        "headline": headline, "issuer_lines": issuer_lines, "issuer_contact": contact, "issuer_ids": ids,
        "logo_path": str(logo) if logo else None,
        "client_label": "Client" if t == "devis" else "Facturé à", "client_lines": c_lines, "client_ids": c_ids,
        "client_email": client.get("email") or "",
        "delivery_lines": delivery_lines, "meta": meta, "subject": d.get("subject") or "",
        "show_discount": show_discount, "show_vat": show_vat, "lines": lines,
        "total_rows": rows, "grand": grand, "mentions": mentions, "payment": payment,
        "notes": d.get("notes") or "", "acceptance": t == "devis", "footer": footer,
        "filename": f"{d.get('number') or 'brouillon-' + str(d['id'])}.pdf",
    }
