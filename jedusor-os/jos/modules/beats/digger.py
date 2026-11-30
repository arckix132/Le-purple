"""Digger : la sélection de prods du jour.

Déroulé de `run()` :
  1. collecte : chaque source (recherche YouTube triée par date, ou derniers uploads d'une chaîne) ;
  2. filtres : durée, déjà vue / déjà dans la bibliothèque, mots exclus, lives ;
  3. pré-score sur les données « plates », puis métadonnées complètes (date, vues) pour les meilleurs ;
  4. score explicable (chaque point a une raison) + sélection gloutonne qui pénalise une chaîne déjà
     choisie (diversité) ;
  5. enregistrement de la sélection, téléchargement + analyse en file d'attente.

Les fonctions de notation sont pures (`score_candidate`, `pick`) et testées sans réseau.
"""
from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from jos import db

from . import keys, service, youtube

log = logging.getLogger("jos.beats")

DIVERSITY_PENALTY = 12        # points retirés par prod déjà retenue de la même chaîne (même jour)
RECENT_PENALTY = 4            # par apparition de la chaîne dans les sélections des 7 derniers jours
RECENT_PENALTY_CAP = 16


class DigError(Exception):
    pass


# --------------------------------------------------------------------------- utilitaires purs

def _fold(text: str) -> str:
    """Minuscules sans accents : « Mélancolique » == « melancolique »."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _contains_word(haystack: str, needle: str) -> bool:
    needle = _fold(needle).strip()
    if not needle:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", _fold(haystack)) is not None


def _fmt_int(n: float) -> str:
    if n >= 1e6:
        return f"{n / 1e6:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " M"
    if n >= 1e3:
        return f"{n / 1e3:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " k"
    return str(int(round(n)))


def _days_since(upload_date: str | None, today: date) -> int | None:
    if not upload_date:
        return None
    try:
        return max(0, (today - date.fromisoformat(upload_date[:10])).days)
    except ValueError:
        return None


@dataclass
class ScoreContext:
    today: date
    settings: dict[str, Any]
    favorite_channels: set[str] = field(default_factory=set)   # noms ou URLs de chaînes favorites (repliés)
    recent_channels: dict[str, int] = field(default_factory=dict)  # chaîne repliée -> nb d'apparitions sur 7 j

    @property
    def keywords(self) -> list[str]:
        return service.word_list(self.settings.get("bonus_keywords", ""))

    @property
    def target_keys(self) -> list[str]:
        return keys.normalize_camelot_list(self.settings.get("target_keys") or "")


def channel_key(c: dict[str, Any]) -> str:
    return _fold(c.get("channel") or c.get("channel_url") or "?")


def filter_reason(c: dict[str, Any], settings: dict[str, Any], seen: set[str]) -> str | None:
    """Pourquoi écarter un candidat (None = on le garde). Les clés servent aux statistiques."""
    if not c.get("video_id") or not c.get("url"):
        return "invalide"
    if c.get("live"):
        return "live"
    if c["video_id"] in seen:
        return "deja_vue"
    duration = c.get("duration")
    if duration is not None and not (settings["dig_min_duration"] <= duration <= settings["dig_max_duration"]):
        return "duree"
    title = c.get("title") or ""
    if any(_contains_word(title, w) for w in service.word_list(settings.get("exclude_words", ""))):
        return "mots_exclus"
    return None


def _target_bpm_reason(bpm: float | None, settings: dict[str, Any], measured: bool) -> dict[str, Any] | None:
    lo, hi = settings.get("target_bpm_min"), settings.get("target_bpm_max")
    if not bpm or (lo is None and hi is None):
        return None
    lo = lo if lo is not None else 0
    hi = hi if hi is not None else 999
    origin = "mesuré" if measured else "annoncé"
    # Un 140 colle aussi à une cible 65–75 en half-time (et inversement).
    for candidate, note in ((bpm, ""), (bpm / 2, " en half-time"), (bpm * 2, " en double-time")):
        if lo <= candidate <= hi:
            return {"kind": "bpm", "label": f"{round(bpm)} BPM {origin}{note}, dans ta cible", "points": 10}
    return {"kind": "bpm", "label": f"{round(bpm)} BPM {origin}, hors cible ({lo}–{hi})", "points": -5}


def _target_key_reason(key: tuple[int, str] | None, targets: list[str], measured: bool) -> dict[str, Any] | None:
    if not key or not targets:
        return None
    code = keys.camelot(*key)
    origin = "mesurée" if measured else "annoncée"
    name = f"{keys.name_en(*key)} ({code})"
    if code in targets:
        return {"kind": "key", "label": f"Tonalité {origin} {name} dans ta cible", "points": 8}
    if any(code in keys.compatible_camelot(t) for t in targets):
        return {"kind": "key", "label": f"Tonalité {origin} {name} compatible avec ta cible", "points": 4}
    return None


def score_candidate(c: dict[str, Any], ctx: ScoreContext) -> tuple[float, list[dict[str, Any]]]:
    """Score 0–100 + raisons [{kind, label, points}] (affichées telles quelles dans l'UI)."""
    reasons: list[dict[str, Any]] = []
    days = _days_since(c.get("upload_date"), ctx.today)

    # Fraîcheur : 30 points le jour même, demi-vie d'une semaine.
    if days is not None:
        pts = 30 * 0.5 ** (days / 7)
        label = "Publiée aujourd'hui" if days == 0 else f"Publiée il y a {days} j"
        reasons.append({"kind": "fresh", "label": label, "points": round(pts, 1)})

    # Popularité : vues par jour, échelle log (10 k vues/jour = 25 points).
    views = c.get("views")
    if views is not None:
        per_day = views / max(1, (days if days is not None else 7) + 1)
        pts = min(25.0, 6.25 * math.log10(1 + per_day))
        reasons.append({"kind": "views", "label": f"{_fmt_int(per_day)} vues/jour", "points": round(pts, 1)})

    # Mots-clés bonus (6 points chacun, 18 max).
    title = c.get("title") or ""
    hits = [w for w in ctx.keywords if _contains_word(title, w)]
    if hits:
        reasons.append({"kind": "keywords", "label": f"Mots-clés : {', '.join(hits)}", "points": min(18, 6 * len(hits))})

    # Chaîne favorite.
    ckey = channel_key(c)
    url_key = _fold(c.get("channel_url") or "")
    if c.get("favorite_source") or ckey in ctx.favorite_channels or (url_key and url_key in ctx.favorite_channels):
        reasons.append({"kind": "favorite", "label": "Chaîne favorite", "points": 15})

    # Cibles BPM / tonalité (annoncées dans le titre avant téléchargement, mesurées après).
    bpm = c.get("bpm") or keys.bpm_from_title(title)
    r = _target_bpm_reason(bpm, ctx.settings, measured=bool(c.get("bpm")))
    if r:
        reasons.append(r)
    key = (c["key_tonic"], c["key_mode"]) if c.get("key_tonic") is not None and c.get("key_mode") else keys.key_from_title(title)
    r = _target_key_reason(key, ctx.target_keys, measured=c.get("key_tonic") is not None)
    if r:
        reasons.append(r)

    # Chaîne déjà très présente ces derniers jours : on laisse de la place aux autres.
    recent = ctx.recent_channels.get(ckey, 0)
    if recent:
        pts = -min(RECENT_PENALTY_CAP, RECENT_PENALTY * recent)
        reasons.append({"kind": "recent", "label": f"Chaîne déjà proposée {recent} fois cette semaine", "points": pts})

    score = max(0.0, min(100.0, sum(r["points"] for r in reasons)))
    return round(score, 1), reasons


def pick(scored: list[dict[str, Any]], n: int, max_per_channel: int = 2,
         already: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Sélection gloutonne : à chaque tour, le meilleur score *ajusté* (pénalité de diversité).

    `already` = prods déjà retenues aujourd'hui par chaîne (quand on « creuse encore »)."""
    pool = list(scored)
    chosen: list[dict[str, Any]] = []
    per_channel: dict[str, int] = dict(already or {})
    while pool and len(chosen) < n:
        best, best_adj = None, -1e9
        for c in pool:
            count = per_channel.get(channel_key(c), 0)
            if count >= max_per_channel:
                continue
            adj = c["score"] - DIVERSITY_PENALTY * count
            if adj > best_adj:
                best, best_adj = c, adj
        if best is None:
            break
        pool.remove(best)
        count = per_channel.get(channel_key(best), 0)
        if count:
            best = {**best, "score": round(max(0.0, best_adj), 1),
                    "reasons": best["reasons"] + [{"kind": "diversity", "label": "Même chaîne qu'une prod déjà retenue",
                                                   "points": -DIVERSITY_PENALTY * count}]}
        per_channel[channel_key(best)] = count + 1
        chosen.append(best)
    return chosen


def summary(reasons: list[dict[str, Any]], limit: int = 3) -> str:
    """Les raisons positives les plus fortes, en une ligne."""
    pos = sorted((r for r in reasons if r["points"] > 0), key=lambda r: -r["points"])[:limit]
    return " · ".join(r["label"] for r in pos)


# --------------------------------------------------------------------------- sources

def list_sources() -> list[dict[str, Any]]:
    return db.rows("SELECT * FROM beats_sources ORDER BY kind DESC, created_at")


def add_source(kind: str, value: str, label: str = "", favorite: bool = False) -> dict[str, Any]:
    value = (value or "").strip()
    if kind not in ("query", "channel"):
        raise service.BeatsError("Type de source : recherche ou chaîne")
    if not value:
        raise service.BeatsError("Indique une recherche (ex : Ninho type beat) ou une chaîne")
    if kind == "channel":
        if not (value.startswith("@") or "youtube.com" in value or "youtu.be" in value):
            raise service.BeatsError("Chaîne : colle l'URL de la chaîne ou son @identifiant")
        value = youtube.channel_url(value)
        label = label or re.sub(r"^.*/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)/videos$", r"\1", value)
    if db.row("SELECT id FROM beats_sources WHERE kind = ? AND value = ?", (kind, value)):
        raise service.BeatsError("Cette source existe déjà")
    sid = db.execute("INSERT INTO beats_sources (kind, value, label, favorite) VALUES (?, ?, ?, ?)",
                     (kind, value, label.strip() or value, 1 if favorite else 0))
    return db.row("SELECT * FROM beats_sources WHERE id = ?", (sid,))  # type: ignore[return-value]


def update_source(source_id: int, changes: dict[str, Any]) -> dict[str, Any]:
    if not db.row("SELECT id FROM beats_sources WHERE id = ?", (source_id,)):
        raise LookupError("Source introuvable")
    for key in ("favorite", "enabled"):
        if key in changes and changes[key] is not None:
            db.execute(f"UPDATE beats_sources SET {key} = ? WHERE id = ?", (1 if changes[key] else 0, source_id))
    if changes.get("label"):
        db.execute("UPDATE beats_sources SET label = ? WHERE id = ?", (str(changes["label"]).strip(), source_id))
    return db.row("SELECT * FROM beats_sources WHERE id = ?", (source_id,))  # type: ignore[return-value]


def delete_source(source_id: int) -> None:
    db.execute("DELETE FROM beats_sources WHERE id = ?", (source_id,))


# --------------------------------------------------------------------------- sélections

def _item_out(item: dict[str, Any]) -> dict[str, Any]:
    item = dict(item)
    item["reasons"] = json.loads(item.get("reasons") or "[]")
    item["why"] = summary(item["reasons"])
    item["track"] = service.get_track(item["track_id"], with_peaks=False) if item.get("track_id") else None
    return item


def get_selection(day: str) -> dict[str, Any] | None:
    sel = db.row("SELECT * FROM beats_selections WHERE day = ?", (day,))
    if not sel:
        return None
    sel["stats"] = json.loads(sel.get("stats") or "{}")
    items = db.rows("SELECT * FROM beats_selection_items WHERE selection_id = ? ORDER BY rank", (sel["id"],))
    sel["items"] = [_item_out(i) for i in items]
    # Progression des téléchargements en cours, pour les cartes.
    jobs = {j["item_id"]: j for j in db.rows(
        "SELECT item_id, status, progress, message FROM beats_jobs WHERE item_id IN "
        "(SELECT id FROM beats_selection_items WHERE selection_id = ?) ORDER BY id", (sel["id"],))}
    for item in sel["items"]:
        item["job"] = jobs.get(item["id"])
    return sel


def history(limit: int = 60) -> list[dict[str, Any]]:
    return db.rows("""
        SELECT s.day, s.status, s.message, COUNT(i.id) AS count,
               SUM(i.decision = 'gardee') AS kept, SUM(i.decision = 'ecartee') AS dismissed
        FROM beats_selections s LEFT JOIN beats_selection_items i ON i.selection_id = s.id
        GROUP BY s.id ORDER BY s.day DESC LIMIT ?""", (limit,))


def set_decision(item_id: int, decision: str | None) -> dict[str, Any]:
    """Garder / écarter depuis la sélection (répercuté sur la prod si elle est téléchargée)."""
    if decision not in ("gardee", "ecartee", None, ""):
        raise service.BeatsError("Décision : gardee ou ecartee")
    item = db.row("SELECT * FROM beats_selection_items WHERE id = ?", (item_id,))
    if not item:
        raise LookupError("Élément de sélection introuvable")
    db.execute("UPDATE beats_selection_items SET decision = ? WHERE id = ?", (decision or None, item_id))
    if item["track_id"]:
        db.execute("UPDATE beats_tracks SET status = ?, updated_at = ? WHERE id = ?",
                   (decision or "a_ecouter", service.now_iso(), item["track_id"]))
    return _item_out(db.row("SELECT * FROM beats_selection_items WHERE id = ?", (item_id,)))  # type: ignore[arg-type]


def rescore_item(item_id: int) -> None:
    """Après analyse : remplace les raisons BPM/tonalité « annoncées » par les valeurs mesurées."""
    item = db.row("SELECT * FROM beats_selection_items WHERE id = ?", (item_id,))
    if not item or not item["track_id"]:
        return
    track = db.row("SELECT bpm, key_tonic, key_mode FROM beats_tracks WHERE id = ?", (item["track_id"],))
    if not track:
        return
    settings = service.get_settings()
    reasons = [r for r in json.loads(item["reasons"] or "[]") if r.get("kind") not in ("bpm", "key")]
    r = _target_bpm_reason(track["bpm"], settings, measured=True)
    if r:
        reasons.append(r)
    key = (track["key_tonic"], track["key_mode"]) if track["key_tonic"] is not None and track["key_mode"] else None
    r = _target_key_reason(key, keys.normalize_camelot_list(settings.get("target_keys") or ""), measured=True)
    if r:
        reasons.append(r)
    score = round(max(0.0, min(100.0, sum(x["points"] for x in reasons))), 1)
    db.execute("UPDATE beats_selection_items SET reasons = ?, score = ? WHERE id = ?",
               (json.dumps(reasons, ensure_ascii=False), score, item_id))


def _parse_time(text: str) -> tuple[int, int]:
    try:
        hh, mm = str(text).split(":")
        return int(hh), int(mm)
    except ValueError:
        return 8, 0


def _stale(timestamp: str | None, hours: float = 0, minutes: float = 0, now: datetime | None = None) -> bool:
    try:
        return (now or datetime.now()) - datetime.fromisoformat(str(timestamp)) > timedelta(hours=hours, minutes=minutes)
    except ValueError:
        return True


def is_due(now: datetime) -> bool:
    """Le planificateur doit-il lancer la sélection du jour ?"""
    settings = service.get_settings()
    if not settings["dig_enabled"]:
        return False
    if not db.row("SELECT id FROM beats_sources WHERE enabled = 1 LIMIT 1"):
        return False
    hh, mm = _parse_time(settings["dig_time"])
    if (now.hour, now.minute) < (hh, mm):
        return False
    sel = db.row("SELECT status, created_at, finished_at FROM beats_selections WHERE day = ?", (now.date().isoformat(),))
    if not sel:
        return True
    if sel["status"] == "running":  # restée « en cours » plus d'une heure = process tué
        return _stale(sel["created_at"], hours=1, now=now)
    if sel["status"] == "error":    # réseau coupé à 8 h ? on retente au passage suivant
        return _stale(sel["finished_at"], minutes=25, now=now)
    return False


def _context(today: date, settings: dict[str, Any]) -> ScoreContext:
    favorites: set[str] = set()
    for s in db.rows("SELECT * FROM beats_sources WHERE kind = 'channel' AND favorite = 1"):
        favorites.add(_fold(s["value"]))
        favorites.add(_fold(s["value"].rsplit("/videos", 1)[0]))
        favorites.add(_fold(s["label"]))
    # Les chaînes des prods favorites de la bibliothèque comptent aussi comme favorites.
    for t in db.rows("SELECT DISTINCT channel FROM beats_tracks WHERE favorite = 1 AND channel IS NOT NULL"):
        favorites.add(_fold(t["channel"]))
    since = (today - timedelta(days=7)).isoformat()
    recent: dict[str, int] = {}
    for r in db.rows("""SELECT i.channel FROM beats_selection_items i JOIN beats_selections s ON s.id = i.selection_id
                        WHERE s.day >= ? AND s.day < ?""", (since, today.isoformat())):
        k = _fold(r["channel"] or "?")
        recent[k] = recent.get(k, 0) + 1
    return ScoreContext(today=today, settings=settings, favorite_channels=favorites, recent_channels=recent)


def collect(sources: list[dict[str, Any]], per_source: int) -> tuple[list[dict[str, Any]], list[str]]:
    """Interroge chaque source ; une source en échec n'empêche pas les autres."""
    found: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for src in sources:
        try:
            if src["kind"] == "query":
                entries = youtube.search(src["value"], per_source, by_date=True)
            else:
                entries = youtube.channel_uploads(src["value"], per_source)
        except youtube.YouTubeError as exc:
            errors.append(f"{src['label'] or src['value']} : {exc}")
            continue
        db.execute("UPDATE beats_sources SET last_run_at = ?, last_count = ? WHERE id = ?",
                   (service.now_iso(), len(entries), src["id"]))
        for e in entries:
            vid = e.get("video_id")
            if not vid or vid in found:
                continue
            e["source"] = src["label"] or src["value"]
            e["favorite_source"] = bool(src["kind"] == "channel" and src["favorite"])
            found[vid] = e
    return list(found.values()), errors


def run(force: bool = False, today: date | None = None, enqueue: bool = True) -> dict[str, Any]:
    """Construit (ou complète, si `force`) la sélection du jour. Renvoie la sélection."""
    from . import worker

    today = today or date.today()
    day = today.isoformat()
    settings = service.get_settings()
    sources = db.rows("SELECT * FROM beats_sources WHERE enabled = 1 ORDER BY id")
    if not sources:
        raise DigError("Aucune source active : ajoute une recherche (ex : « Ninho type beat ») ou une chaîne")

    # Verrou : une seule exécution par jour (l'app et le LaunchAgent peuvent se croiser).
    existing = db.row("SELECT * FROM beats_selections WHERE day = ?", (day,))
    if existing is None:
        try:
            db.execute("INSERT INTO beats_selections (day, status) VALUES (?, 'running')", (day,))
        except sqlite3.IntegrityError:  # un autre process vient de la créer
            return get_selection(day)  # type: ignore[return-value]
    else:
        if existing["status"] == "running" and not _stale(existing["created_at"], hours=1):
            return get_selection(day)  # type: ignore[return-value]  # déjà en cours ailleurs
        if existing["status"] == "done" and not force:
            return get_selection(day)  # type: ignore[return-value]
        db.execute("UPDATE beats_selections SET status = 'running', created_at = ? WHERE day = ?",
                   (service.now_iso(), day))
    sel_id = db.row("SELECT id FROM beats_selections WHERE day = ?", (day,))["id"]  # type: ignore[index]

    try:
        candidates, errors = collect(sources, settings["dig_per_source"])
        seen = {r["video_id"] for r in db.rows("SELECT video_id FROM beats_seen")}
        seen |= {r["video_id"] for r in db.rows("SELECT video_id FROM beats_tracks WHERE video_id IS NOT NULL")}
        stats: dict[str, Any] = {"candidats": len(candidates), "filtres": {}, "sources": len(sources), "erreurs": errors}
        kept = []
        for c in candidates:
            reason = filter_reason(c, settings, seen)
            if reason:
                stats["filtres"][reason] = stats["filtres"].get(reason, 0) + 1
            else:
                kept.append(c)

        ctx = _context(today, settings)
        n = settings["dig_count"]
        # Pré-score sur les données plates (pas de date) pour limiter les requêtes détaillées.
        for c in kept:
            c["score"], c["reasons"] = score_candidate(c, ctx)
        kept.sort(key=lambda c: -c["score"])
        detailed = []
        for c in kept[: n * 3]:
            if not c.get("upload_date") or c.get("views") is None or c.get("duration") is None:
                try:
                    full = youtube.video_info(c["url"])
                    c.update({k: v for k, v in full.items() if v not in (None, "")})
                except youtube.YouTubeError as exc:
                    log.info("Détails indisponibles pour %s : %s", c["url"], exc)
                    continue
                if filter_reason(c, settings, seen):  # la durée exacte peut l'exclure
                    stats["filtres"]["duree"] = stats["filtres"].get("duree", 0) + 1
                    continue
            c["score"], c["reasons"] = score_candidate(c, ctx)
            detailed.append(c)
        detailed.sort(key=lambda c: -c["score"])
        already: dict[str, int] = {}
        for r in db.rows("SELECT channel FROM beats_selection_items WHERE selection_id = ?", (sel_id,)):
            k = channel_key(r)
            already[k] = already.get(k, 0) + 1
        chosen = pick(detailed, n, settings["dig_max_per_channel"], already)
        stats["retenues"] = len(chosen)

        start_rank = (db.row("SELECT COALESCE(MAX(rank), 0) AS r FROM beats_selection_items WHERE selection_id = ?",
                             (sel_id,)) or {"r": 0})["r"]
        for i, c in enumerate(chosen, start=1):
            item_id = db.execute(
                """INSERT INTO beats_selection_items (selection_id, rank, video_id, title, channel, channel_url, url,
                   thumbnail, duration, views, upload_date, source, score, reasons)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (sel_id, start_rank + i, c["video_id"], c["title"], c.get("channel"), c.get("channel_url"), c["url"],
                 c.get("thumbnail"), c.get("duration"), c.get("views"), c.get("upload_date"), c.get("source"),
                 c["score"], json.dumps(c["reasons"], ensure_ascii=False)))
            db.execute("INSERT OR IGNORE INTO beats_seen (video_id) VALUES (?)", (c["video_id"],))
            if enqueue:
                worker.enqueue_download(c["url"], title=c["title"], item_id=item_id, origin="digger")

        if not chosen and errors and not candidates:
            message = "Aucune source n'a répondu : " + " ; ".join(errors)
            status = "error"
        elif not chosen:
            message = "Aucune nouvelle prod ne passe les filtres aujourd'hui"
            status = "done"
        else:
            message = f"{len(chosen)} prods retenues sur {len(candidates)} candidates"
            status = "done"
        db.execute("UPDATE beats_selections SET status = ?, message = ?, stats = ?, finished_at = ? WHERE id = ?",
                   (status, message, json.dumps(stats, ensure_ascii=False), service.now_iso(), sel_id))
    except Exception as exc:
        log.exception("Digger en échec")
        db.execute("UPDATE beats_selections SET status = 'error', message = ?, finished_at = ? WHERE id = ?",
                   (str(exc), service.now_iso(), sel_id))
        raise
    return get_selection(day)  # type: ignore[return-value]
