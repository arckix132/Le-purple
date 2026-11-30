"""File d'attente des téléchargements / analyses (en base) + thread de traitement + planificateur.

- Les jobs vivent dans `beats_jobs` : ils survivent à un redémarrage et sont visibles dans l'UI.
- Un job est « réclamé » par un UPDATE atomique : l'app et la CLI (LaunchAgent) peuvent tourner
  en même temps sans traiter deux fois le même job.
- `drain()` traite la file de façon synchrone (CLI, tests) ; `start()` lance le thread de fond.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from jos import db

from . import analysis, service, youtube

log = logging.getLogger("jos.beats")

_wake = threading.Event()
_stop = threading.Event()
_threads: dict[str, threading.Thread] = {}
SCHEDULER_INTERVAL = 30 * 60   # le planificateur vérifie toutes les 30 min
POLL_INTERVAL = 5              # la file est relue au moins toutes les 5 s (jobs ajoutés par la CLI)


# --------------------------------------------------------------------------- file d'attente

def _now() -> str:
    return service.now_iso()


def enqueue(kind: str, target: str, *, title: str | None = None, options: dict[str, Any] | None = None,
            track_id: int | None = None, item_id: int | None = None) -> int:
    job_id = db.execute(
        "INSERT INTO beats_jobs (kind, target, title, options, track_id, item_id) VALUES (?, ?, ?, ?, ?, ?)",
        (kind, target, title, json.dumps(options or {}), track_id, item_id))
    _wake.set()
    return job_id


def enqueue_download(url: str, *, title: str | None = None, item_id: int | None = None,
                     origin: str = "youtube", audio_format: str | None = None) -> int:
    opts = {"origin": origin, "format": audio_format or service.get_settings()["audio_format"]}
    return enqueue("download", url, title=title, options=opts, item_id=item_id)


def enqueue_analyze(track_id: int, *, title: str | None = None) -> int:
    track = db.row("SELECT path, title FROM beats_tracks WHERE id = ?", (track_id,))
    if not track:
        raise LookupError("Prod introuvable")
    db.execute("UPDATE beats_tracks SET analysis_status = 'pending', analysis_error = NULL WHERE id = ?", (track_id,))
    return enqueue("analyze", track["path"], title=title or track["title"], track_id=track_id)


def list_jobs(limit: int = 100) -> list[dict[str, Any]]:
    rows = db.rows("""
        SELECT * FROM beats_jobs
        ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,
                 CASE WHEN status IN ('running', 'queued') THEN id END ASC, id DESC
        LIMIT ?""", (limit,))
    for r in rows:
        r["options"] = json.loads(r.get("options") or "{}")
    return rows


def job_counts() -> dict[str, int]:
    out = {"queued": 0, "running": 0, "error": 0, "done": 0}
    for r in db.rows("SELECT status, COUNT(*) AS n FROM beats_jobs GROUP BY status"):
        out[r["status"]] = r["n"]
    return out


def _update(job_id: int, **fields: Any) -> None:
    sets = ", ".join(f"{k} = ?" for k in fields)
    db.execute(f"UPDATE beats_jobs SET {sets} WHERE id = ?", [*fields.values(), job_id])


def _status(job_id: int) -> str | None:
    found = db.row("SELECT status FROM beats_jobs WHERE id = ?", (job_id,))
    return found["status"] if found else None


def cancel(job_id: int) -> None:
    """Annule un job en attente ; un job en cours s'arrête au prochain point de contrôle."""
    db.execute("UPDATE beats_jobs SET status = 'cancelled', finished_at = ?, message = 'Annulé' "
               "WHERE id = ? AND status IN ('queued', 'running')", (_now(), job_id))


def retry(job_id: int) -> None:
    db.execute("UPDATE beats_jobs SET status = 'queued', progress = 0, message = NULL, pid = NULL, "
               "started_at = NULL, finished_at = NULL WHERE id = ? AND status IN ('error', 'cancelled')", (job_id,))
    _wake.set()


def clear_finished() -> int:
    return db.execute("DELETE FROM beats_jobs WHERE status IN ('done', 'cancelled', 'error')")


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def recover_stale() -> int:
    """Remet en file les jobs « en cours » dont le process a disparu (app quittée en plein téléchargement)."""
    n = 0
    for job in db.rows("SELECT id, pid FROM beats_jobs WHERE status = 'running'"):
        if job["pid"] != os.getpid() and not _pid_alive(job["pid"]):
            _update(job["id"], status="queued", pid=None, progress=0, message="Repris après interruption")
            n += 1
    return n


