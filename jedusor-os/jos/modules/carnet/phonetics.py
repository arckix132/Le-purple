"""Phonétisation française simplifiée (graphème -> phonème), faite maison.

Le but n'est pas une transcription API parfaite mais une transcription assez fiable pour
comparer des fins de vers et compter les syllabes « à l'oral » comme un rappeur.

Alphabet (un caractère par phonème) :

    voyelles   a  e (é)  E (è)  i  o  u (ou)  y (u)  2 (eu)  @ (e muet prononcé)
    nasales    A (an/en)  I (in/ain/un)  O (on)
    semi-voy.  j (yod)  w (oi, oui)  8 (ui)
    consonnes  p b t d k g f v s z S (ch) Z (j) m n N (gn) G (ng) l R

Chaque phonème garde la position des lettres qui l'ont produit, pour pouvoir colorer
exactement le morceau de texte qui rime.
"""
from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple


class Phone(NamedTuple):
    sym: str
    start: int  # index (inclus) dans le mot d'origine
    end: int    # index (exclu)


VOWEL_PHONES = frozenset("aeEiouy2@AIO")
VOWEL_LETTERS = frozenset("aeiouyàâäéèêëîïôöùûüÿ")
FRONT = frozenset("eiyéèêë")           # c et g « doux » devant ces lettres
OBSTRUENTS = frozenset("bcdfgkptv")    # consonne + r/l forment une attaque (« cr », « pl »)
CONSONANT_DIGRAPHS = ("ch", "ph", "th", "gn", "sh", "rh", "kh")

