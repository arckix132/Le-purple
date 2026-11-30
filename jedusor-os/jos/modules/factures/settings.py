"""Réglages de l'émetteur (stockés dans ~/JedusorOS/settings.json, section "factures")."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from jos import config

SECTION = "factures"

NATURES = {
    "vente": "Vente de marchandises (BIC)",
    "bic": "Prestations de services (BIC)",
    "bnc": "Prestations libérales (BNC)",
}
NATURES_SHORT = {"vente": "Vente BIC", "bic": "Services BIC", "bnc": "BNC"}
VAT_RATES = ["20", "10", "5.5", "2.1", "0"]
PAYMENT_METHODS = {
    "virement": "Virement",
    "especes": "Espèces",
    "paypal": "PayPal",
    "carte": "Carte bancaire",
    "cheque": "Chèque",
}
UNITS = ["unité", "forfait", "heure", "jour", "mois", "titre", "lot"]

DEFAULT_PENALTIES = (
    "En cas de retard de paiement, des pénalités sont exigibles au taux d'intérêt appliqué par la "
    "Banque centrale européenne à son opération de refinancement la plus récente, majoré de 10 points "
    "(art. L441-10 du Code de commerce)."
)
DEFAULT_RECOVERY = (
    "Indemnité forfaitaire pour frais de recouvrement due en cas de retard de paiement : 40 € "
    "(art. D441-5 du Code de commerce)."
)
DEFAULT_DISCOUNT = "Pas d'escompte pour paiement anticipé."

DEFAULTS: dict[str, Any] = {
    # Identité
    "name": "",               # nom et prénom de l'entrepreneur
    "trade_name": "",         # nom commercial
    "address": "",
    "postcode": "",
    "city": "",
    "country": "France",
    "siret": "",
    "ape": "",
    "registration": "",       # immatriculation éventuelle (ex. « RCS Caen 123 456 789 » si activité commerciale)
    "email": "",
    "phone": "",
    "website": "",
    "iban": "",
    "bic": "",
    "bank": "",
    "logo": "",               # nom du fichier dans ~/JedusorOS/factures/
    # Fiscal / social
    "vat_regime": "franchise",  # franchise | assujetti
    "vat_number": "",
    "default_nature": "bnc",
    "versement_liberatoire": False,
    "acre": False,
    "acre_start": "",
    "activity_start": "",
    "declaration_frequency": "trimestrielle",  # mensuelle | trimestrielle
    # Conditions
    "payment_days": 30,
    "quote_validity_days": 30,
    "penalties_text": DEFAULT_PENALTIES,
    "recovery_text": DEFAULT_RECOVERY,
    "discount_text": DEFAULT_DISCOUNT,
    "payment_methods_text": "Virement bancaire, PayPal, espèces.",
    "mediator": "",           # médiateur de la consommation (clients particuliers)
    "extra_mentions": "",
    "catalog_seeded": False,
    # Taux et seuils URSSAF personnalisés (sinon défauts datés de urssaf.py)
    "rates": {},
    "thresholds": {},
}

TEXT_FIELDS = [k for k, v in DEFAULTS.items() if isinstance(v, str)]
BOOL_FIELDS = ["versement_liberatoire", "acre", "catalog_seeded"]
INT_FIELDS = ["payment_days", "quote_validity_days"]


def load() -> dict[str, Any]:
    stored = config.load_settings().get(SECTION, {})
    out = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    return out


def _clean_date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"Date invalide : {text}") from exc


def save(values: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in values.items():
        if key not in DEFAULTS:
            continue
        if key in BOOL_FIELDS:
            clean[key] = bool(value)
        elif key in INT_FIELDS:
            try:
                n = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError("Nombre de jours invalide") from exc
            if not 0 <= n <= 365:
                raise ValueError("Le nombre de jours doit être entre 0 et 365")
            clean[key] = n
        elif key in ("rates", "thresholds"):
            if not isinstance(value, dict):
                raise ValueError(f"{key} : objet attendu")
            clean[key] = value
        elif key in ("acre_start", "activity_start"):
            clean[key] = _clean_date(value)
        else:
            clean[key] = str(value if value is not None else "").strip()
    if "vat_regime" in clean and clean["vat_regime"] not in ("franchise", "assujetti"):
        raise ValueError("Régime de TVA inconnu")
    if "default_nature" in clean and clean["default_nature"] not in NATURES:
        raise ValueError("Nature d'activité inconnue")
    if "declaration_frequency" in clean and clean["declaration_frequency"] not in ("mensuelle", "trimestrielle"):
        raise ValueError("Périodicité de déclaration inconnue")
    if clean.get("siret"):
        clean["siret"] = re.sub(r"\s+", "", clean["siret"])
        if not re.fullmatch(r"\d{14}", clean["siret"]):
            raise ValueError("Le SIRET doit comporter 14 chiffres")
    if clean.get("iban"):
        clean["iban"] = re.sub(r"\s+", "", clean["iban"]).upper()
    config.save_settings(SECTION, clean)
    return load()


def luhn_ok(digits: str) -> bool:
    if not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def missing_for_validation(s: dict[str, Any] | None = None) -> list[str]:
    """Mentions sans lesquelles une facture n'est pas conforme : on bloque la validation."""
    s = s or load()
    labels = {"name": "nom de l'émetteur", "address": "adresse", "postcode": "code postal",
              "city": "ville", "siret": "SIRET"}
    missing = [label for key, label in labels.items() if not str(s.get(key) or "").strip()]
    if s.get("vat_regime") == "assujetti" and not s.get("vat_number"):
        missing.append("numéro de TVA intracommunautaire")
    return missing


def warnings(s: dict[str, Any] | None = None) -> list[str]:
    s = s or load()
    out = []
    siret = s.get("siret") or ""
    if siret and not luhn_ok(siret) and not siret.startswith("356000000"):  # La Poste déroge à Luhn
        out.append("Le SIRET ne passe pas le contrôle de clé : vérifie-le sur l'avis de situation INSEE.")
    if not s.get("iban"):
        out.append("Pas d'IBAN : les factures n'indiqueront pas de coordonnées bancaires.")
    if s.get("acre") and not s.get("acre_start"):
        out.append("ACRE cochée sans date de début : les taux réduits ne seront pas appliqués.")
    return out


def logo_path(s: dict[str, Any] | None = None) -> Path | None:
    s = s or load()
    name = s.get("logo") or ""
    if not name:
        return None
    path = config.module_dir(SECTION) / Path(name).name
    return path if path.is_file() else None


def issuer_snapshot(s: dict[str, Any] | None = None) -> dict[str, Any]:
    """Coordonnées figées sur le document au moment de la validation."""
    s = s or load()
    keys = ["name", "trade_name", "address", "postcode", "city", "country", "siret", "ape", "registration",
            "email", "phone", "website", "iban", "bic", "bank", "vat_regime", "vat_number", "penalties_text",
            "recovery_text", "discount_text", "payment_methods_text", "mediator", "extra_mentions", "logo"]
    return {k: s.get(k, DEFAULTS.get(k)) for k in keys}
