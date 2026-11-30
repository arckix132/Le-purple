"""Pages HTML sous /clients, JSON sous /api/clients."""
from __future__ import annotations

import inspect
import logging
from datetime import date
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel

from jos import ui

from . import audit, seed, service
from . import templates_msgs as msgs

try:  # intégration optionnelle avec le module Factures (écrit en parallèle)
    from jos.modules.factures import service as inv  # type: ignore
except Exception:  # ImportError, ou module en cours d'écriture
    inv = None

log = logging.getLogger("jos.clients")
router = APIRouter()


# ---------------------------------------------------------------- Helpers

def _contact_or_404(cid: int) -> dict[str, Any]:
    try:
        return service.get_contact(cid)
    except service.NotFound:
        raise HTTPException(404, "Fiche introuvable") from None


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except service.NotFound as exc:
        raise HTTPException(404, str(exc)) from None
    except service.FollowupLimit as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


def _base_ctx() -> dict[str, Any]:
    ag = service.agenda()
    relances = [c for c in ag["followups"] if c["followup"]["type"] == "relance"]
    late = len(ag["overdue"]) + sum(1 for c in ag["deliveries"] if c["deadline_left"] < 0)
    return {
        "agenda": ag,
        "todo_count": len(ag["overdue"]) + len(ag["today"]) + len(relances),
        "todo_late": late,
        "stages": service.STAGES,
        "stage_labels": service.STAGE_LABELS,
        "stage_index": {k: i for i, k in enumerate(service.STAGE_KEYS)},
        "offers": service.OFFERS,
        "platforms": service.PLATFORMS,
        "sources": service.SOURCES,
        "beta_remaining": service.beta_remaining(),
        "beta_slots": service.BETA_SLOTS,
        "today_iso": date.today().isoformat(),
    }


def _page(request: Request, template: str, tab: str, **ctx: Any):
    return ui.render(request, template, tab=tab, active="clients", **_base_ctx(), **ctx)


# ---------------------------------------------------------------- Pages

@router.get("/clients")
def page_pipeline(request: Request, vue: str = "kanban"):
    contacts = service.list_contacts()
    lanes = [{"key": k, "label": label, "items": [c for c in contacts if c["stage"] == k]} for k, label in service.STAGES]
    for lane in lanes:
        lane["value"] = sum(c["value"] or 0 for c in lane["items"])
    tags = sorted({t for c in contacts for t in c["tags_list"]})
    return _page(request, "clients/index.html", "pipeline", title="Clients", lanes=lanes, contacts=contacts,
                 tags=tags, view="liste" if vue == "liste" else "kanban", has_example=seed.has_example())


@router.get("/clients/relances")
def page_followups(request: Request):
    ag = service.agenda()
    texts = {c["id"]: msgs.render(c["followup"]["template"], c)["text"] for c in ag["followups"]
             if c["followup"]["template"]}
    return _page(request, "clients/relances.html", "relances", title="Relances", followup_texts=texts)


@router.get("/clients/modeles")
def page_templates(request: Request, contact: int | None = None, modele: str | None = None):
    contacts = service.list_contacts()
    current = next((c for c in contacts if c["id"] == contact), None)
    rendered = msgs.render_all(current)
    selected = modele if modele in msgs.BY_KEY else (msgs.suggested_key(current) if current else rendered[0]["key"])
    return _page(request, "clients/modeles.html", "modeles", title="Modèles de messages", contacts=contacts,
                 current=current, templates=rendered, groups=msgs.GROUPS, selected=selected,
                 variables=msgs.VARIABLES)


@router.get("/clients/mini-audit")
def page_mini_audit(request: Request, contact: int | None = None):
    contacts = [c for c in service.list_contacts() if c["stage"] != "perdu"]
    current = next((c for c in contacts if c["id"] == contact), None)
    return _page(request, "clients/mini_audit.html", "mini-audit", title="Mini-audit express", contacts=contacts,
                 current=current, checks=audit.EXPRESS_CHECKS)


@router.get("/clients/stats")
def page_stats(request: Request):
    return _page(request, "clients/stats.html", "stats", title="Stats commerciales", s=service.stats())


@router.get("/clients/{cid}")
def page_contact(request: Request, cid: int):
    c = _contact_or_404(cid)
    a = audit.get_audit(cid)
    rendered = msgs.render_all(c)
    return _page(request, "clients/fiche.html", "pipeline", title=c["name"], c=c, audit_data=a,
                 audit_completion=audit.completion(a), audit_avg=audit.average(a), templates=rendered,
                 groups=msgs.GROUPS, suggested=msgs.suggested_key(c), kinds=service.EVENT_KINDS,
                 manual_kinds=service.MANUAL_KINDS, checklist=audit.CHECKLIST, radar=audit.radar_svg(a["scores"], 220),
                 factures=inv is not None)


