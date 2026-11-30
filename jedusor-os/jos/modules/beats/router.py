"""Routes HTTP : page /beats et API JSON /api/beats/*."""
from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from jos import ui

from . import analysis, digger, keys, service, worker, youtube

router = APIRouter()
API = "/api/beats"

MEDIA_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".aif": "audio/aiff", ".aiff": "audio/aiff",
               ".flac": "audio/flac", ".m4a": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg",
               ".opus": "audio/ogg", ".caf": "audio/x-caf"}


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc).strip("'\""))
    return HTTPException(400, str(exc))


def _track_or_404(track_id: int) -> dict[str, Any]:
    track = service.get_track(track_id, with_peaks=False)
    if not track:
        raise HTTPException(404, "Prod introuvable")
    return track


# --------------------------------------------------------------------------- page

STATIC_DIR = Path(__file__).parent / "static"
ASSET_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


@router.get("/beats/assets/{name}")
def asset(name: str):
    """JS/CSS du module. Contournement : le noyau monte /static avant /static/beats, qui est donc masqué."""
    path = STATIC_DIR / Path(name).name
    if path.suffix not in ASSET_TYPES or not path.is_file():
        raise HTTPException(404, "Fichier introuvable")
    return FileResponse(path, media_type=ASSET_TYPES[path.suffix], headers={"Cache-Control": "no-cache"})


def _status() -> dict[str, Any]:
    return {"ffmpeg": analysis.ffmpeg_path(), "ytdlp": youtube.version(), "threads": worker.is_running(),
            "library": str(service.library_dir()), "exports": str(service.export_root())}


@router.get("/beats")
def page(request: Request, day: str | None = None):
    today = date.today().isoformat()
    day = day if day and len(day) == 10 else today
    selection = digger.get_selection(day)
    settings = service.get_settings()
    boot = {
        "day": day, "today": today, "settings": settings, "keys": keys.all_keys(),
        "statuses": service.STATUSES, "origins": service.ORIGINS,
        "status": _status(),
    }
    return ui.render(
        request, "beats/index.html", title="Beat Digger",
        selection=selection, day=day, is_today=day == today, history=digger.history(30),
        sources_count=len(digger.list_sources()), stats=service.library_stats(),
        settings=settings, status=boot["status"], summary=digger.summary,
        boot=json.dumps(boot, ensure_ascii=False),
    )


# --------------------------------------------------------------------------- bibliothèque

class TrackPatch(BaseModel):
    favorite: bool | None = None
    rating: int | None = None
    status: str | None = None
    tags: str | list[str] | None = None
    notes: str | None = None
    title: str | None = None
    bpm: float | None = None
    camelot: str | None = None


@router.get(f"{API}/tracks")
def tracks(q: str = "", bpm_min: float | None = None, bpm_max: float | None = None, key: str = "",
           compat: str = "", origin: str = "", status: str = "", favorite: bool = False, min_rating: int = 0,
           tag: str = "", halftime: bool = False, sort: str = "recent", limit: int = 2000):
    items = service.list_tracks(q=q, bpm_min=bpm_min, bpm_max=bpm_max, key=key, compat=compat, origin=origin,
                                status=status, favorite=favorite, min_rating=min_rating, tag=tag,
                                halftime=halftime, sort=sort, limit=limit)
    return {"items": items, "stats": service.library_stats(), "tags": service.all_tags()}


@router.get(f"{API}/tracks/{{track_id}}")
def track(track_id: int):
    found = service.get_track(track_id, with_peaks=True)
    if not found:
        raise HTTPException(404, "Prod introuvable")
    return found


@router.patch(f"{API}/tracks/{{track_id}}")
def patch_track(track_id: int, body: TrackPatch):
    try:
        return service.update_track(track_id, body.model_dump(exclude_unset=True))
    except (service.BeatsError, LookupError, ValueError) as exc:
        raise _fail(exc) from exc


