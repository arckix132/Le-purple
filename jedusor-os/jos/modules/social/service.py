"""Données du module Réseaux : comptes, relevés quotidiens (snapshots), posts, réglages, synchronisation."""
from __future__ import annotations

import logging
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from jos import config, db

from . import connectors, metrics
from .connectors import ConnectorError
from .connectors.instagram import is_instagram_login_token
from .constants import FORMATS, PLATFORMS, SLUG, platform

log = logging.getLogger("jos.social")

ACCOUNT_FIELDS = ("platform", "handle", "label", "color", "client_of", "external_id", "token", "mode")
SNAPSHOT_FIELDS = ("followers", "total_views", "views_day", "posts_count", "reach", "engagement")
POST_METRICS = ("views", "likes", "comments", "shares", "saves", "reach", "duration_s", "avg_watch_s", "retention_pct")
SECRET_KEYS = ("youtube_api_key", "instagram_token", "instagram_app_secret")
STALE_DAYS = 3


class NotFound(Exception):
    pass


# ---------- réglages & méta ----------

def settings() -> dict[str, Any]:
    return dict(config.load_settings().get(SLUG, {}))


def save_settings(values: dict[str, Any]) -> dict[str, Any]:
    clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in values.items() if v is not None}
    return config.save_settings(SLUG, clean)


def mask(secret: str) -> str:
    secret = secret or ""
    if not secret:
        return ""
    return ("•" * 6) + secret[-4:] if len(secret) > 8 else "•" * len(secret)


def public_settings() -> dict[str, Any]:
    s = settings()
    out = {k: v for k, v in s.items() if k not in SECRET_KEYS}
    for k in SECRET_KEYS:
        out[f"has_{k}"] = bool(s.get(k))
        out[f"{k}_masked"] = mask(s.get(k, ""))
    token = s.get("instagram_token", "")
    out["instagram_token_kind"] = ("Instagram (IG…)" if is_instagram_login_token(token) else "Facebook (EAA…)") if token else ""
    exp = s.get("instagram_token_expires")
    out["instagram_token_days_left"] = None
    if exp:
        try:
            out["instagram_token_days_left"] = (datetime.fromisoformat(exp) - datetime.now()).days
        except ValueError:
            pass
    return out


def meta_get(key: str, default: str | None = None) -> str | None:
    r = db.row("SELECT value FROM social_meta WHERE key = ?", (key,))
    return r["value"] if r else default


