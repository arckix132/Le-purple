"""Logique métier du module Sorties : catalogue, splits, plans de sortie, modèles, licences, tableau de bord.

Aucune dépendance HTTP : tout se teste en appelant ces fonctions directement.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from jos import config, db

from . import contracts, planner

SLUG = "sorties"

TRACK_STATUSES: list[tuple[str, str]] = [
    ("idee", "Idée"), ("ecriture", "Écriture"), ("enregistre", "Enregistré"),
    ("mixe", "Mixé"), ("masterise", "Masterisé"), ("sorti", "Sorti"),
]
STATUS_LABELS = dict(TRACK_STATUSES)
STATUS_INDEX = {k: i for i, (k, _) in enumerate(TRACK_STATUSES)}
PROJECT_KINDS = {"single": "Single", "ep": "EP", "album": "Album", "mixtape": "Mixtape"}
ROLES = ["auteur", "compositeur", "beatmaker", "arrangeur", "interprète", "éditeur"]
PROS = ["SACEM", "SABAM", "SOCAN", "SUISA", "ASCAP", "BMI", "PRS", "GEMA", "Non inscrit"]
DISTRIBUTORS = ["DistroKid", "TuneCore", "Believe", "Spinnup", "Amuse", "RouteNote", "CD Baby", "IDOL"]
KEYS = [f"{fr} {mode} ({en}{'m' if mode == 'mineur' else ''})"
        for fr, en in [("Do", "C"), ("Do#", "C#"), ("Ré", "D"), ("Mib", "Eb"), ("Mi", "E"), ("Fa", "F"),
                       ("Fa#", "F#"), ("Sol", "G"), ("Lab", "Ab"), ("La", "A"), ("Sib", "Bb"), ("Si", "B")]
        for mode in ("mineur", "majeur")]
LINK_FIELDS = [("spotify_url", "Spotify"), ("apple_url", "Apple Music"), ("youtube_url", "YouTube"),
               ("deezer_url", "Deezer")]
FILE_FIELDS = [("master_path", "Master WAV"), ("instru_path", "Instrumentale"), ("stems_path", "Stems"),
               ("cover_path", "Pochette")]
TRACK_FIELDS = ["title", "main_artists", "feat_artists", "producers", "bpm", "musical_key", "duration_sec",
                "status", "isrc", "release_date", "distributor", "spotify_url", "apple_url", "youtube_url",
                "deezer_url", "master_path", "instru_path", "stems_path", "cover_path", "lyrics", "notes",
                "epk_hidden"]
PROJECT_FIELDS = ["title", "kind", "artists", "release_date", "distributor", "upc", "cover_path", "notes"]
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

SETTINGS_DEFAULTS: dict[str, str] = {
    "artist_name": "Jédusor",
    "legal_name": "Loïs",
    "email": "",
    "booking_email": "",
    "phone": "",
    "city": "",
    "address": "",
    "tagline": "Rappeur et beatmaker indépendant",
    "bio": ("Jédusor est un rappeur et beatmaker indépendant français de 21 ans. Il écrit ses textes et produit "
            "une partie de ses instrumentales, du freestyle brut (« Freestyle - Drip #1 ») aux morceaux plus "
            "introspectifs comme « Seul » ou « Leçon de vie ».\n\n"
            "Il travaille avec les producteurs Nomad et Pepi'to, et avec l'artiste SXN (Iver) sur le projet "
            "« Jeune Star II »."),
    "bio_short": "Rappeur et beatmaker indépendant français, 21 ans. Il écrit, produit et sort sa musique en indé.",
    "instagram": "", "tiktok": "", "youtube": "", "spotify_artist": "", "apple_artist": "", "deezer_artist": "",
    "website": "", "pro": "SACEM", "ipi": "", "distributor": "",
}


class NotFound(LookupError):
    pass


def now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


# ---------- Réglages / identité ----------

def settings() -> dict[str, str]:
    stored = config.load_settings().get(SLUG, {})
    return {**SETTINGS_DEFAULTS, **{k: v for k, v in stored.items() if v is not None}}


def save_settings(values: dict[str, Any]) -> dict[str, str]:
    clean = {k: (v or "").strip() if isinstance(v, str) else v for k, v in values.items() if v is not None}
    config.save_settings(SLUG, clean)
    return settings()


# ---------- Formats ----------

def parse_duration(value: Any) -> int | None:
    """'3:25' -> 205 ; '205' -> 205 ; '' -> None."""
    if value in (None, ""):
        return None
    text = str(value).strip()
    m = re.fullmatch(r"(\d{1,3}):([0-5]?\d)", text)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return int(float(text))
    raise ValueError("Durée invalide : utilise le format minutes:secondes, par exemple 3:25.")


def normalize_isrc(value: str | None) -> str:
    """Valide et normalise un ISRC (CC-XXX-YY-NNNNN → 12 caractères sans tirets)."""
    text = re.sub(r"[\s\-]", "", (value or "")).upper()
    if not text:
        return ""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{2}\d{5}", text):
        raise ValueError("ISRC invalide : format attendu CC-XXX-AA-NNNNN (12 caractères, ex. FR-XXX-26-00001).")
    return text


def format_isrc(value: str | None) -> str:
    v = value or ""
    return f"{v[:2]}-{v[2:5]}-{v[5:7]}-{v[7:]}" if len(v) == 12 else v


def split_names(text: str | None) -> list[str]:
    parts = re.split(r"\s*(?:,|&|;|\bfeat\.?\s|\bft\.?\s|\s[xX]\s|\set\s)\s*", text or "")
    return [p.strip() for p in parts if p and p.strip()]


def artist_line(track: dict[str, Any]) -> str:
    main = track.get("main_artists") or ""
    feat = track.get("feat_artists") or ""
    if main and feat:
        return f"{main} feat. {feat}"
    if feat:
        return f"feat. {feat}"
    return main or "—"


# ---------- Morceaux ----------

def _decorate_track(t: dict[str, Any]) -> dict[str, Any]:
    t["status_label"] = STATUS_LABELS.get(t["status"], t["status"])
    t["status_index"] = STATUS_INDEX.get(t["status"], 0)
    t["isrc_display"] = format_isrc(t.get("isrc"))
    t["artist_line"] = artist_line(t)
    t["links"] = [(label, t[f]) for f, label in LINK_FIELDS if t.get(f)]
    return t


def list_tracks(q: str = "", status: str = "") -> list[dict[str, Any]]:
    sql = "SELECT * FROM sorties_tracks WHERE 1=1"
    params: list[Any] = []
    if q:
        sql += (" AND (title LIKE ? OR main_artists LIKE ? OR feat_artists LIKE ? OR producers LIKE ?"
                " OR notes LIKE ?)")
        params += [f"%{q}%"] * 5
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY updated_at DESC, id DESC"
    return [_decorate_track(t) for t in db.rows(sql, params)]


def get_track(track_id: int) -> dict[str, Any]:
    t = db.row("SELECT * FROM sorties_tracks WHERE id = ?", [track_id])
    if not t:
        raise NotFound("Morceau introuvable.")
    return _decorate_track(t)


def _track_values(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    if "duration" in out:
        out["duration_sec"] = parse_duration(out.pop("duration"))
    if "isrc" in out:
        out["isrc"] = normalize_isrc(out["isrc"])
    if "title" in out:
        out["title"] = (out["title"] or "").strip()
        if not out["title"]:
            raise ValueError("Le titre est obligatoire.")
    if out.get("release_date") is not None:
        out["release_date"] = str(out["release_date"])
    if "epk_hidden" in out:
        out["epk_hidden"] = 1 if out["epk_hidden"] else 0
    for k, v in list(out.items()):
        if isinstance(v, str) and k not in ("lyrics", "notes"):
            out[k] = v.strip()
    return {k: v for k, v in out.items() if k in TRACK_FIELDS}


def create_track(data: dict[str, Any]) -> int:
    values = _track_values({"status": "idee", "main_artists": settings()["artist_name"], **data})
    if not values.get("title"):
        raise ValueError("Le titre est obligatoire.")
    values = {k: ("" if v is None and k not in ("bpm", "duration_sec", "release_date") else v)
              for k, v in values.items()}
    cols = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    return db.execute(f"INSERT INTO sorties_tracks ({cols}, created_at, updated_at) VALUES ({marks}, ?, ?)",
                      [*values.values(), now(), now()])


def update_track(track_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_track(track_id)
    values = _track_values(data)
    for k in list(values):
        if values[k] is None and k not in ("bpm", "duration_sec", "release_date"):
            values[k] = ""
    if values:
        sets = ", ".join(f"{k} = ?" for k in values)
        db.execute(f"UPDATE sorties_tracks SET {sets}, updated_at = ? WHERE id = ?",
                   [*values.values(), now(), track_id])
    return get_track(track_id)


def delete_track(track_id: int) -> None:
    get_track(track_id)
    db.execute("DELETE FROM sorties_tracks WHERE id = ?", [track_id])


def touch_track(track_id: int) -> None:
    db.execute("UPDATE sorties_tracks SET updated_at = ? WHERE id = ?", [now(), track_id])


def tracks_by_status() -> list[dict[str, Any]]:
    tracks = list_tracks()
    return [{"key": k, "label": label, "tracks": [t for t in tracks if t["status"] == k]}
            for k, label in TRACK_STATUSES]


def file_info(path: str | None) -> dict[str, Any]:
    if not path:
        return {"path": "", "exists": False}
    p = Path(os.path.expanduser(path))
    try:
        exists = p.exists()
        is_dir = p.is_dir() if exists else False
        size = p.stat().st_size if exists and not is_dir else None
    except OSError:
        exists, is_dir, size = False, False, None
    return {"path": path, "exists": exists, "is_dir": is_dir, "size": size, "ext": p.suffix.lower(),
            "name": p.name}


def track_files(track: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"field": f, "label": label, **file_info(track.get(f))} for f, label in FILE_FIELDS]


def image_path(path: str | None) -> Path | None:
    info = file_info(path)
    if info["exists"] and not info.get("is_dir") and info["ext"] in IMAGE_EXT:
        return Path(os.path.expanduser(path))
    return None


def reveal(path: str | None) -> None:
    """Ouvre le Finder sur le fichier (macOS uniquement)."""
    info = file_info(path)
    if not info["path"]:
        raise ValueError("Aucun chemin renseigné.")
    if not info["exists"]:
        raise ValueError(f"Fichier introuvable : {info['path']}")
    if sys.platform != "darwin":
        raise ValueError("Ouverture dans le Finder disponible uniquement sur macOS.")
    subprocess.run(["open", "-R", os.path.expanduser(path)], check=False, timeout=10)


# ---------- Projets ----------

def _decorate_project(p: dict[str, Any]) -> dict[str, Any]:
    p["kind_label"] = PROJECT_KINDS.get(p["kind"], p["kind"])
    return p


def list_projects() -> list[dict[str, Any]]:
    projects = db.rows("""
        SELECT p.*, COUNT(pt.track_id) AS track_count, COALESCE(SUM(t.duration_sec), 0) AS total_sec,
               MIN(CASE t.status WHEN 'idee' THEN 0 WHEN 'ecriture' THEN 1 WHEN 'enregistre' THEN 2
                   WHEN 'mixe' THEN 3 WHEN 'masterise' THEN 4 WHEN 'sorti' THEN 5 END) AS min_status
        FROM sorties_projects p
        LEFT JOIN sorties_project_tracks pt ON pt.project_id = p.id
        LEFT JOIN sorties_tracks t ON t.id = pt.track_id
        GROUP BY p.id ORDER BY COALESCE(p.release_date, '9999') ASC, p.updated_at DESC""")
    for p in projects:
        _decorate_project(p)
        idx = p.get("min_status")
        p["status_label"] = TRACK_STATUSES[idx][1] if idx is not None else "Vide"
    return projects


def get_project(project_id: int) -> dict[str, Any]:
    p = db.row("SELECT * FROM sorties_projects WHERE id = ?", [project_id])
    if not p:
        raise NotFound("Projet introuvable.")
    p["tracks"] = [_decorate_track(t) for t in db.rows("""
        SELECT t.*, pt.position FROM sorties_project_tracks pt JOIN sorties_tracks t ON t.id = pt.track_id
        WHERE pt.project_id = ? ORDER BY pt.position, t.title""", [project_id])]
    p["total_sec"] = sum(t.get("duration_sec") or 0 for t in p["tracks"])
    return _decorate_project(p)


def _project_values(data: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in data.items() if k in PROJECT_FIELDS}
    if "title" in out:
        out["title"] = (out["title"] or "").strip()
        if not out["title"]:
            raise ValueError("Le titre du projet est obligatoire.")
    if out.get("release_date") is not None:
        out["release_date"] = str(out["release_date"])
    for k, v in list(out.items()):
        if v is None and k != "release_date":
            out[k] = ""
        elif isinstance(v, str) and k != "notes":
            out[k] = v.strip()
    return out


def create_project(data: dict[str, Any]) -> int:
    values = _project_values({"kind": "single", "artists": settings()["artist_name"], **data})
    if not values.get("title"):
        raise ValueError("Le titre du projet est obligatoire.")
    cols = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    return db.execute(f"INSERT INTO sorties_projects ({cols}, created_at, updated_at) VALUES ({marks}, ?, ?)",
                      [*values.values(), now(), now()])


def update_project(project_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_project(project_id)
    values = _project_values(data)
    if values:
        sets = ", ".join(f"{k} = ?" for k in values)
        db.execute(f"UPDATE sorties_projects SET {sets}, updated_at = ? WHERE id = ?",
                   [*values.values(), now(), project_id])
    return get_project(project_id)


def delete_project(project_id: int) -> None:
    get_project(project_id)
    db.execute("DELETE FROM sorties_projects WHERE id = ?", [project_id])


def set_tracklist(project_id: int, track_ids: list[int]) -> dict[str, Any]:
    get_project(project_id)
    seen: list[int] = []
    for tid in track_ids:
        if tid not in seen:
            seen.append(tid)
    existing = {r["id"] for r in db.rows("SELECT id FROM sorties_tracks")}
    missing = [t for t in seen if t not in existing]
    if missing:
        raise ValueError(f"Morceau introuvable : {missing[0]}.")
    with db.tx() as conn:
        conn.execute("DELETE FROM sorties_project_tracks WHERE project_id = ?", (project_id,))
        conn.executemany("INSERT INTO sorties_project_tracks (project_id, track_id, position) VALUES (?, ?, ?)",
                         [(project_id, tid, i) for i, tid in enumerate(seen)])
        conn.execute("UPDATE sorties_projects SET updated_at = ? WHERE id = ?", (now(), project_id))
    return get_project(project_id)


def track_projects(track_id: int) -> list[dict[str, Any]]:
    return [_decorate_project(p) for p in db.rows("""
        SELECT p.*, pt.position FROM sorties_project_tracks pt JOIN sorties_projects p ON p.id = pt.project_id
        WHERE pt.track_id = ? ORDER BY p.title""", [track_id])]


# ---------- Crédits & splits ----------

SHARE_COLUMNS = [("lyrics_share", "Paroles"), ("music_share", "Musique"), ("master_share", "Master")]


def contributors(track_id: int) -> list[dict[str, Any]]:
    out = db.rows("SELECT * FROM sorties_contributors WHERE track_id = ? ORDER BY position, id", [track_id])
    for c in out:
        c["roles_list"] = [r for r in (c["roles"] or "").split(",") if r]
        c["display"] = c["artist_name"] or c["legal_name"]
    return out


def validate_splits(items: list[dict[str, Any]], instrumental: bool = False) -> dict[str, Any]:
    """Chaque colonne (paroles, musique, master) doit totaliser exactement 100 %.

    Pour une œuvre instrumentale, la colonne « Paroles » doit rester à 0.
    """
    result: dict[str, Any] = {"columns": {}, "errors": []}
    if not items:
        result["errors"].append("Ajoute au moins un contributeur.")
    for i, c in enumerate(items, 1):
        if not (str(c.get("legal_name") or "").strip() or str(c.get("artist_name") or "").strip()):
            result["errors"].append(f"Contributeur n° {i} : nom légal ou nom d'artiste obligatoire.")
    for key, label in SHARE_COLUMNS:
        total = round(sum(float(c.get(key) or 0) for c in items), 4)
        if key == "lyrics_share" and instrumental:
            ok = total == 0
            if not ok:
                result["errors"].append("Œuvre instrumentale : la colonne Paroles doit rester à 0 %.")
            result["columns"][key] = {"label": label, "total": total, "ok": ok, "na": True}
            continue
        ok = abs(total - 100) < 0.005
        if not ok:
            diff = round(100 - total, 2)
            hint = f"il manque {contracts.fmt_pct(diff)}" if diff > 0 else f"{contracts.fmt_pct(-diff)} en trop"
            result["errors"].append(f"{label} : total {contracts.fmt_pct(total)} au lieu de 100 % ({hint}).")
        result["columns"][key] = {"label": label, "total": total, "ok": ok, "na": False}
    result["ok"] = not result["errors"]
    return result


def split_sheet(track_id: int) -> dict[str, Any]:
    track = get_track(track_id)
    items = contributors(track_id)
    return {"track": track, "contributors": items,
            "validation": validate_splits(items, bool(track.get("split_instrumental"))),
            "split_date": track.get("split_date")}


def save_splits(track_id: int, items: list[dict[str, Any]], split_date: Any = None,
                instrumental: bool = False) -> dict[str, Any]:
    get_track(track_id)
    rows = []
    for i, c in enumerate(items):
        roles = c.get("roles") or []
        if isinstance(roles, str):
            roles = [r.strip() for r in roles.split(",")]
        rows.append((track_id, (c.get("legal_name") or "").strip(), (c.get("artist_name") or "").strip(),
                     ",".join(r for r in roles if r), (c.get("pro") or "").strip(), (c.get("ipi") or "").strip(),
                     (c.get("email") or "").strip(), float(c.get("lyrics_share") or 0),
                     float(c.get("music_share") or 0), float(c.get("master_share") or 0), i))
    with db.tx() as conn:
        conn.execute("DELETE FROM sorties_contributors WHERE track_id = ?", (track_id,))
        conn.executemany("""INSERT INTO sorties_contributors (track_id, legal_name, artist_name, roles, pro, ipi,
                            email, lyrics_share, music_share, master_share, position)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", rows)
        conn.execute("UPDATE sorties_tracks SET split_date = ?, split_instrumental = ?, updated_at = ? WHERE id = ?",
                     (str(split_date) if split_date else None, 1 if instrumental else 0, now(), track_id))
    return split_sheet(track_id)


