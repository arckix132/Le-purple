"""Routes du module Réseaux : pages sous /social, JSON sous /api/social."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any, Iterator

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from jos import ui

from . import connectors, demo, importer, metrics, planner, scheduler, service, stats
from .connectors import ConnectorError
from .constants import (ENGAGEMENT_HELP, FORMATS, IDEA_KINDS, PERIODS, PLATFORMS, STATUSES, TARGETS, VIEWS_HELP)

router = APIRouter()

TABS = [("dashboard", "/social", "Tableau de bord"), ("comptes", "/social/comptes", "Comptes"),
        ("planning", "/social/planning", "Planning"), ("idees", "/social/idees", "Idées et hooks"),
        ("connexions", "/social/connexions", "Connexions")]

FMT = SimpleNamespace(pct=metrics.fr_pct, signed=metrics.fr_signed, ratio=metrics.fr_ratio, num=metrics.fr_num,
                      compact=metrics.fr_compact, short=stats.short_date)


@contextmanager
def handled() -> Iterator[None]:
    try:
        yield
    except (service.NotFound, planner.NotFound) as e:
        raise HTTPException(404, str(e)) from e
    except ConnectorError as e:
        raise HTTPException(400 if e.code in ("manual", "config") else 502, e.message) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def page(request: Request, template: str, tab: str, **ctx: Any):
    return ui.render(request, f"social/{template}", tab=tab, tabs=TABS, platforms=PLATFORMS, formats=FORMATS,
                     statuses=STATUSES, pillars=planner.pillars(), idea_kinds=IDEA_KINDS, targets=TARGETS,
                     periods=PERIODS, f=FMT, engagement_help=ENGAGEMENT_HELP, views_help=VIEWS_HELP,
                     today_iso=date.today().isoformat(), active="social", **ctx)


def _chart_payload(data: dict[str, Any]) -> dict[str, Any]:
    return {"charts": data["charts"], "top": data["top_posts"],
            "sparks": {str(r["id"]): r["spark"] for r in data["rows"]},
            "colors": {str(r["id"]): r["swatch"] for r in data["rows"]}}


# ====================================================================== pages

@router.get("/social")
def dashboard_page(request: Request, periode: str = "30", compte: int | None = None):
    periode = periode if periode in {p for p, _ in PERIODS} else "30"
    data = stats.dashboard(periode, compte)
    return page(request, "dashboard.html", "dashboard", title="Réseaux", d=data, payload=_chart_payload(data),
                all_accounts=service.list_accounts(), settings=service.public_settings())


@router.get("/social/comptes")
def accounts_page(request: Request):
    data = stats.dashboard("30")
    archived = [a for a in service.list_accounts(include_archived=True) if a["archived"]]
    return page(request, "accounts.html", "comptes", title="Comptes", d=data, payload=_chart_payload(data),
                all_accounts=data["accounts"], archived=archived, settings=service.public_settings())


@router.get("/social/comptes/{account_id}")
def account_page(request: Request, account_id: int, periode: str = "90"):
    periode = periode if periode in {p for p, _ in PERIODS} else "90"
    try:
        data = stats.account_detail(account_id, periode)
    except service.NotFound as e:
        raise HTTPException(404, str(e)) from e
    acc = data["account"]
    return page(request, "account.html", "comptes", title=acc["display"], d=data, acc=acc,
                payload={**_chart_payload(data), "posts": data["all_posts"]},
                all_accounts=service.list_accounts(), settings=service.public_settings(),
                plans=planner.list_plans(account_id=account_id)[-8:])


@router.get("/social/planning")
def planning_page(request: Request, vue: str = "mois", jour: str | None = None, compte: int | None = None):
    try:
        anchor = date.fromisoformat(jour) if jour else date.today()
    except ValueError:
        anchor = date.today()
    return page(request, "planning.html", "planning", title="Planning", view="semaine" if vue == "semaine" else "mois",
                anchor=anchor.isoformat(), account_filter=compte, all_accounts=service.list_accounts(),
                ideas=planner.list_ideas())


@router.get("/social/idees")
def ideas_page(request: Request, pilier: str = "", type: str = "", q: str = ""):
    return page(request, "ideas.html", "idees", title="Idées et hooks", ideas=planner.list_ideas(pilier, type, q),
                total=len(planner.list_ideas()), pillar=pilier, kind=type, q=q, all_accounts=service.list_accounts(),
                idea_today=planner.idea_of_day())


@router.get("/social/connexions")
def connections_page(request: Request):
    return page(request, "connections.html", "connexions", title="Connexions", settings=service.public_settings(),
                all_accounts=service.list_accounts(), log=service.sync_log(15), scheduler=scheduler.status(),
                has_demo=demo.has_demo())


@router.get("/social/rapport/{account_id}")
def report_page(request: Request, account_id: int, mois: str | None = None):
    try:
        if mois:
            stats.month_bounds(mois)
        data = stats.report(account_id, mois)
    except (service.NotFound, ValueError) as e:
        raise HTTPException(404, "Rapport introuvable") from e
    return page(request, "report.html", "comptes", title=f"Rapport {data['month_label']}", r=data, acc=data["account"],
                payload={"chart": data["chart"], "views": data["views_chart"]})


# ====================================================================== API : comptes

class AccountIn(BaseModel):
    platform: str | None = None
    handle: str | None = None
    label: str | None = None
    color: str | None = None
    client_of: str | None = None
    external_id: str | None = None
    token: str | None = None
    mode: str | None = None
    archived: bool | None = None
    clear_token: bool | None = None


@router.get("/api/social/accounts")
def api_accounts(archived: bool = False):
    return service.list_accounts(include_archived=archived)


@router.post("/api/social/accounts", status_code=201)
def api_create_account(body: AccountIn):
    with handled():
        return service.create_account(body.model_dump(exclude_unset=True))


@router.patch("/api/social/accounts/{account_id}")
def api_update_account(account_id: int, body: AccountIn):
    data = body.model_dump(exclude_unset=True)
    if data.get("token") == "":
        data.pop("token")  # champ laissé vide = on garde le token existant
    with handled():
        return service.update_account(account_id, data)


@router.delete("/api/social/accounts/{account_id}")
def api_delete_account(account_id: int):
    with handled():
        service.delete_account(account_id)
    return {"ok": True}


@router.post("/api/social/accounts/{account_id}/sync")
def api_sync_account(account_id: int):
    with handled():
        return service.sync_account(account_id)


@router.post("/api/social/sync")
def api_sync_all():
    results = service.sync_all()
    return {"results": results, "ok": sum(1 for r in results if r.get("ok")), "total": len(results)}


class SnapshotIn(BaseModel):
    day: str | None = None
    followers: int | None = None
    total_views: int | None = None
    views_day: int | None = None
    posts_count: int | None = None
    reach: int | None = None


@router.post("/api/social/accounts/{account_id}/snapshots", status_code=201)
def api_add_snapshot(account_id: int, body: SnapshotIn):
    data = body.model_dump()
    day = data.pop("day") or date.today().isoformat()
    with handled():
        service.account_raw(account_id)
        try:
            date.fromisoformat(day)
        except ValueError as e:
            raise ValueError("Date invalide") from e
        if all(v is None for v in data.values()):
            raise ValueError("Renseigne au moins un chiffre")
        service.upsert_snapshot(account_id, day, data, source="manuel")
    return {"ok": True}


@router.delete("/api/social/snapshots/{snapshot_id}")
def api_delete_snapshot(snapshot_id: int):
    service.delete_snapshot(snapshot_id)
    return {"ok": True}


class PostIn(BaseModel):
    external_id: str | None = None
    published_at: str | None = None
    kind: str | None = None
    caption: str | None = None
    url: str | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    reach: int | None = None
    duration_s: int | None = None
    avg_watch_s: float | None = None
    retention_pct: float | None = None


@router.post("/api/social/accounts/{account_id}/posts", status_code=201)
def api_add_post(account_id: int, body: PostIn):
    data = body.model_dump(exclude_unset=True)
    with handled():
        service.account_raw(account_id)
        if not data.get("published_at"):
            raise ValueError("Indique la date de publication")
        if not metrics.to_datetime(data["published_at"]):
            raise ValueError("Date de publication invalide")
        post_id = service.upsert_post(account_id, data, source="manuel")
        planner.relink_plans()
        return service.get_post(post_id)


@router.get("/api/social/posts/{post_id}")
def api_get_post(post_id: int):
    with handled():
        return service.get_post(post_id)


@router.patch("/api/social/posts/{post_id}")
def api_update_post(post_id: int, body: PostIn):
    with handled():
        return service.update_post(post_id, body.model_dump(exclude_unset=True))


@router.delete("/api/social/posts/{post_id}")
def api_delete_post(post_id: int):
    service.delete_post(post_id)
    return {"ok": True}


# ====================================================================== API : import CSV

class PreviewIn(BaseModel):
    text: str
    kind: str | None = None


class ImportIn(BaseModel):
    account_id: int
    text: str
    kind: str
    mapping: dict[str, str]


@router.post("/api/social/import/preview")
def api_import_preview(body: PreviewIn):
    try:
        return importer.preview(body.text, body.kind)
    except importer.ImportError_ as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/social/import")
def api_import(body: ImportIn):
    try:
        with handled():
            return importer.run(body.account_id, body.text, body.mapping, body.kind)
    except importer.ImportError_ as e:
        raise HTTPException(400, str(e)) from e


# ====================================================================== API : tableau de bord

@router.get("/api/social/dashboard")
def api_dashboard(periode: str = "30", compte: int | None = None):
    data = stats.dashboard(periode, compte)
    return {k: v for k, v in data.items() if k not in ("start", "end")} | {
        "start": data["start"].isoformat(), "end": data["end"].isoformat()}


# ====================================================================== API : réglages / connexions

class SettingsIn(BaseModel):
    youtube_api_key: str | None = None
    instagram_token: str | None = None
    instagram_app_id: str | None = None
    instagram_app_secret: str | None = None
    graph_version: str | None = None
    report_signature: str | None = None


@router.get("/api/social/settings")
def api_settings():
    return {**service.public_settings(), "scheduler": scheduler.status()}


@router.put("/api/social/settings")
def api_save_settings(body: SettingsIn):
    data = body.model_dump(exclude_unset=True)
    if "instagram_token" in data:
        data["instagram_token_expires"] = ""
    service.save_settings(data)
    return service.public_settings()


class TestIn(BaseModel):
    handle: str | None = None
    token: str | None = None


@router.post("/api/social/settings/test/{platform}")
def api_test_connection(platform: str, body: TestIn):
    if platform not in ("youtube", "instagram"):
        raise HTTPException(404, "Pas de test pour cette plateforme")
    conn = connectors.get(platform, service.settings())
    try:
        with handled():
            if platform == "youtube":
                return conn.test(body.handle)
            return conn.test(body.token or None)
    finally:
        conn.close()


class ExchangeIn(BaseModel):
    short_token: str
    app_id: str | None = None
    app_secret: str | None = None


@router.post("/api/social/instagram/exchange")
def api_exchange_token(body: ExchangeIn):
    s = service.settings()
    app_id = (body.app_id or s.get("instagram_app_id") or "").strip()
    secret = (body.app_secret or s.get("instagram_app_secret") or "").strip()
    conn = connectors.get("instagram", s)
    try:
        with handled():
            res = conn.exchange(body.short_token, app_id, secret)
    finally:
        conn.close()
    service.save_settings({"instagram_token": res["token"], "instagram_token_expires": res["expires_at"],
                           "instagram_app_id": app_id, **({"instagram_app_secret": secret} if body.app_secret else {})})
    days = (datetime.fromisoformat(res["expires_at"]) - datetime.now()).days
    return {"ok": True, "message": f"Token longue durée enregistré (valable {days} jours).", **service.public_settings()}


@router.get("/api/social/instagram/accounts")
def api_instagram_accounts():
    conn = connectors.get("instagram", service.settings())
    try:
        with handled():
            return conn.discover()
    finally:
        conn.close()


# ====================================================================== API : démo

@router.post("/api/social/demo")
def api_load_demo():
    return {"ok": True, **demo.load()}


@router.delete("/api/social/demo")
def api_clear_demo():
    return {"ok": True, "deleted": demo.clear()}


# ====================================================================== API : planning

class PlanIn(BaseModel):
    account_id: int | None = None
    title: str | None = None
    format: str | None = None
    hook: str | None = None
    caption: str | None = None
    hashtags: str | None = None
    pillar: str | None = None
    status: str | None = None
    plan_day: str | None = None
    plan_time: str | None = None
    post_url: str | None = None
    idea_id: int | None = None
    notes: str | None = None


@router.get("/api/social/plans")
def api_plans(start: str | None = None, end: str | None = None, compte: int | None = None):
    return planner.list_plans(start, end, account_id=compte)


@router.get("/api/social/calendar")
def api_calendar(start: str, end: str, compte: int | None = None):
    """Tout ce qu'il faut pour dessiner le calendrier : posts prévus, non datés et posts publiés (non rattachés)."""
    try:
        d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as e:
        raise HTTPException(400, "Dates invalides") from e
    plans = planner.list_plans(start, end, account_id=compte)
    linked = {p["post_id"] for p in planner.list_plans() if p["post_id"]}
    accounts = {a["id"]: a for a in service.list_accounts()}
    ids = [compte] if compte else list(accounts)
    published = []
    for p in service.posts(ids, d0, d1):
        if p["id"] in linked or p["account_id"] not in accounts:
            continue
        a = accounts[p["account_id"]]
        published.append({"id": p["id"], "account_id": p["account_id"], "day": (p["published_at"] or "")[:10],
                          "time": (p["published_at"] or "")[11:16], "caption": p["caption"], "kind": p["kind"],
                          "kind_label": FORMATS.get(p["kind"], p["kind"]), "views": p["views"], "url": p["url"],
                          "swatch": a["swatch"], "account": a["display"]})
    return {"plans": plans, "unscheduled": planner.list_plans(unscheduled=True, account_id=compte), "published": published,
            "accounts": {str(k): {"display": v["display"], "swatch": v["swatch"], "platform": v["platform"]} for k, v in accounts.items()}}


