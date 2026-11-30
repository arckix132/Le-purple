"""Données de démonstration : 90 jours réalistes pour voir le rendu tout de suite. Supprimables en un clic
(tout est marqué is_demo, les relevés et posts partent en cascade avec les comptes)."""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from typing import Any

from jos import db

from . import metrics as m

DAYS = 90

ACCOUNTS: list[dict[str, Any]] = [
    {
        "platform": "instagram", "handle": "lois.build", "label": "@lois.build", "client_of": "",
        "start": 2140, "conv": 0.0042, "base_growth": 3.0, "median": 2300, "per_week": 4,
        "formats": [("reel", 0.6, 1.0), ("carrousel", 0.3, 0.55), ("photo", 0.1, 0.35)],
        "best_days": {1: 1.45, 3: 1.3, 6: 0.7}, "times": [("12:30", 0.9), ("18:30", 1.25), ("21:00", 1.0)],
        "rates": {"likes": 0.055, "comments": 0.007, "shares": 0.012, "saves": 0.018},
        "captions": [
            "Ta bio a trois secondes pour dire ce que tu vends.",
            "J'ai audité le compte d'une boulangerie : trois changements, rien de plus.",
            "Avant / après d'une grille client : ce qu'on a changé et pourquoi.",
            "Tu postes tous les jours et personne ne t'écrit ? Regarde la fin de tes légendes.",
            "Ce que 249 € par mois couvrent vraiment dans mon accompagnement.",
            "Un commerce de quartier n'a pas besoin de 10 000 abonnés.",
            "5 légendes réécrites pour donner envie d'écrire en DM.",
            "J'utilise l'IA pour écrire mes légendes. Pas comme tu crois.",
            "Bilan du mois : clients signés, messages envoyés, ce qui n'a pas marché.",
            "Le Reel qui a ramené 4 clients à une fleuriste.",
            "Pourquoi tes stories à la une font fuir tes clients.",
            "Je montre l'outil que je me suis codé pour suivre mes clients.",
        ],
    },
    {
        "platform": "tiktok", "handle": "jedusor", "label": "Jédusor", "client_of": "",
        "start": 8350, "conv": 0.0035, "base_growth": 6.0, "median": 5200, "per_week": 5, "daily_views": True,
        "formats": [("video", 1.0, 1.0)],
        "best_days": {4: 1.5, 5: 1.35, 0: 0.75}, "times": [("17:00", 1.0), ("20:30", 1.35), ("23:15", 1.1)],
        "rates": {"likes": 0.085, "comments": 0.006, "shares": 0.009, "saves": 0.007},
        "captions": [
            "J'ai fait cette prod à 2 h du matin, je sais pas si je la garde",
            "Ce son n'a pas encore de nom. Aide-moi.",
            "Freestyle une prise, pas de montage",
            "Du sample au beat en 30 secondes",
            "Le couplet qui voulait pas sortir",
            "Teaser : refrain du prochain son",
            "Réaction à mon premier son de 2021",
            "Session studio de nuit, épisode 4",
            "Vous la voulez en entier ?",
            "Le beat que j'ai failli supprimer",
        ],
    },
    {
        "platform": "youtube", "handle": "jedusor", "label": "Jédusor (YouTube)", "client_of": "",
        "start": 1175, "conv": 0.006, "base_growth": 1.2, "median": 900, "per_week": 2, "total_views": 212000,
        "formats": [("short", 0.85, 1.0), ("video", 0.15, 2.2)],
        "best_days": {5: 1.3}, "times": [("18:00", 1.0), ("20:00", 1.15)],
        "rates": {"likes": 0.045, "comments": 0.004, "shares": 0.0, "saves": 0.0},
        "captions": [
            "Jédusor – freestyle studio #shorts",
            "Making-of d'une prod en 60 secondes #shorts",
            "Jédusor – Nuit blanche (clip officiel)",
            "Le refrain qui tourne en boucle #shorts",
            "Une prise, pas de montage #shorts",
            "Comment je construis un beat trap #shorts",
        ],
    },
    {
        "platform": "instagram", "handle": "maison.ocre", "label": "@maison.ocre", "client_of": "Maison Ocre",
        "start": 1235, "conv": 0.005, "base_growth": 1.0, "median": 1100, "per_week": 3,
        "formats": [("reel", 0.55, 1.0), ("carrousel", 0.35, 0.6), ("photo", 0.1, 0.4)],
        "best_days": {2: 1.35, 5: 1.25}, "times": [("11:30", 0.95), ("18:00", 1.2)],
        "rates": {"likes": 0.06, "comments": 0.009, "shares": 0.01, "saves": 0.022},
        "captions": [
            "Nouvelle collection de tasses émaillées, pièces uniques.",
            "Une matinée à l'atelier : du tour à l'émaillage.",
            "Comment entretenir ta céramique (et la garder 20 ans).",
            "Les coulisses d'une cuisson à 1 250 degrés.",
            "Atelier découverte samedi : il reste 3 places.",
            "Ce que tu ne vois pas derrière un bol à 38 €.",
            "Réassort des assiettes sable, enfin.",
            "On a raté cette fournée. On vous montre quand même.",
        ],
    },
]