def meta_set(key: str, value: str | None) -> None:
    db.execute("INSERT INTO social_meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, value))


# ---------- comptes ----------

def _decorate(a: dict[str, Any], s: dict[str, Any] | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    p = platform(a["platform"])
    handle = a["handle"].lstrip("@")
    a["display"] = a["label"] or (f"@{handle}" if a["platform"] != "youtube" else handle)
    a["handle_display"] = f"@{handle}" if handle and not handle.startswith("UC") else handle
    a["platform_name"] = p["name"]
    a["icon"] = p["icon"]
    a["views_label"] = p["views"]
    a["swatch"] = a["color"] or p["color"]
    conn = connectors.get(a["platform"], s if s is not None else settings())
    a["api"] = bool(conn.auto)
    a["connected"] = bool(conn.auto and a["mode"] != "manual" and conn.configured(a))
    last = a.get("last_day")
    a["days_since_data"] = (today - metrics.to_day(last)).days if last else None
    a["stale"] = a["days_since_data"] is None or a["days_since_data"] > STALE_DAYS
    if a.get("is_demo"):
        a["status"], a["status_tone"] = "Démo", "info"
    elif a["last_error"]:
        a["status"], a["status_tone"] = "Erreur", "bad"
    elif a["connected"]:
        a["status"], a["status_tone"] = "API", "good"
    elif conn.auto and a["mode"] != "manual":
        a["status"], a["status_tone"] = "À connecter", "warn"
    else:
        a["status"], a["status_tone"] = "Import / saisie", "outline"
    a["has_token"] = bool(a.get("token"))
    a.pop("token", None)
    return a


def list_accounts(include_archived: bool = False, account_id: int | None = None) -> list[dict[str, Any]]:
    where = [] if include_archived else ["a.archived = 0"]
    params: list[Any] = []
    if account_id:
        where.append("a.id = ?")
        params.append(account_id)
    sql = ("SELECT a.*, (SELECT MAX(day) FROM social_snapshots s WHERE s.account_id = a.id) AS last_day, "
           "(SELECT COUNT(*) FROM social_posts p WHERE p.account_id = a.id) AS posts_n "
           "FROM social_accounts a" + (" WHERE " + " AND ".join(where) if where else "") +
           " ORDER BY a.client_of != '', a.created_at, a.id")
    s = settings()
    return [_decorate(a, s) for a in db.rows(sql, params)]


def account_raw(account_id: int) -> dict[str, Any]:
    a = db.row("SELECT * FROM social_accounts WHERE id = ?", (account_id,))
    if not a:
        raise NotFound("Compte introuvable")
    return a


def get_account(account_id: int) -> dict[str, Any]:
    found = list_accounts(include_archived=True, account_id=account_id)
    if not found:
        raise NotFound("Compte introuvable")
    return found[0]


def _clean_account(data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data[k] for k in ACCOUNT_FIELDS if k in data and data[k] is not None}
    if "platform" in out and out["platform"] not in PLATFORMS:
        raise ValueError("Plateforme inconnue")
    if "handle" in out:
        out["handle"] = connectors.clean_handle(out["handle"]) or out["handle"].strip()
        if not out["handle"]:
            raise ValueError("Le handle est obligatoire")
    if "color" in out and out["color"] and not re.fullmatch(r"#[0-9A-Fa-f]{6}", out["color"]):
        raise ValueError("Couleur invalide (format #RRGGBB)")
    if "mode" in out and out["mode"] not in ("auto", "manual"):
        out["mode"] = "auto"
    for k in ("label", "client_of", "external_id", "token"):
        if k in out:
            out[k] = str(out[k]).strip()
    return out


def create_account(data: dict[str, Any], is_demo: bool = False) -> dict[str, Any]:
    clean = _clean_account(data)
    if not clean.get("platform") or not clean.get("handle"):
        raise ValueError("Plateforme et handle obligatoires")
    clean["is_demo"] = 1 if is_demo else 0
    cols = ", ".join(clean)
    new_id = db.execute(f"INSERT INTO social_accounts ({cols}) VALUES ({', '.join('?' * len(clean))})", clean.values())
    return get_account(new_id)


def update_account(account_id: int, data: dict[str, Any]) -> dict[str, Any]:
    account_raw(account_id)
    clean = _clean_account(data)
    if "token" in data and data.get("token") is None:
        clean.pop("token", None)
    if data.get("clear_token"):
        clean["token"] = ""
    if "archived" in data:
        clean["archived"] = 1 if data["archived"] else 0
    if clean:
        sets = ", ".join(f"{k} = ?" for k in clean)
        db.execute(f"UPDATE social_accounts SET {sets} WHERE id = ?", [*clean.values(), account_id])
    return get_account(account_id)


def delete_account(account_id: int) -> None:
    account_raw(account_id)
    db.execute("DELETE FROM social_accounts WHERE id = ?", (account_id,))


# ---------- snapshots ----------

def upsert_snapshot(account_id: int, day: date | str, values: dict[str, Any], source: str = "manuel") -> None:
    vals = {k: values.get(k) for k in SNAPSHOT_FIELDS}
    day_s = day.isoformat() if isinstance(day, date) else str(day)[:10]
    sets = ", ".join(f"{k} = COALESCE(excluded.{k}, {k})" for k in SNAPSHOT_FIELDS)
    db.execute(
        f"INSERT INTO social_snapshots (account_id, day, {', '.join(SNAPSHOT_FIELDS)}, source) "
        f"VALUES (?, ?, {', '.join('?' * len(SNAPSHOT_FIELDS))}, ?) "
        f"ON CONFLICT(account_id, day) DO UPDATE SET {sets}, source = excluded.source, "
        f"updated_at = datetime('now', 'localtime')",
        [account_id, day_s, *vals.values(), source],
    )


def delete_snapshot(snapshot_id: int) -> None:
    db.execute("DELETE FROM social_snapshots WHERE id = ?", (snapshot_id,))


def snapshots(account_ids: Iterable[int], start: date | None = None) -> dict[int, list[dict[str, Any]]]:
    ids = list(account_ids)
    out: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
    if not ids:
        return out
    sql = f"SELECT * FROM social_snapshots WHERE account_id IN ({', '.join('?' * len(ids))})"
    params: list[Any] = list(ids)
    if start:
        sql += " AND day >= ?"
        params.append(start.isoformat())
    for r in db.rows(sql + " ORDER BY day", params):
        out[r["account_id"]].append(r)
    return out


def latest_followers(account_id: int) -> int | None:
    r = db.row("SELECT followers FROM social_snapshots WHERE account_id = ? AND followers IS NOT NULL "
               "ORDER BY day DESC LIMIT 1", (account_id,))
    return r["followers"] if r else None


# ---------- posts ----------

def external_id_from_url(url: str) -> str | None:
    url = (url or "").strip()
    patterns = [
        r"instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/([\w-]+)",
        r"youtube\.com/(?:shorts|live)/([\w-]{11})",
        r"[?&]v=([\w-]{11})",
        r"youtu\.be/([\w-]{11})",
        r"tiktok\.com/@[\w.-]+/(?:video|photo)/(\d+)",
        r"(?:twitter|x)\.com/\w+/status/(\d+)",
        r"open\.spotify\.com/(?:intl-\w+/)?track/(\w+)",
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def normalize_url(url: str) -> str:
    url = (url or "").strip().lower()
    url = re.sub(r"^https?://(www\.|m\.)?", "", url)
    return url.split("?")[0].split("#")[0].rstrip("/")


def _post_values(post: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ("published_at", "kind", "caption", "url", "thumbnail"):
        if k in post:
            out[k] = post[k]
    for k in POST_METRICS:
        if k in post:
            out[k] = post[k]
    if out.get("kind") and out["kind"] not in FORMATS:
        out["kind"] = "video"
    return out


def upsert_post(account_id: int, post: dict[str, Any], source: str = "manuel", day: date | None = None) -> int:
    """Crée ou met à jour un post (clé : compte + id externe) et garde un relevé du jour de ses compteurs."""
    ext = str(post.get("external_id") or "").strip() or external_id_from_url(post.get("url", "")) \
        or f"m-{uuid.uuid4().hex[:12]}"
    vals = _post_values(post)
    kind_given = bool(vals.get("kind"))
    if not kind_given:
        vals["kind"] = "video"
    text_cols = ("published_at", "kind", "caption", "url", "thumbnail")
    sets = [f"{k} = CASE WHEN excluded.{k} IS NULL OR excluded.{k} = '' THEN {k} ELSE excluded.{k} END"
            for k in text_cols if k in vals and (k != "kind" or kind_given)]
    sets += [f"{k} = COALESCE(excluded.{k}, {k})" for k in POST_METRICS if k in vals]
    cols = ["account_id", "external_id", *vals.keys(), "source"]
    params = [account_id, ext, *[("" if v is None and k in ("caption", "url", "thumbnail") else v) for k, v in vals.items()], source]
    db.execute(
        f"INSERT INTO social_posts ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT(account_id, external_id) DO UPDATE SET {', '.join(sets + ['updated_at = datetime(\'now\', \'localtime\')'])}",
        params,
    )
    row = db.row("SELECT * FROM social_posts WHERE account_id = ? AND external_id = ?", (account_id, ext))
    if any(row.get(k) is not None for k in ("views", "likes", "comments")):
        db.execute(
            "INSERT INTO social_post_stats (post_id, day, views, likes, comments, shares, saves) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(post_id, day) DO UPDATE SET views = excluded.views, likes = excluded.likes, "
            "comments = excluded.comments, shares = excluded.shares, saves = excluded.saves",
            (row["id"], (day or date.today()).isoformat(), row["views"], row["likes"], row["comments"], row["shares"], row["saves"]),
        )
    return row["id"]


def get_post(post_id: int) -> dict[str, Any]:
    p = db.row("SELECT * FROM social_posts WHERE id = ?", (post_id,))
    if not p:
        raise NotFound("Post introuvable")
    p["history"] = db.rows("SELECT * FROM social_post_stats WHERE post_id = ? ORDER BY day", (post_id,))
    return p


def update_post(post_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_post(post_id)
    vals = _post_values(data)
    if vals:
        sets = ", ".join(f"{k} = ?" for k in vals)
        db.execute(f"UPDATE social_posts SET {sets}, updated_at = datetime('now', 'localtime') WHERE id = ?",
                   [*vals.values(), post_id])
    return get_post(post_id)


def delete_post(post_id: int) -> None:
    db.execute("DELETE FROM social_posts WHERE id = ?", (post_id,))


def posts(account_ids: Iterable[int], start: date | None = None, end: date | None = None) -> list[dict[str, Any]]:
    ids = list(account_ids)
    if not ids:
        return []
    sql = f"SELECT * FROM social_posts WHERE account_id IN ({', '.join('?' * len(ids))})"
    params: list[Any] = list(ids)
    if start:
        sql += " AND published_at >= ?"
        params.append(start.isoformat())
    if end:
        sql += " AND published_at < ?"
        params.append((end + timedelta(days=1)).isoformat())
    return db.rows(sql + " ORDER BY published_at DESC", params)


def find_post_by_url(url: str, account_id: int | None = None) -> dict[str, Any] | None:
    ext = external_id_from_url(url)
    norm = normalize_url(url)
    sql = "SELECT * FROM social_posts" + (" WHERE account_id = ?" if account_id else "")
    for p in db.rows(sql, (account_id,) if account_id else ()):
        if norm and normalize_url(p["url"]) == norm:
            return p
        if ext and (p["external_id"] == ext or (ext in (p["url"] or ""))):
            return p
    return None


# ---------- synchronisation ----------

def log_sync(account_id: int | None, ok: bool, message: str, trigger: str = "manuel") -> None:
    db.execute("INSERT INTO social_sync_log (account_id, ok, trigger, message) VALUES (?, ?, ?, ?)",
               (account_id, 1 if ok else 0, trigger, message[:500]))
    db.execute("DELETE FROM social_sync_log WHERE id NOT IN (SELECT id FROM social_sync_log ORDER BY id DESC LIMIT 200)")


def sync_log(limit: int = 20) -> list[dict[str, Any]]:
    return db.rows("SELECT l.*, a.handle, a.label, a.platform FROM social_sync_log l "
                   "LEFT JOIN social_accounts a ON a.id = l.account_id ORDER BY l.id DESC LIMIT ?", (limit,))


def can_sync(acc: dict[str, Any], s: dict[str, Any] | None = None) -> bool:
    conn = connectors.get(acc["platform"], s if s is not None else settings())
    return bool(conn.auto and acc.get("mode") != "manual" and conn.configured(acc) and not acc.get("archived"))


def sync_account(account_id: int, trigger: str = "manuel") -> dict[str, Any]:
    """Interroge l'API de la plateforme et enregistre le relevé du jour + les posts. Lève ConnectorError."""
    acc = account_raw(account_id)
    label = acc["label"] or "@" + acc["handle"]
    conn = connectors.get(acc["platform"], settings())
    try:
        if not conn.auto:
            raise ConnectorError("manual", f"{conn.label} n'a pas d'API ouverte : importe l'export CSV ou utilise la saisie rapide.")
        if acc["mode"] == "manual":
            raise ConnectorError("manual", "Ce compte est en mode import manuel (modifiable dans la fiche du compte).")
        snap = conn.fetch_snapshot(acc)
        if snap.get("external_id") and snap["external_id"] != acc["external_id"] and not acc["external_id"]:
            db.execute("UPDATE social_accounts SET external_id = ? WHERE id = ?", (snap["external_id"], account_id))
        items = conn.fetch_posts(acc)
    except ConnectorError as e:
        db.execute("UPDATE social_accounts SET last_error = ? WHERE id = ?",
                   ("" if e.code == "manual" else e.message, account_id))
        if e.code != "manual":
            log_sync(account_id, False, f"{label} : {e.message}", trigger)
        raise
    finally:
        conn.close()
    today = date.today()
    for p in items:
        upsert_post(account_id, p, source="api", day=today)
    recent = [p for p in items if (d := metrics.to_day(p.get("published_at"))) and d >= today - timedelta(days=30)]
    eng = metrics.engagement_rate(recent, followers=snap.get("followers"))
    upsert_snapshot(account_id, today, {**snap, "engagement": eng}, source="api")
    db.execute("UPDATE social_accounts SET last_sync_at = datetime('now', 'localtime'), last_error = '' WHERE id = ?",
               (account_id,))
    from . import planner  # import local : planner dépend de service
    linked = planner.relink_plans()
    msg = f"{label} : {metrics.fr_num(snap.get('followers'))} abonnés, {len(items)} posts lus"
    log_sync(account_id, True, msg, trigger)
    return {"ok": True, "account_id": account_id, "followers": snap.get("followers"), "posts": len(items),
            "linked": linked, "message": msg}


def sync_all(trigger: str = "manuel") -> list[dict[str, Any]]:
    s = settings()
    results = []
    for acc in db.rows("SELECT * FROM social_accounts WHERE archived = 0 AND is_demo = 0 ORDER BY id"):
        if not can_sync(acc, s):
            continue
        try:
            results.append(sync_account(acc["id"], trigger))
        except ConnectorError as e:
            results.append({"ok": False, "account_id": acc["id"], "message": e.message, "code": e.code})
        except Exception as e:  # une plateforme qui casse ne bloque pas les autres
            log.exception("Synchro du compte %s en échec", acc["id"])
            results.append({"ok": False, "account_id": acc["id"], "message": f"Erreur inattendue : {e}"})
    return results


def maybe_refresh_instagram_token(days_before: int = 10) -> bool:
    """Prolonge le token Instagram (IG…) quand il approche de l'expiration. Les tokens Facebook ne le permettent pas."""
    s = settings()
    token = s.get("instagram_token", "")
    exp = s.get("instagram_token_expires")
    if not token or not exp or not is_instagram_login_token(token):
        return False
    try:
        left = (datetime.fromisoformat(exp) - datetime.now()).days
    except ValueError:
        return False
    if left > days_before:
        return False
    conn = connectors.get("instagram", s)
    try:
        res = conn.refresh(token)
    except ConnectorError as e:
        log_sync(None, False, f"Prolongation du token Instagram : {e.message}", "auto")
        return False
    finally:
        conn.close()
    save_settings({"instagram_token": res["token"], "instagram_token_expires": res["expires_at"]})
    log_sync(None, True, "Token Instagram prolongé de 60 jours", "auto")
    return True