@router.post("/api/social/plans", status_code=201)
def api_create_plan(body: PlanIn):
    with handled():
        return planner.create_plan(body.model_dump(exclude_unset=True))


@router.get("/api/social/plans/{plan_id}")
def api_get_plan(plan_id: int):
    with handled():
        return planner.get_plan(plan_id)


@router.patch("/api/social/plans/{plan_id}")
def api_update_plan(plan_id: int, body: PlanIn):
    with handled():
        return planner.update_plan(plan_id, body.model_dump(exclude_unset=True))


@router.delete("/api/social/plans/{plan_id}")
def api_delete_plan(plan_id: int):
    planner.delete_plan(plan_id)
    return {"ok": True}


class LinkIn(BaseModel):
    url: str


@router.post("/api/social/plans/{plan_id}/link")
def api_link_plan(plan_id: int, body: LinkIn):
    if not body.url.strip():
        raise HTTPException(400, "Colle l'URL du post publié")
    with handled():
        plan = planner.link_plan(plan_id, body.url)
    plan["message"] = ("Post rattaché : ses stats s'affichent sur la carte." if plan["post_id"]
                       else "URL enregistrée : les stats seront rattachées à la prochaine actualisation ou au prochain import.")
    return plan


# ====================================================================== API : idées

class IdeaIn(BaseModel):
    kind: str | None = None
    text: str | None = None
    pillar: str | None = None
    target: str | None = None
    notes: str | None = None
    favorite: bool | None = None


