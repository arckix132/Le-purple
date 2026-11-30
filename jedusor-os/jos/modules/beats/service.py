"""Logique métier de la bibliothèque : réglages, prods, filtres, fichiers, exports.

Aucune dépendance HTTP ici : le router, le worker, le digger et la CLI passent tous par ce module.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from jos import config, db

from . import keys
from .analysis import AUDIO_EXTS

SLUG = "beats"
STATUSES = {"a_ecouter": "À écouter", "gardee": "Gardée", "ecartee": "Écartée", "utilisee": "Utilisée"}
ORIGINS = {"youtube": "YouTube", "digger": "Digger", "import": "Import", "dossier": "Dossier surveillé"}

DEFAULTS: dict[str, Any] = {
    "audio_format": "mp3",            # mp3 (320 kb/s) | wav
    "bpm_min": 70,                    # plage de correction d'octave du BPM
    "bpm_max": 180,
    "analysis_seconds": 90,           # durée de l'extrait central analysé
    "dig_enabled": True,
    "dig_time": "08:00",
    "dig_count": 10,
    "dig_per_source": 15,             # résultats examinés par source
    "dig_min_duration": 90,
    "dig_max_duration": 300,
    "dig_max_per_channel": 2,
    "exclude_words": "remix, slowed, reverb, sped up, nightcore, 1 hour, 1 heure, 10 hours, reaction, "
                     "tutorial, tuto, karaoke, lyrics, official video, clip officiel, cookup",
    "bonus_keywords": "",             # mots du titre qui donnent un bonus (dark, piano, guitare…)
    "target_bpm_min": None,
    "target_bpm_max": None,
    "target_keys": "",                # "8A, 9A" ou "Am, Em"
    "export_dir": "",                 # vide = ~/JedusorOS/beats/exports
}


class BeatsError(Exception):
    """Erreur métier, message destiné à l'utilisateur."""


# --------------------------------------------------------------------------- réglages

def _as_int(value: Any, default: int | None, lo: int | None = None, hi: int | None = None) -> int | None:
    if value in (None, ""):
        return default
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    if lo is not None:
        number = max(lo, number)
    if hi is not None:
        number = min(hi, number)
    return number


def get_settings() -> dict[str, Any]:
    stored = config.load_settings().get(SLUG, {})
    return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}


def save_settings(values: dict[str, Any]) -> dict[str, Any]:
    """Valide et enregistre (les clés inconnues sont ignorées)."""
    current = get_settings()
    clean: dict[str, Any] = {}
    for key, value in values.items():
        if key not in DEFAULTS:
            continue
        if key == "audio_format":
            if value not in ("mp3", "wav"):
                raise BeatsError("Format audio : mp3 ou wav")
            clean[key] = value
        elif key == "dig_enabled":
            clean[key] = bool(value)
        elif key == "dig_time":
            if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(value or "")):
                raise BeatsError("Heure du digger au format HH:MM (ex : 08:00)")
            hh, mm = str(value).split(":")
            clean[key] = f"{int(hh):02d}:{mm}"
        elif key in ("bpm_min", "bpm_max"):
            clean[key] = _as_int(value, DEFAULTS[key], 40, 240)
        elif key == "analysis_seconds":
            clean[key] = _as_int(value, 90, 15, 600)
        elif key == "dig_count":
            clean[key] = _as_int(value, 10, 1, 50)
        elif key == "dig_per_source":
            clean[key] = _as_int(value, 15, 3, 50)
        elif key in ("dig_min_duration", "dig_max_duration"):
            clean[key] = _as_int(value, DEFAULTS[key], 0, 3600)
        elif key == "dig_max_per_channel":
            clean[key] = _as_int(value, 2, 1, 10)
        elif key in ("target_bpm_min", "target_bpm_max"):
            clean[key] = _as_int(value, None, 40, 240)
        elif key == "target_keys":
            clean[key] = ", ".join(keys.normalize_camelot_list(str(value or "")))
        elif key == "export_dir":
            clean[key] = str(value or "").strip()
        else:
            clean[key] = str(value or "").strip()
    merged = {**current, **clean}
    if merged["bpm_min"] >= merged["bpm_max"]:
        raise BeatsError("Plage BPM : le minimum doit être inférieur au maximum")
    if merged["bpm_max"] < merged["bpm_min"] * 2 - 5:
        raise BeatsError("Plage BPM trop étroite : elle doit couvrir au moins une octave (ex : 70–140)")
    if merged["dig_min_duration"] >= merged["dig_max_duration"]:
        raise BeatsError("Durée des prods : le minimum doit être inférieur au maximum")
    config.save_settings(SLUG, clean)
    return get_settings()


