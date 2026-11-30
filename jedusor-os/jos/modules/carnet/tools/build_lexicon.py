"""Construit `data/lexique.txt.gz`, le lexique français du dictionnaire de rimes.

Ce script ne tourne PAS au démarrage de l'app : il sert une fois, à la main, pour régénérer
le fichier commité dans le module. L'app lit ensuite ce fichier hors ligne.

Source : les listes de fréquence françaises du paquet pip `wordfreq` (données sous licence
CC BY-SA 4.0, © Robyn Speer et contributeurs ; voir https://github.com/rspeer/wordfreq).
On télécharge la roue une fois (`pip download --no-deps wordfreq`), on la dézippe, puis :

    python -I jos/modules/carnet/tools/build_lexicon.py chemin/vers/wordfreq/data/large_fr.msgpack.gz

Le fichier produit contient un mot par ligne, du plus fréquent au moins fréquent.
"""
from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

LIMIT = 42_000
OUT = Path(__file__).resolve().parent.parent / "data" / "lexique.txt.gz"
WORD = re.compile(r"^[a-zàâäçéèêëîïôöùûüÿœæ]+(?:-[a-zàâäçéèêëîïôöùûüÿœæ]+)*$")
VOWELS = set("aeiouyàâäéèêëîïôöùûüÿœæ")
KEEP_SHORT = {"a", "à", "y", "ô", "ou", "où", "eu", "en", "on", "un", "et", "es", "il", "le", "la", "je", "tu"}


def _keep(word: str) -> bool:
    if not WORD.match(word):
        return False
    if len(word) < 2 and word not in KEEP_SHORT:
        return False
    if not VOWELS & set(word):
        return False
    if re.search(r"(.)\1\1", word):  # « aaah », « mmmh »
        return False
    if re.search(r"[bcdfghjklmnpqrstvwxz]{5}", word):  # sigles et bruit
        return False
    return True


def read_wordfreq(path: Path) -> list[str]:
    import msgpack  # dépendance de construction uniquement

    with gzip.open(path) as fh:
        data = msgpack.load(fh, raw=False)
    return [w for bucket in data[1:] for w in bucket]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    words = read_wordfreq(Path(argv[1]))
    kept: list[str] = []
    seen: set[str] = set()
    for w in words:
        if w in seen or not _keep(w):
            continue
        seen.add(w)
        kept.append(w)
        if len(kept) >= LIMIT:
            break
    header = "# Lexique Jédusor OS — source : wordfreq (CC BY-SA 4.0), filtré, trié par fréquence\n"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as fh:
        fh.write(header)
        fh.write("\n".join(kept))
        fh.write("\n")
    print(f"{len(kept)} mots -> {OUT} ({OUT.stat().st_size // 1024} Ko)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