@router.get("/api/social/ideas")
def api_ideas(pilier: str = "", type: str = "", q: str = ""):
    return planner.list_ideas(pilier, type, q)


@router.post("/api/social/ideas", status_code=201)
def api_create_idea(body: IdeaIn):
    with handled():
        return planner.create_idea(body.model_dump(exclude_unset=True))


@router.patch("/api/social/ideas/{idea_id}")
def api_update_idea(idea_id: int, body: IdeaIn):
    with handled():
        return planner.update_idea(idea_id, body.model_dump(exclude_unset=True))


@router.delete("/api/social/ideas/{idea_id}")
def api_delete_idea(idea_id: int):
    planner.delete_idea(idea_id)
    return {"ok": True}


@router.post("/api/social/ideas/{idea_id}/plan", status_code=201)
def api_plan_idea(idea_id: int, body: PlanIn):
    with handled():
        return planner.plan_from_idea(idea_id, body.model_dump(exclude_unset=True))


# ====================================================================== API : rapports

class ReportIn(BaseModel):
    summary: str = ""
    recommendations: str = ""
    goals: str = ""


@router.put("/api/social/reports/{account_id}/{month}")
def api_save_report(account_id: int, month: str, body: ReportIn):
    with handled():
        stats.save_report(account_id, month, body.model_dump())
    return {"ok": True, "saved_at": datetime.now().isoformat(timespec="seconds")}


@router.get("/api/social/reports/{account_id}/{month}")
def api_report(account_id: int, month: str):
    with handled():
        r = stats.report(account_id, month)
    return {k: v for k, v in r.items() if k not in ("start", "end")} | {"start": r["start"].isoformat(), "end": r["end"].isoformat()}
