"""Planificateur de contenu (posts prévus) et banque d'idées / hooks."""
from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Any

from jos import db

from . import service
from .constants import FORMATS, IDEA_KINDS, PILLARS, STATUS_LABELS

PLAN_FIELDS = ("account_id", "title", "format", "hook", "caption", "hashtags", "pillar", "status", "plan_day",
               "plan_time", "post_url", "idea_id", "notes")
IDEA_FIELDS = ("kind", "text", "pillar", "target", "notes", "favorite")

# Banque de départ : sujets et accroches concrets, ton direct, pas de promesse miracle.
SEED_IDEAS: list[tuple[str, str, str, str]] = [
    # (kind, pillar, target, text)
    ("hook", "Audit Instagram", "lois.build",
     "J'ai audité 30 comptes de commerçants ce mois-ci. Le problème n'était presque jamais le contenu."),
    ("hook", "Audit Instagram", "lois.build",
     "Ta bio a trois secondes pour dire ce que tu vends. La tienne dit quoi ?"),
    ("idee", "Audit Instagram", "lois.build",
     "Audit en direct du compte d'un abonné : bio, 9 derniers posts, stories à la une. 60 secondes, trois corrections concrètes."),
    ("idee", "Audit Instagram", "lois.build",
     "Avant / après d'une grille client Vitrine Insta Premium : ce qu'on a changé, pourquoi, et les chiffres 30 jours plus tard."),
    ("hook", "Contenu qui vend", "lois.build",
     "Personne n'achète un produit qu'il n'a pas vu en vrai. Sur Insta, c'est la vidéo qui fait ce travail."),
    ("hook", "Contenu qui vend", "lois.build",
     "Tu postes tous les jours et personne ne t'écrit ? Il manque sûrement une phrase à la fin de tes posts."),
    ("idee", "Contenu qui vend", "lois.build",
     "Carrousel : 5 légendes de commerçants réécrites pour donner envie d'écrire en DM, version avant / après."),
    ("idee", "Contenu qui vend", "lois.build",
     "Reel « une matinée dans la boutique » tourné chez un client : montrer les gestes et les produits, pas le discours."),
    ("hook", "Acquisition", "lois.build",
     "Ce ne sont pas tes abonnés qui paient, ce sont les gens qui t'écrivent. Voilà comment en avoir plus."),
    ("hook", "Acquisition", "lois.build",
     "Un commerce de quartier n'a pas besoin de 10 000 abonnés. Il a besoin des 500 bonnes personnes à 3 km."),
    ("idee", "Acquisition", "lois.build",
     "Expliquer le chemin abonné → message → rendez-vous, avec les réponses types que j'utilise vraiment."),
    ("hook", "Build in public", "lois.build",
     "Je lance une offre à 249 € par mois. Je vais montrer les chiffres, même quand ils sont mauvais."),
    ("idee", "Build in public", "lois.build",
     "Bilan du mois en chiffres : clients signés, messages envoyés, taux de réponse, et ce qui n'a pas marché."),
    ("idee", "Build in public", "lois.build",
     "Montrer l'outil que je me suis codé pour suivre les stats de mes clients : écran partagé, pas de blabla."),
    ("hook", "IA appliquée au business", "lois.build",
     "J'utilise l'IA pour écrire mes légendes. Pas comme tu crois."),
    ("idee", "IA appliquée au business", "lois.build",
     "Démo : transformer un vocal de 2 minutes d'un client en 5 idées de posts, sans perdre sa façon de parler."),
    ("idee", "IA appliquée au business", "lois.build",
     "Trois tâches qu'un commerçant peut confier à l'IA dès ce soir (réponses aux avis, fiches produits, planning), et une à ne jamais lui confier."),
    ("hook", "Musique / Jédusor", "musique",
     "J'ai fait cette prod à 2 h du matin. Je sais pas encore si je la garde."),
    ("hook", "Musique / Jédusor", "musique",
     "Ce son n'a pas encore de nom. Aide-moi à lui en trouver un."),
    ("idee", "Musique / Jédusor", "musique",
     "Teasing : 15 secondes du refrain qui tournent sur l'écran du studio, sans le titre. Demander en commentaire si je la sors."),
    ("idee", "Musique / Jédusor", "musique",
     "Making-of d'une prod : du sample au beat final en 30 secondes accélérées, le son qui monte à la fin."),
    ("idee", "Musique / Jédusor", "musique",
     "Freestyle en une prise, caméra fixe, lumière du studio. Pas de montage, le texte en sous-titres."),
    ("idee", "Musique / Jédusor", "musique",
     "Session studio en coulisses : le moment où le couplet ne marche pas, et comment je le débloque."),
    ("idee", "Musique / Jédusor", "musique",
     "Réécouter mes premiers sons de 2021 : ce que j'ai appris depuis, extraits à l'appui."),
]


class NotFound(Exception):
    pass


# ---------- idées ----------

