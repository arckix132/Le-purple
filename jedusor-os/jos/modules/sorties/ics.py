"""Export iCalendar (RFC 5545) des tâches de sortie, lisible par Calendrier (Apple), Google Agenda, Outlook.

Points du standard respectés : fins de ligne CRLF, lignes pliées à 75 octets (UTF-8 non coupé),
échappement des TEXT (\\ ; , et retours ligne), UID stables, DTSTAMP en UTC, événements « journée entière ».
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

CRLF = "\r\n"
PRODID = "-//Jedusor OS//Sorties//FR"


def escape_text(value: str) -> str:
    """Échappement d'une valeur TEXT (RFC 5545 §3.3.11)."""
    return (str(value or "")
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\r\n", "\\n")
            .replace("\r", "\\n")
            .replace("\n", "\\n"))


def fold(line: str, limit: int = 75) -> str:
    """Plie une ligne de contenu à `limit` octets sans couper un caractère UTF-8 (§3.1)."""
    raw = line.encode("utf-8")
    if len(raw) <= limit:
        return line
    parts: list[str] = []
    current = ""
    size = 0
    max_size = limit
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > max_size:
            parts.append(current)
            current, size = ch, n
            max_size = limit - 1  # les lignes de continuation commencent par une espace
        else:
            current += ch
            size += n
    parts.append(current)
    return (CRLF + " ").join(parts)


@dataclass
class Event:
    uid: str
    summary: str
    start: date
    end: date | None = None            # exclusif ; par défaut lendemain de `start`
    description: str = ""
    categories: list[str] = field(default_factory=list)
    url: str = ""
    done: bool = False
    alarm_hour: int | None = 9         # rappel le jour même à cette heure ; None pour aucun


def _stamp(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build_calendar(events: list[Event], name: str = "Sorties", now: datetime | None = None) -> str:
    stamp = _stamp(now)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{escape_text(name)}", "X-WR-TIMEZONE:Europe/Paris"]
    for ev in events:
        end = ev.end or (ev.start + timedelta(days=1))
        lines += [
            "BEGIN:VEVENT",
            f"UID:{ev.uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{ev.start.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
            f"SUMMARY:{escape_text(('[Fait] ' if ev.done else '') + ev.summary)}",
            "TRANSP:TRANSPARENT",
            "STATUS:CONFIRMED",
        ]
        if ev.description:
            lines.append(f"DESCRIPTION:{escape_text(ev.description)}")
        if ev.categories:
            lines.append("CATEGORIES:" + ",".join(escape_text(c) for c in ev.categories))
        if ev.url:
            lines.append(f"URL:{ev.url}")
        if ev.alarm_hour is not None and not ev.done:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape_text(ev.summary)}",
                      f"TRIGGER;RELATED=START:PT{int(ev.alarm_hour)}H", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return CRLF.join(fold(line) for line in lines) + CRLF