# --------------------------------------------------------------------------- exceptions
# Mots irréguliers ou anglicismes du rap : transcription complète imposée.
EXCEPTIONS: dict[str, str] = {
    # mots-outils et formes très fréquentes
    "est": "E", "et": "e", "es": "E", "les": "le", "des": "de", "mes": "me", "tes": "te", "ses": "se",
    "ces": "se", "eu": "y", "eue": "y", "eus": "y", "eut": "y", "eûmes": "ym", "eurent": "yR",
    "monsieur": "m@sj2", "messieurs": "mesj2", "femme": "fam", "femmes": "fam", "second": "s@gO",
    "seconde": "s@gOd", "oignon": "oNO", "aujourd": "oZuRd", "aujourd'hui": "oZuRd8i",
    "fils": "fis", "os": "os", "plus": "ply", "tous": "tus", "sept": "sEt", "huit": "8it", "vingt": "vI",
    "dix": "dis", "six": "sis", "cinq": "sIk", "mille": "mil", "ville": "vil", "villes": "vil",
    "village": "vilaZ", "villages": "vilaZ", "tranquille": "tRAkil", "tranquilles": "tRAkil",
    "million": "miljO", "millions": "miljO", "milliard": "miljaR", "milliards": "miljaR",
    "lille": "lil", "pupille": "pypil", "fusil": "fyzi", "gentil": "ZAti", "outil": "uti", "outils": "uti",
    "sourcil": "suRsi", "persil": "pERsi", "nombril": "nObRi", "août": "ut", "pays": "pEi",
    "abbaye": "abEi", "aiguille": "eg8ij", "écho": "eko", "chorale": "koRal", "orchestre": "oRkEstR",
    "christ": "kRist", "jésus": "Zezy", "chaos": "kao", "chœur": "k2R", "choeur": "k2R", "chrome": "kRom",
    "hier": "jER", "fier": "fjER", "fière": "fjER", "cher": "SER", "chers": "SER", "mer": "mER", "fer": "fER",
    "ver": "vER", "vers": "vER", "enfer": "AfER", "hiver": "ivER", "amer": "amER", "super": "sypER",
    "cancer": "kAsER", "laser": "lazER", "poker": "pokER", "hamster": "amstER", "gangster": "gAgstER",
    "gangsters": "gAgstER", "revolver": "RevolvER", "leader": "lid2R", "dealer": "dil2R",
    "dealers": "dil2R", "dealeur": "dil2R", "dealeurs": "dil2R", "rappeur": "Rap2R", "ennemi": "Enmi",
    "ennemis": "Enmi", "examen": "EgzamI", "abdomen": "abdomEn", "amen": "amEn", "pollen": "polEn",
    "gluten": "glytEn", "album": "albom", "albums": "albom", "parfum": "paRfI", "parfums": "paRfI",
    "oeil": "2j", "œil": "2j", "yeux": "j2", "clef": "kle", "clefs": "kle", "cerf": "sER", "nerf": "nER",
    "nerfs": "nER", "boeufs": "b2", "bœufs": "b2", "oeufs": "2", "œufs": "2", "corps": "koR",
    "temps": "tA", "doigt": "dwa", "doigts": "dwa", "respect": "REspE", "aspect": "aspE",
    "suspect": "syspE", "instinct": "IstI", "distinct": "distI", "prompt": "pRO", "exempt": "EgzA",
    "sud": "syd", "est-ce": "Es", "qu'est-ce": "kEs", "y'a": "ja", "ya": "ja", "faisons": "f@zO",
    "faisait": "f@zE", "faisaient": "f@zE", "faisant": "f@zA", "solennel": "solanEl",
    "œuvre": "2vR", "oeuvre": "2vR", "sœur": "s2R", "soeur": "s2R", "cœur": "k2R", "coeur": "k2R",
    "nœud": "n2", "noeud": "n2", "mœurs": "m2R", "moeurs": "m2R", "rer": "ER2ER", "psg": "peEsZe",
    "rsa": "ERsa", "smic": "smik", "tmax": "timaks", "mcdo": "mEkdo",
    "ient-cli": "jAkli", "808": "8it@sA8it",
    # anglicismes et vocabulaire rap
    "street": "stRit", "streets": "stRit", "beat": "bit", "beats": "bit", "feat": "fit", "feats": "fit",
    "featuring": "fitS@RiG", "flow": "flo", "flows": "flo", "show": "So", "shows": "So",
    "showcase": "Sokez", "money": "mone", "baby": "bebi", "cool": "kul", "yeah": "jE", "game": "gEm",
    "team": "tim", "deal": "dil", "gang": "gAg", "gangs": "gAg", "cash": "kaS", "fresh": "fRES",
    "swag": "swag", "bling": "bliG", "clean": "klin", "crew": "kRu", "punchline": "p2nSlajn",
    "punchlines": "p2nSlajn", "punch": "p2nS", "freestyle": "fRistajl", "freestyles": "fRistajl",
    "week-end": "wikEnd", "hood": "ud", "squad": "skwad", "shit": "Sit", "joint": "ZwI", "joints": "ZwI",
    "bendo": "bEndo", "binks": "binks", "igo": "igo", "khey": "kE", "kheys": "kE", "wesh": "wES",
    "hess": "Es", "la hess": "laEs", "hessa": "Esa", "seum": "s2m", "tieks": "tjEk",
    "business": "biznEs", "bizness": "biznEs", "biz": "biz", "buzz": "b2z", "fast food": "fastfud",
    "open mic": "opEnmajk", "mic": "majk", "cypher": "sajf2R", "haters": "Et2R", "fans": "fan",
    "rap": "Rap", "kick": "kik", "kickeur": "kik2R", "kicker": "kik2R", "kicke": "kik", "snare": "snER",
    "sample": "sampl", "sampler": "sampl2R", "streaming": "stRimiG", "stream": "stRim",
    "streams": "stRim", "spotify": "spotifaj", "nike": "najk", "air max": "ERmaks", "henny": "Eni",
    "whisky": "wiski", "vodka": "vodka", "lean": "lin", "purple": "p2Rp2l", "tacos": "takos",
    "kebab": "kebab", "snack": "snak", "scooter": "skut2R", "jogging": "dZogiG", "cagoule": "kagul",
    "chicha": "SiSa", "malcolm": "malkolm", "jédusor": "ZedyzoR", "smala": "smala", "mektoub": "mEktub",
    "inchallah": "inSala", "wallah": "wala", "starfoullah": "staRfula", "bsahtek": "bsatEk",
    "zahef": "zaEf", "zehef": "zeEf", "babtou": "babtu", "feuj": "f2Z", "meuf": "m2f", "meufs": "m2f",
    "keum": "k2m", "teuf": "t2f", "teufs": "t2f", "reuf": "R2f", "reufs": "R2f", "reum": "R2m",
    "tèj": "tEZ", "chelou": "S@lu", "relou": "R@lu", "ouf": "uf", "oufs": "uf", "srab": "sRab",
    "sah": "sa", "tchop": "tSop", "tchoper": "tSope", "gova": "gova", "keuf": "k2f", "keufs": "k2f",
    "schmitt": "Smit", "gav": "gav", "chtar": "Star", "hebs": "Ebs", "michto": "miSto", "tchoin": "tSwI",
    "tchoins": "tSwI", "bicrave": "bikRav", "plavon": "plavO", "benef": "benEf", "bénef": "benEf",
    "tox": "toks", "khapta": "kapta", "gadjo": "gadZo", "gadji": "gadZi", "dar": "daR", "scred": "skREd",
    "scredi": "skREdi", "bled": "blEd", "blédard": "bledaR", "aïd": "aid", "mskine": "mskin",
    "miskine": "miskin", "kilo": "kilo", "kilos": "kilo", "covid": "kovid", "internet": "ItERnEt",
    "net": "nEt", "brut": "bRyt", "chut": "Syt", "zut": "zyt", "ouest": "wEst", "but": "byt",
    "scout": "skut", "foot": "fut", "short": "SoRt", "flirt": "fl2Rt", "test": "tEst", "toast": "tost",
    "spot": "spot", "cut": "k2t", "kit": "kit", "hit": "it", "tweet": "twit", "yaourt": "jauRt",
    "mazout": "mazut", "granit": "gRanit", "transit": "tRAzit", "déficit": "defisit",
}

# ---------------------------------------------------------------- finales muettes / sonores
S_PRONOUNCED = {
    "as", "atlas", "hélas", "pancréas", "vasistas", "stras", "ours", "mars", "mœurs", "sens", "contresens",
    "bus", "autobus", "virus", "bonus", "campus", "cactus", "terminus", "consensus", "processus", "blocus",
    "rébus", "tonus", "lotus", "papyrus", "cursus", "humus", "mucus", "sinus", "minus", "focus", "chorus",
    "hiatus", "angélus", "anus", "fœtus", "foetus", "vénus", "us", "lis", "bis", "iris", "oasis", "tennis",
    "jadis", "maïs", "cassis", "pubis", "tournevis", "lapis", "albatros", "rhinocéros", "pathos", "cosmos",
    "tétanos", "mérinos", "rhinos", "thermos", "ethos", "logos", "aloès", "palmarès", "hadès", "agnès",
    "x", "bis", "métis", "gratis", "volubilis", "myosotis", "express", "process", "stress", "boss", "miss",
    "mess", "fitness", "business", "bizness", "plus-que", "sus", "ras", "pus", "obus", "abribus", "airbus",
    "omnibus", "rictus", "fœhn", "tous", "kermès", "cortès", "ibis", "mantis", "cannabis", "hammams",
    "calvados", "kudos", "tacos", "nachos", "binks", "hebs",
}
X_PRONOUNCED = {"index", "lynx", "sphinx", "silex", "latex", "thorax", "fax", "box", "max", "mix", "fix",
                "relax", "duplex", "larynx", "pharynx", "phénix", "codex", "vortex", "kleenex", "rolex", "tmax",
                "durex", "matrix", "triplex", "ex", "tex", "rex", "lux", "flux", "influx", "reflux", "onyx", "sax"}
