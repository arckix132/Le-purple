"""Rendu des pages : un environnement Jinja qui voit les gabarits du noyau et de chaque module."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from jinja2 import ChoiceLoader, Environment, FileSystemLoader, select_autoescape

from .icons import icon

CORE_TEMPLATES = Path(__file__).parent / "templates"
_loaders: list[FileSystemLoader] = [FileSystemLoader(str(CORE_TEMPLATES))]
env = Environment(loader=ChoiceLoader(_loaders), autoescape=select_autoescape(["html", "xml"]))
NAV: list[dict[str, Any]] = []

MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def add_template_dir(path: Path) -> None:
    if path.is_dir():
        _loaders.append(FileSystemLoader(str(path)))


def _to_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.fromisoformat(str(value)[:19]).date()
    except ValueError:
        return None


def eur(value: Any, decimals: int = 2) -> str:
    """1234.5 -> '1 234,50 €' (espace fine insécable, comme en France)."""
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        return "—"
    text = f"{amount:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return f"{text} €"


def num(value: Any, decimals: int = 0) -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        return "—"
    return f"{amount:,.{decimals}f}".replace(",", " ").replace(".", ",")


def compact(value: Any) -> str:
    """12500 -> '12,5 k' ; 1200000 -> '1,2 M'."""
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        return "—"
    for limit, suffix in ((1e6, "M"), (1e3, "k")):
        if abs(amount) >= limit:
            return f"{amount / limit:.1f}".rstrip("0").rstrip(".").replace(".", ",") + f" {suffix}"
    return num(amount)


def date_fr(value: Any, with_year: bool = True) -> str:
    d = _to_date(value)
    if not d:
        return "—"
    text = f"{d.day} {MONTHS[d.month - 1]}"
    return f"{text} {d.year}" if with_year else text


def date_long(value: Any) -> str:
    d = _to_date(value)
    if not d:
        return "—"
    return f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1].rstrip('.')} {d.year}"


def duration(seconds: Any) -> str:
    try:
        total = int(float(seconds or 0))
    except (TypeError, ValueError):
        return "—"
    return f"{total // 60}:{total % 60:02d}"


env.globals.update(icon=icon, nav=NAV, today=date.today)
env.filters.update(eur=eur, num=num, compact=compact, date_fr=date_fr, date_long=date_long, duration=duration)


def render(request: Request, template: str, status_code: int = 200, **context: Any) -> HTMLResponse:
    context.setdefault("active", request.url.path.strip("/").split("/")[0] or "home")
    html = env.get_template(template).render(request=request, **context)
    return HTMLResponse(html, status_code=status_code)
