"""Clés de rime et dictionnaire de rimes.

Une « clé de rime » sur n syllabes = les phonèmes depuis le noyau vocalique de la n-ième
syllabe en partant de la fin, normalisés (é/è confondus, e muet ~ eu) :

    thune -> 1: « yn »        commises -> 1: « iz »   2: « omiz »
    riche -> 1: « iS »        comique  -> 1: « ik »   2: « omik »

Niveaux (vocabulaire du carnet) :
    riche       3 dernières syllabes identiques
    suffisante  2 dernières syllabes identiques
    pauvre      dernière syllabe identique (voyelle + consonnes finales)
    assonance   même dernière voyelle, consonnes finales différentes
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Iterable

from .lexicon import words
from .phonetics import VOWEL_PHONES, Phone
from .syllables import line_phones

NORMALIZE = str.maketrans({"E": "e", "@": "2"})
LEVELS = ("riche", "suffisante", "pauvre", "assonance")


def normalize(syms: str) -> str:
    return syms.translate(NORMALIZE)


def vowel_positions(syms: str) -> list[int]:
    return [k for k, s in enumerate(syms) if s in VOWEL_PHONES]


def tail(syms: str, n: int) -> str | None:
    """Phonèmes depuis la n-ième voyelle en partant de la fin (None si pas assez de syllabes)."""
    pos = vowel_positions(syms)
    if len(pos) < n or n < 1:
        return None
    return normalize(syms[pos[-n]:])


def rhyme_key(text: str, n: int = 1) -> str | None:
    return tail("".join(p.sym for p in line_phones(text)), n)


def vowel_pattern(syms: str, n: int) -> str:
    vs = [normalize(s) for s in syms if s in VOWEL_PHONES]
    return "".join(vs[-n:])


def shared_syllables(a: str, b: str, limit: int = 4) -> int:
    """Nombre de syllabes finales strictement identiques (voyelle + consonnes)."""
    k = 0
    while k < limit and tail(a, k + 1) is not None and tail(a, k + 1) == tail(b, k + 1):
        k += 1
    return k


def shared_vowels(a: str, b: str, limit: int = 4) -> int:
    """Nombre de voyelles finales identiques (assonance multisyllabique)."""
    va = [normalize(s) for s in a if s in VOWEL_PHONES]
    vb = [normalize(s) for s in b if s in VOWEL_PHONES]
    k = 0
    while k < min(limit, len(va), len(vb)) and va[-1 - k] == vb[-1 - k]:
        k += 1
    return k


@dataclass
class Match:
    level: str | None      # riche | suffisante | pauvre | assonance | None
    syllables: int         # syllabes strictement identiques
    vowels: int            # voyelles identiques


def compare(a: str, b: str) -> Match:
    """Compare deux mots ou expressions (texte brut)."""
    pa = "".join(p.sym for p in line_phones(a))
    pb = "".join(p.sym for p in line_phones(b))
    return compare_phonemes(pa, pb)


def compare_phonemes(pa: str, pb: str) -> Match:
    syl = shared_syllables(pa, pb)
    vow = shared_vowels(pa, pb)
    if syl >= 3:
        level = "riche"
    elif syl == 2:
        level = "suffisante"
    elif syl == 1:
        level = "pauvre"
    elif vow >= 1:
        level = "assonance"
    else:
        level = None
    return Match(level, syl, vow)


# ------------------------------------------------------------------------- dictionnaire
@dataclass(frozen=True)
class Entry:
    word: str
    phon: str
    syllables: int
    rank: int


class RhymeIndex:
    """Index en mémoire : dernière voyelle -> entrées. Construit une fois (≈ 1–2 s)."""

    def __init__(self, vocabulary: Iterable[str]):
        self.by_vowel: dict[str, list[Entry]] = {}
        seen_phon: set[str] = set()
        self.size = 0
        for rank, word in enumerate(vocabulary):
            phon = "".join(p.sym for p in line_phones(word))
            n = sum(1 for s in phon if s in VOWEL_PHONES)
            if n == 0:
                continue
            self.size += 1
            if phon in seen_phon:  # homophone moins fréquent : on garde le premier
                continue
            seen_phon.add(phon)
            last = normalize(phon[vowel_positions(phon)[-1]])
            self.by_vowel.setdefault(last, []).append(Entry(word, phon, n, rank))

    def search(self, word: str, syllables: int | None = None, limit: int = 40) -> dict:
        phon = "".join(p.sym for p in line_phones(word))
        result = {"word": word, "phonetic": phon, "syllables": sum(1 for s in phon if s in VOWEL_PHONES),
                  "groups": {lvl: [] for lvl in LEVELS}}
        if not result["syllables"]:
            return result
        last = normalize(phon[vowel_positions(phon)[-1]])
        query_onset = _onset(phon)
        buckets: dict[str, list[tuple]] = {lvl: [] for lvl in LEVELS}
        for e in self.by_vowel.get(last, ()):
            if e.phon == phon or e.word == word.lower():
                continue
            if syllables and (e.syllables != syllables if syllables < 4 else e.syllables < 4):
                continue
            m = compare_phonemes(phon, e.phon)
            if not m.level:
                continue
            support = _onset(e.phon) == query_onset and query_onset != ""
            buckets[m.level].append((-m.vowels, not support, e.rank, e))
        for lvl in LEVELS:
            items = sorted(buckets[lvl], key=lambda t: t[:3])[:limit]
            result["groups"][lvl] = [{"word": t[3].word, "syllables": t[3].syllables, "phonetic": t[3].phon}
                                     for t in items]
        result["total"] = sum(len(b) for b in buckets.values())
        return result


def _onset(phon: str) -> str:
    """Consonne d'appui : la consonne juste avant la dernière voyelle."""
    pos = vowel_positions(phon)
    if not pos or pos[-1] == 0:
        return ""
    prev = phon[pos[-1] - 1]
    return "" if prev in VOWEL_PHONES else prev


_index: RhymeIndex | None = None
_index_lock = threading.Lock()


def index() -> RhymeIndex:
    global _index
    if _index is None:
        with _index_lock:
            if _index is None:
                _index = RhymeIndex(words())
    return _index


def find_rhymes(word: str, syllables: int | None = None, limit: int = 40) -> dict:
    word = (word or "").strip()
    if not word:
        return {"word": "", "phonetic": "", "syllables": 0, "groups": {lvl: [] for lvl in LEVELS}, "total": 0}
    return index().search(word, syllables, limit)


def phones_tail(phs: list[Phone], n: int) -> list[Phone]:
    """Les phonèmes d'une ligne à partir de la n-ième voyelle depuis la fin."""
    pos = [k for k, p in enumerate(phs) if p.sym in VOWEL_PHONES]
    if len(pos) < n:
        return phs
    return phs[pos[-n]:]