PLANS = [
    # (décalage en jours, heure, compte (index), format, statut, sujet, hook)
    (-6, "18:30", 0, "reel", "publie", "Audit express d'une boulangerie", "J'ai audité le compte d'une boulangerie : trois changements, rien de plus."),
    (-3, "20:30", 1, "video", "publie", "Teaser refrain du prochain son", "Vous la voulez en entier ?"),
    (0, "18:30", 0, "carrousel", "programme", "5 légendes réécrites avant / après", "Tu postes tous les jours et personne ne t'écrit ?"),
    (0, "21:00", 1, "video", "monte", "Freestyle une prise au studio", "Freestyle une prise, pas de montage"),
    (1, "12:30", 3, "reel", "programme", "Maison Ocre : une matinée à l'atelier", "Ce que tu ne vois pas derrière un bol à 38 €."),
    (2, "18:30", 0, "reel", "monte", "Bilan du mois en chiffres", "Je lance une offre à 249 € par mois. Je montre les chiffres."),
    (3, "20:30", 1, "video", "a_tourner", "Making-of de la prod de 2 h du matin", "J'ai fait cette prod à 2 h du matin."),
    (5, "18:00", 2, "short", "a_tourner", "Short : du sample au beat", "Du sample au beat en 30 secondes"),
    (8, "18:30", 0, "reel", "idee", "Démo IA : vocal client vers 5 idées de posts", "J'utilise l'IA pour écrire mes légendes. Pas comme tu crois."),
    (11, "12:30", 3, "carrousel", "idee", "Guide d'entretien de la céramique", ""),
    (None, None, 0, "reel", "idee", "Montrer Jédusor OS en build in public", "Je me suis codé mon propre outil de stats."),
    (None, None, 1, "video", "idee", "Réaction à mes sons de 2021", "Réécouter mes premiers sons, ça pique."),
]


def has_demo() -> bool:
    return bool(db.row("SELECT 1 AS x FROM social_accounts WHERE is_demo = 1 LIMIT 1"))


def clear() -> int:
    with db.tx() as conn:
        conn.execute("DELETE FROM social_plans WHERE is_demo = 1")
        n = conn.execute("DELETE FROM social_accounts WHERE is_demo = 1").rowcount
    return n


def load(today: date | None = None, seed: int = 7) -> dict[str, int]:
    today = today or date.today()
    clear()
    rnd = random.Random(seed)
    start = today - timedelta(days=DAYS - 1)
    days = m.daterange(start, today)
    totals = {"accounts": 0, "snapshots": 0, "posts": 0, "plans": 0}
    account_ids: list[int] = []
    posts_by_account: dict[int, list[int]] = {}
    with db.tx() as conn:
        for spec in ACCOUNTS:
            cur = conn.execute(
                "INSERT INTO social_accounts (platform, handle, label, client_of, mode, is_demo, last_sync_at) "
                "VALUES (?, ?, ?, ?, 'manual', 1, ?)",
                (spec["platform"], spec["handle"], spec["label"], spec["client_of"],
                 datetime.now().isoformat(sep=" ", timespec="seconds")))
            acc_id = cur.lastrowid
            account_ids.append(acc_id)
            totals["accounts"] += 1
            posts, daily_new_views = _posts(spec, days, today, rnd)
            # back-catalogue : les anciens posts continuent de tourner un peu
            followers = spec["start"]
            total_views = spec.get("total_views")
            post_count = 40 + rnd.randint(0, 30)
            snap_rows = []
            for d in days:
                fresh = daily_new_views.get(d, 0)
                background = spec["median"] * (0.35 if spec.get("daily_views") else 0.25) * rnd.uniform(0.7, 1.3)
                views_today = int(fresh + background)
                growth = spec["base_growth"] + fresh * spec["conv"] + rnd.gauss(0, max(1.0, spec["base_growth"]))
                followers = max(0, followers + int(round(growth)))
                post_count += sum(1 for p in posts if p["day"] == d)
                if total_views is not None:
                    total_views += views_today
                snap_rows.append((acc_id, d.isoformat(), followers,
                                  total_views,
                                  views_today if spec.get("daily_views") else None,
                                  post_count, "demo"))
            conn.executemany("INSERT INTO social_snapshots (account_id, day, followers, total_views, views_day, "
                             "posts_count, source) VALUES (?, ?, ?, ?, ?, ?, ?)", snap_rows)
            totals["snapshots"] += len(snap_rows)
            ids = []
            for i, p in enumerate(posts):
                ext = f"demo-{spec['platform']}-{spec['handle']}-{i}"
                url = {
                    "instagram": f"https://www.instagram.com/{'reel' if p['kind'] == 'reel' else 'p'}/DEMO{acc_id}x{i}/",
                    "tiktok": f"https://www.tiktok.com/@{spec['handle']}/video/7{acc_id:03d}{i:06d}",
                    "youtube": f"https://www.youtube.com/{'shorts/' if p['kind'] == 'short' else 'watch?v='}dm{acc_id:02d}x{i:05d}",
                }.get(spec["platform"], "")
                cur = conn.execute(
                    "INSERT INTO social_posts (account_id, external_id, published_at, kind, caption, url, views, likes, "
                    "comments, shares, saves, reach, duration_s, avg_watch_s, retention_pct, source) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo')",
                    (acc_id, ext, p["published_at"], p["kind"], p["caption"], url, p["views"], p["likes"], p["comments"],
                     p["shares"], p["saves"], p["reach"], p["duration_s"], p["avg_watch_s"], p["retention_pct"]))
                ids.append(cur.lastrowid)
            posts_by_account[acc_id] = ids
            totals["posts"] += len(posts)
        for offset, time, acc_idx, fmt, status, title, hook in PLANS:
            acc_id = account_ids[acc_idx]
            day = (today + timedelta(days=offset)).isoformat() if offset is not None else None
            post_id = None
            if status == "publie" and posts_by_account[acc_id]:
                post_id = conn.execute("SELECT id FROM social_posts WHERE account_id = ? AND published_at < ? "
                                       "ORDER BY published_at DESC LIMIT 1",
                                       (acc_id, (today + timedelta(days=offset + 1)).isoformat())).fetchone()
                post_id = post_id[0] if post_id else None
            conn.execute("INSERT INTO social_plans (account_id, title, format, hook, status, plan_day, plan_time, "
                         "post_id, is_demo) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
                         (acc_id, title, fmt, hook, status, day, time, post_id))
            totals["plans"] += 1
    return totals


