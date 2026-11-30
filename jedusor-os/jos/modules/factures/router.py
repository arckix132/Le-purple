"""Routes du module Factures : pages HTML sous /factures, JSON sous /api/factures."""
from __future__ import annotations

from datetime import date
from functools import wraps
from typing import Any, Callable

from fastapi import APIRouter, Body, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response

from jos import config, ui

from . import emails, export, facturx, service, urssaf
from . import settings as st
from .mentions import build_view
from .money import euros_str, fmt_eur

router = APIRouter()
API = "/api/factures"
MAX_LOGO = 2 * 1024 * 1024


def guard(fn: Callable) -> Callable:
    """Traduit les erreurs métier en réponses HTTP lisibles."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except service.FacturesError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return wrapper


def _page(request: Request, template: str, title: str, tab: str, **ctx: Any):
    s = st.load()
    return ui.render(request, f"factures/{template}", title=title, tab=tab, active="factures",
                     settings_missing=st.missing_for_validation(s), s=s, **ctx)


def _json_doc(d: dict[str, Any]) -> dict[str, Any]:
    """Document sérialisable pour le JS (montants en centimes + chaînes prêtes à éditer)."""
    out = {k: v for k, v in d.items() if k not in ("issuer_json", "client_json")}
    out["lines"] = [{**ln, "unit_price": euros_str(ln["unit_price_cents"])} for ln in d.get("lines", [])]
    return out


# ============================================================================================ pages

@router.get("/factures")
def index(request: Request, type: str = "", status: str = "", q: str = ""):
    docs = service.list_documents(type=type or None, status=status or None, q=q.strip())
    ov = service.overview()
    t = date.today()
    prev = (t.year - 1, 12) if t.month == 1 else (t.year, t.month - 1)
    ca_month, ca_prev = urssaf.month_ca(t.year, t.month), urssaf.month_ca(*prev)
    any_doc = bool(docs) or bool(type or status or q) and bool(service.list_documents())
    return _page(request, "index.html", "Factures", "documents", docs=docs, ov=ov, ca_month=ca_month,
                 ca_prev=ca_prev, f_type=type, f_status=status, q=q, any_doc=any_doc)


@router.get("/factures/doc/nouveau")
def new_document(request: Request, type: str = "facture", client_id: int | None = None):
    if type not in service.TYPES or type == "avoir":
        raise HTTPException(404, "Type de document inconnu")
    blank = {"id": None, "type": type, "kind": "standard", "number": None, "client_id": client_id, "subject": "",
             "issue_date": None, "due_date": None, "valid_until": None, "service_date": None, "service_end": None,
             "delivery_address": "", "notes": "", "lines": [], "type_label": service.TYPE_LABELS[type],
             "source_number": None}
    return _editor(request, blank)


def _editor(request: Request, d: dict[str, Any]):
    s = st.load()
    return _page(request, "editor.html", f"{d['type_label']} {d.get('number') or ''}".strip(), "documents", doc=d,
                 data={"doc": _json_doc(d), "clients": service.list_clients(), "catalog": service.list_catalog(True),
                       "regime": s["vat_regime"], "natures": st.NATURES, "vat_rates": st.VAT_RATES,
                       "units": st.UNITS, "default_nature": s["default_nature"],
                       "payment_days": s["payment_days"], "quote_validity_days": s["quote_validity_days"]})


@router.get("/factures/doc/{doc_id}")
@guard
def document_page(request: Request, doc_id: int):
    d = service.get_document(doc_id)
    if not d["number"]:
        return _editor(request, d)
    view = build_view(d)
    return _page(request, "view.html", f"{d['type_label']} {d['number']}", "documents", doc=d, v=view,
                 email=emails.send_email(d), reminders=emails.reminders(d) if d["remaining_cents"] > 0 else [],
                 methods=st.PAYMENT_METHODS, remaining=euros_str(max(d["remaining_cents"], 0)),
                 data={"id": d["id"], "type": d["type"], "remaining": euros_str(max(d["remaining_cents"], 0))})


@router.get("/factures/doc/{doc_id}/papier")
@guard
def paper_fragment(request: Request, doc_id: int):
    """Aperçu HTML seul (fragment), utilisé par l'éditeur."""
    v = build_view(service.get_document(doc_id))
    html = ui.env.get_template("factures/_paper.html").render(v=v, request=request)
    return Response(html, media_type="text/html")


@router.get("/factures/doc/{doc_id}/pdf")
@guard
def document_pdf(doc_id: int, inline: bool = False):
    data, filename = export.document_pdf(doc_id)
    disp = "inline" if inline else "attachment"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{disp}; filename="{filename}"'})