def claim_next() -> dict[str, Any] | None:
    """Réclame atomiquement le plus ancien job en attente."""
    with db.tx() as conn:
        row = conn.execute("SELECT id FROM beats_jobs WHERE status = 'queued' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return None
        cur = conn.execute("UPDATE beats_jobs SET status = 'running', pid = ?, started_at = ?, progress = 0 "
                           "WHERE id = ? AND status = 'queued'", (os.getpid(), _now(), row["id"]))
        if cur.rowcount != 1:
            return None
        job = dict(conn.execute("SELECT * FROM beats_jobs WHERE id = ?", (row["id"],)).fetchone())
    job["options"] = json.loads(job.get("options") or "{}")
    return job


# --------------------------------------------------------------------------- exécution

def run_job(job: dict[str, Any]) -> None:
    job_id = job["id"]
    try:
        if job["kind"] == "download":
            message = _run_download(job)
        elif job["kind"] == "analyze":
            message = _run_analyze(job)
        else:
            raise service.BeatsError(f"Type de job inconnu : {job['kind']}")
        if _status(job_id) == "running":
            _update(job_id, status="done", progress=1, message=message, finished_at=_now())
    except youtube.Cancelled:
        _update(job_id, status="cancelled", message="Annulé", finished_at=_now())
    except (youtube.YouTubeError, analysis.AnalysisError, service.BeatsError, LookupError) as exc:
        _update(job_id, status="error", message=str(exc), finished_at=_now())
    except Exception as exc:  # bug inattendu : on le journalise mais on ne tue pas le worker
        log.exception("Job %s en échec", job_id)
        _update(job_id, status="error", message=f"Erreur inattendue : {exc}", finished_at=_now())


def _analyze_into(track_id: int, path: Path) -> dict[str, Any] | None:
    """Analyse et enregistre ; renvoie le résultat ou None (erreur enregistrée sur la prod)."""
    settings = service.get_settings()
    try:
        result = analysis.analyze_file(path, bpm_range=(settings["bpm_min"], settings["bpm_max"]),
                                       segment=settings["analysis_seconds"])
    except analysis.AnalysisError as exc:
        service.save_analysis_error(track_id, str(exc))
        return None
    service.save_analysis(track_id, result)
    return result


def _run_analyze(job: dict[str, Any]) -> str:
    track_id = job["track_id"]
    track = db.row("SELECT * FROM beats_tracks WHERE id = ?", (track_id,))
    if not track:
        raise LookupError("Prod supprimée entre-temps")
    _update(job["id"], progress=0.2, message="Analyse BPM et tonalité")
    result = _analyze_into(track_id, Path(track["path"]))
    if result is None:
        err = (db.row("SELECT analysis_error FROM beats_tracks WHERE id = ?", (track_id,)) or {}).get("analysis_error")
        raise analysis.AnalysisError(err or "Analyse impossible")
    _after_analysis(track_id)
    return _summary(result)


def _summary(result: dict[str, Any]) -> str:
    bits = []
    if result.get("bpm"):
        bits.append(f"{round(result['bpm'])} BPM")
    if result.get("key_en"):
        bits.append(f"{result['key_en']} ({result['camelot']})")
    return " · ".join(bits) or "Analysée"


def _after_analysis(track_id: int) -> None:
    """Met à jour le score des éléments de sélection liés (BPM/tonalité réels)."""
    from . import digger
    for item in db.rows("SELECT id FROM beats_selection_items WHERE track_id = ?", (track_id,)):
        digger.rescore_item(item["id"])


def _link_item(item_id: int | None, track_id: int) -> None:
    if item_id:
        db.execute("UPDATE beats_selection_items SET track_id = ? WHERE id = ?", (track_id, item_id))


def _run_download(job: dict[str, Any]) -> str:
    url, opts = job["target"], job["options"]
    origin = opts.get("origin", "youtube")

    # Playlist / chaîne : on éclate en un job par vidéo.
    if youtube.is_collection_url(url):
        _update(job["id"], progress=0.1, message="Lecture de la playlist")
        entries = [e for e in youtube.expand(url) if e.get("url")]
        if not entries:
            raise youtube.YouTubeError("Playlist vide ou privée")
        for e in entries:
            enqueue_download(e["url"], title=e.get("title"), origin=origin, audio_format=opts.get("format"))
        return f"Playlist : {len(entries)} vidéos ajoutées à la file"

    vid = youtube.video_id_from_url(url)
    if vid:
        existing = service.track_by_video(vid)
        if existing and Path(existing["path"]).exists():
            _link_item(job.get("item_id"), existing["id"])
            return "Déjà dans la bibliothèque"

    last_check = [0.0]

    def progress(fraction: float, message: str) -> bool:
        # Écrit en base au plus 2 fois par seconde et vérifie une éventuelle annulation.
        now = time.monotonic()
        if now - last_check[0] < 0.5 and fraction < 0.8:
            return True
        last_check[0] = now
        if _status(job["id"]) == "cancelled":
            return False
        _update(job["id"], progress=round(fraction, 3), message=message)
        return True

    tmp_path, info = youtube.download(url, service.incoming_dir(), opts.get("format", "mp3"), progress)
    if not job.get("title"):
        _update(job["id"], title=info["title"])
    _update(job["id"], progress=0.88, message="Analyse BPM et tonalité")

    # Rangement provisoire, puis analyse, puis nom définitif « Titre [140 BPM] [Am].mp3 ».
    final = service.unique_path(service.library_dir(), service.track_filename(info["title"], None, None, tmp_path.suffix))
    tmp_path.replace(final)
    track_id = service.create_track(
        final, title=info["title"], channel=info.get("channel"), channel_url=info.get("channel_url"),
        url=info.get("url") or url, video_id=info.get("video_id"), views=info.get("views"),
        upload_date=info.get("upload_date"), thumbnail=info.get("thumbnail"), duration=info.get("duration"),
        origin=origin, managed=1)
    _update(job["id"], track_id=track_id)
    _link_item(job.get("item_id"), track_id)

    result = _analyze_into(track_id, final)
    if result is None:
        err = (db.row("SELECT analysis_error FROM beats_tracks WHERE id = ?", (track_id,)) or {}).get("analysis_error")
        return f"Téléchargée, analyse impossible : {err}"
    renamed = service.unique_path(service.library_dir(),
                                  service.track_filename(info["title"], result.get("bpm"), result.get("key_en"), final.suffix))
    try:
        final.replace(renamed)
        service.set_path(track_id, renamed)
    except OSError:
        log.warning("Renommage impossible : %s", final)
    _after_analysis(track_id)
    return _summary(result)


def drain(max_jobs: int | None = None) -> int:
    """Traite la file jusqu'à épuisement (synchrone). Renvoie le nombre de jobs traités."""
    done = 0
    while max_jobs is None or done < max_jobs:
        job = claim_next()
        if not job:
            break
        run_job(job)
        done += 1
    return done


# --------------------------------------------------------------------------- threads

def _worker_loop() -> None:
    recover_stale()
    while not _stop.is_set():
        try:
            job = claim_next()
        except Exception:
            log.exception("Lecture de la file impossible")
            job = None
        if job:
            run_job(job)
            continue
        _wake.wait(POLL_INTERVAL)
        _wake.clear()


def _scheduler_loop() -> None:
    from . import digger
    # Petit délai : laisse l'app finir de démarrer avant de lancer du réseau.
    if _stop.wait(15):
        return
    while not _stop.is_set():
        try:
            if digger.is_due(datetime.now()):
                digger.run()
            service.rescan_watched()
        except Exception:
            log.exception("Planificateur du digger en échec")
        _stop.wait(SCHEDULER_INTERVAL)


def worker_enabled() -> bool:
    # JOS_WORKER prime ; sinon on suit JOS_SCHEDULER (=0 en test : rien ne tourne en fond).
    return os.environ.get("JOS_WORKER", os.environ.get("JOS_SCHEDULER", "1")) != "0"


def scheduler_enabled() -> bool:
    return os.environ.get("JOS_SCHEDULER", "1") != "0"


def _spawn(name: str, target: Any) -> None:
    thread = _threads.get(name)
    if thread and thread.is_alive():
        return
    thread = threading.Thread(target=target, name=f"beats-{name}", daemon=True)
    _threads[name] = thread
    thread.start()


def start() -> None:
    """Appelé par MODULE['startup'] : lance le worker et le planificateur (sauf JOS_SCHEDULER=0)."""
    _stop.clear()
    if worker_enabled():
        _spawn("worker", _worker_loop)
    if scheduler_enabled():
        _spawn("scheduler", _scheduler_loop)


def stop(timeout: float = 5) -> None:
    _stop.set()
    _wake.set()
    for thread in list(_threads.values()):
        thread.join(timeout)
    _threads.clear()


def is_running() -> dict[str, bool]:
    return {name: t.is_alive() for name, t in _threads.items()}


def wake() -> None:
    _wake.set()


def run_in_background(fn: Any, *args: Any) -> threading.Thread:
    """Pour « Lancer maintenant » : le digger fait du réseau, on ne bloque pas la requête HTTP."""
    thread = threading.Thread(target=fn, args=args, name="beats-dig-now", daemon=True)
    thread.start()
    return thread