def word_list(text: str) -> list[str]:
    return [w.strip().lower() for w in re.split(r"[,;\n]+", text or "") if w.strip()]


# --------------------------------------------------------------------------- dossiers

def root_dir() -> Path:
    return config.module_dir(SLUG)


def library_dir() -> Path:
    path = root_dir() / "library"
    path.mkdir(parents=True, exist_ok=True)
    return path


def incoming_dir() -> Path:
    path = library_dir() / ".incoming"
    path.mkdir(parents=True, exist_ok=True)
    return path


def imports_dir() -> Path:
    path = library_dir() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def export_root() -> Path:
    custom = get_settings().get("export_dir")
    path = Path(custom).expanduser() if custom else root_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_filename(text: str, max_len: int = 120) -> str:
    """Nom de fichier lisible et sûr sur macOS (pas de / ni :, pas de caractères de contrôle)."""
    text = unicodedata.normalize("NFC", text or "")
    text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    text = re.sub(r'[\\/:*?"<>|]+', "-", text)
    text = re.sub(r"\s+", " ", text).strip(" .-")
    if len(text) > max_len:
        text = text[:max_len].rstrip(" .-")
    return text or "Sans titre"


def track_filename(title: str, bpm: float | None, key_en: str | None, ext: str) -> str:
    """'Titre [140 BPM] [Am].mp3' (les crochets manquants si l'analyse n'a rien donné)."""
    parts = [safe_filename(title)]
    if bpm:
        parts.append(f"[{round(bpm)} BPM]")
    if key_en:
        parts.append(f"[{key_en}]")
    return " ".join(parts) + "." + ext.lstrip(".")


