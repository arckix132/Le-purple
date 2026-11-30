"""Micro-entreprise : CA encaissé, cotisations estimées, plafonds, seuils de TVA, livre des recettes.

Les micro-entrepreneurs déclarent le chiffre d'affaires ENCAISSÉ (pas facturé), ventilé par catégorie.
Tous les taux et seuils ci-dessous sont des valeurs par défaut DATÉES, modifiables dans les réglages :
ils changent régulièrement, il faut les vérifier sur autoentrepreneur.urssaf.fr et impots.gouv.fr.
"""
from __future__ import annotations

import calendar
import csv
import io
import json
from datetime import date
from decimal import Decimal
from typing import Any

from jos import db

from . import settings as st
from .money import HUNDRED, dec, fmt_dec, round_int

# --------------------------------------------------------------------------------------------- taux datés

RATES_2026: dict[str, Any] = {
    "valid_from": "2026-01-01",
    "source": "autoentrepreneur.urssaf.fr — à vérifier",
    # Cotisations sociales, en % du CA encaissé.
    # BNC (professions libérales non réglementées, SSI) : 24,6 % depuis le 01/07/2024, 26,1 % au 01/01/2026.
    "social": {"vente": "12.3", "bic": "21.2", "bnc": "26.1"},
    # Contribution à la formation professionnelle (commerçant 0,1 %, libéral 0,2 %, artisan 0,3 %).
    "cfp": {"vente": "0.1", "bic": "0.1", "bnc": "0.2"},
    # Versement libératoire de l'impôt sur le revenu (sur option).
    "vl": {"vente": "1", "bic": "1.7", "bnc": "2.2"},
    # ACRE : exonération partielle des cotisations sociales (pas de la CFP ni du VL),
    # jusqu'à la fin du 3e trimestre civil suivant le début d'activité.
    # 25 % pour les débuts d'activité depuis le 01/07/2025, 50 % avant.
    "acre_reduction": "25",
    "acre_reduction_before_2025_07": "50",
}

THRESHOLDS_2026: dict[str, Any] = {
    "valid_from": "2026-01-01",
    "source": "impots.gouv.fr / autoentrepreneur.urssaf.fr — à vérifier",
    # Plafonds de CA du régime micro (en €, CA annuel).
    "micro_total": 188700,       # vente de marchandises (et total en cas d'activité mixte)
    "micro_services": 77700,     # prestations de services (BIC + BNC)
    # Franchise en base de TVA : seuil de base et seuil majoré.
    "tva_total": 85000,
    "tva_total_majore": 93500,
    "tva_services": 37500,
    "tva_services_majore": 41250,
}

NATURE_KEYS = ("vente", "bic", "bnc")
MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def effective_rates(s: dict[str, Any] | None = None) -> dict[str, Any]:
    s = s or st.load()
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in RATES_2026.items()}
    for key, value in (s.get("rates") or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key].update({n: str(v) for n, v in value.items() if n in NATURE_KEYS and str(v).strip() != ""})
        elif key in out and value not in (None, ""):
            out[key] = str(value)
    return out


def effective_thresholds(s: dict[str, Any] | None = None) -> dict[str, Any]:
    s = s or st.load()
    out = dict(THRESHOLDS_2026)
    for key, value in (s.get("thresholds") or {}).items():
        if key in out and str(value).strip() not in ("", "None"):
            out[key] = int(dec(value))
    return out


# --------------------------------------------------------------------------------------------- périodes

