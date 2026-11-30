"""Logique métier du Carnet : textes, versions, idées, recherche, import/export, seed."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from jos import config, db

from . import constraints
from .syllables import section_title

SCHEMA = """
CREATE TABLE IF NOT EXISTS carnet_texts (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL DEFAULT 'Sans titre',
    content     TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'brouillon',   -- brouillon | fini | enregistre
    bpm         REAL,
    tags        TEXT NOT NULL DEFAULT '',             -- "egotrip, nuit"
    beat_ref    TEXT,                                  -- id beats_tracks ou nom de fichier local
    seed        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS carnet_texts_updated ON carnet_texts(updated_at);

CREATE TABLE IF NOT EXISTS carnet_versions (
    id          INTEGER PRIMARY KEY,
    text_id     INTEGER NOT NULL REFERENCES carnet_texts(id) ON DELETE CASCADE,
    title       TEXT NOT NULL DEFAULT '',
    content     TEXT NOT NULL,
    reason      TEXT NOT NULL DEFAULT 'auto',         -- creation | auto | manuel | avant restauration
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS carnet_versions_text ON carnet_versions(text_id, created_at);

CREATE TABLE IF NOT EXISTS carnet_ideas (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL DEFAULT 'punchline',    -- punchline | theme | titre | concept | phrase
    content     TEXT NOT NULL,
    tags        TEXT NOT NULL DEFAULT '',
    favorite    INTEGER NOT NULL DEFAULT 0,
    seed        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
"""

STATUSES = {"brouillon": "Brouillon", "fini": "Fini", "enregistre": "Enregistré"}
IDEA_KINDS = {"punchline": "Punchline", "theme": "Thème", "titre": "Titre", "concept": "Concept",
              "phrase": "Phrase entendue"}
SNAPSHOT_EVERY = timedelta(minutes=5)
MAX_VERSIONS = 300
MAX_IMPORT_BYTES = 1_000_000
SORTS = {
    "recent": "updated_at DESC",
    "ancien": "updated_at ASC",
    "titre": "title COLLATE NOCASE ASC",
    "cree": "created_at DESC",
}


class NotFound(LookupError):
    pass


def _now(now: datetime | None = None) -> str:
    return (now or datetime.now()).isoformat(timespec="seconds")


def clean_tags(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        parts = value
    else:
        parts = str(value or "").split(",")
    seen = dict.fromkeys(p.strip().lower() for p in parts if str(p).strip())
    return ", ".join(seen)


def tag_list(value: str) -> list[str]:
    return [t for t in (value or "").split(", ") if t]


# ----------------------------------------------------------------------------- FTS
_fts: bool | None = None


def fts_available() -> bool:
    """Crée la table FTS5 si SQLite la supporte. Sinon, la recherche passe par LIKE."""
    global _fts
    if _fts is None:
        try:
            with db.tx() as conn:
                conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS carnet_fts USING fts5("
                             "title, content, tags, tokenize='unicode61 remove_diacritics 2')")
                n_fts = conn.execute("SELECT count(*) FROM carnet_fts").fetchone()[0]
                n_txt = conn.execute("SELECT count(*) FROM carnet_texts").fetchone()[0]
                if n_fts != n_txt:
                    conn.execute("DELETE FROM carnet_fts")
                    conn.execute("INSERT INTO carnet_fts(rowid, title, content, tags) "
                                 "SELECT id, title, content, tags FROM carnet_texts")
            _fts = True
        except sqlite3.OperationalError:
            _fts = False
    return _fts


def _fts_sync(conn: sqlite3.Connection, text_id: int, deleted: bool = False) -> None:
    if not fts_available():
        return
    conn.execute("DELETE FROM carnet_fts WHERE rowid = ?", (text_id,))
    if not deleted:
        conn.execute("INSERT INTO carnet_fts(rowid, title, content, tags) "
                     "SELECT id, title, content, tags FROM carnet_texts WHERE id = ?", (text_id,))


def _fts_query(q: str) -> str:
    terms = re.findall(r"[\wÀ-ÿ]+", q)
    return " ".join(f'"{t}"*' for t in terms)


# ----------------------------------------------------------------------------- textes
def stats(content: str) -> dict:
    bars, excerpt = 0, []
    for line in (content or "").split("\n"):
        if not line.strip() or section_title(line) is not None:
            continue
        bars += 1
        if len(excerpt) < 2:
            excerpt.append(line.strip())
    return {"bars": bars, "excerpt": " / ".join(excerpt)}


def _decorate(row: dict) -> dict:
    row = dict(row)
    row.update(stats(row.get("content", "")))
    row["tag_list"] = tag_list(row.get("tags", ""))
    row["status_label"] = STATUSES.get(row.get("status"), row.get("status"))
    return row


def list_texts(q: str = "", status: str = "", tag: str = "", sort: str = "recent") -> list[dict]:
    where, params = [], []
    q = (q or "").strip()
    if q:
        fq = _fts_query(q)
        if fts_available() and fq:
            where.append("id IN (SELECT rowid FROM carnet_fts WHERE carnet_fts MATCH ?)")
            params.append(fq)
        else:
            where.append("(title LIKE ? OR content LIKE ? OR tags LIKE ?)")
            params += [f"%{q}%"] * 3
    if status in STATUSES:
        where.append("status = ?")
        params.append(status)
    if tag:
        where.append("(', ' || tags || ',') LIKE ?")
        params.append(f"%, {tag.strip().lower()},%")
    sql = "SELECT * FROM carnet_texts"
    if where:
        sql += " WHERE " + " AND ".join(where)
    order = SORTS.get(sort, SORTS["recent"])
    rows = [_decorate(r) for r in db.rows(f"{sql} ORDER BY {order}, id DESC", params)]
    if sort == "mesures":
        rows.sort(key=lambda r: -r["bars"])
    return rows


def all_tags() -> list[str]:
    out: dict[str, None] = {}
    for r in db.rows("SELECT tags FROM carnet_texts WHERE tags != ''"):
        for t in tag_list(r["tags"]):
            out[t] = None
    return sorted(out)


def get_text(text_id: int) -> dict:
    row = db.row("SELECT * FROM carnet_texts WHERE id = ?", (text_id,))
    if not row:
        raise NotFound("Texte introuvable")
    return _decorate(row)


def _fields(data: dict) -> dict:
    out = {}
    if "title" in data:
        out["title"] = (str(data["title"] or "").strip() or "Sans titre")[:200]
    if "content" in data:
        out["content"] = str(data["content"] or "").replace("\r\n", "\n")
    if "status" in data:
        if data["status"] not in STATUSES:
            raise ValueError("Statut inconnu : brouillon, fini ou enregistre")
        out["status"] = data["status"]
    if "bpm" in data:
        bpm = data["bpm"]
        if bpm in (None, ""):
            out["bpm"] = None
        else:
            bpm = float(bpm)
            if not 30 <= bpm <= 300:
                raise ValueError("Le BPM doit être entre 30 et 300")
            out["bpm"] = bpm
    if "tags" in data:
        out["tags"] = clean_tags(data["tags"])
    if "beat_ref" in data:
        out["beat_ref"] = str(data["beat_ref"])[:500] if data["beat_ref"] else None
    return out


def create_text(data: dict, now: datetime | None = None, seed: bool = False) -> dict:
    fields = {"title": "Sans titre", "content": "", "status": "brouillon", "tags": ""}
    fields.update(_fields(data))
    stamp = _now(now)
    fields.update(created_at=stamp, updated_at=stamp, seed=1 if seed else 0)
    cols = ", ".join(fields)
    with db.tx() as conn:
        cur = conn.execute(f"INSERT INTO carnet_texts ({cols}) VALUES ({', '.join('?' * len(fields))})",
                           list(fields.values()))
        text_id = cur.lastrowid
        if fields["content"].strip():
            conn.execute("INSERT INTO carnet_versions (text_id, title, content, reason, created_at) "
                         "VALUES (?, ?, ?, 'creation', ?)", (text_id, fields["title"], fields["content"], stamp))
        _fts_sync(conn, text_id)
    return get_text(text_id)


def update_text(text_id: int, data: dict, now: datetime | None = None) -> dict:
    """Mise à jour partielle. Une version est prise si le contenu change et que la dernière
    version date d'au moins 5 minutes."""
    current = get_text(text_id)
    fields = _fields(data)
    version_created = False
    stamp = _now(now)
    with db.tx() as conn:
        if fields:
            fields["updated_at"] = stamp
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE carnet_texts SET {sets} WHERE id = ?", [*fields.values(), text_id])
        if "content" in fields and fields["content"] != current["content"] and fields["content"].strip():
            last = conn.execute("SELECT created_at FROM carnet_versions WHERE text_id = ? "
                                "ORDER BY created_at DESC, id DESC LIMIT 1", (text_id,)).fetchone()
            moment = now or datetime.now()
            if not last or moment - datetime.fromisoformat(last[0]) >= SNAPSHOT_EVERY:
                conn.execute("INSERT INTO carnet_versions (text_id, title, content, reason, created_at) "
                             "VALUES (?, ?, ?, 'auto', ?)",
                             (text_id, fields.get("title", current["title"]), fields["content"], stamp))
                version_created = True
                _prune(conn, text_id)
        _fts_sync(conn, text_id)
    text = get_text(text_id)
    text["version_created"] = version_created
    return text


def _prune(conn: sqlite3.Connection, text_id: int) -> None:
    conn.execute("DELETE FROM carnet_versions WHERE text_id = ? AND id NOT IN ("
                 "SELECT id FROM carnet_versions WHERE text_id = ? ORDER BY created_at DESC, id DESC LIMIT ?)",
                 (text_id, text_id, MAX_VERSIONS))


def delete_text(text_id: int) -> None:
    get_text(text_id)
    with db.tx() as conn:
        conn.execute("DELETE FROM carnet_versions WHERE text_id = ?", (text_id,))
        conn.execute("DELETE FROM carnet_texts WHERE id = ?", (text_id,))
        _fts_sync(conn, text_id, deleted=True)


# ----------------------------------------------------------------------------- versions
def list_versions(text_id: int) -> list[dict]:
    get_text(text_id)
    rows = db.rows("SELECT id, text_id, title, reason, created_at, content FROM carnet_versions "
                   "WHERE text_id = ? ORDER BY created_at DESC, id DESC", (text_id,))
    for r in rows:
        r.update(stats(r.pop("content")))
    return rows


def get_version(version_id: int) -> dict:
    row = db.row("SELECT * FROM carnet_versions WHERE id = ?", (version_id,))
    if not row:
        raise NotFound("Version introuvable")
    return row


def snapshot(text_id: int, reason: str = "manuel", now: datetime | None = None) -> dict:
    text = get_text(text_id)
    vid = db.execute("INSERT INTO carnet_versions (text_id, title, content, reason, created_at) VALUES (?, ?, ?, ?, ?)",
                     (text_id, text["title"], text["content"], reason, _now(now)))
    return get_version(vid)


def restore(text_id: int, version_id: int, now: datetime | None = None) -> dict:
    version = get_version(version_id)
    if version["text_id"] != text_id:
        raise NotFound("Cette version n'appartient pas à ce texte")
    snapshot(text_id, "avant restauration", now)
    stamp = _now(now)
    with db.tx() as conn:
        conn.execute("UPDATE carnet_texts SET content = ?, updated_at = ? WHERE id = ?",
                     (version["content"], stamp, text_id))
        _fts_sync(conn, text_id)
    return get_text(text_id)


# ----------------------------------------------------------------------------- idées
def list_ideas(q: str = "", kind: str = "", tag: str = "", favorite: bool = False) -> list[dict]:
    where, params = [], []
    if q.strip():
        where.append("(content LIKE ? OR tags LIKE ?)")
        params += [f"%{q.strip()}%"] * 2
    if kind in IDEA_KINDS:
        where.append("kind = ?")
        params.append(kind)
    if tag:
        where.append("(', ' || tags || ',') LIKE ?")
        params.append(f"%, {tag.strip().lower()},%")
    if favorite:
        where.append("favorite = 1")
    sql = "SELECT * FROM carnet_ideas" + (" WHERE " + " AND ".join(where) if where else "")
    rows = db.rows(sql + " ORDER BY favorite DESC, created_at DESC, id DESC", params)
    for r in rows:
        r["kind_label"] = IDEA_KINDS.get(r["kind"], r["kind"])
        r["tag_list"] = tag_list(r["tags"])
    return rows


def get_idea(idea_id: int) -> dict:
    row = db.row("SELECT * FROM carnet_ideas WHERE id = ?", (idea_id,))
    if not row:
        raise NotFound("Idée introuvable")
    row["kind_label"] = IDEA_KINDS.get(row["kind"], row["kind"])
    row["tag_list"] = tag_list(row["tags"])
    return row


def create_idea(data: dict, seed: bool = False) -> dict:
    content = str(data.get("content") or "").strip()
    if not content:
        raise ValueError("L'idée est vide")
    kind = data.get("kind") or "punchline"
    if kind not in IDEA_KINDS:
        raise ValueError("Type d'idée inconnu")
    iid = db.execute("INSERT INTO carnet_ideas (kind, content, tags, favorite, seed, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (kind, content[:2000], clean_tags(data.get("tags")), 1 if data.get("favorite") else 0,
                      1 if seed else 0, _now()))
    return get_idea(iid)


def update_idea(idea_id: int, data: dict) -> dict:
    get_idea(idea_id)
    fields = {}
    if "content" in data:
        content = str(data["content"] or "").strip()
        if not content:
            raise ValueError("L'idée est vide")
        fields["content"] = content[:2000]
    if "kind" in data:
        if data["kind"] not in IDEA_KINDS:
            raise ValueError("Type d'idée inconnu")
        fields["kind"] = data["kind"]
    if "tags" in data:
        fields["tags"] = clean_tags(data["tags"])
    if "favorite" in data:
        fields["favorite"] = 1 if data["favorite"] else 0
    if fields:
        db.execute(f"UPDATE carnet_ideas SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                   [*fields.values(), idea_id])
    return get_idea(idea_id)


def delete_idea(idea_id: int) -> None:
    get_idea(idea_id)
    db.execute("DELETE FROM carnet_ideas WHERE id = ?", (idea_id,))


# ----------------------------------------------------------------------------- import / export
def _md_to_lyrics(text: str) -> tuple[str | None, str]:
    title = None
    out = []
    for line in text.split("\n"):
        m = re.match(r"^\s*(#{1,6})\s+(.*)$", line)
        if m:
            heading = m.group(2).strip()
            if m.group(1) == "#" and title is None:
                title = heading
                continue
            out.append(f"[{heading}]")
            continue
        out.append(re.sub(r"(\*\*|__)(.+?)\1", r"\2", line))
    return title, "\n".join(out).strip("\n")


def import_file(filename: str, data: bytes) -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in (".txt", ".md", ".markdown"):
        raise ValueError(f"{filename} : seuls les fichiers .txt et .md sont acceptés")
    if len(data) > MAX_IMPORT_BYTES:
        raise ValueError(f"{filename} : fichier trop lourd (1 Mo maximum)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    title = None
    if ext != ".txt":
        title, text = _md_to_lyrics(text)
    return create_text({"title": title or Path(filename).stem.replace("_", " "), "content": text.strip("\n"),
                        "tags": "import"})


def export_txt(text_id: int) -> tuple[str, str]:
    t = get_text(text_id)
    meta = [STATUSES.get(t["status"], "")]
    if t["bpm"]:
        meta.append(f"{t['bpm']:g} BPM")
    body = f"{t['title']}\n{' · '.join(m for m in meta if m)}\n\n{t['content'].rstrip()}\n"
    slug = re.sub(r"[^a-z0-9]+", "-", t["title"].lower()).strip("-") or f"texte-{text_id}"
    return f"{slug}.txt", body


# ----------------------------------------------------------------------------- prods (module beats)
def _beats_table() -> bool:
    return bool(db.row("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'beats_tracks'"))


def beats_library(q: str = "", limit: int = 60) -> dict:
    """Prods de la bibliothèque Beat Digger, si le module est installé. Lecture seule."""
    if not _beats_table():
        return {"available": False, "items": []}
    cols = {r["name"] for r in db.rows("PRAGMA table_info(beats_tracks)")}
    if not {"id", "title", "path"} <= cols:
        return {"available": False, "items": []}
    bpm = "bpm" if "bpm" in cols else "NULL"
    sql = f"SELECT id, title, {bpm} AS bpm, path FROM beats_tracks"
    params: list = []
    if q.strip():
        sql += " WHERE title LIKE ?"
        params.append(f"%{q.strip()}%")
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    items = []
    for r in db.rows(sql, params):
        items.append({"id": r["id"], "title": r["title"] or Path(r["path"]).stem,
                      "bpm": round(r["bpm"]) if r["bpm"] else None, "exists": Path(r["path"]).is_file()})
    return {"available": True, "items": items}


def beat_path(beat_id: int) -> Path:
    if not _beats_table():
        raise NotFound("Module Beat Digger absent")
    row = db.row("SELECT path FROM beats_tracks WHERE id = ?", (beat_id,))
    if not row or not Path(row["path"]).is_file():
        raise NotFound("Fichier audio introuvable")
    return Path(row["path"])


# ----------------------------------------------------------------------------- seed
SEED_TITLE = "Exemple — Lampadaires"
SEED_TEXT = """[Couplet 1]
J'écris sous les lampadaires, l'encre a le goût du bitume
J'compte les heures à l'envers, t'façon la nuit m'allume
Les grands parlent de thune, les petits visent la lune
Moi j'garde la plume, j'ai pas d'autre fortune

[Refrain]
On fait d'la musique, c'est pas d'la magie
C'est des nuits blanches et des mots qui s'agitent
On fait d'la musique, c'est pas d'la magie
Une page par jour, j'avance à mon rythme

[Couplet 2]
Le quartier m'observe, il connaît mes failles
J'ai rangé mes nerfs, j'ai gardé mes batailles
Si la vie triche, j'apprends à lire les cartes
Riche de rien, mais j'refuse qu'on m'écarte"""

SEED_IDEAS = [
    ("punchline", "J'ai pas la clé du succès, j'ai crocheté la serrure", "egotrip"),
    ("titre", "Lampadaires", "nuit"),
    ("theme", "Le silence du hall à quatre heures du matin", "quartier, nuit"),
]


def seed() -> bool:
    """Ajoute un texte et quelques idées d'exemple, une seule fois (même si on les supprime)."""
    if config.get_setting("carnet", "seeded", False):
        return False
    if not db.row("SELECT id FROM carnet_texts WHERE seed = 1"):
        create_text({"title": SEED_TITLE, "content": SEED_TEXT, "bpm": 92, "tags": "exemple"}, seed=True)
        for kind, content, tags in SEED_IDEAS:
            create_idea({"kind": kind, "content": content, "tags": tags}, seed=True)
    config.save_settings("carnet", {"seeded": True})
    return True


def remove_seed() -> int:
    ids = [r["id"] for r in db.rows("SELECT id FROM carnet_texts WHERE seed = 1")]
    for tid in ids:
        delete_text(tid)
    n = db.execute("DELETE FROM carnet_ideas WHERE seed = 1")
    return len(ids) + (n or 0)


# ----------------------------------------------------------------------------- noyau
def today() -> list[dict]:
    c = constraints.of_the_day()
    cards = [{"title": f"Contrainte : {c['theme']}", "subtitle": f"{', '.join(c['words'])} · {c['bpm']} BPM",
              "url": "/carnet/idees", "badge": "Écriture", "tone": "accent"}]
    last = db.row("SELECT id, title, updated_at, content FROM carnet_texts WHERE status = 'brouillon' "
                  "ORDER BY updated_at DESC, id DESC LIMIT 1")
    if last:
        cards.append({"title": last["title"], "subtitle": f"Texte en cours · {stats(last['content'])['bars']} mesures",
                      "url": f"/carnet/{last['id']}", "badge": "Reprendre"})
    since = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
    n = db.row("SELECT count(*) AS n FROM carnet_texts WHERE updated_at >= ?", (since,))["n"]
    cards.append({"value": n, "title": "textes travaillés cette semaine", "url": "/carnet",
                  "tone": "good" if n else ""})
    return cards


def search(q: str) -> list[dict]:
    out = []
    for t in list_texts(q=q)[:6]:
        out.append({"title": t["title"], "subtitle": t["excerpt"][:80] or t["status_label"], "url": f"/carnet/{t['id']}"})
    for i in list_ideas(q=q)[:4]:
        out.append({"title": i["content"][:80], "subtitle": i["kind_label"], "url": "/carnet/idees"})
    return out