@router.delete(f"{API}/tracks/{{track_id}}")
def delete_track(track_id: int, delete_file: bool = False):
    try:
        return service.delete_track(track_id, delete_file=delete_file)
    except (service.BeatsError, LookupError) as exc:
        raise _fail(exc) from exc


@router.post(f"{API}/tracks/{{track_id}}/analyze")
def reanalyze(track_id: int):
    _track_or_404(track_id)
    return {"job_id": worker.enqueue_analyze(track_id)}


@router.get(f"{API}/tracks/{{track_id}}/audio")
def audio(track_id: int):
    """Stream du fichier (FileResponse gère les requêtes Range : lecture et déplacement instantanés)."""
    track = _track_or_404(track_id)
    path = Path(track["path"])
    if not path.is_file():
        raise HTTPException(404, "Fichier introuvable sur le disque (déplacé ou supprimé ?)")
    return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                        filename=path.name, content_disposition_type="inline")


@router.post(f"{API}/tracks/{{track_id}}/reveal")
def reveal(track_id: int):
    track = _track_or_404(track_id)
    try:
        return service.reveal_in_finder(track["path"])
    except service.BeatsError as exc:
        raise _fail(exc) from exc


@router.get(f"{API}/export.csv")
def export_csv(q: str = "", bpm_min: float | None = None, bpm_max: float | None = None, key: str = "",
               compat: str = "", origin: str = "", status: str = "", favorite: bool = False, min_rating: int = 0,
               tag: str = "", halftime: bool = False):
    items = service.list_tracks(q=q, bpm_min=bpm_min, bpm_max=bpm_max, key=key, compat=compat, origin=origin,
                                status=status, favorite=favorite, min_rating=min_rating, tag=tag, halftime=halftime)
    name = f"beats-{date.today().isoformat()}.csv"
    return Response(service.export_csv(items), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post(f"{API}/export/favorites")
def export_favorites():
    try:
        return service.export_favorites()
    except service.BeatsError as exc:
        raise _fail(exc) from exc


# --------------------------------------------------------------------------- import local

class ScanBody(BaseModel):
    path: str
    watch: bool = True


@router.post(f"{API}/import")
async def import_files(files: list[UploadFile] = File(...)):
    """Glisser-déposer : fichiers copiés dans la bibliothèque puis analysés."""
    added, skipped = [], []
    for upload in files:
        name = Path(upload.filename or "").name
        if not name or not service.is_audio(Path(name)):
            skipped.append(name or "?")
            continue
        dest = service.unique_path(service.imports_dir(), service.safe_filename(Path(name).stem) + Path(name).suffix.lower())
        with dest.open("wb") as fh:
            shutil.copyfileobj(upload.file, fh)
        track_id = service.create_track(dest, title=Path(name).stem, origin="import", managed=1)
        worker.enqueue_analyze(track_id, title=name)
        added.append(track_id)
    if not added:
        raise HTTPException(400, "Aucun fichier audio reconnu (mp3, wav, aiff, flac, m4a…)")
    return {"added": added, "skipped": skipped}


@router.post(f"{API}/scan")
def scan(body: ScanBody):
    try:
        return service.add_folder(body.path, watched=body.watch)
    except service.BeatsError as exc:
        raise _fail(exc) from exc


@router.get(f"{API}/folders")
def folders():
    return service.list_folders()


@router.post(f"{API}/folders/{{folder_id}}/rescan")
def rescan(folder_id: int):
    folder = next((f for f in service.list_folders() if f["id"] == folder_id), None)
    if not folder:
        raise HTTPException(404, "Dossier introuvable")
    if not folder["exists"]:
        raise HTTPException(400, f"Dossier introuvable sur le disque : {folder['path']}")
    return service.scan_folder(Path(folder["path"]))


@router.delete(f"{API}/folders/{{folder_id}}")
def delete_folder(folder_id: int, forget_tracks: bool = False):
    try:
        service.remove_folder(folder_id, forget_tracks=forget_tracks)
    except LookupError as exc:
        raise _fail(exc) from exc
    return {"ok": True}


# --------------------------------------------------------------------------- téléchargements

class DownloadBody(BaseModel):
    urls: str
    format: str | None = None


@router.post(f"{API}/download")
def download(body: DownloadBody):
    urls = youtube.split_urls(body.urls)
    if not urls:
        raise HTTPException(400, "Aucun lien reconnu : colle une ou plusieurs URL YouTube (vidéo ou playlist)")
    fmt = body.format if body.format in ("mp3", "wav") else None
    ids = [worker.enqueue_download(u, audio_format=fmt) for u in urls]
    return {"jobs": ids, "count": len(ids), "worker": worker.is_running().get("worker", False)}


@router.get(f"{API}/jobs")
def jobs(limit: int = 100):
    return {"items": worker.list_jobs(limit), "counts": worker.job_counts()}


@router.post(f"{API}/jobs/{{job_id}}/retry")
def retry_job(job_id: int):
    worker.retry(job_id)
    return {"ok": True}


@router.post(f"{API}/jobs/{{job_id}}/cancel")
def cancel_job(job_id: int):
    worker.cancel(job_id)
    return {"ok": True}


@router.post(f"{API}/jobs/clear")
def clear_jobs():
    return {"deleted": worker.clear_finished()}


# --------------------------------------------------------------------------- digger

class SourceBody(BaseModel):
    kind: str
    value: str
    label: str = ""
    favorite: bool = False


class SourcePatch(BaseModel):
    favorite: bool | None = None
    enabled: bool | None = None
    label: str | None = None


class DecisionBody(BaseModel):
    decision: str | None = None


@router.get(f"{API}/sources")
def sources():
    return digger.list_sources()


@router.post(f"{API}/sources")
def add_source(body: SourceBody):
    try:
        return digger.add_source(body.kind, body.value, body.label, body.favorite)
    except service.BeatsError as exc:
        raise _fail(exc) from exc


@router.patch(f"{API}/sources/{{source_id}}")
def patch_source(source_id: int, body: SourcePatch):
    try:
        return digger.update_source(source_id, body.model_dump(exclude_unset=True))
    except LookupError as exc:
        raise _fail(exc) from exc


@router.delete(f"{API}/sources/{{source_id}}")
def delete_source(source_id: int):
    digger.delete_source(source_id)
    return {"ok": True}


def _dig_safely() -> None:
    try:
        digger.run(force=True)
    except Exception:  # l'erreur est enregistrée sur la sélection du jour
        pass


@router.post(f"{API}/dig")
def dig():
    """Lance (ou complète) la sélection du jour en arrière-plan ; l'UI suit via /selection."""
    if not digger.list_sources():
        raise HTTPException(400, "Ajoute d'abord une source : une recherche (ex : « Ninho type beat ») ou une chaîne")
    worker.run_in_background(_dig_safely)
    return {"ok": True, "day": date.today().isoformat()}


@router.get(f"{API}/selection")
def selection(day: str | None = None):
    return digger.get_selection(day or date.today().isoformat())


@router.get(f"{API}/selections")
def selections():
    return digger.history(90)


@router.post(f"{API}/selection-items/{{item_id}}/decision")
def decide(item_id: int, body: DecisionBody):
    try:
        return digger.set_decision(item_id, body.decision)
    except (service.BeatsError, LookupError) as exc:
        raise _fail(exc) from exc


# --------------------------------------------------------------------------- réglages

@router.get(f"{API}/settings")
def get_settings():
    return {"settings": service.get_settings(), "status": _status()}


@router.put(f"{API}/settings")
def put_settings(body: dict[str, Any]):
    try:
        return {"settings": service.save_settings(body), "status": _status()}
    except service.BeatsError as exc:
        raise _fail(exc) from exc


@router.get(f"{API}/keys")
def all_keys():
    return keys.all_keys()