@router.get("/clients/{cid}/audit")
def page_audit(request: Request, cid: int):
    c = _contact_or_404(cid)
    a = audit.get_audit(cid)
    return _page(request, "clients/audit.html", "pipeline", title=f"Audit · {c['name']}", c=c, a=a,
                 axes=audit.AXES, formats=audit.FORMATS, bio_limit=audit.BIO_LIMIT, checklist=audit.CHECKLIST,
                 default_followup=audit.DEFAULT_FOLLOWUP, radar=audit.radar_svg(a["scores"]),
                 message=audit.to_message(c, a), updated_at=audit.audit_updated_at(cid))


@router.get("/clients/{cid}/livrable")
def page_deliverable(request: Request, cid: int):
    c = _contact_or_404(cid)
    a = audit.get_audit(cid)
    flags = audit.section_flags(a)
    numbers, n = {}, 0
    for key, on in flags.items():
        if on:
            n += 1
            numbers[key] = f"{n:02d}"
    return ui.render(request, "clients/livrable.html", c=c, a=a, flags=flags, numbers=numbers,
                     titles=audit.SECTION_TITLES, axes=audit.AXES, radar=audit.radar_svg(a["scores"], 300),
                     avg=audit.average(a), empty=audit.is_empty(a), completion=audit.completion(a),
                     issued=date.today(), active="clients")


@router.get("/clients/{cid}/livrable.txt", response_class=PlainTextResponse)
def deliverable_text(cid: int):
    c = _contact_or_404(cid)
    return audit.to_message(c, audit.get_audit(cid))


@router.get("/clients/{cid}/devis")
def create_quote(cid: int):
    """Crée (si possible) le client côté Factures puis ouvre le formulaire de devis pré-rempli."""
    c = _contact_or_404(cid)
    params: dict[str, Any] = {"client": c["name"], "item": c["offer"] or service.MAIN_OFFER}
    if c.get("value"):
        params["price"] = f"{c['value']:g}"
    if c.get("email"):
        params["email"] = c["email"]
    if c.get("handle"):
        params["handle"] = c["handle"]
    fn = getattr(inv, "get_or_create_client", None) if inv else None
    if callable(fn):
        try:
            accepted = inspect.signature(fn).parameters
            candidates = {"name": c["name"], "email": c.get("email") or "", "handle": c.get("handle") or "",
                          "instagram": c.get("handle") or "", "notes": f"Fiche Clients #{cid}"}
            if any(p.kind == p.VAR_KEYWORD for p in accepted.values()):
                kwargs = candidates
            else:
                kwargs = {k: v for k, v in candidates.items() if k in accepted}
            client = fn(**kwargs)
            client_id = client.get("id") if isinstance(client, dict) else client
            if client_id:
                params["client_id"] = client_id
        except Exception:  # l'intégration ne doit jamais bloquer : on retombe sur les paramètres d'URL
            log.exception("Factures : get_or_create_client en échec")
    try:
        service.add_event(cid, "devis", f"Devis préparé : {params['item']}")
    except Exception:
        log.exception("Journalisation du devis en échec")
    return RedirectResponse(f"/factures/devis/nouveau?{urlencode(params)}", status_code=303)


# ---------------------------------------------------------------- API : fiches

class ContactIn(BaseModel):
    name: str | None = None
    first_name: str | None = None
    handle: str | None = None
    platform: str | None = None
    niche: str | None = None
    followers: int | float | str | None = None
    source: str | None = None
    offer: str | None = None
    value: float | str | None = None
    notes: str | None = None
    strength: str | None = None
    problem: str | None = None
    email: str | None = None
    next_action: str | None = None
    next_action_date: str | None = None
    tags: str | list[str] | None = None
    lost_reason: str | None = None
    stage: str | None = None


@router.get("/api/clients/contacts")
def api_list(q: str = "", stage: str | None = None):
    return service.list_contacts(q=q, stage=stage)


@router.post("/api/clients/contacts", status_code=201)
def api_create(body: ContactIn):
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    cid = _guard(service.create_contact, data)
    return service.get_contact(cid)


@router.get("/api/clients/contacts/{cid}")
def api_get(cid: int):
    return _contact_or_404(cid)