ER_PRONOUNCED = {"mer", "fer", "ver", "cher", "fier", "hier", "hiver", "enfer", "amer", "super", "cancer",
                 "laser", "poker", "hamster", "gangster", "revolver", "leader", "bitter", "starter", "master",
                 "poster", "roller", "joker", "rocker", "hacker", "flipper", "cluster", "blister", "thriller",
                 "bunker", "freezer", "cocker", "docker", "reporter", "speaker", "manager", "challenger",
                 "boomer", "rapper", "dealer", "biker", "cutter", "trader", "loser", "player", "mixer",
                 "gober", "steamer", "kärcher", "karcher", "der", "ter", "sweater", "spencer", "esther",
                 "jupiter", "lucifer", "magister", "auster", "eider", "pull-over", "badder", "éther",
                 "geyser", "stathouder", "quaker", "scooter", "chester", "partner", "converter"}
T_PRONOUNCED = {"net", "brut", "chut", "dot", "fat", "mat", "rapt", "scout", "zut", "ouest", "huit", "sept",
                "christ", "internet", "kit", "hit", "tweet", "but", "transit", "déficit", "accessit", "mazout",
                "yaourt", "foot", "short", "flirt", "spot", "cut", "set", "jet", "chat-bot", "bot", "robot-",
                "granit", "prurit", "coït", "mammouth", "bath", "lot-", "watt", "volt", "kilowatt", "skate",
                "spirit", "sprint", "toast", "pickpocket", "basket", "ticket-", "cricket", "racket", "rocket",
                "market", "jacket", "budget", "gadget", "bracelet-", "fret", "ket", "zest", "lest", "rut", "fat",
                "smart", "start", "kart", "art-", "heart", "beat", "feat", "street", "tweet", "shoot", "boost",
                "toast", "boot", "flat", "chut", "brut", "dribble-", "luth", "bermuda-", "zénith", "aneth"}
D_PRONOUNCED = {"sud", "bled", "david", "raid", "stand", "bad", "lead", "food", "hood", "kid", "skid",
                "squad", "hard", "board", "skateboard", "snowboard", "week-end", "weekend", "plaid", "lad",
                "rad", "djihad", "jihad", "caïd", "aïd", "baobab-", "sid", "fred", "ted", "ad", "red", "bold",
                "gold", "cold", "trend", "rand", "land", "band", "grand-", "hold", "world", "nord-", "cid",
                "tchad", "ohad", "covid", "oued", "barmaid", "celluloïd", "lipid", "pad", "ipad", "send",
                "mod", "god", "lord", "word", "hood"}
P_MUTE = {"trop", "galop", "sirop", "drap", "sparadrap", "beaucoup", "coup", "loup", "contrecoup", "camp",
          "champ", "contrechamp", "croup", "sirop", "estoup"}
C_MUTE = {"tabac", "estomac", "porc", "caoutchouc", "croc", "escroc", "accroc", "clerc", "marc", "cric",
          "broc", "raccroc", "blanc", "franc", "banc", "flanc", "tronc", "jonc", "ajonc", "almanach"}
L_MUTE = {"gentil", "outil", "fusil", "sourcil", "persil", "nombril", "cul", "soûl", "saoul", "pouls",
          "chenil", "coutil", "fournil"}
F_MUTE = {"clef", "cerf", "nerf", "chef-d'œuvre"}
Z_MUTE = {"riz", "raz"}
G_PRONOUNCED = {"gang", "bang", "boomerang", "grog", "gag", "zig", "zigzag", "bug", "blog", "joug", "erg",
                "iceberg", "hamburger", "smog", "gong", "ping", "pong", "ping-pong", "slang", "boing", "thug",
                "drug", "plug", "swag", "big", "dog", "hotdog", "bulldog", "mig", "lag", "tag", "bag",
                "sandwich-", "grigrig", "king", "kong", "ring", "bling", "string", "swing", "sing", "song"}
