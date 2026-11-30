"""Agrégats affichés : tableau de bord global, fiche compte, rapport client mensuel."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from jos import db

from . import insights, metrics as m, service
from .constants import FORMATS, PLATFORMS

MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]
SHORT_MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def short_date(d: date) -> str:
    return f"{d.day} {SHORT_MONTHS[d.month - 1]}"


def period_bounds(period: str, today: date, first: date | None) -> tuple[date, date, int]:
    if period == "all":
        start = min(first or today - timedelta(days=29), today - timedelta(days=6))
    else:
        days = int(period) if str(period).isdigit() else 30
        start = today - timedelta(days=days - 1)
    return start, today, (today - start).days + 1


def _first_day(snaps: dict[int, list[dict]], posts: list[dict]) -> date | None:
    days = [m.to_day(r["day"]) for rows in snaps.values() for r in rows]
    days += [m.to_day(p["published_at"]) for p in posts if p.get("published_at")]
    days = [d for d in days if d]
    return min(days) if days else None


def enrich_post(p: dict, accounts: dict[int, dict], followers: dict[int, int | None]) -> dict:
    acc = accounts.get(p["account_id"], {})
    eng = m.engagement(p, followers.get(p["account_id"]))
    return {
        "id": p["id"], "account_id": p["account_id"], "account": acc.get("display", ""), "platform": acc.get("platform", ""),
        "icon": acc.get("icon", "link"), "swatch": acc.get("swatch", "#999"),
        "published_at": p["published_at"], "kind": p["kind"], "kind_label": FORMATS.get(p["kind"], p["kind"]),
        "caption": p["caption"] or "", "url": p["url"] or "", "thumbnail": p.get("thumbnail") or "",
        "views": p["views"], "likes": p["likes"], "comments": p["comments"], "shares": p["shares"], "saves": p["saves"],
        "reach": p.get("reach"), "retention_pct": p.get("retention_pct"), "avg_watch_s": p.get("avg_watch_s"),
        "duration_s": p.get("duration_s"), "interactions": m.interactions(p), "engagement": eng,
    }


def _views(snaps: list[dict], posts: list[dict], start: date, end: date) -> tuple[dict[date, int], str]:
    return m.daily_views(snaps, posts, start, end)


def dashboard(period: str = "30", account_id: int | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    accounts = [a for a in service.list_accounts() if not account_id or a["id"] == account_id]
    ids = [a["id"] for a in accounts]
    by_id = {a["id"]: a for a in accounts}
    snaps = service.snapshots(ids)
    all_posts = service.posts(ids)
    first = _first_day(snaps, all_posts)
    start, end, ndays = period_bounds(str(period), today, first)
    prev_start, prev_end = start - timedelta(days=ndays), start - timedelta(days=1)
    days = m.daterange(start, end)

    fpoints = {i: m.points_from(snaps[i], "followers") for i in ids}
    latest = {i: m.value_on(fpoints[i], today) for i in ids}
    posts_by_acc: dict[int, list[dict]] = {i: [] for i in ids}
    for p in all_posts:
        posts_by_acc[p["account_id"]].append(p)

    def in_range(p: dict, a: date, b: date) -> bool:
        d = m.to_day(p.get("published_at"))
        return bool(d and a <= d <= b)

    period_posts = [p for p in all_posts if in_range(p, start, end)]
    prev_posts = [p for p in all_posts if in_range(p, prev_start, prev_end)]

    # --- KPIs ---
    audience = sum(v for v in latest.values() if v)
    def total_var(n: int) -> dict | None:
        vs = [m.variation(fpoints[i], today, n) for i in ids]
        vs = [v for v in vs if v]
        if not vs:
            return None
        absolute = sum(v["abs"] for v in vs)
        base = audience - absolute
        return {"abs": absolute, "pct": (absolute / base) if base else None, "partial": any(v["partial"] for v in vs)}

    views_now = views_prev = 0
    daily_by_acc: dict[int, dict[date, int]] = {}
    sources: dict[int, str] = {}
    for i in ids:
        daily, src = _views(snaps[i], posts_by_acc[i], start, end)
        daily_by_acc[i], sources[i] = daily, src
        views_now += sum(daily.values())
        prev, _ = _views(snaps[i], posts_by_acc[i], prev_start, prev_end)
        views_prev += sum(prev.values())

    eng_now = m.engagement_rate(period_posts, latest)
    eng_prev = m.engagement_rate(prev_posts, latest)
    month_posts = [p for p in all_posts if in_range(p, today - timedelta(days=29), today)]
    best = max(month_posts, key=lambda p: (m.performance(p), m.interactions(p)), default=None)

    kpis = {
        "audience": audience,
        "d7": total_var(7),
        "d30": total_var(30),
        "views": views_now,
        "views_prev": views_prev,
        "views_delta": m.pct_change(views_prev, views_now) if views_prev else None,
        "engagement": eng_now,
        "engagement_prev": eng_prev,
        "engagement_delta": (eng_now - eng_prev) if eng_now is not None and eng_prev is not None else None,
        "posts": len(period_posts),
        "posts_prev": len(prev_posts),
        "posts_per_week": len(period_posts) / (ndays / 7) if ndays else 0,
        "best": enrich_post(best, by_id, latest) if best else None,
    }

    # --- courbe des abonnés par plateforme (ou par compte si un seul compte filtré) ---
    groups: dict[str, list[int]] = {}
    if account_id:
        groups = {by_id[account_id]["display"]: [account_id]} if account_id in by_id else {}
    else:
        for a in accounts:
            groups.setdefault(a["platform"], []).append(a["id"])
    follower_series = []
    for key, members in groups.items():
        cols = [m.carry_forward(fpoints[i], days) for i in members]
        values = []
        for k in range(len(days)):
            vals = [c[k] for c in cols if c[k] is not None]
            values.append(sum(vals) if vals else None)
        if any(v is not None for v in values):
            color = by_id[members[0]]["swatch"] if account_id else PLATFORMS.get(key, PLATFORMS["autre"])["color"]
            name = key if account_id else PLATFORMS.get(key, PLATFORMS["autre"])["name"]
            follower_series.append({"name": name, "values": values, "color": color})

    # --- vues par semaine (par jour sur 7 j, par mois au-delà de 6 mois) ---
    by = "day" if ndays <= 14 else "week" if ndays <= 190 else "month"
    view_groups: dict[str, dict[date, int]] = {}
    for i in ids:
        key = by_id[i]["display"] if account_id else by_id[i]["platform"]
        bucket = view_groups.setdefault(key, {})
        for d, v in daily_by_acc[i].items():
            bucket[d] = bucket.get(d, 0) + v
    view_labels: list[str] = []
    view_series = []
    for key, daily in view_groups.items():
        buckets = m.bucket(daily, start, end, by)
        if not view_labels:
            view_labels = [short_date(max(d, start)) if by != "month" else SHORT_MONTHS[d.month - 1] for d, _ in buckets]
        if any(v for _, v in buckets):
            color = by_id[account_id]["swatch"] if account_id else PLATFORMS.get(key, PLATFORMS["autre"])["color"]
            name = key if account_id else PLATFORMS.get(key, PLATFORMS["autre"])["name"]
            view_series.append({"name": name, "values": [v for _, v in buckets], "color": color})

    # --- tableau comparatif ---
    spark_days = m.daterange(today - timedelta(days=29), today)
    rows = []
    for a in accounts:
        i = a["id"]
        pp = [p for p in period_posts if p["account_id"] == i]
        rows.append({
            **a,
            "followers": latest[i],
            "d7": m.variation(fpoints[i], today, 7),
            "d30": m.variation(fpoints[i], today, 30),
            "spark": m.carry_forward(fpoints[i], spark_days),
            "views": sum(daily_by_acc[i].values()),
            "views_source": sources[i],
            "engagement": m.engagement_rate(pp, latest),
            "posts_period": len(pp),
        })

    # --- top posts & insights ---
    top = sorted(period_posts, key=lambda p: (m.performance(p), m.interactions(p)), reverse=True)[:50]
    top_posts = [enrich_post(p, by_id, latest) for p in top]
    window_start = today - timedelta(days=max(ndays, 90) - 1)
    insight_posts = [p for p in all_posts if in_range(p, window_start, today)]
    found = insights.build(insight_posts, accounts, fpoints, today)

    has_data = bool(any(snaps[i] for i in ids) or all_posts)
    return {
        "period": str(period), "start": start, "end": end, "ndays": ndays, "account_id": account_id,
        "accounts": accounts, "kpis": kpis, "rows": rows, "top_posts": top_posts, "insights": found,
        "has_data": has_data, "has_demo": any(a["is_demo"] for a in service.list_accounts()),
        "charts": {
            "followers": {"labels": [short_date(d) for d in days], "series": follower_series},
            "views": {"labels": view_labels, "series": view_series, "by": by},
        },
    }


def account_detail(account_id: int, period: str = "90", today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    acc = service.get_account(account_id)
    data = dashboard(period, account_id, today)
    latest = {account_id: service.latest_followers(account_id)}
    data["account"] = acc
    data["all_posts"] = [enrich_post(p, {account_id: acc}, latest) for p in service.posts([account_id])]
    data["snapshots"] = list(reversed(service.snapshots([account_id])[account_id]))[:60]
    data["reports"] = db.rows("SELECT month, updated_at FROM social_reports WHERE account_id = ? ORDER BY month DESC",
                              (account_id,))
    return data


# ---------- rapport client mensuel ----------

def month_bounds(month: str) -> tuple[date, date]:
    y, mo = (int(x) for x in month.split("-"))
    return date(y, mo, 1), date(y, mo, calendar.monthrange(y, mo)[1])


def month_label(month: str) -> str:
    y, mo = (int(x) for x in month.split("-"))
    return f"{MONTHS_FR[mo - 1]} {y}"


def available_months(account_id: int, today: date | None = None) -> list[str]:
    today = today or date.today()
    rows = db.rows("SELECT DISTINCT substr(day, 1, 7) AS m FROM social_snapshots WHERE account_id = ? "
                   "UNION SELECT DISTINCT substr(published_at, 1, 7) FROM social_posts WHERE account_id = ? AND published_at IS NOT NULL",
                   (account_id, account_id))
    months = {r["m"] for r in rows if r["m"]}
    months.add(today.strftime("%Y-%m"))
    return sorted(months, reverse=True)


def report(account_id: int, month: str | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    acc = service.get_account(account_id)
    month = month or today.strftime("%Y-%m")
    start, last = month_bounds(month)
    end = min(last, today) if start <= today else last
    snaps = service.snapshots([account_id])[account_id]
    fpoints = m.points_from(snaps, "followers")
    all_posts = service.posts([account_id])
    followers_end = m.value_on(fpoints, end)
    followers_start = m.value_on(fpoints, start - timedelta(days=1))
    if followers_start is None:
        inside = sorted(d for d in fpoints if start <= d <= end)
        followers_start = fpoints[inside[0]] if inside else None
    month_posts = [p for p in all_posts if (d := m.to_day(p.get("published_at"))) and start <= d <= end]
    prev_start = (start - timedelta(days=1)).replace(day=1)
    prev_end = start - timedelta(days=1)
    prev_posts = [p for p in all_posts if (d := m.to_day(p.get("published_at"))) and prev_start <= d <= prev_end]
    views, source = m.daily_views(snaps, all_posts, start, end)
    prev_views, _ = m.daily_views(snaps, all_posts, prev_start, prev_end)
    eng = m.engagement_rate(month_posts, followers=followers_end)
    prev_eng = m.engagement_rate(prev_posts, followers=followers_end)
    days = m.daterange(start, end)
    latest = {account_id: followers_end}
    top = sorted(month_posts, key=lambda p: (m.performance(p), m.interactions(p)), reverse=True)[:5]

    formats = []
    for kind in sorted({p["kind"] for p in month_posts}):
        group = [p for p in month_posts if p["kind"] == kind]
        formats.append({"kind": FORMATS.get(kind, kind), "count": len(group),
                        "median_views": m.median([p["views"] for p in group if p.get("views")]),
                        "engagement": m.engagement_rate(group, followers=followers_end)})
    window = [p for p in all_posts if (d := m.to_day(p.get("published_at"))) and end - timedelta(days=89) <= d <= end]
    found = insights.build(window, [acc], {account_id: fpoints}, end)
    saved = db.row("SELECT * FROM social_reports WHERE account_id = ? AND month = ?", (account_id, month)) or {}
    auto_recs = insights.recommendations(found, eng)
    delta = (followers_end - followers_start) if followers_end is not None and followers_start is not None else None
    return {
        "account": acc, "month": month, "month_label": month_label(month), "start": start, "end": end,
        "months": available_months(account_id, today),
        "followers_start": followers_start, "followers_end": followers_end, "followers_delta": delta,
        "followers_pct": m.pct_change(followers_start, followers_end),
        "views": sum(views.values()), "views_prev": sum(prev_views.values()), "views_source": source,
        "views_delta": m.pct_change(sum(prev_views.values()), sum(views.values())) if prev_views else None,
        "engagement": eng, "engagement_prev": prev_eng, "posts": len(month_posts), "posts_prev": len(prev_posts),
        "top": [enrich_post(p, {account_id: acc}, latest) for p in top],
        "formats": formats, "insights": found,
        "chart": {"labels": [short_date(d) for d in days],
                  "series": [{"name": "Abonnés", "values": m.carry_forward(fpoints, days), "color": acc["swatch"]}]},
        "views_chart": {"labels": [str(d.day) for d in days],
                        "series": [{"name": acc["views_label"], "values": [views.get(d, 0) for d in days], "color": acc["swatch"]}]},
        "summary": saved.get("summary", ""),
        "recommendations": saved.get("recommendations") or "\n".join(f"- {r}" for r in auto_recs),
        "goals": saved.get("goals", ""),
        "saved_at": saved.get("updated_at"),
    }


def save_report(account_id: int, month: str, data: dict[str, Any]) -> None:
    service.account_raw(account_id)
    month_bounds(month)  # valide le format
    db.execute(
        "INSERT INTO social_reports (account_id, month, summary, recommendations, goals) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(account_id, month) DO UPDATE SET summary = excluded.summary, recommendations = excluded.recommendations, "
        "goals = excluded.goals, updated_at = datetime('now', 'localtime')",
        (account_id, month, data.get("summary", ""), data.get("recommendations", ""), data.get("goals", "")),
    )
