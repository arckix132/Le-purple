"""Insights automatiques : règles déterministes sur l'historique (pas d'IA).

Chaque insight est un dict {key, tone, title, text, url?} affiché comme une phrase factuelle courte.
La performance d'un post est comparée à la médiane de SON compte (indice), pour pouvoir mélanger
des comptes de tailles très différentes.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

from . import metrics as m
from .constants import FORMATS

DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
SLOTS = [(6, 10, "entre 6 h et 10 h"), (10, 13, "entre 10 h et 13 h"), (13, 17, "entre 13 h et 17 h"),
         (17, 20, "entre 17 h et 20 h"), (20, 23, "entre 20 h et 23 h")]
NIGHT = "la nuit (23 h – 6 h)"
MIN_POSTS = 6           # en dessous, pas de tendance de jour/heure/format
MIN_GROUP = 2           # posts minimum dans un groupe (jour, créneau) pour qu'il compte
MIN_FORMAT = 3
OUTPERFORM = 2.0        # un post « sur-performe » au-delà de 2× la médiane de son compte
MIN_LIFT = 1.15         # un jour / créneau n'est signalé que s'il fait au moins +15 % sur la médiane


def _slot(hour: int) -> str:
    for a, b, label in SLOTS:
        if a <= hour < b:
            return label
    return NIGHT


def _excerpt(text: str, n: int = 48) -> str:
    text = " ".join((text or "").split())
    if not text:
        return "Post sans légende"
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def with_index(posts: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Ajoute `perf` (vues ou interactions) et `index` (perf / médiane du compte) à chaque post."""
    rows = [dict(p, perf=m.performance(p)) for p in posts]
    by_account: dict[Any, list[int]] = defaultdict(list)
    for p in rows:
        if p["perf"] > 0:
            by_account[p.get("account_id")].append(p["perf"])
    medians = {k: m.median(v) for k, v in by_account.items()}
    for p in rows:
        med = medians.get(p.get("account_id"))
        p["index"] = (p["perf"] / med) if med else None
        p["account_median"] = med
    return rows


def _best_group(rows: list[dict], keyf, min_n: int) -> tuple[Any, float, int, dict] | None:
    groups: dict[Any, list[float]] = defaultdict(list)
    for p in rows:
        k = keyf(p)
        if k is not None and p["index"] is not None:
            groups[k].append(p["index"])
    scored = {k: (m.median(v), len(v)) for k, v in groups.items() if len(v) >= min_n}
    if len(scored) < 2:
        return None
    best = max(scored, key=lambda k: (scored[k][0], scored[k][1]))
    others = [i for k, v in groups.items() if k != best for i in v]
    lift = (scored[best][0] / m.median(others)) if others and m.median(others) else 0.0
    return best, lift, scored[best][1], scored


def best_day(rows: list[dict]) -> dict | None:
    found = _best_group(rows, lambda p: m.to_day(p.get("published_at")).weekday() if m.to_day(p.get("published_at")) else None, MIN_GROUP)
    if not found or found[1] < MIN_LIFT:
        return None
    day, med, n, scored = found
    worst = min(scored, key=lambda k: scored[k][0])
    return {"key": "best_day", "tone": "good", "title": "Meilleur jour", "value": f"le {DAYS[day]}",
            "text": f"Le {DAYS[day]} : les posts publiés ce jour-là font {m.fr_ratio(med)} les vues des autres jours "
                    f"({n} posts, comparés à la médiane de leur compte). Le {DAYS[worst]} est le moins porteur."}


def best_slot(rows: list[dict]) -> dict | None:
    timed = [p for p in rows if m.has_time(p.get("published_at"))]
    if len(timed) < MIN_POSTS:
        return None
    found = _best_group(timed, lambda p: _slot(m.to_datetime(p["published_at"]).hour), MIN_GROUP)
    if not found or found[1] < MIN_LIFT:
        return None
    slot, med, n, _ = found
    return {"key": "best_slot", "tone": "good", "title": "Meilleure heure", "value": slot,
            "text": f"Publier {slot} : {m.fr_ratio(med)} les vues des autres créneaux ({n} posts)."}


def best_format(rows: list[dict]) -> dict | None:
    found = _best_group(rows, lambda p: p.get("kind") or None, MIN_FORMAT)
    if not found:
        return None
    kind, _, n, scored = found
    med = scored[kind][0]
    worst = min(scored, key=lambda k: scored[k][0])
    label = FORMATS.get(kind, kind)
    text = f"{label} : {m.fr_ratio(med)} la médiane ({n} posts)."
    if worst != kind:
        text += f" {FORMATS.get(worst, worst)} : {m.fr_ratio(scored[worst][0])} ({scored[worst][1]} posts)."
    return {"key": "best_format", "tone": "good" if med >= 1.1 else "info", "title": "Format qui marche le mieux",
            "value": label, "text": text}