def unique_path(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    stem, suffix = candidate.stem, candidate.suffix
    n = 2
    while candidate.exists():
        candidate = directory / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTS and not path.name.startswith(".")


# --------------------------------------------------------------------------- prods

TRACK_COLUMNS = ("title", "channel", "channel_url", "url", "video_id", "views", "upload_date", "thumbnail",
                 "duration", "file_size", "origin", "managed")
ANALYSIS_COLUMNS = ("duration", "bpm", "bpm_alt", "bpm_confidence", "key_tonic", "key_mode", "key_confidence",
                    "camelot", "loudness", "loudness_unit", "energy")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def serialize(track: dict[str, Any] | None, with_peaks: bool = False) -> dict[str, Any] | None:
    """Ligne SQL -> dict API (libellés de tonalité, tags en liste, présence du fichier)."""
    if not track:
        return None
    out = dict(track)
    peaks = out.pop("peaks", None)
    if with_peaks:
        try:
            out["peaks"] = json.loads(peaks) if peaks else []
        except json.JSONDecodeError:
            out["peaks"] = []
    tonic, mode = out.get("key_tonic"), out.get("key_mode")
    has_key = tonic is not None and mode in (keys.MAJOR, keys.MINOR)
    out["key_en"] = keys.name_en(tonic, mode) if has_key else None
    out["key_fr"] = keys.name_fr(tonic, mode) if has_key else None
    out["key_label"] = keys.display(tonic, mode)
    out["compatible"] = keys.compatible_camelot(out["camelot"]) if out.get("camelot") else []
    out["tags_list"] = [t for t in (s.strip() for s in (out.get("tags") or "").split(",")) if t]
    out["favorite"] = bool(out.get("favorite"))
    out["managed"] = bool(out.get("managed"))
    out["status_label"] = STATUSES.get(out.get("status"), out.get("status"))
    out["origin_label"] = ORIGINS.get(out.get("origin"), out.get("origin"))
    out["file_exists"] = bool(out.get("path")) and Path(out["path"]).exists()
    out["filename"] = Path(out["path"]).name if out.get("path") else ""
    return out


def get_track(track_id: int, with_peaks: bool = True) -> dict[str, Any] | None:
    return serialize(db.row("SELECT * FROM beats_tracks WHERE id = ?", (track_id,)), with_peaks=with_peaks)


def track_by_path(path: str | Path) -> dict[str, Any] | None:
    return db.row("SELECT * FROM beats_tracks WHERE path = ?", (str(path),))


def track_by_video(video_id: str) -> dict[str, Any] | None:
    return db.row("SELECT * FROM beats_tracks WHERE video_id = ? ORDER BY id LIMIT 1", (video_id,))


def create_track(path: str | Path, **fields: Any) -> int:
    """Insère une prod (ou renvoie l'id existant pour ce chemin)."""
    path = str(Path(path).expanduser())
    existing = track_by_path(path)
    if existing:
        return existing["id"]
    data = {k: v for k, v in fields.items() if k in TRACK_COLUMNS}
    data.setdefault("title", Path(path).stem)
    try:
        data.setdefault("file_size", Path(path).stat().st_size)
    except OSError:
        pass
    cols = ["path", *data.keys()]
    sql = f"INSERT INTO beats_tracks ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
    return db.execute(sql, [path, *data.values()])


def save_analysis(track_id: int, result: dict[str, Any]) -> None:
    values = {k: result.get(k) for k in ANALYSIS_COLUMNS}
    if values.get("duration") is None:
        values.pop("duration")
    sets = ", ".join(f"{k} = ?" for k in values)
    db.execute(
        f"UPDATE beats_tracks SET {sets}, peaks = ?, analysis_status = 'done', analysis_error = NULL, "
        f"analyzed_at = ?, updated_at = ? WHERE id = ?",
        [*values.values(), json.dumps(result.get("peaks") or []), now_iso(), now_iso(), track_id])


def save_analysis_error(track_id: int, message: str) -> None:
    db.execute("UPDATE beats_tracks SET analysis_status = 'error', analysis_error = ?, analyzed_at = ?, "
               "updated_at = ? WHERE id = ?", (message, now_iso(), now_iso(), track_id))


def set_path(track_id: int, path: Path) -> None:
    db.execute("UPDATE beats_tracks SET path = ?, updated_at = ? WHERE id = ?", (str(path), now_iso(), track_id))


def normalize_tags(value: Any) -> str:
    items = value if isinstance(value, list) else str(value or "").split(",")
    seen: list[str] = []
    for item in items:
        tag = re.sub(r"\s+", " ", str(item)).strip().lower()
        if tag and tag not in seen:
            seen.append(tag)
    return ", ".join(seen)


def update_track(track_id: int, changes: dict[str, Any]) -> dict[str, Any]:
    """Modifications manuelles depuis l'UI : favori, note, statut, tags, notes, titre."""
    if not db.row("SELECT id FROM beats_tracks WHERE id = ?", (track_id,)):
        raise LookupError("Prod introuvable")
    clean: dict[str, Any] = {}
    for key, value in changes.items():
        if value is None and key not in ("notes",):
            continue
        if key == "favorite":
            clean[key] = 1 if value else 0
        elif key == "rating":
            rating = _as_int(value, 0)
            if rating is None or not 0 <= rating <= 5:
                raise BeatsError("La note va de 0 à 5")
            clean[key] = rating
        elif key == "status":
            if value not in STATUSES:
                raise BeatsError(f"Statut inconnu : {value}")
            clean[key] = value
        elif key == "tags":
            clean[key] = normalize_tags(value)
        elif key == "notes":
            clean[key] = str(value or "")[:5000]
        elif key == "title":
            title = str(value).strip()
            if not title:
                raise BeatsError("Le titre ne peut pas être vide")
            clean[key] = title[:300]
        elif key == "camelot":  # correction manuelle de la tonalité
            parsed = keys.parse_key_name(str(value))
            if not parsed:
                raise BeatsError("Tonalité non reconnue (ex : 8A, Am, F#m)")
            clean.update(key_tonic=parsed[0], key_mode=parsed[1], camelot=keys.camelot(*parsed), key_confidence=1.0)
        elif key == "bpm":  # correction manuelle du BPM
            bpm = float(value)
            if not 40 <= bpm <= 250:
                raise BeatsError("BPM entre 40 et 250")
            clean.update(bpm=round(bpm, 1), bpm_alt=round(bpm / 2 if bpm >= 110 else bpm * 2, 1), bpm_confidence=1.0)
    if clean:
        sets = ", ".join(f"{k} = ?" for k in clean)
        db.execute(f"UPDATE beats_tracks SET {sets}, updated_at = ? WHERE id = ?", [*clean.values(), now_iso(), track_id])
        # Garder/écarter depuis la bibliothèque se reflète sur la sélection du jour.
        if "status" in clean and clean["status"] in ("gardee", "ecartee"):
            db.execute("UPDATE beats_selection_items SET decision = ? WHERE track_id = ?", (clean["status"], track_id))
    return get_track(track_id)  # type: ignore[return-value]


def delete_track(track_id: int, delete_file: bool = False) -> dict[str, Any]:
    track = db.row("SELECT * FROM beats_tracks WHERE id = ?", (track_id,))
    if not track:
        raise LookupError("Prod introuvable")
    removed = False
    # On ne supprime jamais un fichier simplement référencé (dossier surveillé) : il appartient à Loïs.
    if delete_file and track["managed"]:
        try:
            Path(track["path"]).unlink(missing_ok=True)
            removed = True
        except OSError as exc:
            raise BeatsError(f"Suppression du fichier impossible : {exc}") from exc
    db.execute("DELETE FROM beats_tracks WHERE id = ?", (track_id,))
    return {"ok": True, "file_deleted": removed}


def list_tracks(q: str = "", bpm_min: float | None = None, bpm_max: float | None = None,
                key: str = "", compat: str = "", origin: str = "", status: str = "", favorite: bool = False,
                min_rating: int = 0, tag: str = "", halftime: bool = False, sort: str = "recent",
                limit: int = 2000) -> list[dict[str, Any]]:
    """Recherche multi-critères. `compat` = code Camelot ou id de prod : tonalités compatibles."""
    where, params = ["1 = 1"], []
    if q:
        like = f"%{q.strip()}%"
        where.append("(title LIKE ? OR channel LIKE ? OR tags LIKE ? OR notes LIKE ? OR path LIKE ?)")
        params += [like] * 5
    if bpm_min is not None or bpm_max is not None:
        lo = bpm_min if bpm_min is not None else 0
        hi = bpm_max if bpm_max is not None else 999
        if halftime:
            where.append("((bpm BETWEEN ? AND ?) OR (bpm_alt BETWEEN ? AND ?))")
            params += [lo, hi, lo, hi]
        else:
            where.append("bpm BETWEEN ? AND ?")
            params += [lo, hi]
    if key:
        parsed = keys.parse_key_name(key)
        if parsed:
            where.append("camelot = ?")
            params.append(keys.camelot(*parsed))
    if compat:
        code = compat
        if str(compat).isdigit():
            ref = db.row("SELECT camelot FROM beats_tracks WHERE id = ?", (int(compat),))
            code = ref["camelot"] if ref else ""
        codes = keys.compatible_camelot(code or "")
        if codes:
            where.append(f"camelot IN ({', '.join('?' for _ in codes)})")
            params += codes
            if str(compat).isdigit():
                where.append("id != ?")
                params.append(int(compat))
    if origin:
        where.append("origin = ?")
        params.append(origin)
    if status:
        where.append("status = ?")
        params.append(status)
    if favorite:
        where.append("favorite = 1")
    if min_rating:
        where.append("rating >= ?")
        params.append(int(min_rating))
    if tag:
        where.append("(',' || REPLACE(tags, ', ', ',') || ',') LIKE ?")
        params.append(f"%,{tag.strip().lower()},%")
    order = {
        "recent": "added_at DESC, id DESC",
        "bpm": "bpm IS NULL, bpm ASC",
        "title": "title COLLATE NOCASE ASC",
        "rating": "rating DESC, favorite DESC, added_at DESC",
        "energy": "energy DESC",
    }.get(sort, "added_at DESC, id DESC")
    sql = (f"SELECT * FROM beats_tracks WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?")
    return [serialize(r) for r in db.rows(sql, [*params, int(limit)])]  # type: ignore[misc]


def library_stats() -> dict[str, Any]:
    row = db.row("""
        SELECT COUNT(*) AS total,
               SUM(status = 'a_ecouter') AS a_ecouter,
               SUM(status = 'gardee') AS gardee,
               SUM(favorite = 1) AS favorites,
               SUM(analysis_status = 'pending') AS pending,
               SUM(analysis_status = 'error') AS errors
        FROM beats_tracks""") or {}
    return {k: int(v or 0) for k, v in row.items()}


def all_tags() -> list[str]:
    tags: dict[str, int] = {}
    for r in db.rows("SELECT tags FROM beats_tracks WHERE tags != ''"):
        for t in r["tags"].split(","):
            t = t.strip()
            if t:
                tags[t] = tags.get(t, 0) + 1
    return [t for t, _ in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))]