H_KEEP_BEFORE = frozenset("cs")  # « -ch », « -sh » finals : le h n'est pas muet, il fait partie du son
ENT_NOT_VERB = {
    "souvent", "argent", "agent", "sergent", "régent", "urgent", "client", "patient", "orient", "parent",
    "couvent", "accent", "talent", "content", "absent", "présent", "serpent", "torrent", "dent", "vent",
    "cent", "lent", "sent", "ment", "trident", "prudent", "évident", "excellent", "différent", "fréquent",
    "équivalent", "adolescent", "innocent", "décent", "récent", "intelligent", "négligent", "diligent",
    "violent", "insolent", "indulgent", "exigent", "contingent", "détergent", "résident", "président",
    "accident", "incident", "occident", "confident", "dissident", "ardent", "strident", "impudent",
    "imprudent", "impatient", "conscient", "inconscient", "omniscient", "efficient", "coefficient",
    "quotient", "récipient", "ingrédient", "expédient", "inconvénient", "émollient", "auparavant",
    "pendent", "consent", "ressent", "pressent", "dément", "repent", "dolent", "fluent", "affluent",
    "confluent", "influent", "onguent", "fervent", "survent", "paravent", "auvent", "event", "silent",
    "parent", "apparent", "transparent", "adhérent", "cohérent", "incohérent", "inhérent", "référent",
    "concurrent", "récurrent", "succulent", "opulent", "turbulent", "virulent", "purulent", "fraudulent",
    "corpulent", "somnolent", "équivalent", "ambivalent", "polyvalent", "pertinent", "impertinent",
    "continent", "permanent", "imminent", "éminent", "proéminent", "abstinent", "incontinent",
    "compétent", "incompétent", "latent", "patent", "omnipotent", "impotent", "pénitent", "intermittent",
    "mécontent", "malcontent", "décadent", "antécédent", "précédent", "ascendant", "descendant",
    "excédent", "indécent", "éloquent", "délinquant", "subséquent", "conséquent", "fréquent",
    "grandiloquent", "évent", "advent", "sapient", "client", "orient", "convent",
}
MENT_VERBS = {
    "aiment", "sèment", "fument", "dorment", "ferment", "affirment", "riment", "priment", "expriment",
    "impriment", "suppriment", "compriment", "répriment", "oppriment", "déprime", "estiment", "animent",
    "calment", "filment", "liment", "triment", "déciment", "chôment", "consument", "parfument", "assument",
    "résument", "allument", "enrhument", "endorment", "enferment", "confirment", "infirment", "arment",
    "désarment", "alarment", "charment", "forment", "transforment", "informent", "réforment",
    "conforment", "déforment", "germent", "ferment", "referment", "renferment", "frément", "abîment",
    "aiment", "raniment", "réaniment", "écument", "inhument", "exhument", "hument", "brûment", "gomment",
    "nomment", "dénomment", "surnomment", "renomment", "assomment", "consomment", "somment", "chôment",
    "rament", "proclament", "réclament", "déclament", "acclament", "blâment", "clament", "trament",
    "enflamment", "affament", "diffament", "entament", "embaument", "parsèment", "essaiment", "sèment",
    "dépriment", "s'aiment", "trament", "griment", "friment", "riment", "liment", "étament", "rement",
    "fument", "plument", "déplument", "rallument", "inhument", "costument", "légitiment", "victiment",
    "intiment", "subliment",
}
IL_L_WORDS = {"ville", "villes", "mille", "milles", "tranquille", "tranquilles", "village", "villages",
              "villa", "villas", "lille", "bacille", "pupille", "distiller", "osciller", "oscille",
              "million", "millions", "milliard", "milliards", "millier", "milliers", "millénaire",
              "villageois", "tranquillité", "tranquillement", "capillaire", "pupilles", "cyrillique",
              "vaudeville", "bidonville", "distille", "instiller", "scintille", "codicille", "achille",
              "sibylle", "imbécile-"}
CH_K_PARTS = ("chor", "chao", "écho", "orchestr", "psych", "tech", "archéo", "charism", "eucharist",
              "chiropr", "lichen", "chrom", "chron", "chlor", "chris", "christ", "orchid", "chiroptère",
              "archange", "archaï", "chianti")
IENT_NOUNS = {"client", "clients", "patient", "patients", "orient", "conscient", "inconscient",
              "impatient", "quotient", "récipient", "ingrédient", "expédient", "inconvénient",
              "efficient", "coefficient", "omniscient", "émollient", "science"}


def _has_vowel(s: str) -> bool:
    """Lettre voyelle prononçable, en ignorant le u de « qu » / « gu » devant voyelle."""
    for i, ch in enumerate(s):
        if ch in VOWEL_LETTERS:
            if ch == "u" and i > 0 and s[i - 1] in "qg" and i + 1 < len(s) and s[i + 1] in VOWEL_LETTERS:
                continue
            if ch == "u" and i > 0 and s[i - 1] == "q":
                continue
            return True
    return False


def _known_words() -> frozenset[str]:
    try:
        from .lexicon import word_set
        return word_set()
    except Exception:  # lexique absent : on se contente des listes
        return frozenset()


def _verbal_ent(w: str) -> bool:
    """« ils mangent » (muet) vs « le vent », « souvent » (nasale)."""
    if w in ENT_NOT_VERB:
        return False
    if not _has_vowel(w[:-3]):
        return False
    if w.endswith("ment"):
        return w in MENT_VERBS
    if w.endswith("ient"):
        return not w.endswith(("vient", "tient"))
    known = _known_words()
    if known and (w + "s" in known or w + "e" in known):
        return False  # « violents », « contente » : adjectif ou nom
    return True


def _s_pronounced(w: str) -> bool:
    if w in S_PRONOUNCED:
        return True
    return w.endswith("ss")


def _x_mute(w: str) -> bool:
    if w in X_PRONOUNCED:
        return False
    if w.endswith(("aux", "eux", "oux", "oix", "aix", "ix", "eaux")):
        return True
    if w.endswith(("ax", "ex", "ox", "ux", "yx", "nx")):
        return False
    return True


