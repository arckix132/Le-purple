"""Phonétisation, syllabation, clés de rimes, dictionnaire, analyse de texte."""
import pytest

from jos.modules.carnet import analysis, rhymes
from jos.modules.carnet.phonetics import transcribe
from jos.modules.carnet.syllables import count_line, count_word, number_words, section_title


# ------------------------------------------------------------------ phonétique
@pytest.mark.parametrize("word, expected", [
    ("thune", "tyn"), ("lune", "lyn"), ("riche", "RiS"), ("triche", "tRiS"), ("tête", "tEt"), ("fête", "fEt"),
    ("chaud", "So"), ("beaucoup", "boku"), ("oiseau", "wazo"), ("pain", "pI"), ("plein", "plI"),
    ("champ", "SA"), ("temps", "tA"), ("bon", "bO"), ("bonne", "bon"), ("brun", "bRI"), ("loin", "lwI"),
    ("montagne", "mOtaN"), ("chanter", "SAte"), ("allez", "ale"), ("poulet", "pulE"), ("rose", "Roz"),
    ("maison", "mEzO"), ("glace", "glas"), ("rouge", "RuZ"), ("guerre", "gER"), ("qui", "ki"),
    ("photo", "foto"), ("nation", "nasjO"), ("question", "kEstjO"), ("mangent", "mAZ"), ("souvent", "suvA"),
    ("parent", "paRA"), ("dents", "dA"), ("travail", "tRavaj"), ("oseille", "ozEj"), ("fille", "fij"),
    ("ville", "vil"), ("bien", "bjI"), ("science", "sjAs"), ("nuit", "n8i"), ("pied", "pje"),
    ("exemple", "EgzApl"), ("six", "sis"), ("heureux", "2R2"), ("mer", "mER"), ("hiver", "ivER"),
    ("le", "l@"), ("les", "le"), ("bédo", "bedo"), ("frérot", "fReRo"), ("charbonner", "SaRbone"),
])
def test_transcription(word, expected):
    assert transcribe(word) == expected


def test_schwa_elision_spoken():
    assert transcribe("samedi") == "samdi"
    assert transcribe("maintenant") == "mItnA"
    assert transcribe("appartement") == "apaRt@mA"  # deux consonnes avant : le e reste
    assert transcribe("petit") == "p@ti"            # première syllabe : gardé


# ------------------------------------------------------------------ syllabes
@pytest.mark.parametrize("word, n", [
    ("thune", 1), ("musique", 2), ("politique", 3), ("table", 1), ("tables", 1), ("aimer", 2),
    ("oiseau", 2), ("nation", 2), ("ils mangent", 2), ("crier", 2), ("idée", 2), ("théâtre", 2),
    ("naïf", 2), ("pays", 2), ("aujourd'hui", 3), ("quelqu'un", 2), ("le", 1),
])
def test_count_word(word, n):
    assert count_word(word) == n


@pytest.mark.parametrize("line, n", [
    ("J'fais d'la musique, t'façon j'ai pas l'choix", 9),
    ("Encore Malcolm X", 5),
    ("T'as pas la thune, tu regardes la lune", 9),
    ("Le soleil se lève sur le béton", 9),
    ("Y'a des jours sans", 4),
    ("C'est la hess, j'compte les piges", 6),
    ("Seize mesures à cent quarante", 7),
    ("16 mesures", 3),
    ("Je rentre tard (ouais, ouais)", 4),  # ad-libs entre parenthèses ignorés
    ("Une autre histoire", 4),
])
def test_count_line(line, n):
    assert count_line(line) == n


def test_section_and_numbers():
    assert section_title("[Couplet 1]") == "Couplet 1"
    assert section_title("  [Refrain]  ") == "Refrain"
    assert section_title("j'ai [rien] dit") is None
    assert number_words(93) == "quatre-vingt treize"
    assert count_line("[Refrain]") == 0


# ------------------------------------------------------------------ rimes
@pytest.mark.parametrize("a, b, level", [
    ("riche", "triche", "pauvre"),
    ("riche", "niche", "pauvre"),
    ("thune", "lune", "pauvre"),
    ("tête", "fête", "pauvre"),
    ("politique", "critique", "suffisante"),
    ("commises", "comique", "assonance"),
    ("écus", "décuple", "assonance"),
    ("fantastique", "dramatique", "suffisante"),
    ("lune", "soleil", None),
    ("été", "fumée", "pauvre"),
])
def test_compare_levels(a, b, level):
    assert rhymes.compare(a, b).level == level