def seed_ideas() -> int:
    """Pré-remplit la banque une seule fois (si Loïs vide la banque, elle reste vide)."""
    if service.meta_get("ideas_seeded"):
        return 0
    with db.tx() as conn:
        conn.executemany("INSERT INTO social_ideas (kind, pillar, target, text) VALUES (?, ?, ?, ?)", SEED_IDEAS)
        conn.execute("INSERT INTO social_meta(key, value) VALUES ('ideas_seeded', '1') "
                     "ON CONFLICT(key) DO UPDATE SET value = '1'")
    return len(SEED_IDEAS)


def list_ideas(pillar: str = "", kind: str = "", q: str = "") -> list[dict[str, Any]]:
    sql, params = "SELECT * FROM social_ideas WHERE 1 = 1", []
    if pillar:
        sql += " AND pillar = ?"
        params.append(pillar)
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    if q:
        sql += " AND (text LIKE ? OR notes LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    return db.rows(sql + " ORDER BY favorite DESC, used, id DESC", params)


def get_idea(idea_id: int) -> dict[str, Any]:
    r = db.row("SELECT * FROM social_ideas WHERE id = ?", (idea_id,))
    if not r:
        raise NotFound("Idée introuvable")
    return r


def _clean_idea(data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data[k] for k in IDEA_FIELDS if k in data and data[k] is not None}
    if "kind" in out and out["kind"] not in IDEA_KINDS:
        out["kind"] = "idee"
    if "text" in out:
        out["text"] = str(out["text"]).strip()
        if not out["text"]:
            raise ValueError("Le texte de l'idée est vide")
    if "favorite" in out:
        out["favorite"] = 1 if out["favorite"] else 0
    return out


def create_idea(data: dict[str, Any]) -> dict[str, Any]:
    clean = _clean_idea(data)
    if not clean.get("text"):
        raise ValueError("Le texte de l'idée est vide")
    new_id = db.execute(f"INSERT INTO social_ideas ({', '.join(clean)}) VALUES ({', '.join('?' * len(clean))})",
                        clean.values())
    return get_idea(new_id)


def update_idea(idea_id: int, data: dict[str, Any]) -> dict[str, Any]:
    get_idea(idea_id)
    clean = _clean_idea(data)
    if clean:
        db.execute(f"UPDATE social_ideas SET {', '.join(f'{k} = ?' for k in clean)} WHERE id = ?",
                   [*clean.values(), idea_id])
    return get_idea(idea_id)


def delete_idea(idea_id: int) -> None:
    db.execute("DELETE FROM social_ideas WHERE id = ?", (idea_id,))


def idea_of_day(today: date | None = None) -> dict[str, Any] | None:
    """Idée tirée au sort de façon stable pour la journée, parmi les moins utilisées."""
    today = today or date.today()
    ideas = db.rows("SELECT * FROM social_ideas WHERE used = (SELECT MIN(used) FROM social_ideas) ORDER BY id")
    if not ideas:
        return None
    h = int(hashlib.sha1(today.isoformat().encode()).hexdigest(), 16)
    return ideas[h % len(ideas)]


def plan_from_idea(idea_id: int, data: dict[str, Any]) -> dict[str, Any]:
    idea = get_idea(idea_id)
    payload = {
        "title": data.get("title") or (idea["text"][:90] if idea["kind"] == "idee" else ""),
        "hook": idea["text"] if idea["kind"] == "hook" else data.get("hook", ""),
        "pillar": idea["pillar"],
        "idea_id": idea_id,
        "status": "idee",
        **{k: v for k, v in data.items() if k in ("account_id", "plan_day", "plan_time", "format") and v},
    }
    if not payload["title"]:
        payload["title"] = idea["text"][:90]
    plan = create_plan(payload)
    db.execute("UPDATE social_ideas SET used = used + 1 WHERE id = ?", (idea_id,))
    return plan


# ---------- planning ----------

def _clean_plan(data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data[k] for k in PLAN_FIELDS if k in data}
    if "status" in out and out["status"] not in STATUS_LABELS:
        raise ValueError("Statut inconnu")
    if "format" in out and out["format"] not in FORMATS:
        out["format"] = "reel"
    if "plan_day" in out:
        if out["plan_day"]:
            try:
                out["plan_day"] = date.fromisoformat(str(out["plan_day"])[:10]).isoformat()
            except ValueError as e:
                raise ValueError("Date invalide") from e
        else:
            out["plan_day"] = None
    if "plan_time" in out:
        t = (out["plan_time"] or "").strip()
        if t and not re.fullmatch(r"\d{1,2}:\d{2}", t):
            raise ValueError("Heure invalide (format HH:MM)")
        out["plan_time"] = t.zfill(5) if t else None
    if "account_id" in out:
        out["account_id"] = int(out["account_id"]) if out["account_id"] else None
    if "idea_id" in out:
        out["idea_id"] = int(out["idea_id"]) if out["idea_id"] else None
    for k in ("title", "hook", "caption", "hashtags", "pillar", "post_url", "notes"):
        if k in out:
            out[k] = (out[k] or "").strip()
    return out