def _final_consonant(stem: str) -> tuple[bool, str | None]:
    """La consonne finale du radical est-elle muette ? Si oui, timbre du « e » qui la précède."""
    c = stem[-1]
    prev = stem[-2] if len(stem) > 1 else ""
    if c == "r":
        if prev == "e" and len(stem) > 3 and stem not in ER_PRONOUNCED:
            return True, "e"  # manger, papier
        return False, None
    if c == "z":
        if prev == "e":
            return True, "e"  # chez, assez
        return (True, None) if stem in Z_MUTE else (False, None)
    if c == "d":
        if stem in D_PRONOUNCED:
            return False, None
        return True, ("e" if prev == "e" else None)  # pied ; grand, nord
    if c == "t":
        if stem in T_PRONOUNCED or (stem.endswith(("ct", "st", "pt")) and len(stem) > 3):
            return False, None
        return True, ("E" if prev == "e" else None)  # poulet ; fort, chat
    if c == "p":
        if stem in P_MUTE or prev == "m" or stem.endswith("oup"):
            return True, None
        return False, None
    if c == "g":
        if stem in G_PRONOUNCED:
            return False, None
        if stem.endswith("ing") and len(stem) >= 4 and stem[-4] not in VOWEL_LETTERS:
            return False, None  # parking
        if prev == "n" or stem in ("bourg", "faubourg", "legs"):
            return True, None
        return False, None
    if c == "c":
        if stem in ("donc", "zinc"):
            return False, None
        if stem in C_MUTE or prev == "n":
            return True, None
        return False, None
    if c == "b":
        return (True, None) if stem.endswith("mb") else (False, None)
    if c == "f":
        return (True, "e") if stem in F_MUTE else (False, None)
    if c == "l":
        return (True, None) if stem in L_MUTE else (False, None)
    if c == "h":
        return (False, None) if prev in H_KEEP_BEFORE else (True, None)
    return False, None


def _final(w: str) -> tuple[int, dict[int, str]]:
    """Calcule la fin prononcée du mot : les lettres d'index >= end sont muettes.

    Renvoie aussi des timbres imposés pour certains « e » (poulet -> E, chanter -> e, les -> e, le -> @).
    """
    n = len(w)
    end = n
    override: dict[int, str] = {}
    stripped = False
    last = w[-1]
    if last == "s" and not _s_pronounced(w) and n > 1:
        end -= 1
        stripped = True
    elif last == "x" and _x_mute(w) and n > 1:
        end -= 1
        stripped = True
    if not stripped and n > 3 and w.endswith("ent") and _verbal_ent(w):
        return n - 3, override
    if end == 0:
        return end, override
    stem = w[:end]
    c = stem[-1]
    if c == "e":
        if _has_vowel(stem[:-1]):
            end -= 1  # e muet final : table, tables
        else:
            override[end - 1] = "e" if stripped else "@"  # les, des / le, de, que
        return end, override
    if c not in VOWEL_LETTERS and c not in "mn" and len(stem) > 1:
        mute, timbre = _final_consonant(stem)
        if mute:
            end -= 1
            if timbre and end > 0 and w[end - 1] == "e":
                override[end - 1] = timbre
    return end, override


def _is_nasal(w: str, j: int) -> bool:
    """w[j] est un n/m qui suit une voyelle : forme-t-il une voyelle nasale ?"""
    if j >= len(w) or w[j] not in "nm":
        return False
    nxt = w[j + 1] if j + 1 < len(w) else ""
    if nxt == "":
        return True
    if nxt in VOWEL_LETTERS or nxt in "nmh":
        return False
    return True


def _consonant_units(s: str) -> list[str]:
    units, k = [], 0
    while k < len(s):
        if s[k:k + 2] in CONSONANT_DIGRAPHS:
            units.append(s[k:k + 2])
            k += 2
        elif k + 1 < len(s) and s[k] == s[k + 1]:
            units.append(s[k:k + 2])
            k += 2
        else:
            units.append(s[k])
            k += 1
    return units


def _plain_e(w: str, i: int, end: int) -> str | None:
    """Timbre d'un « e » sans accent qui n'appartient à aucun digramme. None = muet."""
    j = i + 1
    while j < len(w) and w[j] not in VOWEL_LETTERS:
        j += 1
    cons = w[i + 1:j]
    if w[i + 1:i + 2] == "x":
        return "E"
    if j >= end:  # plus de voyelle prononcée derrière : e + consonne finale (sel, bec, ouest)
        return "E" if cons else "@"
    units = _consonant_units(cons)
    if not units:
        return "e"
    prev = w[i - 1] if i > 0 else ""
    if len(units) == 1 and len(units[0]) == 1 or units[0] in CONSONANT_DIGRAPHS and len(units) == 1:
        if prev in VOWEL_LETTERS and i > 0:
            return None  # remerciement, dévouement, gaieté
        return "@"
    if len(units) == 2 and units[0] in OBSTRUENTS and units[1] in ("r", "l"):
        return "@"  # secret, reflet
    return "E"  # terre, belle, reste, merci


