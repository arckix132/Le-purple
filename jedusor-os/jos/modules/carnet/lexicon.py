"""Lexique embarqué : `data/lexique.txt.gz` (fréquences wordfreq) + `data/argot.txt` (éditable)."""
from __future__ import annotations

import gzip
import threading
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"
LEXICON_PATH = DATA / "lexique.txt.gz"
ARGOT_PATH = DATA / "argot.txt"
ARGOT_RANK = 4000  # rang de fréquence donné aux mots d'argot absents de la liste générale
_lock = threading.Lock()


def _read_lines(path: Path, compressed: bool) -> list[str]:
    try:
        opener = gzip.open(path, "rt", encoding="utf-8") if compressed else path.open(encoding="utf-8")
        with opener as fh:
            return [ln.strip().lower() for ln in fh if ln.strip() and not ln.startswith("#")]
    except FileNotFoundError:
        return []


@lru_cache(maxsize=1)
def words() -> tuple[str, ...]:
    """Tous les mots, du plus fréquent au moins fréquent, sans doublon."""
    with _lock:
        base = _read_lines(LEXICON_PATH, True)
        seen = set(base)
        merged = list(base)
        extra = [w for w in dict.fromkeys(_read_lines(ARGOT_PATH, False)) if w not in seen]
        pos = min(ARGOT_RANK, len(merged))
        merged[pos:pos] = extra
        return tuple(merged)


@lru_cache(maxsize=1)
def word_set() -> frozenset[str]:
    return frozenset(words())