# --------------------------------------------------------------------------- fichiers locaux

def reveal_in_finder(path: str | Path) -> dict[str, Any]:
    """`open -R` sur macOS (sélectionne le fichier dans le Finder), sans effet ailleurs."""
    path = Path(path)
    if not path.exists():
        raise BeatsError("Fichier introuvable sur le disque")
    if sys.platform != "darwin":
        return {"ok": False, "detail": "Ouvrir dans le Finder n'est disponible que sur macOS"}
    subprocess.Popen(["open", "-R", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True}


def iter_audio_files(folder: Path) -> Iterable[Path]:
    for base, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            p = Path(base) / name
            if is_audio(p):
                yield p


def import_file(src: Path, copy: bool = True) -> tuple[int, bool]:
    """Ajoute un fichier local : copié dans la bibliothèque (import) ou simplement référencé.

    Renvoie (track_id, créé ?)."""
    src = src.expanduser().resolve()
    if copy:
        dest = unique_path(imports_dir(), safe_filename(src.stem) + src.suffix.lower())
        shutil.copy2(src, dest)
        return create_track(dest, title=src.stem, origin="import", managed=1), True
    existing = track_by_path(src)
    if existing:
        return existing["id"], False
    return create_track(src, title=src.stem, origin="dossier", managed=0), True


def add_folder(path: str, watched: bool = True) -> dict[str, Any]:
    folder = Path(path).expanduser()
    if not folder.is_dir():
        raise BeatsError(f"Dossier introuvable : {folder}")
    folder = folder.resolve()
    if watched:
        db.execute("INSERT OR IGNORE INTO beats_folders (path, watched) VALUES (?, 1)", (str(folder),))
    return scan_folder(folder, copy=not watched)


def scan_folder(folder: Path, copy: bool = False) -> dict[str, Any]:
    """Ajoute les fichiers audio pas encore connus et met leur analyse en file d'attente."""
    from . import worker

    added = 0
    for file in iter_audio_files(folder):
        if not copy and track_by_path(file.resolve()):
            continue
        track_id, created = import_file(file, copy=copy)
        if created:
            worker.enqueue_analyze(track_id, title=file.name)
            added += 1
    total = sum(1 for _ in iter_audio_files(folder))
    db.execute("UPDATE beats_folders SET last_scan_at = ?, last_count = ? WHERE path = ?",
               (now_iso(), total, str(folder)))
    return {"folder": str(folder), "added": added, "total": total}


def rescan_watched() -> int:
    added = 0
    for f in db.rows("SELECT * FROM beats_folders WHERE watched = 1"):
        if Path(f["path"]).is_dir():
            added += scan_folder(Path(f["path"]))["added"]
    return added


def list_folders() -> list[dict[str, Any]]:
    out = db.rows("SELECT * FROM beats_folders ORDER BY path")
    for f in out:
        f["exists"] = Path(f["path"]).is_dir()
        f["tracks"] = (db.row("SELECT COUNT(*) AS n FROM beats_tracks WHERE path LIKE ?", (f["path"] + "/%",)) or {}).get("n", 0)
    return out


def remove_folder(folder_id: int, forget_tracks: bool = False) -> None:
    folder = db.row("SELECT * FROM beats_folders WHERE id = ?", (folder_id,))
    if not folder:
        raise LookupError("Dossier introuvable")
    if forget_tracks:
        db.execute("DELETE FROM beats_tracks WHERE managed = 0 AND path LIKE ?", (folder["path"] + "/%",))
    db.execute("DELETE FROM beats_folders WHERE id = ?", (folder_id,))


# --------------------------------------------------------------------------- exports

CSV_FIELDS = [("Titre", "title"), ("Chaîne", "channel"), ("BPM", "bpm"), ("Half/double", "bpm_alt"),
              ("Tonalité", "key_fr"), ("Key", "key_en"), ("Camelot", "camelot"), ("Durée (s)", "duration"),
              ("Loudness", "loudness"), ("Unité", "loudness_unit"), ("Énergie", "energy"), ("Note", "rating"),
              ("Favori", "favorite"), ("Statut", "status_label"), ("Tags", "tags"), ("Source", "origin_label"),
              ("URL", "url"), ("Chemin", "path"), ("Ajoutée le", "added_at")]


def export_csv(tracks: list[dict[str, Any]]) -> str:
    """CSV séparé par des points-virgules, avec BOM : s'ouvre directement dans Excel/Numbers en français."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow([label for label, _ in CSV_FIELDS])
    for t in tracks:
        row = []
        for _, key in CSV_FIELDS:
            value = t.get(key)
            if key == "favorite":
                value = "oui" if value else ""
            elif isinstance(value, float):
                value = f"{value:g}".replace(".", ",")
            row.append("" if value is None else value)
        writer.writerow(row)
    return "﻿" + buf.getvalue()


def export_favorites(day: date | None = None) -> dict[str, Any]:
    """Copie les favoris dans « Favoris AAAA-MM-JJ » (dossier d'export)."""
    day = day or date.today()
    favorites = db.rows("SELECT * FROM beats_tracks WHERE favorite = 1 ORDER BY title")
    if not favorites:
        raise BeatsError("Aucun favori à exporter : marque des prods avec F ou l'étoile")
    target = export_root() / f"Favoris {day.isoformat()}"
    target.mkdir(parents=True, exist_ok=True)
    copied, missing = 0, []
    for t in favorites:
        src = Path(t["path"])
        if not src.exists():
            missing.append(t["title"])
            continue
        dest = target / src.name
        if not dest.exists():
            shutil.copy2(src, dest)
        copied += 1
    return {"path": str(target), "copied": copied, "missing": missing}


# --------------------------------------------------------------------------- noyau : accueil & recherche

def search(q: str) -> list[dict[str, Any]]:
    like = f"%{q}%"
    rows = db.rows("SELECT id, title, channel, bpm, camelot, key_tonic, key_mode FROM beats_tracks "
                   "WHERE title LIKE ? OR channel LIKE ? OR tags LIKE ? ORDER BY favorite DESC, added_at DESC LIMIT 8",
                   (like, like, like))
    out = []
    for r in rows:
        bits = []
        if r["bpm"]:
            bits.append(f"{round(r['bpm'])} BPM")
        if r["key_tonic"] is not None and r["key_mode"]:
            bits.append(f"{keys.name_en(r['key_tonic'], r['key_mode'])} · {r['camelot']}")
        if r["channel"]:
            bits.append(r["channel"])
        out.append({"title": r["title"], "subtitle": " · ".join(bits), "url": f"/beats?track={r['id']}"})
    return out


def today_cards() -> list[dict[str, Any]]:
    from . import digger

    cards: list[dict[str, Any]] = []
    day = date.today()
    sel = digger.get_selection(day.isoformat())
    if sel and sel["items"]:
        n = len(sel["items"])
        ready = sum(1 for i in sel["items"] if i.get("track"))
        cards.append({"value": str(n), "title": "prods sélectionnées aujourd'hui",
                      "subtitle": f"{ready} prêtes à écouter" if ready < n else "Toutes téléchargées et analysées",
                      "url": "/beats", "tone": "accent"})
        top = sel["items"][0]
        bits = []
        track = top.get("track") or {}
        if track.get("bpm"):
            bits.append(f"{round(track['bpm'])} BPM")
        if track.get("key_en"):
            bits.append(f"{track['key_en']} · {track['camelot']}")
        if top.get("channel"):
            bits.append(top["channel"])
        cards.append({"title": top["title"], "subtitle": " · ".join(bits) or "Top de la sélection",
                      "url": f"/beats?track={track['id']}" if track.get("id") else "/beats",
                      "badge": f"score {round(top['score'])}", "tone": "accent"})
    elif sel and sel["status"] == "running":
        cards.append({"title": "Sélection du jour en cours", "subtitle": "Recherche et téléchargement des prods",
                      "url": "/beats"})
    stats = library_stats()
    if stats["a_ecouter"]:
        cards.append({"value": str(stats["a_ecouter"]), "title": "prods à écouter",
                      "subtitle": f"sur {stats['total']} dans la bibliothèque", "url": "/beats?status=a_ecouter"})
    active = (db.row("SELECT COUNT(*) AS n FROM beats_jobs WHERE status IN ('queued', 'running')") or {}).get("n", 0)
    if active:
        cards.append({"value": str(active), "title": "téléchargements / analyses en cours", "url": "/beats#telechargements"})
    if not cards and not db.row("SELECT id FROM beats_sources LIMIT 1"):
        cards.append({"title": "Configure le digger", "subtitle": "Ajoute des recherches YouTube ou des chaînes de beatmakers",
                      "url": "/beats#sources"})
    return cards