def outperformers(rows: list[dict], limit: int = 3) -> list[dict]:
    counts: dict[Any, int] = defaultdict(int)
    for p in rows:
        if p["index"] is not None:
            counts[p.get("account_id")] += 1
    top = sorted((p for p in rows if p["index"] and p["index"] > OUTPERFORM and counts[p.get("account_id")] >= 5),
                 key=lambda p: p["index"], reverse=True)[:limit]
    out = []
    for p in top:
        what = "vues" if (p.get("views") or 0) > 0 else "interactions"
        out.append({"key": "outperformer", "tone": "good", "title": "Post qui sur-performe", "url": p.get("url") or None,
                    "post_id": p.get("id"),
                    "text": f"« {_excerpt(p.get('caption', ''))} » ({FORMATS.get(p.get('kind'), p.get('kind') or 'post')}, "
                            f"{m.to_day(p.get('published_at')).strftime('%d/%m') if m.to_day(p.get('published_at')) else '—'}) : "
                            f"{m.fr_compact(p['perf'])} {what}, soit {m.fr_ratio(p['index'])} la médiane du compte."})
    return out


def regularity(posts: list[Mapping[str, Any]], account_label: str, today: date, window: int = 30) -> list[dict]:
    start = today - timedelta(days=window - 1)
    days = [d for p in posts if (d := m.to_day(p.get("published_at")))]
    recent = [d for d in days if start <= d <= today]
    out: list[dict] = []
    if not days:
        return out
    per_week = len(recent) / (window / 7)
    gap, g0, g1 = m.longest_gap(recent, start, today)
    last = max(days)
    since = (today - last).days
    tone = "warn" if since >= 4 or gap >= 7 else "info"
    text = f"{account_label} : {len(recent)} posts en {window} jours ({m.fr_num(per_week, 1)} par semaine)"
    if gap >= 3 and g0 and g1:
        text += f", plus longue pause {gap} jours (du {g0.strftime('%d/%m')} au {g1.strftime('%d/%m')})"
    text += "." if since < 2 else f". Dernier post il y a {since} jours."
    out.append({"key": "regularity", "tone": tone, "title": "Régularité", "text": text})
    return out


def weekly_growth(points: Mapping[date, int], account_label: str, today: date) -> dict | None:
    now = m.value_on(points, today)
    w1 = m.value_on(points, today - timedelta(days=7))
    w2 = m.value_on(points, today - timedelta(days=14))
    if now is None or w1 is None:
        return None
    this_week = now - w1
    text = f"{account_label} : {m.fr_signed(this_week)} abonnés sur 7 jours ({m.fr_pct(m.pct_change(w1, now), signed=True)})"
    tone = "good" if this_week > 0 else "warn" if this_week < 0 else "info"
    if w2 is not None:
        prev = w1 - w2
        text += f", contre {m.fr_signed(prev)} la semaine d'avant."
        if this_week < prev:
            tone = "warn" if this_week <= 0 or prev > 0 and this_week < prev * 0.7 else "info"
    else:
        text += "."
    return {"key": "growth", "tone": tone, "title": "Croissance hebdo", "text": text}


def build(posts: list[Mapping[str, Any]], accounts: list[Mapping[str, Any]],
          followers: Mapping[int, Mapping[date, int]], today: date) -> list[dict]:
    """Assemble tous les insights pour un ensemble de comptes et leurs posts (déjà filtrés sur la fenêtre)."""
    rows = with_index(posts)
    out: list[dict] = []
    for acc in accounts:
        g = weekly_growth(followers.get(acc["id"], {}), acc["display"], today)
        if g:
            out.append(g)
    measurable = [p for p in rows if p["index"] is not None]
    if len(measurable) >= MIN_POSTS:
        for rule in (best_day, best_slot, best_format):
            found = rule(measurable)
            if found:
                out.append(found)
        out.extend(outperformers(measurable))
    for acc in accounts:
        out.extend(regularity([p for p in posts if p.get("account_id") == acc["id"]], acc["display"], today))
    return out


def recommendations(found: list[dict], engagement: float | None) -> list[str]:
    """Pistes concrètes tirées des insights, pour pré-remplir un rapport client."""
    recs: list[str] = []
    keys = {i["key"]: i for i in found}
    if "best_format" in keys:
        recs.append(f"Garder le format {keys['best_format']['value']} comme format principal : " + keys["best_format"]["text"])
    if "best_day" in keys or "best_slot" in keys:
        bits = [keys[k]["value"] for k in ("best_day", "best_slot") if k in keys]
        recs.append("Caler les publications importantes " + ", ".join(bits) + ".")
    reg = [i for i in found if i["key"] == "regularity" and i["tone"] == "warn"]
    if reg:
        recs.append("Tenir un rythme fixe (3 posts par semaine minimum) : la régularité a décroché ce mois-ci.")
    if engagement is not None and engagement < 0.03:
        recs.append("Finir chaque légende par une question simple ou une invitation à écrire en DM "
                    f"pour faire remonter l'engagement ({m.fr_pct(engagement)}).")
    if any(i["key"] == "outperformer" for i in found):
        recs.append("Décliner les posts qui ont sur-performé (même angle, nouveau hook) dans les 2 semaines.")
    if not recs:
        recs.append("Continuer sur la même base et poster au moins 3 fois par semaine pour avoir assez de données.")
    return recs