def _g2p(w: str, elided: bool = False) -> list[Phone]:
    """Cœur de la conversion. `w` est en minuscules, sans apostrophe ni tiret."""
    n = len(w)
    if n == 0:
        return []
    if elided:
        end, override = n, {}
    else:
        end, override = _final(w)
    out: list[Phone] = []

    def emit(sym: str, a: int, b: int) -> None:
        for ch in sym:
            out.append(Phone(ch, a, b))

    def before_vowel(k: int) -> bool:
        return k < end and w[k] in VOWEL_LETTERS

    def onset_cluster(k: int) -> bool:
        """La lettre en k est précédée d'une attaque consonne + r/l (cr, pl, tr…)."""
        return k >= 2 and w[k - 1] in "rl" and w[k - 2] in OBSTRUENTS

    i = 0
    while i < end:
        c = w[i]
        nxt = w[i + 1] if i + 1 < n else "#"  # sentinelle : "" serait « dans » toute chaîne
        rest = w[i:]

        # ------------------------------------------------------------------ voyelles
        if c in "aàâä":
            if c == "a" and nxt in "iî" and w[i + 2:i + 3] in ("n", "m") and _is_nasal(w, i + 2):
                emit("I", i, i + 3); i += 3; continue           # pain, faim
            if c == "a" and rest.startswith("aill"):
                emit("aj", i, i + 4); i += 4; continue          # travaille
            if c == "a" and rest.startswith("ail") and i + 3 >= end:
                emit("aj", i, i + 3); i += 3; continue          # travail
            if c == "a" and nxt in "iî":
                emit("E", i, i + 2); i += 2; continue           # lait, maison
            if c == "a" and nxt == "y":
                if i + 2 < n and w[i + 2] in VOWEL_LETTERS:
                    emit("Ej", i, i + 2); i += 2; continue      # payer, crayon
                emit("E", i, i + 2); i += 2; continue
            if c == "a" and nxt == "u":
                emit("o", i, i + 2); i += 2; continue           # chaud
            if c == "a" and nxt in "nm" and _is_nasal(w, i + 1):
                emit("A", i, i + 2); i += 2; continue           # chant, champ
            emit("a", i, i + 1); i += 1; continue

        if c == "e" and rest.startswith("eau"):
            emit("o", i, i + 3); i += 3; continue
        if c == "e" and nxt in "uû":
            if rest.startswith("euill"):
                emit("2j", i, i + 5); i += 5; continue          # feuille
            if rest.startswith("euil") and i + 4 >= end:
                emit("2j", i, i + 4); i += 4; continue          # fauteuil
            emit("2", i, i + 2); i += 2; continue               # peur, deux
        if c == "e" and nxt in "iî":
            if w[i + 2:i + 3] in ("n", "m") and _is_nasal(w, i + 2):
                emit("I", i, i + 3); i += 3; continue           # plein
            if rest.startswith("eill"):
                emit("Ej", i, i + 4); i += 4; continue          # oseille
            if rest.startswith("eil") and i + 3 >= end:
                emit("Ej", i, i + 3); i += 3; continue          # soleil
            emit("E", i, i + 2); i += 2; continue               # neige
        if c == "e" and nxt == "y":
            if i + 2 < n and w[i + 2] in VOWEL_LETTERS:
                emit("Ej", i, i + 2); i += 2; continue
            emit("E", i, i + 2); i += 2; continue               # jockey
        if c == "e" and nxt in "nm":
            if i == 0 and w[i + 1:i + 3] in ("nn", "mm"):
                emit("A", i, i + 2); i += 2; continue           # ennui, emmener
            if rest.startswith("emment"):
                emit("a", i, i + 1); i += 1; continue           # évidemment
            if _is_nasal(w, i + 1):
                prev = w[i - 1] if i > 0 else ""
                after = w[i + 2] if i + 2 < n else ""
                if prev in "iy" and i >= 1:
                    if after == "c" or w in IENT_NOUNS or (after == "t" and prev == "i" and w in ENT_NOT_VERB):
                        emit("A", i, i + 2); i += 2; continue   # science, client
                    emit("I", i, i + 2); i += 2; continue       # bien, moyen
                if prev == "é":
                    emit("I", i, i + 2); i += 2; continue       # européen
                emit("A", i, i + 2); i += 2; continue           # vent, temps
        if c == "e":
            if i in override:
                emit(override[i], i, i + 1); i += 1; continue
            if i > 0 and w[i - 1] == "g" and nxt in "aouâô":
                i += 1; continue                                 # mangeons, geai
            sym = _plain_e(w, i, end)
            if sym:
                emit(sym, i, i + 1)
            i += 1; continue
        if c == "é":
            emit("e", i, i + 1); i += 1; continue
        if c in "èêë":
            if c == "ê" and nxt in "nm" and _is_nasal(w, i + 1):
                emit("A", i, i + 2); i += 2; continue
            emit("E", i, i + 1); i += 1; continue

        if c in "iîï":
            if c == "i" and rest in ("ing", "ings") and i > 0 and w[i - 1] not in VOWEL_LETTERS:
                emit("iG", i, n); i = n; continue               # parking
            if c in "iî" and nxt in "nm" and _is_nasal(w, i + 1):
                emit("I", i, i + 2); i += 2; continue           # fin, simple
            if c == "i" and rest.startswith("ill"):
                if i == 0 or w in IL_L_WORDS:
                    emit("il", i, i + 3); i += 3; continue      # illégal, ville
                emit("ij", i, i + 3); i += 3; continue          # fille
            if c == "i" and before_vowel(i + 1) and w[i + 1] not in "ï":
                if onset_cluster(i):
                    emit("i", i, i + 1)                         # crier, client
                else:
                    emit("j", i, i + 1)                         # pied, nation
                i += 1; continue
            emit("i", i, i + 1); i += 1; continue

        if c in "oôö":
            if c == "o" and nxt in "iî":
                if w[i + 2:i + 3] in ("n", "m") and _is_nasal(w, i + 2):
                    emit("wI", i, i + 3); i += 3; continue      # loin, point
                emit("wa", i, i + 2); i += 2; continue          # moi, voix
            if c == "o" and nxt == "y":
                if i + 2 < n and w[i + 2] in VOWEL_LETTERS:
                    emit("waj", i, i + 2); i += 2; continue     # voyage
                emit("oj", i, i + 2); i += 2; continue
            if c == "o" and nxt in "uûù":
                if rest.startswith("ouill"):
                    emit("uj", i, i + 5); i += 5; continue      # brouiller
                if rest.startswith("ouil") and i + 4 >= end:
                    emit("uj", i, i + 4); i += 4; continue      # fenouil
                if before_vowel(i + 2) and not onset_cluster(i):
                    emit("w", i, i + 2); i += 2; continue       # oui, jouer
                emit("u", i, i + 2); i += 2; continue           # loup
            if c == "o" and nxt == "o":
                emit("u", i, i + 2); i += 2; continue           # cool, foot
            if c in "oô" and nxt in "nm" and _is_nasal(w, i + 1):
                emit("O", i, i + 2); i += 2; continue           # bon, nom
            emit("o", i, i + 1); i += 1; continue

        if c in "uûùü":
            if c == "u" and rest.startswith("ueill") and i > 0 and w[i - 1] in "cg":
                emit("2j", i, i + 5); i += 5; continue          # cueillir
            if c == "u" and rest.startswith("ueil") and i > 0 and w[i - 1] in "cg":
                emit("2j", i, i + 4); i += 4; continue          # accueil, orgueil
            if c == "u" and nxt in "nm" and _is_nasal(w, i + 1):
                if nxt == "m" and i + 2 >= n:
                    emit("om", i, i + 2); i += 2; continue      # maximum, forum
                emit("I", i, i + 2); i += 2; continue           # lundi, brun
            if c == "u" and before_vowel(i + 1) and not onset_cluster(i):
                emit("8", i, i + 1); i += 1; continue           # nuit, tuer
            emit("y", i, i + 1); i += 1; continue

        if c in "yÿ":
            if (i == 0 and before_vowel(i + 1)) or (i > 0 and w[i - 1] in VOWEL_LETTERS and before_vowel(i + 1)):
                emit("j", i, i + 1); i += 1; continue           # yeux, rayon
            if nxt in "nm" and _is_nasal(w, i + 1):
                emit("I", i, i + 2); i += 2; continue           # sympa, lynx
            emit("i", i, i + 1); i += 1; continue

        # ----------------------------------------------------------------- consonnes
        if c == "c":
            if nxt == "h":
                if w[i + 2:i + 3] in ("r", "l") or any(p in w and w.find(p) <= i < w.find(p) + len(p) for p in CH_K_PARTS):
                    emit("k", i, i + 2)
                else:
                    emit("S", i, i + 2)
                i += 2; continue
            if nxt in ("k", "q"):
                i += 1; continue                                 # ticket, acquérir
            if nxt == "c":
                if w[i + 2:i + 3] in FRONT and w[i + 2:i + 3] != "":
                    emit("ks", i, i + 3); i += 2; continue      # accent
                emit("k", i, i + 2); i += 2; continue
            if nxt in FRONT and nxt != "":
                emit("s", i, i + 1); i += 1; continue
            emit("k", i, i + 1); i += 1; continue
        if c == "ç":
            emit("s", i, i + 1); i += 1; continue
        if c == "g":
            if nxt == "n":
                emit("N", i, i + 2); i += 2; continue
            if nxt == "u" and w[i + 2:i + 3] in FRONT and w[i + 2:i + 3] != "":
                emit("g", i, i + 2); i += 2; continue           # guerre, guitare
            if nxt == "g":
                if w[i + 2:i + 3] in FRONT and w[i + 2:i + 3] != "":
                    emit("gZ", i, i + 3); i += 2; continue
                emit("g", i, i + 2); i += 2; continue
            if nxt in FRONT and nxt != "":
                emit("Z", i, i + 1); i += 1; continue
            emit("g", i, i + 1); i += 1; continue
        if c == "q":
            if nxt == "u":
                emit("k", i, i + 2); i += 2; continue
            emit("k", i, i + 1); i += 1; continue
        if c == "s":
            if rest.startswith("sch"):
                emit("S", i, i + 3); i += 3; continue
            if nxt == "h":
                emit("S", i, i + 2); i += 2; continue
            if nxt == "s":
                emit("s", i, i + 2); i += 2; continue
            if nxt == "c" and w[i + 2:i + 3] in FRONT and w[i + 2:i + 3] != "":
                emit("s", i, i + 2); i += 2; continue           # science
            prev = w[i - 1] if i > 0 else ""
            if prev in VOWEL_LETTERS and nxt in VOWEL_LETTERS and nxt != "":
                emit("z", i, i + 1); i += 1; continue           # rose, maison
            if w.startswith("trans") and i == 4 and nxt in VOWEL_LETTERS and nxt != "":
                emit("z", i, i + 1); i += 1; continue           # transition
            emit("s", i, i + 1); i += 1; continue
        if c == "t":
            if nxt == "h":
                emit("t", i, i + 2); i += 2; continue
            if nxt == "t":
                emit("t", i, i + 2); i += 2; continue
            prev = w[i - 1] if i > 0 else ""
            if prev not in ("s", "x") and i > 0:
                if rest.startswith(("tion", "tiel", "tial", "tieux", "tieuse")):
                    emit("s", i, i + 1); i += 1; continue       # nation, essentiel
                if rest.startswith(("tient", "tience")) and prev in VOWEL_LETTERS:
                    emit("s", i, i + 1); i += 1; continue       # patience
                if rest in ("tie", "ties") and w[:i].endswith(("a", "é")):
                    emit("s", i, i + 1); i += 1; continue       # démocratie
            emit("t", i, i + 1); i += 1; continue
        if c == "x":
            if i == 0:
                emit("ks", i, i + 1); i += 1; continue
            if w[i - 1] == "e" and (i == 1 or w[:i] in ("inex", "réex", "hex")) and nxt in VOWEL_LETTERS and nxt != "":
                emit("gz", i, i + 1); i += 1; continue          # exemple, exister
            if rest.startswith(("xième", "xièmes")):
                emit("z", i, i + 1); i += 1; continue           # deuxième
            emit("ks", i, i + 1); i += 1; continue
        if c == "p":
            if nxt == "h":
                emit("f", i, i + 2); i += 2; continue
            if nxt == "p":
                emit("p", i, i + 2); i += 2; continue
            emit("p", i, i + 1); i += 1; continue
        if c == "r":
            if nxt in "rh" and nxt != "":
                emit("R", i, i + 2); i += 2; continue
            emit("R", i, i + 1); i += 1; continue
        if c == "k":
            if nxt == "h":
                emit("k", i, i + 2); i += 2; continue
            emit("k", i, i + 1); i += 1; continue
        if c == "h":
            i += 1; continue
        if c == "j":
            emit("Z", i, i + 1); i += 1; continue
        if c == "w":
            emit("w", i, i + 1); i += 1; continue
        if c in "bdflmnvz":
            sym = {"b": "b", "d": "d", "f": "f", "l": "l", "m": "m", "n": "n", "v": "v", "z": "z"}[c]
            if nxt == c:
                emit(sym, i, i + 2); i += 2; continue
            emit(sym, i, i + 1); i += 1; continue
        i += 1  # caractère inconnu : ignoré

    # Les consonnes finales prononcées gardent la trace des lettres muettes qui suivent
    # (« dents » : la nasale couvre aussi « ts ») pour que la coloration englobe tout le mot.
    if out and end < n:
        last = out[-1]
        out[-1] = Phone(last.sym, last.start, n)
    return _elide_schwas(out)