@router.get("/factures/doc/{doc_id}/xml")
@guard
def document_xml(doc_id: int):
    d = service.get_document(doc_id)
    if d["type"] not in ("facture", "avoir"):
        raise HTTPException(400, "Le XML Factur-X concerne les factures et les avoirs.")
    if not d["number"]:
        raise HTTPException(400, "Valide le document avant d'exporter le XML.")
    xml = export.xml_for(d)
    return Response(xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{d["number"]}.xml"'})


@router.get("/factures/clients")
def clients_page(request: Request, q: str = "", id: int | None = None):
    return _page(request, "clients.html", "Clients", "clients", clients=service.list_clients(q.strip()), q=q,
                 open_id=id)


@router.get("/factures/catalogue")
def catalog_page(request: Request):
    return _page(request, "catalogue.html", "Catalogue", "catalogue", items=service.list_catalog(),
                 natures=st.NATURES, units=st.UNITS, vat_rates=st.VAT_RATES)


@router.get("/factures/urssaf")
def urssaf_page(request: Request, year: int | None = None):
    t = date.today()
    year = year or t.year
    dash = urssaf.dashboard(year)
    years = sorted({t.year, t.year - 1, year} | {int(r["y"]) for r in _payment_years()}, reverse=True)
    chart = {"labels": [m["label"] for m in dash["months"]],
             "series": [{"name": st.NATURES_SHORT[n], "values": [m[n] / 100 for m in dash["months"]]}
                        for n in urssaf.NATURE_KEYS]}
    return _page(request, "urssaf.html", "URSSAF & CA", "urssaf", d=dash, years=years, chart=chart,
                 natures=st.NATURES, natures_short=st.NATURES_SHORT, defaults=urssaf.RATES_2026,
                 thresholds_defaults=urssaf.THRESHOLDS_2026)


def _payment_years() -> list[dict[str, Any]]:
    from jos import db
    return db.rows("SELECT DISTINCT substr(paid_on, 1, 4) AS y FROM factures_payments")


@router.get("/factures/urssaf/recettes.csv")
def recettes_csv(year: int | None = None, start: str | None = None, end: str | None = None):
    try:
        if start and end:
            a, b = date.fromisoformat(start), date.fromisoformat(end)
        else:
            y = year or date.today().year
            a, b = date(y, 1, 1), date(y, 12, 31)
    except ValueError as exc:
        raise HTTPException(400, "Dates invalides") from exc
    name = f"livre-des-recettes-{a.isoformat()}_{b.isoformat()}.csv" if start else f"livre-des-recettes-{a.year}.csv"
    return Response(urssaf.recettes_csv(a, b), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/factures/efacturation")
def einvoicing_page(request: Request):
    return _page(request, "efacturation.html", "Facturation électronique", "efacturation",
                 facturx_ok=facturx.available())


@router.get("/factures/reglages")
def settings_page(request: Request):
    s = st.load()
    return _page(request, "reglages.html", "Réglages factures", "reglages", natures=st.NATURES,
                 warnings=st.warnings(s), logo=st.logo_path(s), data={"settings": s})


# ============================================================================================ API

@router.get(f"{API}/settings")
def api_settings():
    s = st.load()
    return {"settings": s, "missing": st.missing_for_validation(s), "warnings": st.warnings(s)}


@router.put(f"{API}/settings")
@guard
def api_save_settings(payload: dict[str, Any] = Body(...)):
    payload.pop("logo", None)
    payload.pop("catalog_seeded", None)
    s = st.save(payload)
    return {"settings": s, "missing": st.missing_for_validation(s), "warnings": st.warnings(s)}


@router.post(f"{API}/settings/logo")
async def api_upload_logo(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > MAX_LOGO:
        raise HTTPException(400, "Logo trop lourd (2 Mo maximum)")
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = "png"
    elif data[:3] == b"\xff\xd8\xff":
        ext = "jpg"
    else:
        raise HTTPException(400, "Formats acceptés : PNG ou JPEG")
    folder = config.module_dir("factures")
    for old in folder.glob("logo.*"):
        old.unlink()
    (folder / f"logo.{ext}").write_bytes(data)
    st.save({"logo": f"logo.{ext}"})
    return {"ok": True, "logo": f"logo.{ext}"}


@router.delete(f"{API}/settings/logo")
def api_delete_logo():
    path = st.logo_path()
    if path:
        path.unlink(missing_ok=True)
    st.save({"logo": ""})
    return {"ok": True}


@router.get(f"{API}/logo")
def api_logo():
    path = st.logo_path()
    if not path:
        raise HTTPException(404, "Pas de logo")
    return FileResponse(path)


@router.get(f"{API}/archive-logo/{{name}}")
def api_archived_logo(name: str):
    path = st.logo_path({"logo": name})
    if not path:
        raise HTTPException(404, "Logo introuvable")
    return FileResponse(path)


# ---- clients

@router.get(f"{API}/clients")
def api_clients(q: str = ""):
    return service.list_clients(q.strip())


@router.post(f"{API}/clients")
@guard
def api_create_client(payload: dict[str, Any] = Body(...)):
    return service.create_client(payload)


@router.get(f"{API}/clients/{{client_id}}")
@guard
def api_client(client_id: int):
    return service.get_client(client_id)


@router.put(f"{API}/clients/{{client_id}}")
@guard
def api_update_client(client_id: int, payload: dict[str, Any] = Body(...)):
    return service.update_client(client_id, payload)


@router.delete(f"{API}/clients/{{client_id}}")
@guard
def api_delete_client(client_id: int):
    service.delete_client(client_id)
    return {"ok": True}


# ---- catalogue

@router.get(f"{API}/catalogue")
def api_catalog(active: bool = False):
    return service.list_catalog(active)


@router.post(f"{API}/catalogue")
@guard
def api_create_item(payload: dict[str, Any] = Body(...)):
    return service.create_catalog_item(payload)


@router.put(f"{API}/catalogue/{{item_id}}")
@guard
def api_update_item(item_id: int, payload: dict[str, Any] = Body(...)):
    return service.update_catalog_item(item_id, payload)


@router.delete(f"{API}/catalogue/{{item_id}}")
@guard
def api_delete_item(item_id: int):
    service.delete_catalog_item(item_id)
    return {"ok": True}


# ---- documents

@router.get(f"{API}/documents")
def api_documents(type: str = "", status: str = "", q: str = "", client_id: int | None = None):
    docs = service.list_documents(type=type or None, status=status or None, q=q.strip(), client_id=client_id)
    keep = ("id", "type", "kind", "number", "display_number", "type_label", "client_id", "client_name", "subject",
            "issue_date", "due_date", "valid_until", "total_ht_cents", "total_ttc_cents", "paid_cents",
            "remaining_cents", "status", "status_label", "status_tone", "overdue_days")
    return [{k: d.get(k) for k in keep} for d in docs]


@router.post(f"{API}/documents")
@guard
def api_create_document(payload: dict[str, Any] = Body(...)):
    doc_type = payload.pop("type", "facture")
    if doc_type == "avoir":
        raise HTTPException(400, "Un avoir se crée depuis la facture concernée.")
    return _json_doc(service.create_document(doc_type, payload))


@router.get(f"{API}/documents/{{doc_id}}")
@guard
def api_document(doc_id: int):
    return _json_doc(service.get_document(doc_id))


@router.put(f"{API}/documents/{{doc_id}}")
@guard
def api_update_document(doc_id: int, payload: dict[str, Any] = Body(...)):
    return _json_doc(service.update_document(doc_id, payload))


@router.delete(f"{API}/documents/{{doc_id}}")
@guard
def api_delete_document(doc_id: int):
    service.delete_document(doc_id)
    return {"ok": True}


@router.get(f"{API}/documents/{{doc_id}}/readiness")
@guard
def api_readiness(doc_id: int):
    return service.readiness(doc_id)


@router.post(f"{API}/documents/{{doc_id}}/valider")
@guard
def api_validate(doc_id: int, payload: dict[str, Any] = Body(default={})):
    return _json_doc(service.validate_document(doc_id, payload.get("issue_date")))


@router.post(f"{API}/documents/{{doc_id}}/envoye")
@guard
def api_mark_sent(doc_id: int):
    return _json_doc(service.mark_sent(doc_id))


@router.post(f"{API}/documents/{{doc_id}}/decision")
@guard
def api_decision(doc_id: int, payload: dict[str, Any] = Body(...)):
    return _json_doc(service.set_decision(doc_id, payload.get("decision")))


@router.post(f"{API}/documents/{{doc_id}}/facturer")
@guard
def api_invoice_quote(doc_id: int, payload: dict[str, Any] = Body(default={})):
    return _json_doc(service.invoice_from_quote(doc_id, payload.get("mode", "total"), payload.get("pct")))


@router.post(f"{API}/documents/{{doc_id}}/avoir")
@guard
def api_credit_note(doc_id: int):
    return _json_doc(service.credit_note(doc_id))


@router.post(f"{API}/documents/{{doc_id}}/dupliquer")
@guard
def api_duplicate(doc_id: int):
    return _json_doc(service.duplicate(doc_id))


@router.get(f"{API}/documents/{{doc_id}}/email")
@guard
def api_email(doc_id: int):
    d = service.get_document(doc_id)
    return {"send": emails.send_email(d), "reminders": emails.reminders(d)}


@router.post(f"{API}/documents/{{doc_id}}/paiements")
@guard
def api_add_payment(doc_id: int, payload: dict[str, Any] = Body(...)):
    return _json_doc(service.add_payment(doc_id, payload.get("amount"), payload.get("paid_on"),
                                         payload.get("method") or "virement", payload.get("reference") or "",
                                         payload.get("note") or ""))


@router.delete(f"{API}/paiements/{{payment_id}}")
@guard
def api_delete_payment(payment_id: int):
    return _json_doc(service.delete_payment(payment_id))


# ---- tableaux de bord

@router.get(f"{API}/urssaf")
def api_urssaf(year: int | None = Query(default=None)):
    d = urssaf.dashboard(year or date.today().year)
    d["rows"] = d["rows"][-200:]
    return d


@router.get(f"{API}/overview")
def api_overview():
    return service.overview()


@router.get("/factures/nouvelle")
def shortcut_new():
    return RedirectResponse("/factures/doc/nouveau?type=facture")


def _unused() -> None:  # garde fmt_eur importé pour les gabarits éventuels
    fmt_eur(0)
