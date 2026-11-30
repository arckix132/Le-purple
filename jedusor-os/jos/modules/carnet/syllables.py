"""Découpage des vers en mots et comptage des syllables « à l'oral ».

Règles : groupes vocaliques (via la phonétisation), e muet final non compté, e muet intérieur
avalé selon la règle des trois consonnes, élisions (j', t', c', qu', l', d', m', n', s', y'),
diphtongues courantes (oi, ui, ien, ion…) comptées pour une syllabe, chiffres lus en toutes
lettres, lettres isolées épelées (« X » -> iks). Les ad-libs entre parenthèses ne comptent pas.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from .phonetics import VOWEL_PHONES, Phone, phones

LETTERS = "A-Za-zÀ-ÖØ-öø-ÿœŒæÆ"
TOKEN = re.compile(rf"[{LETTERS}0-9]+(?:['’][{LETTERS}0-9]+)*['’]?")
SECTION = re.compile(r"^\s*\[([^\]]{1,60})\]\s*$")
ADLIB = re.compile(r"\([^()]*\)")
LETTER_NAMES = {
    "b": "bé", "c": "cé", "d": "dé", "f": "èf", "g": "gé", "h": "ache", "j": "ji", "k": "ka", "l": "èl",
    "m": "èm", "n": "ène", "p": "pé", "q": "ku", "r": "èr", "s": "èsse", "t": "té", "v": "vé",
    "w": "doublevé", "x": "iks", "z": "zèd", "e": "eu", "i": "i", "o": "o", "u": "u",
}
UNITS = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze",
         "douze", "treize", "quatorze", "quinze", "seize"]
TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante", 8: "quatre-vingt"}
VOWEL_LETTERS = set("aeiouyàâäéèêëîïôöùûüÿ")


class Token(NamedTuple):
    text: str
    start: int
    end: int


def section_title(line: str) -> str | None:
    m = SECTION.match(line)
    return m.group(1).strip() if m else None


def number_words(n: int) -> str:
    """Nombre en lettres (0–9999), suffisant pour compter les syllabes de « 16 » ou « 93 »."""
    if n < 17:
        return UNITS[n]
    if n < 20:
        return "dix " + UNITS[n - 10]
    if n < 100:
        t, u = divmod(n, 10)
        if t in (7, 9):
            return f"{TENS[t - 1]} {number_words(10 + u)}"
        return TENS[t] + ("" if u == 0 else " et un" if u == 1 and t != 8 else f" {UNITS[u]}")
    if n < 1000:
        h, r = divmod(n, 100)
        head = "cent" if h == 1 else f"{UNITS[h]} cent"
        return head if r == 0 else f"{head} {number_words(r)}"
    if n < 10000:
        k, r = divmod(n, 1000)
        head = "mille" if k == 1 else f"{UNITS[k]} mille"
        return head if r == 0 else f"{head} {number_words(r)}"
    return " ".join(UNITS[int(d)] for d in str(n))


def tokens(line: str) -> list[Token]:
    """Mots d'une ligne (les tirets séparent, les apostrophes restent dans le mot)."""
    clean = ADLIB.sub(lambda m: " " * len(m.group(0)), line)
    return [Token(m.group(0), m.start(), m.end()) for m in TOKEN.finditer(clean)]


def token_phones(tok: Token) -> list[Phone]:
    text = tok.text.rstrip("'’")
    off = tok.start
    if text.isdigit():
        out = []
        for w in number_words(int(text)).replace("-", " ").split():
            out += [Phone(p.sym, off, off + len(text)) for p in phones(w)]
        return out
    low = text.lower().replace("’", "'")
    from .phonetics import EXCEPTIONS
    if low in EXCEPTIONS:
        return [Phone(p.sym, p.start + off, p.end + off) for p in phones(low)]
    if len(text) == 1 and low not in ("a", "à", "y", "ô", "ò"):
        name = LETTER_NAMES.get(low)
        return [Phone(p.sym, off, off + 1) for p in phones(name)] if name else []
    if 2 <= len(text) <= 4 and text.isupper() and not (set(low) & VOWEL_LETTERS):
        out = []
        for ch in low:  # sigle épelé : PSG, BMW
            out += [Phone(p.sym, off, off + len(text)) for p in phones(LETTER_NAMES.get(ch, ch))]
        return out
    parts = re.split(r"(['’])", text)
    out: list[Phone] = []
    pos = off
    words = [p for p in parts if p not in ("'", "’")]
    for k, part in enumerate(words):
        last = k == len(words) - 1
        if not part:
            pos += 1
            continue
        lowp = part.lower()
        if not last:
            if lowp == "y":
                out.append(Phone("j", pos, pos + 1))  # y'a
            else:  # j' t' c' l' qu' jusqu' lorsqu' : forme élidée, finale prononcée
                out += [Phone(p.sym, p.start + pos, p.end + pos) for p in phones(lowp, elided=True)]
        else:
            out += [Phone(p.sym, p.start + pos, p.end + pos) for p in phones(part)]
        pos += len(part) + 1
    return out


def line_phones(line: str) -> list[Phone]:
    """Phonèmes d'une ligne, avec positions absolues dans la ligne."""
    if section_title(line) is not None:
        return []
    out: list[Phone] = []
    for tok in tokens(line):
        out.extend(token_phones(tok))
    return out


def count_word(word: str) -> int:
    return sum(1 for p in line_phones(word) if p.sym in VOWEL_PHONES)


def count_line(line: str) -> int:
    return sum(1 for p in line_phones(line) if p.sym in VOWEL_PHONES)