def _elide_schwas(phones: list[Phone]) -> list[Phone]:
    """E muet intérieur avalé à l'oral : « samedi » -> samdi, « maintenant » -> maint'nant.

    Règle des trois consonnes : on supprime le @ précédé d'une seule consonne elle-même
    précédée d'une voyelle, et suivi d'une consonne. Le @ de la première syllabe est gardé.
    """
    syms = [p.sym for p in phones]
    keep = [True] * len(phones)
    first_vowel = next((k for k, s in enumerate(syms) if s in VOWEL_PHONES), None)
    for k, s in enumerate(syms):
        if s != "@" or k == first_vowel:
            continue
        if k + 2 >= len(syms) or syms[k + 1] in VOWEL_PHONES:
            continue
        if k >= 2 and syms[k - 1] not in VOWEL_PHONES and syms[k - 1] not in "jw8" and \
                (syms[k - 2] in VOWEL_PHONES and keep[k - 2]):
            keep[k] = False
    if all(keep):
        return phones
    out = []
    for k, p in enumerate(phones):
        if keep[k]:
            out.append(p)
        elif out:  # le e muet reste « coloré » avec la consonne qui le précède
            prev = out[-1]
            out[-1] = Phone(prev.sym, prev.start, max(prev.end, p.end))
    return out


