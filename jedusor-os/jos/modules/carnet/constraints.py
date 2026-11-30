"""Contraintes d'écriture : un thème, trois mots imposés, un tempo. De quoi débloquer une session."""
from __future__ import annotations

import random
from datetime import date

THEMES = [
    "Le quartier a changé, toi non",
    "La première thune que t'as gagnée",
    "Lettre à toi-même à quinze ans",
    "Ce que ta daronne ne sait pas",
    "Le dernier métro",
    "Un ami perdu de vue",
    "La nuit où tout a basculé",
    "Le prix de la loyauté",
    "Écrire depuis une chambre trop petite",
    "Ce que l'argent n'achète pas",
    "La salle d'attente",
    "Le jour du verdict",
    "Les murs du hall",
    "Faire du sale proprement",
    "Un héritage sans notaire",
    "La pression du premier album",
    "Vivre entre deux pays",
    "L'ego trip assumé",
    "Les promesses de fin d'été",
    "Le studio à trois heures du matin",
    "Quand le téléphone ne sonne plus",
    "La rue racontée par un lampadaire",
    "Le petit frère qui te regarde",
    "Une histoire d'amour au parloir",
    "La fierté et ses factures",
    "Les rêves qu'on a revendus",
    "Monter à Paris",
    "Le silence après le succès",
    "Les cicatrices qu'on cache sous la capuche",
    "Rouler sans destination",
    "Un dimanche au bled",
    "La jalousie des proches",
    "Le dernier couplet avant d'arrêter",
    "Ce que tu dirais à ton père",
    "L'hiver dans les tours",
    "Une journée de taff ordinaire",
    "La foi et le doute",
    "Les écrans qui nous mangent",
    "Le temps qui file entre les doigts",
    "La victoire sans témoin",
]

WORDS = [
    "bitume", "sablier", "boussole", "oseille", "binks", "ascenseur", "parloir", "horizon", "carrelage",
    "néon", "fourrière", "cicatrice", "chrome", "miroir", "ticket", "cadenas", "sirène", "pluie",
    "capuche", "boussole", "chandelle", "silence", "goudron", "béton", "givre", "vitre", "satellite",
    "verdict", "piscine", "brouillard", "fusée", "frontière", "paillettes", "papillon", "cendrier",
    "trophée", "chaîne", "falaise", "tempête", "corbeau", "requin", "mirage", "fumée", "lanterne",
    "valise", "boomerang", "radar", "pellicule", "tribunal", "couronne", "marionnette", "vertige",
    "calendrier", "échiquier", "allumette", "vipère", "loterie", "pendule", "sous-sol", "toboggan",
    "cerf-volant", "carapace", "photocopie", "messagerie", "prière", "station-service", "jackpot",
    "rétroviseur", "clé", "billet", "météo", "boxe", "plafond", "racine", "orage", "lune", "thune",
    "khey", "daron", "bendo", "zoulette", "igo", "bédo", "frérot", "guetteur", "charbon", "la hess",
    "survêt", "sacoche", "gamos", "périph", "RER", "kebab", "minuit", "parking", "loyer", "smic",
]

TEMPOS = [
    (72, "cloud / mélancolique"), (78, "piano-voix"), (85, "boom bap lent"), (90, "boom bap"),
    (94, "boom bap"), (100, "afro-trap"), (105, "afro"), (120, "jersey / club"), (128, "club"),
    (135, "trap"), (140, "trap"), (142, "drill"), (145, "drill"), (150, "trap rapide"), (160, "jungle"),
]

CHALLENGES = [
    "Huit mesures sans le mot « je ».",
    "Rimes multisyllabiques sur au moins deux syllabes.",
    "Un refrain de quatre lignes maximum.",
    "Une punchline toutes les quatre mesures.",
    "Commencer par la fin de l'histoire.",
    "Écrire à la deuxième personne.",
    "Une seule rime pour tout le couplet.",
    "Pas de rime en -é.",
    "Placer un dialogue entre deux personnages.",
    "Seize mesures, pas une de plus.",
]


def draw(seed: int | None = None) -> dict:
    rng = random.Random(seed)
    bpm, style = rng.choice(TEMPOS)
    return {
        "theme": rng.choice(THEMES),
        "words": rng.sample(sorted(set(WORDS)), 3),
        "bpm": bpm,
        "style": style,
        "challenge": rng.choice(CHALLENGES),
    }


def of_the_day(day: date | None = None) -> dict:
    day = day or date.today()
    out = draw(day.toordinal() * 7919)
    out["day"] = day.isoformat()
    return out