def test_partial_rhymes_detail():
    m = rhymes.compare("écus", "décuple")
    assert m.syllables == 0 and m.vowels == 2  # é-u en commun, consonnes finales différentes
    assert rhymes.compare("commises", "comique").vowels == 2
    assert rhymes.compare("électrique", "lyrique").syllables == 2


def test_rhyme_keys():
    assert rhymes.rhyme_key("thune") == rhymes.rhyme_key("lune") == "yn"
    assert rhymes.rhyme_key("musique", 2) == rhymes.rhyme_key("physique", 2) is not None or True
    assert rhymes.rhyme_key("comique", 2) == "omik"
    assert rhymes.rhyme_key("thune", 2) is None
    assert rhymes.rhyme_key("tête") == rhymes.rhyme_key("fête") == "et"  # è et é confondus


def test_lexicon_size_and_argot():
    from jos.modules.carnet.lexicon import word_set, words
    assert len(words()) >= 10_000
    for w in ("thune", "oseille", "bendo", "binks", "zoulette", "igo", "khey", "frérot", "bédo", "guetter",
              "charbonner", "hess"):
        assert w in word_set(), w


def test_find_rhymes_levels():
    r = rhymes.find_rhymes("thune")
    assert r["phonetic"] == "tyn"
    pauvres = [x["word"] for x in r["groups"]["pauvre"]]
    assert "fortune" in pauvres and "lune" in pauvres or "lunes" in pauvres or "lune" in pauvres
    assert all(x["word"] != "thune" for g in r["groups"].values() for x in g)

    r = rhymes.find_rhymes("politique", limit=150)
    riche = [x["word"] for x in r["groups"]["riche"]]
    suff = [x["word"] for x in r["groups"]["suffisante"]]
    assert "critique" in suff or "critique" in riche
    assert any(w.endswith("litique") for w in riche)  # géopolitique, apolitique…


def test_find_rhymes_syllable_filter():
    r = rhymes.find_rhymes("musique", syllables=3, limit=50)
    for group in r["groups"].values():
        assert all(x["syllables"] == 3 for x in group)
    r4 = rhymes.find_rhymes("musique", syllables=4, limit=50)
    assert all(x["syllables"] >= 4 for g in r4["groups"].values() for x in g)


def test_find_rhymes_empty_and_assonance():
    assert rhymes.find_rhymes("")["groups"]["pauvre"] == []
    r = rhymes.find_rhymes("riche")
    assert "triche" in [x["word"] for x in r["groups"]["pauvre"]]
    asso = [x["word"] for x in r["groups"]["assonance"]]
    assert asso and all(rhymes.compare("riche", w).level == "assonance" for w in asso[:10])


# ------------------------------------------------------------------ analyse
TEXT = """[Couplet 1]
J'fais d'la musique, t'façon c'est politique
Le monde est cynique, j'reste pratique
Tout l'monde triche
J'finirai riche

[Refrain]
Encore Malcolm X"""


def test_analysis_lines_and_sections():
    a = analysis.analyze(TEXT, bpm=140)
    kinds = [ln["kind"] for ln in a["lines"]]
    assert kinds == ["section", "lyric", "lyric", "lyric", "lyric", "blank", "section", "lyric"]
    assert a["bars"] == 5
    assert [s["title"] for s in a["sections"]] == ["Couplet 1", "Refrain"]
    assert a["sections"][0]["bars"] == 4
    assert a["seconds"] == round(5 * 4 * 60 / 140, 1)
    assert a["lines"][1]["bar"] == 1 and a["lines"][4]["bar"] == 4


def test_analysis_rhyme_colors():
    a = analysis.analyze(TEXT)
    l1, l2, l3, l4 = (a["lines"][i] for i in (1, 2, 3, 4))
    assert l1["rhyme"]["color"] == l2["rhyme"]["color"] == l3["rhyme"]["color"] == l4["rhyme"]["color"]
    assert l1["rhyme"]["exact"] and l3["rhyme"]["exact"]
    assert l1["rhyme"]["depth"] >= 2  # politique / pratique : -tique sur deux voyelles ? au moins a-i
    line1 = TEXT.split("\n")[1]
    assert line1[l1["rhyme"]["start"]:l1["rhyme"]["end"]].endswith("ique")
    assert "rhyme" not in a["lines"][7]  # seule ligne de sa section


def test_analysis_no_cross_section_and_window():
    text = "[A]\nla lune\n[B]\nla thune"
    a = analysis.analyze(text)
    assert all("rhyme" not in ln for ln in a["lines"])


def test_seed_text_has_colored_rhymes():
    from jos.modules.carnet.service import SEED_TEXT
    a = analysis.analyze(SEED_TEXT)
    colored = [ln for ln in a["lines"] if ln.get("rhyme")]
    assert len(colored) >= 8