# --------------------------------------------------------------------------- normalisation
_FOLD = str.maketrans({"œ": "eu", "æ": "é", "’": "'", "ʼ": "'"})


def _prepare(word: str) -> tuple[str, list[int]]:
    """Minuscules + ligatures dépliées, avec la table de correspondance vers le mot d'origine."""
    chars: list[str] = []
    index: list[int] = []
    for k, ch in enumerate(word.lower()):
        mapped = ch.translate(_FOLD)
        for m in mapped:
            chars.append(m)
            index.append(k)
    return "".join(chars), index


def _spread(phon: str, length: int) -> list[Phone]:
    """Transcription imposée (exception) : on répartit les phonèmes sur les lettres."""
    if not phon:
        return []
    m = len(phon)
    return [Phone(s, (k * length) // m, max((k * length) // m + 1, ((k + 1) * length) // m)) for k, s in enumerate(phon)]


@lru_cache(maxsize=60_000)
def _word_phones(word: str, elided: bool) -> tuple[Phone, ...]:
    if not elided and word in EXCEPTIONS:
        return tuple(_spread(EXCEPTIONS[word], len(word)))
    w, index = _prepare(word)
    if not elided and w in EXCEPTIONS:
        return tuple(_spread(EXCEPTIONS[w], len(word)))
    phones = _g2p(w, elided)
    remap = []
    for p in phones:
        a = index[p.start] if p.start < len(index) else len(word)
        b = (index[p.end - 1] + 1) if 0 < p.end <= len(index) else len(word)
        remap.append(Phone(p.sym, a, b))
    return tuple(remap)


def phones(word: str, elided: bool = False) -> list[Phone]:
    """Phonèmes d'un mot (sans apostrophe ni tiret). `elided` : forme élidée (« jusqu' »)."""
    word = word.strip()
    if not word:
        return []
    return list(_word_phones(word, elided))


def transcribe(word: str) -> str:
    """« thune » -> « tyn ». Accepte aussi une expression (mots séparés par des espaces)."""
    if " " in word.strip() or "'" in word or "’" in word or "-" in word:
        from .syllables import line_phones
        return "".join(p.sym for p in line_phones(word))
    return "".join(p.sym for p in phones(word))


def count_vowels(phs: list[Phone] | str) -> int:
    syms = phs if isinstance(phs, str) else "".join(p.sym for p in phs)
    return sum(1 for s in syms if s in VOWEL_PHONES)
