"""Routes du module Sorties : pages HTML sous /sorties, JSON sous /api/sorties, fichiers (PDF, .ics, images)."""
from __future__ import annotations

import re
import unicodedata
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Iterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from jos import ui

from . import contracts, ics, pdf, planner, service
from .models import (LicenseIn, PlanIn, PlanPatch, ProjectIn, SettingsIn, SplitsIn, TaskIn, TemplateIn,
                     TracklistIn, TrackIn)

router = APIRouter()


@contextmanager
def guard() -> Iterator[None]:
    """Traduit les erreurs métier en réponses HTTP lisibles."""
    try:
        yield
    except service.NotFound as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower() or "document"


def common() -> dict:
    return {
        "statuses": service.TRACK_STATUSES, "kinds": service.PROJECT_KINDS, "roles": service.ROLES,
        "pros": service.PROS, "distributors": service.DISTRIBUTORS, "keys": service.KEYS,
        "categories": planner.CATEGORIES, "task_statuses": planner.TASK_STATUSES,
        "license_types": contracts.LICENSE_TYPES, "me": service.settings(),
    }


def plan_form_ctx() -> dict:
    return {"templates": service.list_templates(), "suggested_date": planner.next_friday(),
            "default_template": service.default_template_id()}


def page(request: Request, template: str, title: str, sub: str, **ctx):
    return ui.render(request, f"sorties/{template}", title=title, sub=sub, active="sorties", **common(), **ctx)


# ======================= Pages =======================

@router.get("/sorties")
def dashboard_page(request: Request):
    return page(request, "dashboard.html", "Sorties", "dashboard", d=service.dashboard(), **plan_form_ctx(),
                tracks=service.list_tracks(), projects=service.list_projects())


@router.get("/sorties/catalogue")
def catalogue_page(request: Request, q: str = "", statut: str = "", vue: str = "morceaux"):
    all_tracks = service.list_tracks()
    counts = {k: sum(1 for t in all_tracks if t["status"] == k) for k, _ in service.TRACK_STATUSES}
    return page(request, "catalogue.html", "Catalogue", "catalogue", tracks=service.list_tracks(q, statut),
                total=len(all_tracks), counts=counts, q=q, statut=statut, vue=vue,
                projects=service.list_projects())


@router.get("/sorties/morceaux/{track_id}")
def track_page(request: Request, track_id: int, tab: str = "infos"):
    with guard():
        track = service.get_track(track_id)
    sheet = service.split_sheet(track_id)
    return page(request, "track.html", track["title"], "catalogue", track=track, tab=tab,
                sheet=sheet, files=service.track_files(track), plans=service.plans_for_track(track_id),
                in_projects=service.track_projects(track_id), **plan_form_ctx())


@router.get("/sorties/projets/{project_id}")
def project_page(request: Request, project_id: int):
    with guard():
        project = service.get_project(project_id)
    in_list = {t["id"] for t in project["tracks"]}
    return page(request, "project.html", project["title"], "catalogue", project=project,
                available=[t for t in service.list_tracks() if t["id"] not in in_list],
                plans=service.plans_for_project(project_id), cover=bool(service.image_path(project["cover_path"])),
                **plan_form_ctx())


@router.get("/sorties/plans")
def plans_page(request: Request, nouveau: int = 0, morceau: int | None = None):
    return page(request, "plans.html", "Plans de sortie", "plans", plans=service.list_plans(),
                tracks=service.list_tracks(), projects=service.list_projects(), open_new=bool(nouveau),
                preselect_track=morceau, **plan_form_ctx())


@router.get("/sorties/plans/{plan_id}")
def plan_page(request: Request, plan_id: int, vue: str = "timeline"):
    with guard():
        plan = service.get_plan(plan_id)
    return page(request, "plan.html", plan["title"], "plans", plan=plan, vue=vue,
                weeks=planner.group_by_week(plan["tasks"], plan["release"]),
                chart=planner.gantt(plan["tasks"], plan["release"]),
                categories_used=sorted({t["category"] for t in plan["tasks"]},
                                       key=lambda c: planner.CATEGORIES.index(c) if c in planner.CATEGORIES else 99))