@router.patch("/api/clients/contacts/{cid}")
def api_update(cid: int, body: ContactIn):
    data = body.model_dump(exclude_unset=True)
    return _guard(service.update_contact, cid, data)


@router.delete("/api/clients/contacts/{cid}")
def api_delete(cid: int):
    _guard(service.delete_contact, cid)
    return {"ok": True}


class MoveIn(BaseModel):
    stage: str
    order: list[int] | None = None


@router.post("/api/clients/contacts/{cid}/move")
def api_move(cid: int, body: MoveIn):
    return _guard(service.move, cid, body.stage, body.order)


class EventIn(BaseModel):
    kind: str
    label: str = ""
    detail: str = ""
    at: str | None = None


@router.post("/api/clients/contacts/{cid}/events", status_code=201)
def api_add_event(cid: int, body: EventIn):
    return _guard(service.add_event, cid, body.kind, body.label, body.detail, body.at)


@router.delete("/api/clients/events/{eid}")
def api_delete_event(eid: int):
    _guard(service.delete_event, eid)
    return {"ok": True}


# ---------------------------------------------------------------- API : messages

@router.get("/api/clients/templates")
def api_templates(contact: int | None = None):
    c = _contact_or_404(contact) if contact else None
    return msgs.render_all(c)


class CopyIn(BaseModel):
    template: str


@router.post("/api/clients/contacts/{cid}/copied")
def api_copied(cid: int, body: CopyIn):
    """Journalise la copie d'un modèle dans l'historique (« DM copié : … »)."""
    if body.template not in msgs.BY_KEY:
        raise HTTPException(400, "Modèle inconnu")
    _contact_or_404(cid)
    kind, label = msgs.copy_kind(body.template)
    return _guard(service.add_event, cid, kind, label)


# ---------------------------------------------------------------- API : audit et livrable

@router.get("/api/clients/contacts/{cid}/audit")
def api_get_audit(cid: int):
    _contact_or_404(cid)
    a = audit.get_audit(cid)
    return {"audit": a, "completion": audit.completion(a), "average": audit.average(a)}


@router.put("/api/clients/contacts/{cid}/audit")
def api_save_audit(cid: int, data: dict[str, Any] = Body(...)):
    c = _contact_or_404(cid)
    a = _guard(audit.save_audit, cid, data)
    return {"audit": a, "completion": audit.completion(a), "average": audit.average(a),
            "message": audit.to_message(c, a), "radar": str(audit.radar_svg(a["scores"]))}


class ChecklistIn(BaseModel):
    key: str
    done: bool


@router.post("/api/clients/contacts/{cid}/checklist")
def api_checklist(cid: int, body: ChecklistIn):
    _contact_or_404(cid)
    a = _guard(audit.set_checklist, cid, body.key, body.done)
    return {"checklist": a["checklist"]}


class MiniAuditIn(BaseModel):
    contact_id: int | None = None
    prenom: str = ""
    handle: str = ""
    checks: dict[str, bool] = {}
    point_fort: str = ""
    probleme: str = ""
    save: bool = False


@router.post("/api/clients/mini-audit")
def api_mini_audit(body: MiniAuditIn):
    c = _contact_or_404(body.contact_id) if body.contact_id else None
    prenom = body.prenom or (c["prenom"] if c else "")
    handle = body.handle or (c["handle"] if c else "")
    text = audit.mini_audit_message(prenom, body.checks, body.point_fort, body.probleme, handle)
    if c and body.save:
        updates = {k: v for k, v in (("strength", body.point_fort), ("problem", body.probleme)) if v.strip()}
        if updates:
            service.update_contact(c["id"], updates)
        ko = [label for k, label, _ in audit.EXPRESS_CHECKS if not body.checks.get(k)]
        service.add_event(c["id"], "audit", "Mini-audit express copié",
                          "Points à corriger : " + (", ".join(ko) if ko else "aucun"))
    return {"message": text, "lines": len(text.splitlines())}


# ---------------------------------------------------------------- API : agenda, stats, exemple

@router.get("/api/clients/agenda")
def api_agenda():
    return service.agenda()


@router.get("/api/clients/stats")
def api_stats():
    return service.stats()


@router.post("/api/clients/example")
def api_load_example():
    n = seed.load_example()
    return {"created": n, "message": f"{n} fiches d'exemple chargées" if n else "L'exemple est déjà chargé"}


@router.delete("/api/clients/example")
def api_clear_example():
    n = seed.clear_example()
    return {"deleted": n, "message": f"{n} fiches d'exemple supprimées" if n else "Aucune fiche d'exemple"}