def _last_day(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def _month_after(d: date) -> tuple[int, int]:
    return (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)


def deadline_for(period_end: date) -> date:
    """Date limite de déclaration : dernier jour du mois qui suit la fin de période (mensuelle ou trimestrielle)."""
    return _last_day(*_month_after(period_end))


def periods(year: int, freq: str) -> list[dict[str, Any]]:
    out = []
    if freq == "mensuelle":
        for m in range(1, 13):
            start, end = date(year, m, 1), _last_day(year, m)
            out.append({"label": f"{MONTHS[m - 1]} {year}", "start": start, "end": end, "deadline": deadline_for(end)})
    else:
        for q in range(4):
            start, end = date(year, 3 * q + 1, 1), _last_day(year, 3 * q + 3)
            out.append({"label": f"T{q + 1} {year}", "start": start, "end": end, "deadline": deadline_for(end)})
    return out


def next_declaration(ref: date, freq: str) -> dict[str, Any]:
    """Première déclaration dont la date limite n'est pas passée."""
    for y in (ref.year - 1, ref.year):
        for p in periods(y, freq):
            if p["deadline"] >= ref:
                return {**p, "days_left": (p["deadline"] - ref).days, "open": p["end"] >= ref}
    raise AssertionError("inatteignable")


def acre_window(s: dict[str, Any]) -> tuple[date, date] | None:
    if not s.get("acre") or not s.get("acre_start"):
        return None
    start = date.fromisoformat(s["acre_start"])
    q = (start.month - 1) // 3 + 3  # 3e trimestre civil suivant
    y = start.year + q // 4
    q %= 4
    return start, _last_day(y, 3 * q + 3)


def acre_reduction(s: dict[str, Any], rates: dict[str, Any]) -> Decimal:
    window = acre_window(s)
    if not window:
        return Decimal(0)
    if window[0] < date(2025, 7, 1):
        return dec(rates.get("acre_reduction_before_2025_07", "50"))
    return dec(rates.get("acre_reduction", "25"))


# --------------------------------------------------------------------------------------------- encaissements

def _allocate(amount: int, weights: dict[str, int]) -> dict[str, int]:
    """Répartit `amount` centimes au prorata des poids (méthode du plus fort reste, somme exacte)."""
    weights = {k: max(v, 0) for k, v in weights.items()}
    total = sum(weights.values())
    if total == 0 or amount == 0:
        key = next(iter(weights), "bnc")
        return {key: amount}
    sign = -1 if amount < 0 else 1
    amount = abs(amount)
    raw = {k: Decimal(amount) * w / total for k, w in weights.items()}
    out = {k: int(v) for k, v in raw.items()}
    rest = amount - sum(out.values())
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[:rest]:
        out[k] += 1
    return {k: sign * v for k, v in out.items() if v}


def encashments(start: date, end: date) -> list[dict[str, Any]]:
    """Livre des recettes : une ligne par paiement et par nature (remboursements d'avoir en négatif).

    `amount_cents` = part encaissée (TTC), `ht_cents` = part hors taxe, base du CA à déclarer.
    """
    pays = db.rows("""
        SELECT p.*, d.id AS doc_id, d.type AS doc_type, d.number, d.subject, d.client_json, d.total_ht_cents,
               d.total_ttc_cents, s.number AS source_number
        FROM factures_payments p
        JOIN factures_documents d ON d.id = p.document_id
        LEFT JOIN factures_documents s ON s.id = d.source_id
        WHERE p.paid_on BETWEEN ? AND ? AND d.number IS NOT NULL
        ORDER BY p.paid_on, p.id""", [start.isoformat(), end.isoformat()])
    natures_cache: dict[int, dict[str, int]] = {}
    labels_cache: dict[int, str] = {}
    rows = []
    for p in pays:
        did = p["doc_id"]
        if did not in natures_cache:
            weights: dict[str, int] = {}
            lines = db.rows("SELECT nature, label, total_ht_cents FROM factures_lines WHERE document_id = ? "
                            "ORDER BY position", [did])
            for ln in lines:
                weights[ln["nature"]] = weights.get(ln["nature"], 0) + ln["total_ht_cents"]
            natures_cache[did] = weights
            labels_cache[did] = p["subject"] or (lines[0]["label"] if lines else "")
        sign = -1 if p["doc_type"] == "avoir" else 1
        ttc = sign * p["amount_cents"]
        ht = ttc if p["total_ttc_cents"] in (0, p["total_ht_cents"]) else round_int(
            Decimal(ttc) * p["total_ht_cents"] / p["total_ttc_cents"])
        ht_split = _allocate(ht, natures_cache[did])
        ttc_split = _allocate(ttc, {k: abs(v) for k, v in ht_split.items()}) if len(ht_split) > 1 else {
            next(iter(ht_split)): ttc}
        client = json.loads(p["client_json"] or "{}").get("name", "")
        ref = p["number"] + (f" (rembourse {p['source_number']})" if p["doc_type"] == "avoir" and p["source_number"] else "")
        for nature, part in ht_split.items():
            rows.append({
                "date": p["paid_on"], "doc_id": did, "number": p["number"], "reference": ref,
                "doc_type": p["doc_type"], "client": client, "nature": nature,
                "nature_label": st.NATURES_SHORT[nature], "label": labels_cache[did],
                "amount_cents": ttc_split.get(nature, 0), "ht_cents": part,
                "method": st.PAYMENT_METHODS.get(p["method"], p["method"]), "payment_ref": p["reference"],
            })
    return rows


def ca_by_nature(rows: list[dict[str, Any]]) -> dict[str, int]:
    out = {k: 0 for k in NATURE_KEYS}
    for r in rows:
        out[r["nature"]] += r["ht_cents"]
    return out


def cotisations(ca: dict[str, int], s: dict[str, Any], rates: dict[str, Any], period_end: date) -> dict[str, Any]:
    """Cotisations estimées d'une période (centimes). ACRE appliquée si la période se termine dans la fenêtre."""
    window = acre_window(s)
    acre = bool(window and window[0] <= period_end <= window[1])
    reduction = acre_reduction(s, rates) if acre else Decimal(0)
    out = {"social": 0, "cfp": 0, "vl": 0, "acre": acre, "by_nature": {}}
    for n in NATURE_KEYS:
        base = Decimal(ca.get(n, 0))
        social_rate = dec(rates["social"][n]) * (HUNDRED - reduction) / HUNDRED
        social = round_int(base * social_rate / HUNDRED)
        cfp = round_int(base * dec(rates["cfp"][n]) / HUNDRED)
        vl = round_int(base * dec(rates["vl"][n]) / HUNDRED) if s.get("versement_liberatoire") else 0
        out["social"] += social
        out["cfp"] += cfp
        out["vl"] += vl
        out["by_nature"][n] = {"rate": fmt_dec(social_rate, 2), "social": social, "cfp": cfp, "vl": vl}
    out["total"] = out["social"] + out["cfp"] + out["vl"]
    return out


def _prorata(year: int, s: dict[str, Any]) -> Decimal:
    """L'année du début d'activité, plafonds et seuils sont ajustés au prorata du temps d'activité."""
    start = s.get("activity_start")
    if not start:
        return Decimal(1)
    d = date.fromisoformat(start)
    if d.year != year:
        return Decimal(1)
    days_year = 366 if calendar.isleap(year) else 365
    return Decimal((date(year, 12, 31) - d).days + 1) / days_year


def _gauge(label: str, value: int, limit_eur: int, prorata: Decimal, hint: str, majore_eur: int | None = None) -> dict:
    limit = round_int(Decimal(limit_eur) * 100 * prorata)
    majore = round_int(Decimal(majore_eur) * 100 * prorata) if majore_eur else None
    pct = float(Decimal(value) / limit * 100) if limit else 0.0
    if majore and value > majore:
        level = "bad"
    elif value > limit:
        level = "bad" if not majore else "warn"
    elif pct >= 80:
        level = "warn"
    else:
        level = "good"
    return {"label": label, "value_cents": value, "limit_cents": limit, "majore_cents": majore,
            "pct": round(min(pct, 100.0), 1), "pct_raw": round(pct, 1), "level": level, "hint": hint,
            "majore_pct": round(float(Decimal(majore) / Decimal(limit) * 100), 1) if majore else None}


def thresholds_status(ca: dict[str, int], year: int, s: dict[str, Any]) -> dict[str, Any]:
    th = effective_thresholds(s)
    prorata = _prorata(year, s)
    total = sum(ca.values())
    services = ca["bic"] + ca["bnc"]
    gauges = [
        _gauge("Plafond micro — CA total", total, th["micro_total"], prorata,
               "Au-delà deux années de suite, sortie du régime micro."),
        _gauge("Plafond micro — services", services, th["micro_services"], prorata,
               "Prestations de services BIC + BNC."),
        _gauge("Franchise TVA — CA total", total, th["tva_total"], prorata,
               "Seuil de base, puis seuil majoré (repère).", th["tva_total_majore"]),
        _gauge("Franchise TVA — services", services, th["tva_services"], prorata,
               "Seuil de base, puis seuil majoré (repère).", th["tva_services_majore"]),
    ]
    alerts = []
    if gauges[0]["level"] == "bad" or gauges[1]["level"] == "bad":
        alerts.append(("bad", "Plafond du régime micro dépassé cette année : si cela se répète l'an prochain, "
                              "tu bascules au régime réel. À anticiper avec l'URSSAF ou un comptable."))
    for g in gauges[2:]:
        if g["majore_cents"] and g["value_cents"] > g["majore_cents"]:
            alerts.append(("bad", f"{g['label']} : seuil majoré dépassé. La TVA est due dès le jour du dépassement : "
                                  "factures à émettre avec TVA, numéro de TVA à demander au SIE. À vérifier sur impots.gouv.fr."))
        elif g["value_cents"] > g["limit_cents"]:
            alerts.append(("warn", f"{g['label']} : seuil de base dépassé. La franchise reste acquise cette année "
                                   "tant que le seuil majoré n'est pas atteint, mais elle sera perdue au 1er janvier suivant."))
        elif g["pct_raw"] >= 80:
            alerts.append(("warn", f"{g['label']} : {fmt_dec(g['pct_raw'], 0)} % du seuil atteint."))
    return {"gauges": gauges, "alerts": alerts, "prorata": float(prorata), "values": th}


def dashboard(year: int, s: dict[str, Any] | None = None, ref: date | None = None) -> dict[str, Any]:
    s = s or st.load()
    ref = ref or date.today()
    rates = effective_rates(s)
    rows = encashments(date(year, 1, 1), date(year, 12, 31))
    months = []
    for m in range(1, 13):
        sub = [r for r in rows if int(r["date"][5:7]) == m]
        ca = ca_by_nature(sub)
        months.append({"label": MONTHS[m - 1], **ca, "total": sum(ca.values())})
    freq = s.get("declaration_frequency") or "trimestrielle"
    plist = []
    for p in periods(year, freq):
        sub = [r for r in rows if p["start"].isoformat() <= r["date"] <= p["end"].isoformat()]
        ca = ca_by_nature(sub)
        cot = cotisations(ca, s, rates, p["end"])
        if p["start"] > ref:
            state = ("a_venir", "À venir", "outline")
        elif p["end"] >= ref:
            state = ("en_cours", "En cours", "info")
        elif p["deadline"] >= ref:
            state = ("a_declarer", "À déclarer", "warn")
        else:
            state = ("passee", "Échéance passée", "")
        plist.append({**p, "ca": ca, "total": sum(ca.values()), "cotisations": cot, "state": state[0],
                      "state_label": state[1], "state_tone": state[2]})
    ca_year = ca_by_nature(rows)
    cot_year = {"social": sum(p["cotisations"]["social"] for p in plist),
                "cfp": sum(p["cotisations"]["cfp"] for p in plist),
                "vl": sum(p["cotisations"]["vl"] for p in plist)}
    cot_year["total"] = sum(cot_year.values())
    return {
        "year": year, "rows": rows, "months": months, "periods": plist, "frequency": freq,
        "ca": ca_year, "ca_total": sum(ca_year.values()), "cotisations": cot_year,
        "net_cents": sum(ca_year.values()) - cot_year["total"],
        "thresholds": thresholds_status(ca_year, year, s), "rates": rates,
        "next": next_declaration(ref, freq), "acre_window": acre_window(s),
        "acre_reduction": float(acre_reduction(s, rates)),
    }


def month_ca(y: int, m: int) -> int:
    rows = encashments(date(y, m, 1), _last_day(y, m))
    return sum(r["ht_cents"] for r in rows)


def recettes_csv(start: date, end: date) -> str:
    """Livre des recettes (obligatoire en micro) : CSV « ; » + BOM UTF-8, lisible dans Excel / Numbers."""
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Date d'encaissement", "Référence pièce", "Client", "Nature", "Désignation",
                "Montant encaissé (EUR)", "Dont HT (EUR)", "Mode de règlement", "Référence du paiement"])

    def amount(c: int) -> str:
        return f"{Decimal(c) / 100:.2f}".replace(".", ",")

    total = 0
    for r in encashments(start, end):
        w.writerow([date.fromisoformat(r["date"]).strftime("%d/%m/%Y"), r["reference"], r["client"],
                    st.NATURES[r["nature"]], r["label"], amount(r["amount_cents"]), amount(r["ht_cents"]),
                    r["method"], r["payment_ref"]])
        total += r["amount_cents"]
    w.writerow([])
    w.writerow(["Total", "", "", "", "", amount(total), "", "", ""])
    return buf.getvalue()