@router.get("/sorties/modeles")
def templates_page(request: Request, id: int | None = None):
    templates = service.list_templates()
    current = None
    if templates:
        with guard():
            current = service.get_template(id or templates[0]["id"])
    return page(request, "modeles.html", "Modèles de plan", "modeles", templates=templates, current=current)


@router.get("/sorties/licences")
def licenses_page(request: Request):
    return page(request, "licences.html", "Licences de beats", "licences", licenses=service.list_licenses())


@router.get("/sorties/licences/nouvelle")
def license_new_page(request: Request, type: str = "mp3", sens: str = "vente", morceau: int | None = None):
    if type not in contracts.LICENSE_TYPES:
        type = "mp3"
    lic = service.license_defaults(type, "achat" if sens == "achat" else "vente")
    if morceau:
        try:
            t = service.get_track(morceau)
            lic.update(beat_title=t["title"], track_id=t["id"])
        except service.NotFound:
            pass
    return page(request, "licence.html", "Nouveau contrat de licence", "licences", lic=lic, articles=None,
                tracks=service.list_tracks(), disclaimer=contracts.DISCLAIMER)


@router.get("/sorties/licences/{license_id}")
def license_page(request: Request, license_id: int):
    with guard():
        lic = service.get_license(license_id)
    return page(request, "licence.html", f"Licence — {lic['beat_title']}", "licences", lic=lic,
                articles=contracts.build_articles(lic), parties=contracts.parties(lic),
                summary=contracts.summary_rows(lic), tracks=service.list_tracks(), disclaimer=contracts.DISCLAIMER)


@router.get("/sorties/epk")
def epk_page(request: Request):
    return page(request, "epk.html", "Kit presse (EPK)", "epk", epk=service.epk())


@router.get("/sorties/epk/imprimer")
def epk_print(request: Request):
    data = service.epk()
    covers = {t["id"] for t in data["all_tracks"] if service.image_path(t.get("cover_path"))}
    return ui.render(request, "sorties/epk_print.html", epk=data, covers=covers, day=date.today())


# ======================= Fichiers =======================

@router.get("/sorties/morceaux/{track_id}/split.pdf")
def split_pdf(track_id: int):
    with guard():
        sheet = service.split_sheet(track_id)
    data = pdf.split_sheet_pdf(sheet, service.settings())
    name = f"split-sheet-{slugify(sheet['track']['title'])}.pdf"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


@router.get("/sorties/licences/{license_id}/contrat.pdf")
def license_pdf(license_id: int):
    with guard():
        lic = service.get_license(license_id)
    data = pdf.license_pdf(lic)
    name = f"licence-{lic['license_type']}-{slugify(lic['beat_title'])}.pdf"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


def _events(plans: list[dict], base_url: str) -> list[ics.Event]:
    events = []
    for plan in plans:
        for t in plan["tasks"]:
            if t["status"] == "ignore":
                continue
            desc = [f"{plan['title']} — {t['jlabel']} (sortie le {planner.day_fr(plan['release'])})",
                    f"Catégorie : {t['category']}", f"Statut : {t['status_label']}"]
            if t["note"]:
                desc.append("")
                desc.append(t["note"])
            events.append(ics.Event(
                uid=f"sorties-task-{t['id']}@jedusor-os", summary=f"{t['title']} · {plan['title']}",
                start=planner.as_date(t["due_date"]), description="\n".join(desc), categories=[t["category"]],
                url=f"{base_url}/sorties/plans/{plan['id']}", done=t["status"] == "fait"))
        events.append(ics.Event(uid=f"sorties-release-{plan['id']}@jedusor-os", summary=f"Sortie : {plan['title']}",
                                start=plan["release"], description=f"Jour J — {plan['title']}",
                                categories=["Jour J"], url=f"{base_url}/sorties/plans/{plan['id']}"))
    return events