# ---------- Modèles de plan ----------

def list_templates() -> list[dict[str, Any]]:
    return db.rows("""SELECT tp.*, COUNT(tt.id) AS task_count, MIN(tt.offset_days) AS first_offset,
                      MAX(tt.offset_days) AS last_offset
                      FROM sorties_templates tp LEFT JOIN sorties_template_tasks tt ON tt.template_id = tp.id
                      GROUP BY tp.id ORDER BY tp.is_default DESC, tp.name""")


def get_template(template_id: int) -> dict[str, Any]:
    tp = db.row("SELECT * FROM sorties_templates WHERE id = ?", [template_id])
    if not tp:
        raise NotFound("Modèle introuvable.")
    tp["tasks"] = db.rows("SELECT * FROM sorties_template_tasks WHERE template_id = ? "
                          "ORDER BY offset_days, position", [template_id])
    for t in tp["tasks"]:
        t["jlabel"] = planner.jlabel(t["offset_days"])
    return tp


def default_template_id() -> int | None:
    r = db.row("SELECT id FROM sorties_templates ORDER BY is_default DESC, id LIMIT 1")
    return r["id"] if r else None


def save_template(template_id: int | None, data: dict[str, Any], seed_key: str | None = None) -> int:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Le nom du modèle est obligatoire.")
    tasks = data.get("tasks") or []
    if not tasks:
        raise ValueError("Un modèle doit contenir au moins une tâche.")
    with db.tx() as conn:
        if data.get("is_default"):
            conn.execute("UPDATE sorties_templates SET is_default = 0")
        if template_id is None:
            cur = conn.execute("INSERT INTO sorties_templates (name, description, is_default, seed_key) "
                               "VALUES (?, ?, ?, ?)",
                               (name, data.get("description") or "", 1 if data.get("is_default") else 0, seed_key))
            template_id = cur.lastrowid
        else:
            if not conn.execute("SELECT 1 FROM sorties_templates WHERE id = ?", (template_id,)).fetchone():
                raise NotFound("Modèle introuvable.")
            conn.execute("UPDATE sorties_templates SET name = ?, description = ?, is_default = ? WHERE id = ?",
                         (name, data.get("description") or "", 1 if data.get("is_default") else 0, template_id))
            conn.execute("DELETE FROM sorties_template_tasks WHERE template_id = ?", (template_id,))
        conn.executemany("""INSERT INTO sorties_template_tasks (template_id, title, category, offset_days,
                            span_days, note, position) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                         [(template_id, t["title"].strip(), t.get("category") or "Organisation",
                           int(t["offset_days"]), max(1, int(t.get("span_days") or 1)), t.get("note") or "", i)
                          for i, t in enumerate(tasks)])
    return template_id


def duplicate_template(template_id: int) -> int:
    tp = get_template(template_id)
    return save_template(None, {"name": f"{tp['name']} (copie)", "description": tp["description"],
                                "tasks": tp["tasks"]})


def delete_template(template_id: int) -> None:
    get_template(template_id)
    db.execute("DELETE FROM sorties_templates WHERE id = ?", [template_id])


def template_from_plan(plan_id: int, name: str) -> int:
    plan = get_plan(plan_id)
    return save_template(None, {"name": name or f"Modèle — {plan['title']}",
                                "description": f"Créé depuis le plan « {plan['title']} ».",
                                "tasks": plan["tasks"]})


# ---------- Plans de sortie ----------

def _subject(track_id: int | None, project_id: int | None) -> tuple[str, str]:
    if track_id:
        t = get_track(track_id)
        return t["title"], f"/sorties/morceaux/{track_id}"
    if project_id:
        p = get_project(project_id)
        return p["title"], f"/sorties/projets/{project_id}"
    return "", ""


def create_plan(data: dict[str, Any], today: date | None = None) -> int:
    release = planner.as_date(data.get("release_date"))
    if not release:
        raise ValueError("Date de sortie obligatoire.")
    track_id, project_id = data.get("track_id"), data.get("project_id")
    subject_title, _ = _subject(track_id, project_id)
    title = (data.get("title") or "").strip() or subject_title
    if not title:
        raise ValueError("Choisis un morceau ou un projet, ou donne un titre au plan.")
    template_id = data.get("template_id") or default_template_id()
    if template_id:
        tp = get_template(template_id)
        template_name, template_tasks = tp["name"], tp["tasks"]
    else:
        template_name, template_tasks = planner.TEMPLATE_PRESETS[0]["name"], planner.preset_tasks()
    tasks = planner.build_tasks(release, template_tasks)
    stamp = now()
    with db.tx() as conn:
        cur = conn.execute("""INSERT INTO sorties_plans (title, track_id, project_id, release_date, template_name,
                              created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                           (title, track_id, project_id, release.isoformat(), template_name, stamp, stamp))
        plan_id = cur.lastrowid
        conn.executemany("""INSERT INTO sorties_tasks (plan_id, title, category, offset_days, span_days, due_date,
                            status, note, position, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         [(plan_id, t["title"], t["category"], t["offset_days"], t["span_days"], t["due_date"],
                           t["status"], t["note"], t["position"], stamp) for t in tasks])
        _sync_subject_date(conn, track_id, project_id, release)
    return plan_id


def _sync_subject_date(conn, track_id: int | None, project_id: int | None, release: date) -> None:
    if track_id:
        conn.execute("UPDATE sorties_tracks SET release_date = ?, updated_at = ? WHERE id = ?",
                     (release.isoformat(), now(), track_id))
    if project_id:
        conn.execute("UPDATE sorties_projects SET release_date = ?, updated_at = ? WHERE id = ?",
                     (release.isoformat(), now(), project_id))


def plan_tasks(plan_id: int, today: date | None = None) -> list[dict[str, Any]]:
    tasks = db.rows("SELECT * FROM sorties_tasks WHERE plan_id = ? ORDER BY due_date, position, id", [plan_id])
    return planner.decorate(tasks, today)


def get_plan(plan_id: int, today: date | None = None) -> dict[str, Any]:
    plan = db.row("SELECT * FROM sorties_plans WHERE id = ?", [plan_id])
    if not plan:
        raise NotFound("Plan de sortie introuvable.")
    today = today or date.today()
    release = planner.as_date(plan["release_date"])
    plan["release"] = release
    plan["tasks"] = plan_tasks(plan_id, today)
    plan["progress"] = planner.progress(plan["tasks"])
    plan["days_left"] = (release - today).days
    plan["is_friday"] = planner.is_friday(release)
    plan["warnings"] = [w for w in planner.release_warnings(release, today) if w["code"] != "past"]
    plan["subject_title"], plan["subject_url"] = "", ""
    try:
        plan["subject_title"], plan["subject_url"] = _subject(plan["track_id"], plan["project_id"])
    except NotFound:
        pass
    return plan


def list_plans(today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    plans = db.rows("SELECT * FROM sorties_plans ORDER BY release_date")
    tasks = db.rows("SELECT plan_id, status, due_date FROM sorties_tasks")
    for p in plans:
        mine = [t for t in tasks if t["plan_id"] == p["id"]]
        p["progress"] = planner.progress(mine)
        p["release"] = planner.as_date(p["release_date"])
        p["days_left"] = (p["release"] - today).days
        p["is_friday"] = planner.is_friday(p["release"])
    upcoming = [p for p in plans if p["days_left"] >= -28]
    past = sorted([p for p in plans if p["days_left"] < -28], key=lambda p: p["release_date"], reverse=True)
    return upcoming + past


def plans_for_track(track_id: int) -> list[dict[str, Any]]:
    ids = [r["id"] for r in db.rows("""
        SELECT id FROM sorties_plans WHERE track_id = ?
        UNION SELECT pl.id FROM sorties_plans pl JOIN sorties_project_tracks pt ON pt.project_id = pl.project_id
        WHERE pt.track_id = ?""", [track_id, track_id])]
    return sorted((get_plan(i) for i in ids), key=lambda p: p["release_date"])


def plans_for_project(project_id: int) -> list[dict[str, Any]]:
    ids = [r["id"] for r in db.rows("SELECT id FROM sorties_plans WHERE project_id = ?", [project_id])]
    return sorted((get_plan(i) for i in ids), key=lambda p: p["release_date"])


def update_plan(plan_id: int, data: dict[str, Any]) -> dict[str, Any]:
    plan = get_plan(plan_id)
    stamp = now()
    with db.tx() as conn:
        if data.get("title") is not None and data["title"].strip():
            conn.execute("UPDATE sorties_plans SET title = ? WHERE id = ?", (data["title"].strip(), plan_id))
        if data.get("notes") is not None:
            conn.execute("UPDATE sorties_plans SET notes = ? WHERE id = ?", (data["notes"], plan_id))
        release = planner.as_date(data.get("release_date"))
        if release and release != plan["release"]:
            conn.execute("UPDATE sorties_plans SET release_date = ? WHERE id = ?", (release.isoformat(), plan_id))
            for t in planner.shift_tasks(plan["tasks"], release):
                conn.execute("UPDATE sorties_tasks SET due_date = ?, updated_at = ? WHERE id = ?",
                             (t["due_date"], stamp, t["id"]))
            _sync_subject_date(conn, plan["track_id"], plan["project_id"], release)
        conn.execute("UPDATE sorties_plans SET updated_at = ? WHERE id = ?", (stamp, plan_id))
    return get_plan(plan_id)


def delete_plan(plan_id: int) -> None:
    get_plan(plan_id)
    db.execute("DELETE FROM sorties_plans WHERE id = ?", [plan_id])


def get_task(task_id: int) -> dict[str, Any]:
    t = db.row("SELECT * FROM sorties_tasks WHERE id = ?", [task_id])
    if not t:
        raise NotFound("Tâche introuvable.")
    return planner.decorate([t])[0]


def add_task(plan_id: int, data: dict[str, Any]) -> dict[str, Any]:
    plan = get_plan(plan_id)
    title = (data.get("title") or "").strip()
    if not title:
        raise ValueError("Intitulé de la tâche obligatoire.")
    due = planner.as_date(data.get("due_date")) or date.today()
    offset = (due - plan["release"]).days
    task_id = db.execute("""INSERT INTO sorties_tasks (plan_id, title, category, offset_days, span_days, due_date,
                            status, note, position, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         [plan_id, title, data.get("category") or "Organisation", offset,
                          max(1, int(data.get("span_days") or 1)), due.isoformat(),
                          data.get("status") or "a_faire", data.get("note") or "", len(plan["tasks"]), now()])
    return get_task(task_id)


def update_task(task_id: int, data: dict[str, Any]) -> dict[str, Any]:
    task = get_task(task_id)
    plan = db.row("SELECT release_date FROM sorties_plans WHERE id = ?", [task["plan_id"]])
    values: dict[str, Any] = {}
    if data.get("title") is not None:
        if not data["title"].strip():
            raise ValueError("Intitulé de la tâche obligatoire.")
        values["title"] = data["title"].strip()
    for k in ("category", "note", "span_days"):
        if data.get(k) is not None:
            values[k] = data[k]
    if data.get("status"):
        values["status"] = data["status"]
        values["done_at"] = now() if data["status"] == "fait" else None
    due = planner.as_date(data.get("due_date"))
    if due:
        values["due_date"] = due.isoformat()
        values["offset_days"] = (due - planner.as_date(plan["release_date"])).days
    if values:
        sets = ", ".join(f"{k} = ?" for k in values)
        db.execute(f"UPDATE sorties_tasks SET {sets}, updated_at = ? WHERE id = ?", [*values.values(), now(), task_id])
        db.execute("UPDATE sorties_plans SET updated_at = ? WHERE id = ?", [now(), task["plan_id"]])
    return get_task(task_id)


def delete_task(task_id: int) -> None:
    get_task(task_id)
    db.execute("DELETE FROM sorties_tasks WHERE id = ?", [task_id])


def open_tasks_between(start: date, end: date) -> list[dict[str, Any]]:
    tasks = db.rows("""SELECT t.*, p.title AS plan_title, p.release_date FROM sorties_tasks t
                       JOIN sorties_plans p ON p.id = t.plan_id
                       WHERE t.status IN ('a_faire', 'en_cours') AND t.due_date BETWEEN ? AND ?
                       ORDER BY t.due_date, t.position""", [start.isoformat(), end.isoformat()])
    return planner.decorate(tasks)


def overdue_tasks(today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    tasks = db.rows("""SELECT t.*, p.title AS plan_title, p.release_date FROM sorties_tasks t
                       JOIN sorties_plans p ON p.id = t.plan_id
                       WHERE t.status IN ('a_faire', 'en_cours') AND t.due_date < ?
                       ORDER BY t.due_date, t.position""", [today.isoformat()])
    return planner.decorate(tasks, today)


def next_release(today: date | None = None) -> dict[str, Any] | None:
    today = today or date.today()
    r = db.row("SELECT id FROM sorties_plans WHERE release_date >= ? ORDER BY release_date LIMIT 1",
               [today.isoformat()])
    if r:
        return {"kind": "plan", "plan": get_plan(r["id"], today)}
    t = db.row("SELECT * FROM sorties_tracks WHERE release_date >= ? ORDER BY release_date LIMIT 1",
               [today.isoformat()])
    if t:
        release = planner.as_date(t["release_date"])
        return {"kind": "track", "track": _decorate_track(t), "release": release,
                "days_left": (release - today).days}
    return None


# ---------- Licences ----------

def _decorate_license(lic: dict[str, Any]) -> dict[str, Any]:
    kind = contracts.LICENSE_TYPES.get(lic["license_type"], contracts.LICENSE_TYPES["mp3"])
    lic["type_label"] = kind["label"]
    lic["type_short"] = kind["short"]
    lic["exclusive"] = kind["exclusive"]
    lic["direction_label"] = "Vente" if lic["direction"] == "vente" else "Achat"
    lic["counterpart"] = ((lic["licensee_artist"] or lic["licensee_legal"]) if lic["direction"] == "vente"
                          else (lic["producer_artist"] or lic["producer_legal"])) or "—"
    return lic


def license_defaults(license_type: str = "mp3", direction: str = "vente") -> dict[str, Any]:
    kind = contracts.LICENSE_TYPES.get(license_type, contracts.LICENSE_TYPES["mp3"])
    me = settings()
    out: dict[str, Any] = {"direction": direction, "license_type": license_type, "territory": "Monde entier",
                           "effective_date": date.today().isoformat(), **kind["defaults"]}
    mine = {"legal": me["legal_name"], "artist": me["artist_name"], "email": me["email"], "address": me["address"]}
    side = "producer" if direction == "vente" else "licensee"
    for k, v in mine.items():
        out[f"{side}_{k}"] = v
    if direction == "vente":
        out["credit_text"] = f"prod. {me['artist_name']}"
    return out


def list_licenses() -> list[dict[str, Any]]:
    return [_decorate_license(r) for r in db.rows("SELECT * FROM sorties_licenses ORDER BY updated_at DESC, id DESC")]


def get_license(license_id: int) -> dict[str, Any]:
    lic = db.row("SELECT * FROM sorties_licenses WHERE id = ?", [license_id])
    if not lic:
        raise NotFound("Contrat introuvable.")
    return _decorate_license(lic)


def _license_values(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    out["radio"] = 1 if out.get("radio") else 0
    if out.get("effective_date") is not None:
        out["effective_date"] = str(out["effective_date"])
    for k, v in list(out.items()):
        if isinstance(v, str) and k != "extra_clauses":
            out[k] = v.strip()
    if not out.get("beat_title"):
        raise ValueError("Titre de l'instrumental obligatoire.")
    return out


def create_license(data: dict[str, Any]) -> int:
    values = _license_values(data)
    cols = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    return db.execute(f"INSERT INTO sorties_licenses ({cols}, created_at, updated_at) VALUES ({marks}, ?, ?)",
                      [*values.values(), now(), now()])


def update_license(license_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_license(license_id)
    values = _license_values(data)
    sets = ", ".join(f"{k} = ?" for k in values)
    db.execute(f"UPDATE sorties_licenses SET {sets}, updated_at = ? WHERE id = ?", [*values.values(), now(), license_id])
    return get_license(license_id)


def delete_license(license_id: int) -> None:
    get_license(license_id)
    db.execute("DELETE FROM sorties_licenses WHERE id = ?", [license_id])


# ---------- Collaborateurs ----------

def collaborators() -> list[dict[str, Any]]:
    """Personnes croisées dans le catalogue (producteurs, featurings, contributeurs des splits)."""
    me = settings()["artist_name"].lower()
    found: dict[str, dict[str, Any]] = {}

    def add(name: str, role: str, track: dict[str, Any]) -> None:
        name = name.strip()
        if not name or name.lower() == me:
            return
        entry = found.setdefault(name.lower(), {"name": name, "roles": set(), "tracks": {}})
        entry["roles"].add(role)
        entry["tracks"][track["id"]] = track["title"]

    for t in db.rows("SELECT id, title, main_artists, feat_artists, producers FROM sorties_tracks"):
        for n in split_names(t["producers"]):
            add(n, "Production", t)
        for n in split_names(t["feat_artists"]):
            add(n, "Featuring", t)
        for n in split_names(t["main_artists"]):
            add(n, "Artiste", t)
    for c in db.rows("""SELECT c.legal_name, c.artist_name, c.roles, t.id, t.title FROM sorties_contributors c
                        JOIN sorties_tracks t ON t.id = c.track_id"""):
        add(c["artist_name"] or c["legal_name"], "Crédits", {"id": c["id"], "title": c["title"]})
    out = []
    for e in found.values():
        out.append({"name": e["name"], "roles": sorted(e["roles"]),
                    "tracks": [{"id": k, "title": v} for k, v in e["tracks"].items()]})
    return sorted(out, key=lambda e: (-len(e["tracks"]), e["name"].lower()))


# ---------- Tableau de bord, accueil, recherche ----------

def week_bounds(today: date | None = None) -> tuple[date, date]:
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    return monday, monday + timedelta(days=6)


def dashboard(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    monday, sunday = week_bounds(today)
    tracks = list_tracks()
    columns = [{"key": k, "label": label, "tracks": [t for t in tracks if t["status"] == k]}
               for k, label in TRACK_STATUSES]
    plans = [p for p in list_plans(today) if p["days_left"] >= 0]
    return {
        "next": next_release(today),
        "week_tasks": open_tasks_between(monday, sunday),
        "overdue": overdue_tasks(today),
        "columns": columns,
        "recent": tracks[:6],
        "week": (monday, sunday),
        "stats": {
            "tracks": len(tracks),
            "released": sum(1 for t in tracks if t["status"] == "sorti"),
            "in_progress": sum(1 for t in tracks if t["status"] in ("enregistre", "mixe", "masterise")),
            "plans": len(plans),
            "projects": db.row("SELECT COUNT(*) AS n FROM sorties_projects")["n"],
        },
        "upcoming_plans": plans[:4],
    }


def today_cards(today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    cards: list[dict[str, Any]] = []
    nxt = next_release(today)
    if nxt and nxt["kind"] == "plan":
        p = nxt["plan"]
        cards.append({"title": p["title"], "value": "Jour J" if p["days_left"] == 0 else f"J-{p['days_left']}",
                      "subtitle": f"Sortie {planner.day_fr(p['release'])} · plan à {p['progress']['pct']} %",
                      "url": f"/sorties/plans/{p['id']}", "tone": "accent"})
    elif nxt:
        cards.append({"title": nxt["track"]["title"], "value": f"J-{nxt['days_left']}",
                      "subtitle": f"Sortie {planner.day_fr(nxt['release'])} · aucun plan",
                      "url": f"/sorties/morceaux/{nxt['track']['id']}?tab=plan", "tone": "accent"})
    for t in overdue_tasks(today)[:5]:
        late = (today - planner.as_date(t["due_date"])).days
        cards.append({"title": t["title"], "subtitle": f"{t['plan_title']} · {t['jlabel']} · {late} j de retard",
                      "url": f"/sorties/plans/{t['plan_id']}", "badge": "En retard", "tone": "bad"})
    for t in open_tasks_between(today, today)[:5]:
        cards.append({"title": t["title"], "subtitle": f"{t['plan_title']} · {t['jlabel']} · {t['category']}",
                      "url": f"/sorties/plans/{t['plan_id']}", "badge": "Aujourd'hui", "tone": "warn"})
    return cards


def search(q: str) -> list[dict[str, Any]]:
    q = (q or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    out: list[dict[str, Any]] = []
    for t in db.rows("""SELECT id, title, main_artists, feat_artists, producers, status FROM sorties_tracks
                        WHERE title LIKE ? OR producers LIKE ? OR feat_artists LIKE ? OR main_artists LIKE ?
                        ORDER BY title LIMIT 8""", [like] * 4):
        sub = f"Morceau · {STATUS_LABELS.get(t['status'], '')}"
        if t["producers"]:
            sub += f" · prod. {t['producers']}"
        out.append({"title": t["title"], "subtitle": sub, "url": f"/sorties/morceaux/{t['id']}"})
    for p in db.rows("SELECT id, title, kind, artists FROM sorties_projects WHERE title LIKE ? OR artists LIKE ? "
                     "ORDER BY title LIMIT 5", [like, like]):
        out.append({"title": p["title"], "subtitle": f"Projet · {PROJECT_KINDS.get(p['kind'], p['kind'])}"
                    + (f" · {p['artists']}" if p["artists"] else ""), "url": f"/sorties/projets/{p['id']}"})
    ql = q.lower()
    for c in collaborators():
        if ql in c["name"].lower():
            titles = ", ".join(t["title"] for t in c["tracks"][:3])
            out.append({"title": c["name"], "subtitle": f"Collaborateur · {', '.join(c['roles'])} · {titles}",
                        "url": f"/sorties/catalogue?q={c['name']}"})
    for p in db.rows("SELECT id, title, release_date FROM sorties_plans WHERE title LIKE ? LIMIT 3", [like]):
        out.append({"title": f"Plan de sortie — {p['title']}", "subtitle": f"Sortie le {p['release_date']}",
                    "url": f"/sorties/plans/{p['id']}"})
    for lic in db.rows("SELECT id, beat_title, licensee_artist, licensee_legal, producer_artist FROM sorties_licenses "
                       "WHERE beat_title LIKE ? OR licensee_artist LIKE ? OR licensee_legal LIKE ? "
                       "OR producer_artist LIKE ? LIMIT 3", [like] * 4):
        out.append({"title": f"Licence — {lic['beat_title']}",
                    "subtitle": lic["licensee_artist"] or lic["licensee_legal"] or lic["producer_artist"] or "",
                    "url": f"/sorties/licences/{lic['id']}"})
    return out


# ---------- EPK ----------

def epk(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    me = settings()
    tracks = [t for t in list_tracks() if not t["epk_hidden"]]
    released = [t for t in tracks if t["status"] == "sorti"
                or (t.get("release_date") and planner.as_date(t["release_date"]) <= today)]
    upcoming = sorted([t for t in tracks if t.get("release_date") and planner.as_date(t["release_date"]) > today],
                      key=lambda t: t["release_date"])
    selected = [t for t in tracks if t not in released and t not in upcoming
                and t["status"] in ("mixe", "masterise", "enregistre")]
    selected.sort(key=lambda t: -t["status_index"])
    socials = [(label, me[key]) for key, label in [
        ("spotify_artist", "Spotify"), ("apple_artist", "Apple Music"), ("deezer_artist", "Deezer"),
        ("youtube", "YouTube"), ("instagram", "Instagram"), ("tiktok", "TikTok"), ("website", "Site")] if me.get(key)]
    return {"me": me, "released": released, "upcoming": upcoming, "selected": selected[:8],
            "projects": list_projects(), "collaborators": collaborators()[:10], "socials": socials,
            "all_tracks": list_tracks(), "bio_paragraphs": [p.strip() for p in me["bio"].split("\n") if p.strip()]}
