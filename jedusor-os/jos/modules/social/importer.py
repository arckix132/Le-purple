"""Import CSV (TikTok Studio, Spotify for Artists, Instagram, X, Meta Business Suite...).

Les colonnes sont reconnues par synonymes (FR/EN) puis l'utilisateur ajuste le mapping avant l'import.
Deux types d'import :
- « stats » : une ligne par jour (abonnés, vues du jour, auditeurs...) -> social_snapshots ;
- « posts » : une ligne par publication (légende, lien, vues, likes...) -> social_posts.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from datetime import date, datetime
from typing import Any

from . import planner, service

FIELDS: dict[str, dict[str, str]] = {
    "stats": {
        "date": "Date",
        "followers": "Abonnés (total)",
        "followers_delta": "Abonnés gagnés (jour)",
        "views_day": "Vues / écoutes du jour",
        "total_views": "Vues totales (cumul)",
        "reach": "Couverture / auditeurs",
        "posts_count": "Nombre de posts",
    },
    "posts": {
        "date": "Date de publication",
        "time": "Heure de publication",
        "caption": "Légende / titre",
        "url": "Lien du post",
        "external_id": "ID du post",
        "kind": "Format",
        "views": "Vues",
        "likes": "Likes",
        "comments": "Commentaires",
        "shares": "Partages",
        "saves": "Enregistrements",
        "reach": "Couverture",
        "duration_s": "Durée (s)",
        "avg_watch_s": "Temps de visionnage moyen (s)",
        "retention_pct": "Rétention (%)",
    },
}

COMMON = {
    "date": ["date", "day", "jour", "date de publication", "publish time", "post time", "posted", "posted on",
             "published", "published at", "publication", "created", "created at", "upload date", "video publish time",
             "heure de publication", "date et heure", "time"],
    "reach": ["reach", "couverture", "comptes touches", "accounts reached", "listeners", "auditeurs", "unique viewers"],
}
SYNONYMS: dict[str, dict[str, list[str]]] = {
    "stats": {
        **COMMON,
        "followers": ["followers", "abonnes", "total followers", "followers count", "nombre d abonnes", "subscribers",
                      "total des abonnes", "fans", "followers total"],
        "followers_delta": ["difference in followers", "new followers", "nouveaux abonnes", "net followers",
                            "followers gained", "net new followers", "gain d abonnes", "abonnes gagnes",
                            "subscribers gained"],
        "views_day": ["video views", "views", "vues", "vues de videos", "vues des videos", "plays", "streams", "ecoutes",
                      "lectures", "impressions", "content views", "post views"],
        "total_views": ["total views", "vues totales", "cumulative views", "lifetime views", "total des vues"],
        "posts_count": ["posts", "publications", "nombre de posts", "media count", "videos publiees"],
    },
    "posts": {
        **COMMON,
        "time": ["heure", "hour", "time of day"],
        "caption": ["caption", "legende", "description", "title", "titre", "video title", "texte", "text",
                    "post description", "tweet text"],
        "url": ["url", "link", "lien", "permalink", "video link", "post link", "lien du post"],
        "external_id": ["id", "post id", "video id", "media id", "identifiant", "tweet id"],
        "kind": ["type", "format", "post type", "media type", "content type", "type de publication"],
        "views": ["views", "vues", "video views", "total views", "plays", "lectures", "impressions", "streams",
                  "ecoutes", "nombre de vues"],
        "likes": ["likes", "j aime", "jaime", "mentions j aime", "reactions", "total likes"],
        "comments": ["comments", "commentaires", "total comments", "replies"],
        "shares": ["shares", "partages", "reposts", "retweets", "total shares"],
        "saves": ["saves", "saved", "enregistrements", "favorites", "favoris", "sauvegardes", "add to favorites",
                  "bookmarks"],
        "duration_s": ["duration", "duree", "video duration", "length", "duree de la video"],
        "avg_watch_s": ["average watch time", "temps de visionnage moyen", "avg watch time", "average time watched",
                        "duree moyenne de visionnage", "average view duration"],
        "retention_pct": ["retention", "taux de retention", "watched full video", "percentage watched full",
                          "full video watch rate", "vue complete", "average percentage viewed", "completion rate"],
    },
}

MONTHS = {
    "jan": 1, "janv": 1, "janvier": 1, "january": 1, "feb": 2, "fev": 2, "fevr": 2, "fevrier": 2, "february": 2,
    "mar": 3, "mars": 3, "march": 3, "apr": 4, "avr": 4, "avril": 4, "april": 4, "may": 5, "mai": 5,
    "jun": 6, "juin": 6, "june": 6, "jul": 7, "juil": 7, "juillet": 7, "july": 7, "aug": 8, "aou": 8, "aout": 8,
    "august": 8, "sep": 9, "sept": 9, "septembre": 9, "september": 9, "oct": 10, "octobre": 10, "october": 10,
    "nov": 11, "novembre": 11, "november": 11, "dec": 12, "decembre": 12, "december": 12,
}
KINDS = {
    "reel": "reel", "reels": "reel", "video": "video", "videos": "video", "short": "short", "shorts": "short",
    "carousel": "carrousel", "carrousel": "carrousel", "carousel album": "carrousel", "album": "carrousel",
    "image": "photo", "photo": "photo", "post": "photo", "story": "story", "stories": "story", "son": "son",
    "track": "son", "titre": "son", "song": "son", "text": "texte", "texte": "texte", "tweet": "texte",
}
DEFAULT_KIND = {"instagram": "reel", "tiktok": "video", "youtube": "video", "spotify": "son", "x": "texte",
                "facebook": "video", "autre": "video"}


class ImportError_(ValueError):
    pass


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9%]+", " ", text).split())


# ---------- lecture ----------

def read_csv(text: str) -> tuple[list[str], list[list[str]], str]:
    text = (text or "").lstrip("﻿")
    if not text.strip():
        raise ImportError_("Le fichier est vide.")
    sample = text[:5000]
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t")}
        delim = max(counts, key=counts.get)
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if not rows:
        raise ImportError_("Aucune ligne lisible dans le fichier.")
    # Ligne d'en-tête : celle (parmi les 10 premières) qui reconnaît le plus de colonnes.
    best, best_score = 0, -1
    for i, r in enumerate(rows[:10]):
        cells = [norm(c) for c in r if c.strip()]
        if len(cells) < 2:
            continue
        score = sum(1 for c in cells if _match_field(c, "stats") or _match_field(c, "posts"))
        if score > best_score:
            best, best_score = i, score
    headers = [h.strip() for h in rows[best]]
    data = [r + [""] * (len(headers) - len(r)) for r in rows[best + 1:]]
    return headers, data, delim


def _match_field(header_norm: str, kind: str) -> tuple[str, int] | None:
    best: tuple[str, int] | None = None
    for field, syns in SYNONYMS[kind].items():
        for s in syns:
            if header_norm == s:
                score = 1000 + len(s)
            elif re.search(rf"(^| ){re.escape(s)}( |$)", header_norm):
                score = len(s)
            else:
                continue
            if not best or score > best[1]:
                best = (field, score)
    return best


def guess_kind(headers: list[str]) -> str:
    normed = [norm(h) for h in headers]
    post_like = sum(1 for h in normed if (m := _match_field(h, "posts")) and m[0] in ("caption", "url", "external_id", "kind"))
    return "posts" if post_like else "stats"


def guess_mapping(headers: list[str], kind: str) -> dict[str, str]:
    """{en-tête: champ} ; chaque champ n'est attribué qu'une fois, à la meilleure colonne."""
    scored = []
    for h in headers:
        m = _match_field(norm(h), kind)
        if m:
            scored.append((m[1], h, m[0]))
    mapping = {h: "" for h in headers}
    taken: set[str] = set()
    for _, h, field in sorted(scored, key=lambda x: -x[0]):
        if field not in taken and not mapping[h]:
            mapping[h] = field
            taken.add(field)
    return mapping


# ---------- valeurs ----------

def parse_number(value: Any) -> float | None:
    s = str(value or "").replace(" ", " ").replace("\xa0", " ").strip().lower()
    if s in ("", "-", "—", "n/a", "na", "null", "none"):
        return None
    s = s.replace("%", "").replace("+", "").strip()
    mult = 1
    m = re.fullmatch(r"(-?[\d.,\s]+)\s*([km]|mn|md)?", s)
    if not m:
        return None
    s, suffix = m.group(1).replace(" ", ""), m.group(2)
    if suffix:
        mult = 1000 if suffix == "k" else 1_000_000
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", s) and not suffix else s.replace(",", ".")
    elif "." in s and re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s) and not suffix:
        s = s.replace(".", "")
    try:
        return float(s) * mult
    except ValueError:
        return None


def parse_int(value: Any) -> int | None:
    n = parse_number(value)
    return int(round(n)) if n is not None else None


def parse_duration(value: Any) -> float | None:
    s = str(value or "").strip().lower()
    if not s:
        return None
    if ":" in s:
        parts = [p for p in s.split(":") if p != ""]
        try:
            nums = [float(p.replace(",", ".")) for p in parts]
        except ValueError:
            return None
        total = 0.0
        for n in nums:
            total = total * 60 + n
        return total
    m = re.fullmatch(r"(?:(\d+)\s*min)?\s*(?:([\d.,]+)\s*s(?:ec(?:ondes?|onds?)?)?)?", s)
    if m and (m.group(1) or m.group(2)):
        return int(m.group(1) or 0) * 60 + float((m.group(2) or "0").replace(",", "."))
    return parse_number(s)


def detect_dayfirst(values: list[str]) -> bool:
    for v in values:
        m = re.match(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}", v or "")
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > 12:
                return True
            if b > 12:
                return False
    return True  # par défaut : format français jj/mm


def parse_date(value: Any, today: date | None = None, dayfirst: bool = True) -> datetime | None:
    """Accepte ISO, jj/mm/aaaa, mm/dd/yyyy, « Nov 3, 2026 », « 3 novembre », « November 3 » (sans année)..."""
    today = today or date.today()
    s = str(value or "").strip()
    if not s:
        return None
    hh = mm = 0
    tm = re.search(r"(\d{1,2})[:h](\d{2})(?::\d{2})?\s*(am|pm)?", s, re.I)
    if tm and not re.fullmatch(r"\d{1,2}[:h]\d{2}", s):
        hh, mm = int(tm.group(1)), int(tm.group(2))
        if tm.group(3):
            if tm.group(3).lower() == "pm" and hh < 12:
                hh += 12
            if tm.group(3).lower() == "am" and hh == 12:
                hh = 0
    iso = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    try:
        if iso:
            y, mo, d = (int(x) for x in iso.groups())
            return datetime(y, mo, d, hh, mm)
        num = re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s)
        if num:
            a, b, y = (int(x) for x in num.groups())
            y = y + 2000 if y < 100 else y
            d, mo = (a, b) if dayfirst else (b, a)
            return datetime(y, mo, d, hh, mm)
        words = norm(re.sub(r"\d{1,2}[:h]\d{2}(:\d{2})?\s*(am|pm)?", " ", s, flags=re.I)).split()
        mo = next((MONTHS[w] for w in words if w in MONTHS), None)
        nums = [int(w) for w in words if w.isdigit()]
        if mo and nums:
            year = next((n for n in nums if n > 31), None)
            day_n = next((n for n in nums if 1 <= n <= 31), None)
            if day_n is None:
                return None
            if year is None:
                year = today.year
                if date(year, mo, day_n) > today:
                    year -= 1
            return datetime(year, mo, day_n, hh, mm)
    except ValueError:
        return None
    return None


def parse_kind(value: Any, default: str) -> str:
    v = norm(value)
    if v in KINDS:
        return KINDS[v]
    for k, target in KINDS.items():
        if k in v.split():
            return target
    return default


# ---------- aperçu et import ----------

def preview(text: str, kind: str | None = None) -> dict[str, Any]:
    headers, data, delim = read_csv(text)
    kind = kind if kind in FIELDS else guess_kind(headers)
    return {
        "headers": headers, "kind": kind, "delimiter": {"\t": "tabulation", ";": "point-virgule"}.get(delim, "virgule"),
        "mapping": guess_mapping(headers, kind), "rows": data[:5], "count": len(data),
        "fields": {k: [{"key": f, "label": lbl} for f, lbl in v.items()] for k, v in FIELDS.items()},
    }


def run(account_id: int, text: str, mapping: dict[str, str], kind: str, today: date | None = None) -> dict[str, Any]:
    acc = service.account_raw(account_id)
    if kind not in FIELDS:
        raise ImportError_("Type d'import inconnu.")
    headers, data, _ = read_csv(text)
    cols = {field: headers.index(h) for h, field in (mapping or {}).items() if field and h in headers}
    if "date" not in cols:
        raise ImportError_("Indique quelle colonne contient la date.")
    today = today or date.today()
    dayfirst = detect_dayfirst([r[cols["date"]] for r in data[:200] if len(r) > cols["date"]])

    def cell(r: list[str], field: str) -> str:
        i = cols.get(field)
        return r[i].strip() if i is not None and i < len(r) else ""

    result: dict[str, Any] = {"kind": kind, "imported": 0, "skipped": 0, "errors": [], "warnings": [], "first": None, "last": None}

    def bad(line: int, msg: str) -> None:
        result["skipped"] += 1
        if len(result["errors"]) < 5:
            result["errors"].append(f"Ligne {line} : {msg}")

    parsed: list[tuple[int, datetime, list[str]]] = []
    for n, r in enumerate(data, start=2):
        dt = parse_date(cell(r, "date"), today, dayfirst)
        if not dt:
            bad(n, f"date illisible « {cell(r, 'date')[:30]} »")
            continue
        parsed.append((n, dt, r))
    if parsed:
        result["first"] = min(p[1] for p in parsed).date().isoformat()
        result["last"] = max(p[1] for p in parsed).date().isoformat()

    if kind == "stats":
        by_day: dict[date, dict[str, Any]] = {}
        for n, dt, r in parsed:
            vals = {
                "followers": parse_int(cell(r, "followers")),
                "views_day": parse_int(cell(r, "views_day")),
                "total_views": parse_int(cell(r, "total_views")),
                "reach": parse_int(cell(r, "reach")),
                "posts_count": parse_int(cell(r, "posts_count")),
                "delta": parse_int(cell(r, "followers_delta")),
            }
            if all(v is None for v in vals.values()):
                bad(n, "aucune valeur chiffrée")
                continue
            day = by_day.setdefault(dt.date(), {})
            for k, v in vals.items():
                if v is not None:
                    day[k] = (day.get(k) or 0) + v if k in ("views_day", "delta") else v
        if "followers_delta" in cols and "followers" not in cols and by_day:
            _rebuild_followers(account_id, by_day, result)
        for d, vals in sorted(by_day.items()):
            vals.pop("delta", None)
            service.upsert_snapshot(account_id, d, vals, source="csv")
            result["imported"] += 1
    else:
        default_kind = DEFAULT_KIND.get(acc["platform"], "video")
        for n, dt, r in parsed:
            t = cell(r, "time")
            if t and (tm := re.match(r"(\d{1,2})[:h](\d{2})", t)):
                dt = dt.replace(hour=int(tm.group(1)) % 24, minute=int(tm.group(2)))
            caption, url = cell(r, "caption"), cell(r, "url")
            ext = cell(r, "external_id") or service.external_id_from_url(url) or \
                "csv-" + hashlib.sha1(f"{dt.date()}|{caption[:80]}".encode()).hexdigest()[:12]
            retention = parse_number(cell(r, "retention_pct"))
            if retention is not None and 0 < retention <= 1 and "%" not in cell(r, "retention_pct"):
                retention *= 100
            post = {
                "external_id": ext, "published_at": dt.isoformat(timespec="seconds"), "caption": caption, "url": url,
                "views": parse_int(cell(r, "views")), "likes": parse_int(cell(r, "likes")),
                "comments": parse_int(cell(r, "comments")), "shares": parse_int(cell(r, "shares")),
                "saves": parse_int(cell(r, "saves")), "reach": parse_int(cell(r, "reach")),
                "duration_s": (int(d) if (d := parse_duration(cell(r, "duration_s"))) is not None else None),
                "avg_watch_s": parse_duration(cell(r, "avg_watch_s")), "retention_pct": retention,
            }
            if "kind" in cols:
                post["kind"] = parse_kind(cell(r, "kind"), default_kind)
            else:
                post["kind"] = default_kind
            if all(post[k] is None for k in ("views", "likes", "comments", "shares", "saves")) and not caption and not url:
                bad(n, "ligne sans légende, lien ni chiffre")
                continue
            service.upsert_post(account_id, post, source="csv")
            result["imported"] += 1
        planner.relink_plans()
    if result["imported"] == 0 and not result["errors"]:
        result["errors"].append("Aucune ligne importée : vérifie le mapping des colonnes.")
    return result


def _rebuild_followers(account_id: int, by_day: dict[date, dict[str, Any]], result: dict[str, Any]) -> None:
    """Export TikTok « Difference in followers » sans total : on reconstitue la courbe en partant du total connu."""
    days = sorted(by_day)
    snaps = service.snapshots([account_id])[account_id]
    known = {date.fromisoformat(s["day"]): s["followers"] for s in snaps if s["followers"] is not None}
    anchor_day = next((d for d in reversed(days) if d in known), None)
    if anchor_day is None and known:
        anchor_day = days[-1]
        anchor = known[max(known)]
    elif anchor_day is not None:
        anchor = known[anchor_day]
    else:
        result["warnings"].append("Le fichier ne donne que les abonnés gagnés par jour : saisis ton nombre d'abonnés actuel "
                                  "(Saisie rapide), puis réimporte pour reconstituer la courbe.")
        return
    value = anchor
    by_day[anchor_day]["followers"] = value
    for d in reversed([x for x in days if x < anchor_day]):
        nxt = days[days.index(d) + 1]
        value -= by_day[nxt].get("delta") or 0
        by_day[d]["followers"] = value
    value = anchor
    for d in [x for x in days if x > anchor_day]:
        value += by_day[d].get("delta") or 0
        by_day[d]["followers"] = value