def _decorate(p: dict[str, Any]) -> dict[str, Any]:
    p["status_label"] = STATUS_LABELS.get(p["status"], p["status"])
    p["format_label"] = FORMATS.get(p["format"], p["format"])
    return p


PLAN_SELECT = ("SELECT pl.*, a.handle, a.label AS account_label, a.platform, a.color AS account_color, "
               "po.views AS post_views, po.likes AS post_likes, po.comments AS post_comments, po.shares AS post_shares, "
               "po.saves AS post_saves, po.url AS linked_url "
               "FROM social_plans pl LEFT JOIN social_accounts a ON a.id = pl.account_id "
               "LEFT JOIN social_posts po ON po.id = pl.post_id")


def get_plan(plan_id: int) -> dict[str, Any]:
    r = db.row(PLAN_SELECT + " WHERE pl.id = ?", (plan_id,))
    if not r:
        raise NotFound("Post prévu introuvable")
    return _decorate(r)


def list_plans(start: str | None = None, end: str | None = None, unscheduled: bool = False,
               account_id: int | None = None) -> list[dict[str, Any]]:
    where, params = [], []
    if unscheduled:
        where.append("pl.plan_day IS NULL")
    else:
        if start:
            where.append("pl.plan_day >= ?")
            params.append(start)
        if end:
            where.append("pl.plan_day <= ?")
            params.append(end)
    if account_id:
        where.append("pl.account_id = ?")
        params.append(account_id)
    sql = PLAN_SELECT + (" WHERE " + " AND ".join(where) if where else "") + \
        " ORDER BY pl.plan_day, COALESCE(pl.plan_time, '99:99'), pl.id"
    return [_decorate(r) for r in db.rows(sql, params)]


def create_plan(data: dict[str, Any], is_demo: bool = False) -> dict[str, Any]:
    clean = _clean_plan(data)
    if not (clean.get("title") or clean.get("hook")):
        raise ValueError("Donne au moins un sujet ou un hook")
    clean.setdefault("status", "idee")
    clean["is_demo"] = 1 if is_demo else 0
    new_id = db.execute(f"INSERT INTO social_plans ({', '.join(clean)}) VALUES ({', '.join('?' * len(clean))})",
                        clean.values())
    if clean.get("post_url"):
        link_plan(new_id, clean["post_url"])
    return get_plan(new_id)


def update_plan(plan_id: int, data: dict[str, Any]) -> dict[str, Any]:
    before = get_plan(plan_id)
    clean = _clean_plan(data)
    if clean:
        db.execute(f"UPDATE social_plans SET {', '.join(f'{k} = ?' for k in clean)}, "
                   f"updated_at = datetime('now', 'localtime') WHERE id = ?", [*clean.values(), plan_id])
    if "post_url" in clean and clean["post_url"] != before["post_url"]:
        if clean["post_url"]:
            return link_plan(plan_id, clean["post_url"])
        db.execute("UPDATE social_plans SET post_id = NULL WHERE id = ?", (plan_id,))
    return get_plan(plan_id)


def delete_plan(plan_id: int) -> None:
    db.execute("DELETE FROM social_plans WHERE id = ?", (plan_id,))


def link_plan(plan_id: int, url: str) -> dict[str, Any]:
    """Rattache un post prévu à sa publication : on cherche le post (URL ou ID) dans les stats.
    S'il n'est pas encore remonté, l'URL est gardée et le lien se fera à la prochaine actualisation."""
    plan = get_plan(plan_id)
    url = (url or "").strip()
    post = service.find_post_by_url(url, plan["account_id"]) or service.find_post_by_url(url)
    db.execute("UPDATE social_plans SET post_url = ?, post_id = ?, status = 'publie', "
               "updated_at = datetime('now', 'localtime') WHERE id = ?",
               (url, post["id"] if post else None, plan_id))
    if post and not plan["account_id"]:
        db.execute("UPDATE social_plans SET account_id = ? WHERE id = ?", (post["account_id"], plan_id))
    return get_plan(plan_id)


def relink_plans() -> int:
    """Après une actualisation ou un import : rattache les posts prévus qui ont une URL mais pas encore de stats."""
    count = 0
    for p in db.rows("SELECT id, account_id, post_url FROM social_plans WHERE post_url != '' AND post_id IS NULL"):
        post = service.find_post_by_url(p["post_url"], p["account_id"]) or service.find_post_by_url(p["post_url"])
        if post:
            db.execute("UPDATE social_plans SET post_id = ? WHERE id = ?", (post["id"], p["id"]))
            count += 1
    return count


def today_plans(today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    return [p for p in list_plans(today.isoformat(), today.isoformat()) if p["status"] != "publie"]


def pillars() -> list[str]:
    extra = [r["pillar"] for r in db.rows("SELECT DISTINCT pillar FROM social_ideas WHERE pillar != ''")
             if r["pillar"] not in PILLARS]
    return PILLARS + sorted(extra)
