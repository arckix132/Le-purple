"""Montants : centimes entiers en base, Decimal pour les calculs, jamais de float stocké."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

NBSP = " "  # espace insécable (présente dans les polices PDF standard, contrairement à l'espace fine)
ZERO = Decimal(0)
HUNDRED = Decimal(100)


def dec(value: Any, default: str = "0") -> Decimal:
    """Convertit une saisie ("1 234,5", 12, "12.50", None) en Decimal. Lève ValueError si illisible."""
    if value is None or value == "":
        return Decimal(default)
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError("Nombre attendu")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        value = repr(value)  # 0.1 -> "0.1" (pas 0.1000000000000000055...)
    text = str(value).strip().replace(NBSP, "").replace(" ", "").replace(" ", "").replace("€", "").replace("%", "")
    text = text.replace(",", ".")
    try:
        out = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Nombre illisible : {value!r}") from exc
    if not out.is_finite():
        raise ValueError(f"Nombre illisible : {value!r}")
    return out


def round_int(value: Decimal) -> int:
    """Arrondi commercial (demi supérieur, en valeur absolue) à l'entier."""
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def to_cents(euros: Any) -> int:
    return round_int(dec(euros) * HUNDRED)


def cents_to_dec(cents: int) -> Decimal:
    return (Decimal(int(cents or 0)) / HUNDRED).quantize(Decimal("0.01"))


def euros_str(cents: int) -> str:
    """Montant machine "1234.50" (XML, CSV calculable, champs d'édition)."""
    return f"{cents_to_dec(cents):.2f}"


def _group(int_part: str) -> str:
    out = []
    while len(int_part) > 3:
        out.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    out.insert(0, int_part)
    return NBSP.join(out)


def fmt_eur(cents: int, symbol: bool = True) -> str:
    """123450 -> '1 234,50 €' (format français)."""
    cents = int(cents or 0)
    sign = "-" if cents < 0 else ""
    value = f"{cents_to_dec(abs(cents)):.2f}"
    int_part, frac = value.split(".")
    text = f"{sign}{_group(int_part)},{frac}"
    return f"{text}{NBSP}€" if symbol else text


def fmt_dec(value: Any, max_decimals: int = 3) -> str:
    """Decimal('1.500') -> '1,5' ; Decimal('5.5') -> '5,5' ; Decimal('20') -> '20'."""
    d = dec(value)
    q = d.quantize(Decimal(1).scaleb(-max_decimals), rounding=ROUND_HALF_UP)
    text = f"{q:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    neg = text.startswith("-")
    int_part, _, frac = text.lstrip("-").partition(".")
    out = _group(int_part) + ("," + frac if frac else "")
    return ("-" if neg else "") + out


def fmt_pct(value: Any) -> str:
    return f"{fmt_dec(value, 2)}{NBSP}%"


def norm_dec_str(value: Any, max_decimals: int = 3) -> str:
    """Forme canonique stockée en base : '1.5', '20', '5.5'."""
    d = dec(value).quantize(Decimal(1).scaleb(-max_decimals), rounding=ROUND_HALF_UP)
    text = f"{d:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text
