"""Calculs purs (sans base ni HTTP) : engagement, variations, séries, vues par jour/semaine.

Tout ce qui est chiffré dans le module passe par ici, pour que les règles soient testables et uniques.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import median as _median
from typing import Any, Iterable, Mapping

INTERACTION_KEYS = ("likes", "comments", "shares", "saves")


# ---------- dates ----------

def to_day(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def to_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value)[:19])
    except ValueError:
        d = to_day(value)
        return datetime(d.year, d.month, d.day) if d else None


def has_time(value: Any) -> bool:
    """Vrai si la date de publication porte une heure exploitable (les imports CSV n'en ont souvent pas)."""
    text = str(value or "")
    return len(text) >= 16 and text[11:16] != "00:00"


def daterange(start: date, end: date) -> list[date]:
    if end < start:
        return []
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


# ---------- posts ----------

def interactions(post: Mapping[str, Any]) -> int:
    return sum(int(post.get(k) or 0) for k in INTERACTION_KEYS)


def engagement(post: Mapping[str, Any], followers: int | None = None) -> float | None:
    """(likes + commentaires + partages + enregistrements) / vues, ou / abonnés si les vues manquent."""
    views = int(post.get("views") or 0)
    inter = interactions(post)
    if views > 0:
        return inter / views
    if followers:
        return inter / followers
    return None


def engagement_rate(posts: Iterable[Mapping[str, Any]], followers_by_account: Mapping[int, int | None] | None = None,
                    followers: int | None = None) -> float | None:
    """Engagement moyen pondéré : somme des interactions / somme des dénominateurs (vues, sinon abonnés)."""
    num = den = 0
    for p in posts:
        views = int(p.get("views") or 0)
        if views > 0:
            num += interactions(p)
            den += views
            continue
        f = (followers_by_account or {}).get(p.get("account_id"), followers) if followers_by_account else followers
        if f:
            num += interactions(p)
            den += f
    return num / den if den else None


def performance(post: Mapping[str, Any]) -> int:
    """Mesure de performance brute : les vues, à défaut les interactions."""
    views = int(post.get("views") or 0)
    return views if views > 0 else interactions(post)


def median(values: Iterable[float | int | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return float(_median(vals)) if vals else None


def pct_change(old: float | None, new: float | None) -> float | None:
    if old in (None, 0) or new is None:
        return None
    return (new - old) / old


# ---------- séries temporelles (points = {date: valeur}) ----------

def points_from(rows: Iterable[Mapping[str, Any]], key: str) -> dict[date, int]:
    out: dict[date, int] = {}
    for r in rows:
        d = to_day(r.get("day"))
        if d and r.get(key) is not None:
            out[d] = r[key]
    return out


def value_on(points: Mapping[date, int], day: date) -> int | None:
    """Dernière valeur connue à cette date (ou avant)."""
    best: date | None = None
    for d in points:
        if d <= day and (best is None or d > best):
            best = d
    return points[best] if best is not None else None


def carry_forward(points: Mapping[date, int], days: list[date]) -> list[int | None]:
    if not days:
        return []
    last = value_on(points, days[0])
    out: list[int | None] = []
    for d in days:
        if d in points and points[d] is not None:
            last = points[d]
        out.append(last)
    return out


def variation(points: Mapping[date, int], end: date, days: int) -> dict[str, Any] | None:
    """Variation sur `days` jours jusqu'à `end`. Si l'historique est plus court, part du premier point connu
    dans la fenêtre (et le signale avec partial=True)."""
    new = value_on(points, end)
    if new is None:
        return None
    start = end - timedelta(days=days)
    old = value_on(points, start)
    partial = False
    if old is None:
        inside = sorted(d for d in points if start < d <= end)
        if not inside or inside[0] == max(d for d in points if d <= end):
            return None
        old = points[inside[0]]
        partial = True
    return {"abs": new - old, "pct": pct_change(old, new), "partial": partial}


def daily_views(snapshots: list[Mapping[str, Any]], posts: Iterable[Mapping[str, Any]],
                start: date, end: date) -> tuple[dict[date, int], str]:
    """Vues par jour d'un compte sur [start, end], avec la source utilisée :
    1. `views_day` (exports quotidiens TikTok / Spotify / saisie),
    2. sinon la progression des vues totales entre deux relevés (YouTube),
    3. sinon les vues des posts, rattachées à leur jour de publication.
    """
    out: dict[date, int] = {}
    in_range = [s for s in snapshots if (d := to_day(s.get("day"))) and start <= d <= end]
    if any(s.get("views_day") is not None for s in in_range):
        for s in in_range:
            if s.get("views_day") is not None:
                out[to_day(s["day"])] = out.get(to_day(s["day"]), 0) + int(s["views_day"])
        return out, "quotidien"
    totals = sorted((to_day(s["day"]), int(s["total_views"])) for s in snapshots
                    if s.get("total_views") is not None and to_day(s.get("day")))
    usable = [(d, v) for d, v in totals if d <= end]
    pairs = [(a, b) for a, b in zip(usable, usable[1:]) if b[0] >= start]
    if pairs:
        for (d0, v0), (d1, v1) in pairs:
            gap = (d1 - d0).days
            delta = max(0, v1 - v0)
            if gap <= 0:
                continue
            share = delta / gap
            for i in range(1, gap + 1):
                d = d0 + timedelta(days=i)
                if start <= d <= end:
                    out[d] = out.get(d, 0) + int(round(share))
        return out, "cumul"
    for p in posts:
        d = to_day(p.get("published_at"))
        if d and start <= d <= end and p.get("views"):
            out[d] = out.get(d, 0) + int(p["views"])
    return out, "posts" if out else "aucune"


def bucket(daily: Mapping[date, int], start: date, end: date, by: str = "week") -> list[tuple[date, int]]:
    """Regroupe des valeurs quotidiennes par jour, semaine (lundi) ou mois."""
    if by == "day":
        return [(d, int(daily.get(d, 0))) for d in daterange(start, end)]
    keyf = week_start if by == "week" else (lambda d: d.replace(day=1))
    order: list[date] = []
    sums: dict[date, int] = {}
    for d in daterange(start, end):
        k = keyf(d)
        if k not in sums:
            order.append(k)
            sums[k] = 0
        sums[k] += int(daily.get(d, 0))
    return [(k, sums[k]) for k in order]


def longest_gap(days: Iterable[date], start: date, end: date) -> tuple[int, date | None, date | None]:
    """Plus longue période sans publication entre start et end (bornes comprises comme repères)."""
    marks = sorted({d for d in days if start <= d <= end})
    if not marks:
        return ((end - start).days, start, end)
    best = (0, None, None)
    prev = start - timedelta(days=1)
    for d in marks + [end + timedelta(days=1)]:
        gap = (d - prev).days - 1
        if gap > best[0]:
            best = (gap, prev + timedelta(days=1), d - timedelta(days=1))
        prev = d
    return best


# ---------- formats français (pour les phrases des insights et rapports) ----------

def fr_num(value: float | int | None, decimals: int = 0) -> str:
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")


def fr_compact(value: float | int | None) -> str:
    if value is None:
        return "—"
    a = abs(value)
    for limit, suffix in ((1e6, "M"), (1e3, "k")):
        if a >= limit:
            return f"{value / limit:.1f}".rstrip("0").rstrip(".").replace(".", ",") + f" {suffix}"
    return fr_num(value)


def fr_pct(value: float | None, decimals: int = 1, signed: bool = False) -> str:
    if value is None:
        return "—"
    text = f"{abs(value) * 100:.{decimals}f}".replace(".", ",") + " %"
    if signed:
        return ("+" if value >= 0 else "−") + text
    return ("−" if value < 0 else "") + text


def fr_signed(value: float | int | None) -> str:
    if value is None:
        return "—"
    return ("+" if value >= 0 else "−") + fr_num(abs(value))


def fr_ratio(value: float) -> str:
    return f"{value:.1f}".replace(".", ",") + "×"
