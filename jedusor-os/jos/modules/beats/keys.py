"""Théorie musicale : noms de tonalités (français / anglais), roue Camelot, compatibilités.

Une tonalité est représentée par (tonique, mode) : tonique = classe de hauteur 0..11 (Do = 0),
mode = "major" ou "minor". Tout le reste (noms, Camelot) en découle.
"""
from __future__ import annotations

import re
from typing import Iterable

MAJOR, MINOR = "major", "minor"

# Orthographe usuelle selon le mode (Ré♭ majeur mais Do♯ mineur, Mi♭ majeur mais Ré♯/Mi♭ mineur…).
_EN_MAJOR = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_EN_MINOR = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
_FR_MAJOR = ["Do", "Ré♭", "Ré", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "La♭", "La", "Si♭", "Si"]
_FR_MINOR = ["Do", "Do♯", "Ré", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "Sol♯", "La", "Si♭", "Si"]

# Lecture de noms anglais (C#, Db, F♯…) -> classe de hauteur.
_LETTER = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def name_en(tonic: int, mode: str) -> str:
    """(9, minor) -> 'Am' ; (0, major) -> 'C'. ASCII : utilisable dans un nom de fichier."""
    tonic %= 12
    return f"{_EN_MINOR[tonic]}m" if mode == MINOR else _EN_MAJOR[tonic]


def name_fr(tonic: int, mode: str) -> str:
    """(9, minor) -> 'La mineur'."""
    tonic %= 12
    return f"{_FR_MINOR[tonic]} mineur" if mode == MINOR else f"{_FR_MAJOR[tonic]} majeur"


def display(tonic: int | None, mode: str | None) -> str:
    """'La mineur · Am' (ou '—')."""
    if tonic is None or mode not in (MAJOR, MINOR):
        return "—"
    return f"{name_fr(tonic, mode)} · {name_en(tonic, mode)}"


def camelot(tonic: int, mode: str) -> str:
    """Notation Camelot : Do majeur = 8B, La mineur = 8A, Sol majeur = 9B…

    Chaque pas de quinte ascendante ajoute 1 sur la roue ; un mineur partage le numéro
    de son relatif majeur (tonique + 3 demi-tons).
    """
    major_pc = tonic % 12 if mode == MAJOR else (tonic + 3) % 12
    number = (7 * major_pc + 8) % 12 or 12
    return f"{number}{'A' if mode == MINOR else 'B'}"


_CAMELOT_RE = re.compile(r"^\s*(1[0-2]|[1-9])\s*([AaBb])\s*$")


def parse_camelot(code: str) -> tuple[int, str] | None:
    """'8A' -> (9, 'minor'). Renvoie None si le code est invalide."""
    m = _CAMELOT_RE.match(code or "")
    if not m:
        return None
    number, letter = int(m.group(1)), m.group(2).upper()
    # Inverse de camelot() : 7 est son propre inverse modulo 12 (7*7 = 49 = 1 mod 12).
    major_pc = (7 * (number - 8)) % 12
    if letter == "B":
        return major_pc, MAJOR
    return (major_pc - 3) % 12, MINOR


def compatible_camelot(code: str) -> list[str]:
    """Tonalités qui s'enchaînent bien : même case, ±1 sur la roue, relatif (A <-> B)."""
    parsed = _CAMELOT_RE.match(code or "")
    if not parsed:
        return []
    number, letter = int(parsed.group(1)), parsed.group(2).upper()
    other = "B" if letter == "A" else "A"
    prev_n = (number - 2) % 12 + 1
    next_n = number % 12 + 1
    return [f"{number}{letter}", f"{prev_n}{letter}", f"{next_n}{letter}", f"{number}{other}"]


def parse_key_name(text: str) -> tuple[int, str] | None:
    """Lit 'Am', 'C#m', 'F# minor', 'Bb maj', 'Eb' ou un code Camelot '8A'."""
    text = (text or "").strip()
    if not text:
        return None
    cam = parse_camelot(text)
    if cam:
        return cam
    m = re.match(r"^([A-Ga-g])\s*([#b♯♭]?)\s*(m|min|minor|mineur|maj|major|majeur)?$", text, re.I)
    if not m:
        return None
    pc = _LETTER[m.group(1).upper()]
    acc = m.group(2)
    if acc in ("#", "♯"):
        pc += 1
    elif acc in ("b", "♭"):
        pc -= 1
    suffix = (m.group(3) or "").lower()
    mode = MINOR if suffix in ("m", "min", "minor", "mineur") else MAJOR
    return pc % 12, mode


# Dans un titre YouTube : "… | Am | 140 BPM", "(F# Minor)", "Key: Gm"…
_TITLE_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-G])([#b♯♭]?)\s?(m|min|minor|maj|major)(?![A-Za-z])", re.I)
_TITLE_BPM_RE = re.compile(r"(?<!\d)(\d{2,3}(?:[.,]\d)?)\s?bpm\b", re.I)


def key_from_title(title: str) -> tuple[int, str] | None:
    """Tonalité annoncée dans un titre (exige un suffixe de mode pour éviter les faux positifs)."""
    title = title or ""
    for m in _TITLE_KEY_RE.finditer(title):
        if not m.group(1).isupper():
            continue
        if m.group(0) == "Am" and title[max(0, m.start() - 2):m.start()].lower() == "i ":
            continue  # "I Am …" n'est pas une tonalité
        parsed = parse_key_name(m.group(0).replace(" ", ""))
        if parsed:
            return parsed
    return None


def bpm_from_title(title: str) -> float | None:
    m = _TITLE_BPM_RE.search(title or "")
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    return value if 40 <= value <= 250 else None


def all_keys() -> list[dict[str, str]]:
    """Les 24 tonalités dans l'ordre de la roue Camelot (1A, 1B, 2A…), pour les listes déroulantes."""
    out = []
    for number in range(1, 13):
        for letter in ("A", "B"):
            tonic, mode = parse_camelot(f"{number}{letter}")  # type: ignore[misc]
            out.append({"camelot": f"{number}{letter}", "en": name_en(tonic, mode), "fr": name_fr(tonic, mode),
                        "label": f"{number}{letter} · {name_en(tonic, mode)} · {name_fr(tonic, mode)}"})
    return out


def normalize_camelot_list(values: Iterable[str] | str) -> list[str]:
    """'8A, Am, C#m' -> ['8A', '8A', '12A'] dédoublonné : accepte Camelot ou noms anglais."""
    if isinstance(values, str):
        values = re.split(r"[,;\s]+", values)
    out: list[str] = []
    for v in values:
        parsed = parse_key_name(v)
        if parsed:
            code = camelot(*parsed)
            if code not in out:
                out.append(code)
    return out
