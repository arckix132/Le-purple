from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from jos import db, ui

from . import service

router = APIRouter()


def _guard(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/depenses")
def page(request: Request, tab: str = "abonnements", year: int | None = None):
    year = year or date.today().year
    return ui.render(request, "depenses/index.html", title="Dépenses", tab=tab, year=year,
                     subs=service.list_subscriptions(), expenses=service.list_expenses(year),
                     summary=service.summary(), categories=service.CATEGORIES, periods=service.PERIODS)


@router.get("/api/depenses/summary")
def api_summary():
    return service.summary()


@router.get("/api/depenses/subscriptions")
def api_subs():
    return service.list_subscriptions()


@router.post("/api/depenses/subscriptions")
def api_create_sub(data: dict[str, Any] = Body(...)):
    return {"id": _guard(service.save_subscription, data)}


@router.put("/api/depenses/subscriptions/{sub_id}")
def api_update_sub(sub_id: int, data: dict[str, Any] = Body(...)):
    if not db.row("SELECT id FROM dep_subscriptions WHERE id = ?", (sub_id,)):
        raise HTTPException(404, "Abonnement introuvable.")
    return {"id": _guard(service.save_subscription, data, sub_id)}


@router.post("/api/depenses/subscriptions/{sub_id}/paid")
def api_paid(sub_id: int):
    return _guard(service.mark_paid, sub_id)


@router.delete("/api/depenses/subscriptions/{sub_id}")
def api_delete_sub(sub_id: int):
    db.execute("DELETE FROM dep_subscriptions WHERE id = ?", (sub_id,))
    return {"ok": True}


@router.post("/api/depenses/expenses")
def api_create_exp(data: dict[str, Any] = Body(...)):
    return {"id": _guard(service.save_expense, data)}


@router.put("/api/depenses/expenses/{exp_id}")
def api_update_exp(exp_id: int, data: dict[str, Any] = Body(...)):
    return {"id": _guard(service.save_expense, data, exp_id)}


@router.delete("/api/depenses/expenses/{exp_id}")
def api_delete_exp(exp_id: int):
    db.execute("DELETE FROM dep_expenses WHERE id = ?", (exp_id,))
    return {"ok": True}


@router.get("/api/depenses/expenses.csv")
def api_csv(year: int | None = None):
    name = f"depenses-{year or 'tout'}.csv"
    return Response(service.expenses_csv(year), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
