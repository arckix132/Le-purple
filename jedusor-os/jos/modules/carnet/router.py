"""Pages /carnet et API JSON /api/carnet."""
from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel

from jos import ui

from . import constraints, service
from .analysis import analyze
from .rhymes import find_rhymes
from .syllables import count_line

router = APIRouter()


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except service.NotFound as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


# ------------------------------------------------------------------------------ pages
@router.get("/carnet", response_class=HTMLResponse)
def page_list(request: Request, q: str = "", status: str = "", tag: str = "", sort: str = "recent"):
    texts = service.list_texts(q, status, tag, sort)
    return ui.render(request, "carnet/index.html", title="Carnet", texts=texts, tags=service.all_tags(),
                     statuses=service.STATUSES, q=q, status=status, tag=tag, sort=sort,
                     has_seed=any(t["seed"] for t in texts), active="carnet")


@router.get("/carnet/_cards", response_class=HTMLResponse)
def page_cards(request: Request, q: str = "", status: str = "", tag: str = "", sort: str = "recent"):
    texts = service.list_texts(q, status, tag, sort)
    return ui.render(request, "carnet/_cards.html", texts=texts, q=q, status=status, tag=tag)


@router.get("/carnet/idees", response_class=HTMLResponse)
def page_ideas(request: Request):
    return ui.render(request, "carnet/ideas.html", title="Banque d'idées", ideas=service.list_ideas(),
                     kinds=service.IDEA_KINDS, constraint=constraints.of_the_day(), active="carnet")


@router.get("/carnet/{text_id:int}", response_class=HTMLResponse)
def page_editor(request: Request, text_id: int):
    text = _guard(service.get_text, text_id)
    return ui.render(request, "carnet/editor.html", title=text["title"], text=text,
                     statuses=service.STATUSES, active="carnet")


@router.get("/carnet/{text_id:int}/imprimer", response_class=HTMLResponse)
def page_print(request: Request, text_id: int, auto: int = 0):
    text = _guard(service.get_text, text_id)
    data = analyze(text["content"], text["bpm"])
    return ui.render(request, "carnet/print.html", text=text, analysis=data, auto=auto,
                     statuses=service.STATUSES)


# ------------------------------------------------------------------------------ textes
class TextIn(BaseModel):
    title: str | None = None
    content: str | None = None
    status: str | None = None
    bpm: float | None = None
    tags: str | list[str] | None = None
    beat_ref: str | None = None


def _payload(body: TextIn) -> dict[str, Any]:
    return body.model_dump(exclude_unset=True)


@router.get("/api/carnet/texts")
def api_texts(q: str = "", status: str = "", tag: str = "", sort: str = "recent"):
    return service.list_texts(q, status, tag, sort)


@router.post("/api/carnet/texts", status_code=201)
def api_create(body: TextIn):
    return _guard(service.create_text, _payload(body))


@router.get("/api/carnet/texts/{text_id}")
def api_get(text_id: int):
    return _guard(service.get_text, text_id)


@router.put("/api/carnet/texts/{text_id}")
def api_update(text_id: int, body: TextIn):
    return _guard(service.update_text, text_id, _payload(body))


@router.post("/api/carnet/texts/{text_id}/save")
def api_save_beacon(text_id: int, body: TextIn):
    """Même chose que PUT, pour navigator.sendBeacon à la fermeture de la page."""
    return _guard(service.update_text, text_id, _payload(body))


@router.delete("/api/carnet/texts/{text_id}")
def api_delete(text_id: int):
    _guard(service.delete_text, text_id)
    return {"ok": True}


@router.get("/api/carnet/texts/{text_id}/export.txt")
def api_export(text_id: int):
    name, body = _guard(service.export_txt, text_id)
    return PlainTextResponse(body, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/api/carnet/texts/{text_id}/versions")
def api_versions(text_id: int):
    return _guard(service.list_versions, text_id)


@router.post("/api/carnet/texts/{text_id}/versions", status_code=201)
def api_snapshot(text_id: int):
    return _guard(service.snapshot, text_id, "manuel")


@router.get("/api/carnet/versions/{version_id}")
def api_version(version_id: int):
    return _guard(service.get_version, version_id)


@router.post("/api/carnet/texts/{text_id}/versions/{version_id}/restore")
def api_restore(text_id: int, version_id: int):
    return _guard(service.restore, text_id, version_id)


@router.post("/api/carnet/import")
async def api_import(files: list[UploadFile] = File(...)):
    created, errors = [], []
    for f in files:
        data = await f.read()
        try:
            created.append(service.import_file(f.filename or "texte.txt", data))
        except ValueError as e:
            errors.append(str(e))
    return {"created": created, "errors": errors}


@router.delete("/api/carnet/seed")
def api_remove_seed():
    return {"removed": service.remove_seed()}


# ------------------------------------------------------------------------------ analyse & rimes
class AnalyzeIn(BaseModel):
    text: str = ""
    bpm: float | None = None


@router.post("/api/carnet/analyze")
def api_analyze(body: AnalyzeIn):
    if len(body.text) > 200_000:
        raise HTTPException(413, "Texte trop long pour l'analyse")
    return analyze(body.text, body.bpm)


@router.get("/api/carnet/rhymes")
def api_rhymes(word: str = "", syllables: int | None = None, limit: int = 40):
    return find_rhymes(word[:60], syllables, max(1, min(limit, 150)))


@router.get("/api/carnet/syllables")
def api_syllables(text: str = ""):
    return {"lines": [count_line(line) for line in text.split("\n")]}


# ------------------------------------------------------------------------------ idées
class IdeaIn(BaseModel):
    content: str | None = None
    kind: str | None = None
    tags: str | list[str] | None = None
    favorite: bool | None = None


@router.get("/api/carnet/ideas")
def api_ideas(q: str = "", kind: str = "", tag: str = "", favorite: bool = False):
    return service.list_ideas(q, kind, tag, favorite)


@router.get("/carnet/_ideas", response_class=HTMLResponse)
def page_ideas_list(request: Request, q: str = "", kind: str = "", favorite: bool = False):
    return ui.render(request, "carnet/_ideas.html", ideas=service.list_ideas(q, kind, "", favorite))


@router.post("/api/carnet/ideas", status_code=201)
def api_create_idea(body: IdeaIn):
    return _guard(service.create_idea, body.model_dump(exclude_unset=True))


@router.put("/api/carnet/ideas/{idea_id}")
def api_update_idea(idea_id: int, body: IdeaIn):
    return _guard(service.update_idea, idea_id, body.model_dump(exclude_unset=True))


@router.delete("/api/carnet/ideas/{idea_id}")
def api_delete_idea(idea_id: int):
    _guard(service.delete_idea, idea_id)
    return {"ok": True}


@router.get("/api/carnet/constraint")
def api_constraint(random_draw: bool = False):
    if random_draw:
        return constraints.draw(random.randrange(1 << 30))
    return constraints.of_the_day()


# ------------------------------------------------------------------------------ prods
@router.get("/api/carnet/beats")
def api_beats(q: str = ""):
    return service.beats_library(q)


@router.get("/api/carnet/beats/{beat_id}/audio")
def api_beat_audio(beat_id: int):
    return FileResponse(_guard(service.beat_path, beat_id))
