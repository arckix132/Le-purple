"""Analyse d'un texte pour l'éditeur : syllabes par ligne, sections, couleurs de rimes, flow.

Coloration : la couleur d'une fin de vers dépend de sa dernière voyelle (même son = même
couleur partout dans le texte). Une ligne n'est colorée que si une autre ligne de la même
section, à 6 vers au plus, partage ce son. On marque aussi la profondeur (nombre de syllabes
finales dont les voyelles concordent, jusqu'à 4 : rime multisyllabique) et si la rime est
exacte (voyelle + consonnes finales) ou une simple assonance.
"""
from __future__ import annotations

from .phonetics import VOWEL_PHONES
from .rhymes import normalize
from .syllables import line_phones, section_title

WINDOW = 6
PALETTE_SIZE = 8
# ordre de couleur fixe par son : deux textes différents gardent les mêmes teintes
COLOR_ORDER = "iaeoyuA2OIE@"


def _color(vowel: str) -> int:
    k = COLOR_ORDER.find(vowel)
    return (k if k >= 0 else len(COLOR_ORDER)) % PALETTE_SIZE


def analyze(text: str, bpm: float | None = None) -> dict:
    raw_lines = (text or "").split("\n")
    lines = []
    sections = []
    current = {"title": None, "index": 0, "line": 0, "bars": 0, "syllables": 0}
    section_idx = 0
    for i, line in enumerate(raw_lines):
        title = section_title(line)
        if title is not None:
            if current["bars"] or current["title"]:
                sections.append(current)
            section_idx += 1
            current = {"title": title, "index": section_idx, "line": i, "bars": 0, "syllables": 0}
            lines.append({"i": i, "kind": "section", "title": title, "syllables": 0, "section": section_idx})
            continue
        if not line.strip():
            lines.append({"i": i, "kind": "blank", "syllables": 0, "section": section_idx})
            continue
        phs = line_phones(line)
        syl = sum(1 for p in phs if p.sym in VOWEL_PHONES)
        current["bars"] += 1
        current["syllables"] += syl
        lines.append({"i": i, "kind": "lyric", "syllables": syl, "section": section_idx,
                      "bar": current["bars"], "_phones": phs})
    if current["bars"] or current["title"]:
        sections.append(current)

    _color_rhymes([ln for ln in lines if ln["kind"] == "lyric"])

    for ln in lines:
        ln.pop("_phones", None)
    for s in sections:
        s["avg_syllables"] = round(s["syllables"] / s["bars"], 1) if s["bars"] else 0
        if bpm:
            s["seconds"] = round(s["bars"] * 4 * 60 / bpm, 1)
            s["syllables_per_second"] = round(s["syllables"] / s["seconds"], 2) if s["seconds"] else 0
    bars = sum(s["bars"] for s in sections)
    total_syl = sum(s["syllables"] for s in sections)
    return {
        "lines": lines,
        "sections": sections,
        "bars": bars,
        "syllables": total_syl,
        "avg_syllables": round(total_syl / bars, 1) if bars else 0,
        "seconds": round(bars * 4 * 60 / bpm, 1) if bpm else None,
    }


def _vowels(phs) -> list:
    return [p for p in phs if p.sym in VOWEL_PHONES]


def _color_rhymes(lyrics: list[dict]) -> None:
    for ln in lyrics:
        vs = _vowels(ln["_phones"])
        ln["_v"] = [normalize(p.sym) for p in vs]
        ln["_vp"] = vs
        syms = "".join(p.sym for p in ln["_phones"])
        pos = [k for k, s in enumerate(syms) if s in VOWEL_PHONES]
        ln["_coda"] = normalize(syms[pos[-1] + 1:]) if pos else None
    for a_idx, a in enumerate(lyrics):
        if not a["_v"]:
            continue
        best_depth, exact = 0, False
        for b_idx in range(max(0, a_idx - WINDOW), min(len(lyrics), a_idx + WINDOW + 1)):
            b = lyrics[b_idx]
            if b_idx == a_idx or b["section"] != a["section"] or not b["_v"]:
                continue
            if b["_v"][-1] != a["_v"][-1]:
                continue
            depth = 0
            while depth < min(4, len(a["_v"]), len(b["_v"])) and a["_v"][-1 - depth] == b["_v"][-1 - depth]:
                depth += 1
            same_coda = a["_coda"] == b["_coda"]
            if (depth, same_coda) > (best_depth, exact):
                best_depth, exact = depth, same_coda
        if best_depth:
            start_phone = a["_vp"][-best_depth]
            end = max(p.end for p in a["_phones"])
            a["rhyme"] = {"color": _color(a["_v"][-1]), "depth": best_depth, "exact": exact,
                          "start": start_phone.start, "end": end}
    for ln in lyrics:
        for k in ("_v", "_vp", "_coda"):
            ln.pop(k, None)
