"""SQLite partagé. Chaque module déclare son schéma (CREATE TABLE IF NOT EXISTS ...)."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Iterable, Iterator

from . import config

_schemas: list[str] = []


def register_schema(sql: str) -> None:
    _schemas.append(sql)


def connect() -> sqlite3.Connection:
    config.ensure_home()
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate() -> None:
    with tx() as conn:
        for sql in _schemas:
            conn.executescript(sql)


def rows(sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    with tx() as conn:
        return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def row(sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
    found = rows(sql, params)
    return found[0] if found else None


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    """Exécute une écriture et renvoie lastrowid (ou rowcount si pas d'insert)."""
    with tx() as conn:
        cur = conn.execute(sql, tuple(params))
        return cur.lastrowid or cur.rowcount