def _caption(captions: list[str], kind: str, n: int) -> str:
    """Les Shorts YouTube portent #shorts, les vidéos longues non."""
    pool = [c for c in captions if ("#shorts" in c) == (kind == "short")] if kind in ("short", "video") else captions
    pool = pool or captions
    return pool[n % len(pool)]


def _posts(spec: dict[str, Any], days: list[date], today: date, rnd: random.Random) -> tuple[list[dict], dict[date, float]]:
    posts: list[dict] = []
    daily: dict[date, float] = {}
    prob = spec["per_week"] / 7
    captions = spec["captions"]
    for d in days:
        if rnd.random() > prob * (1.25 if d.weekday() in spec["best_days"] else 0.9):
            continue
        r = rnd.random()
        acc = 0.0
        kind, kfactor = spec["formats"][0][0], spec["formats"][0][2]
        for k, share, factor in spec["formats"]:
            acc += share
            if r <= acc:
                kind, kfactor = k, factor
                break
        time, tfactor = rnd.choice(spec["times"])
        dfactor = spec["best_days"].get(d.weekday(), 1.0)
        viral = rnd.uniform(3.0, 6.0) if rnd.random() < 0.06 else 1.0
        age = (today - d).days
        maturity = min(1.0, 0.35 + age * 0.22)
        views = int(spec["median"] * kfactor * dfactor * tfactor * viral * maturity * rnd.lognormvariate(0, 0.35))
        rates = spec["rates"]
        save_boost = 2.2 if kind == "carrousel" else 1.0
        post = {
            "day": d, "published_at": f"{d.isoformat()}T{time}:00", "kind": kind,
            "caption": _caption(captions, kind, len(posts)),
            "views": views,
            "likes": int(views * rates["likes"] * rnd.uniform(0.7, 1.3)),
            "comments": int(views * rates["comments"] * rnd.uniform(0.5, 1.5)),
            "shares": int(views * rates["shares"] * rnd.uniform(0.5, 1.6) * (1.6 if viral > 1 else 1)) if rates["shares"] else None,
            "saves": int(views * rates["saves"] * save_boost * rnd.uniform(0.6, 1.4)) if rates["saves"] else None,
            "reach": int(views * rnd.uniform(0.62, 0.8)) if spec["platform"] == "instagram" else None,
            "duration_s": rnd.randint(14, 58) if kind in ("reel", "short", "video") and spec["platform"] != "youtube" or kind == "short"
            else (rnd.randint(150, 260) if kind == "video" else None),
            "avg_watch_s": None, "retention_pct": None,
        }
        if post["duration_s"]:
            ret = max(0.18, min(0.92, rnd.gauss(0.48, 0.12) * (1.15 if viral > 1 else 1)))
            post["avg_watch_s"] = round(post["duration_s"] * ret, 1)
            post["retention_pct"] = round(ret * 100, 1) if spec["platform"] == "tiktok" else None
        posts.append(post)
        for k, share in enumerate((0.55, 0.3, 0.15)):
            dd = d + timedelta(days=k)
            if dd <= today:
                daily[dd] = daily.get(dd, 0) + views * share
    return posts, daily