def _ics_response(body: str, filename: str) -> Response:
    return Response(body.encode("utf-8"), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/sorties/plans/{plan_id}/plan.ics")
def plan_ics(request: Request, plan_id: int):
    with guard():
        plan = service.get_plan(plan_id)
    base = str(request.base_url).rstrip("/")
    body = ics.build_calendar(_events([plan], base), name=f"Sortie — {plan['title']}")
    return _ics_response(body, f"sortie-{slugify(plan['title'])}.ics")


@router.get("/sorties/calendrier.ics")
def all_ics(request: Request):
    base = str(request.base_url).rstrip("/")
    plans = [service.get_plan(p["id"]) for p in service.list_plans() if p["days_left"] >= -35]
    return _ics_response(ics.build_calendar(_events(plans, base), name="Jédusor — sorties"), "jedusor-sorties.ics")


@router.get("/sorties/morceaux/{track_id}/pochette")
def track_cover(track_id: int):
    with guard():
        track = service.get_track(track_id)
    path = service.image_path(track.get("cover_path"))
    if not path:
        raise HTTPException(404, "Pas de pochette lisible pour ce morceau.")
    return FileResponse(path)


@router.get("/sorties/projets/{project_id}/pochette")
def project_cover(project_id: int):
    with guard():
        project = service.get_project(project_id)
    path = service.image_path(project.get("cover_path"))
    if not path:
        raise HTTPException(404, "Pas de pochette lisible pour ce projet.")
    return FileResponse(path)


# ======================= API : catalogue =======================

@router.get("/api/sorties/tracks")
def api_tracks(q: str = "", status: str = ""):
    return service.list_tracks(q, status)


@router.post("/api/sorties/tracks", status_code=201)
def api_track_create(body: TrackIn):
    with guard():
        track_id = service.create_track(body.model_dump(exclude_unset=True))
        return service.get_track(track_id)


@router.put("/api/sorties/tracks/{track_id}")
def api_track_update(track_id: int, body: TrackIn):
    with guard():
        return service.update_track(track_id, body.model_dump(exclude_unset=True))


@router.delete("/api/sorties/tracks/{track_id}")
def api_track_delete(track_id: int):
    with guard():
        service.delete_track(track_id)
    return {"ok": True}


@router.put("/api/sorties/tracks/{track_id}/splits")
def api_splits(track_id: int, body: SplitsIn):
    with guard():
        sheet = service.save_splits(track_id, [c.model_dump() for c in body.contributors], body.split_date,
                                    body.instrumental)
    return {"validation": sheet["validation"], "contributors": sheet["contributors"]}


@router.post("/api/sorties/tracks/{track_id}/reveal")
def api_reveal(track_id: int, field: str):
    if field not in dict(service.FILE_FIELDS):
        raise HTTPException(400, "Champ de fichier inconnu.")
    with guard():
        track = service.get_track(track_id)
        service.reveal(track.get(field))
    return {"ok": True}


@router.get("/api/sorties/files/check")
def api_file_check(path: str = ""):
    return service.file_info(path)


@router.post("/api/sorties/projects", status_code=201)
def api_project_create(body: ProjectIn):
    with guard():
        return service.get_project(service.create_project(body.model_dump(exclude_unset=True)))


@router.put("/api/sorties/projects/{project_id}")
def api_project_update(project_id: int, body: ProjectIn):
    with guard():
        return service.update_project(project_id, body.model_dump(exclude_unset=True))


@router.delete("/api/sorties/projects/{project_id}")
def api_project_delete(project_id: int):
    with guard():
        service.delete_project(project_id)
    return {"ok": True}


@router.put("/api/sorties/projects/{project_id}/tracks")
def api_tracklist(project_id: int, body: TracklistIn):
    with guard():
        return service.set_tracklist(project_id, body.track_ids)


# ======================= API : plans =======================

@router.get("/api/sorties/plan-check")
def api_plan_check(date: str):
    d = planner.as_date(date)
    if not d:
        raise HTTPException(400, "Date invalide.")
    friday = d + timedelta(days=(planner.FRIDAY - d.weekday()) % 7)
    return {"date": d.isoformat(), "label": planner.day_fr(d), "is_friday": planner.is_friday(d),
            "next_friday": friday.isoformat(), "warnings": planner.release_warnings(d)}


@router.post("/api/sorties/plans", status_code=201)
def api_plan_create(body: PlanIn):
    with guard():
        plan_id = service.create_plan(body.model_dump())
        plan = service.get_plan(plan_id)
    return {"id": plan_id, "url": f"/sorties/plans/{plan_id}", "warnings": plan["warnings"],
            "tasks": len(plan["tasks"])}


@router.put("/api/sorties/plans/{plan_id}")
def api_plan_update(plan_id: int, body: PlanPatch):
    with guard():
        plan = service.update_plan(plan_id, body.model_dump(exclude_unset=True))
    return {"id": plan_id, "release_date": plan["release_date"], "warnings": plan["warnings"]}


@router.delete("/api/sorties/plans/{plan_id}")
def api_plan_delete(plan_id: int):
    with guard():
        service.delete_plan(plan_id)
    return {"ok": True}


@router.post("/api/sorties/plans/{plan_id}/tasks", status_code=201)
def api_task_create(plan_id: int, body: TaskIn):
    with guard():
        return service.add_task(plan_id, body.model_dump(exclude_unset=True))


@router.post("/api/sorties/plans/{plan_id}/template", status_code=201)
def api_plan_to_template(plan_id: int, name: str = ""):
    with guard():
        tid = service.template_from_plan(plan_id, name)
    return {"id": tid, "url": f"/sorties/modeles?id={tid}"}


@router.put("/api/sorties/tasks/{task_id}")
def api_task_update(task_id: int, body: TaskIn):
    with guard():
        task = service.update_task(task_id, body.model_dump(exclude_unset=True))
        plan = service.get_plan(task["plan_id"])
    return {"task": task, "progress": plan["progress"]}


@router.delete("/api/sorties/tasks/{task_id}")
def api_task_delete(task_id: int):
    with guard():
        service.delete_task(task_id)
    return {"ok": True}


# ======================= API : modèles =======================

@router.post("/api/sorties/templates", status_code=201)
def api_template_create(body: TemplateIn):
    with guard():
        tid = service.save_template(None, body.model_dump())
    return {"id": tid}


@router.put("/api/sorties/templates/{template_id}")
def api_template_update(template_id: int, body: TemplateIn):
    with guard():
        service.save_template(template_id, body.model_dump())
        return service.get_template(template_id)


@router.post("/api/sorties/templates/{template_id}/duplicate", status_code=201)
def api_template_duplicate(template_id: int):
    with guard():
        return {"id": service.duplicate_template(template_id)}


@router.delete("/api/sorties/templates/{template_id}")
def api_template_delete(template_id: int):
    with guard():
        service.delete_template(template_id)
    return {"ok": True}


# ======================= API : licences, réglages =======================

@router.get("/api/sorties/licenses/defaults")
def api_license_defaults(type: str = "mp3", direction: str = "vente"):
    return service.license_defaults(type, direction)


@router.post("/api/sorties/licenses", status_code=201)
def api_license_create(body: LicenseIn):
    with guard():
        lid = service.create_license(body.model_dump())
    return {"id": lid, "url": f"/sorties/licences/{lid}"}


@router.put("/api/sorties/licenses/{license_id}")
def api_license_update(license_id: int, body: LicenseIn):
    with guard():
        service.update_license(license_id, body.model_dump())
    return {"id": license_id, "url": f"/sorties/licences/{license_id}"}


@router.delete("/api/sorties/licenses/{license_id}")
def api_license_delete(license_id: int):
    with guard():
        service.delete_license(license_id)
    return {"ok": True}


@router.put("/api/sorties/settings")
def api_settings(body: SettingsIn):
    return service.save_settings(body.model_dump(exclude_unset=True))


@router.get("/sorties/nouveau-plan")
def new_plan_redirect(morceau: int | None = None):
    return RedirectResponse(f"/sorties/plans?nouveau=1{f'&morceau={morceau}' if morceau else ''}")


# Le noyau monte /static avant les dossiers des modules : /static/sorties/ est masqué.
# Les assets du module sont donc servis ici.
STATIC_DIR = __import__("pathlib").Path(__file__).parent / "static"


@router.get("/sorties/assets/{name}", include_in_schema=False)
def asset(name: str):
    path = STATIC_DIR / name
    if "/" in name or name.startswith(".") or not path.is_file():
        raise HTTPException(404, "Fichier introuvable.")
    return FileResponse(path, headers={"Cache-Control": "no-cache"})
