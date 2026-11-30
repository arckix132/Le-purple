"""Données de départ : la cliente Ambrou (une seule fois, au démarrage, désactivable) et un jeu d'exemple
qu'on charge / supprime d'un clic pour la démo."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from jos import db

from . import audit, service

AMBROU_HANDLE = "@ambrouu1"

AMBROU: dict[str, Any] = {
    "name": "Ambrou",
    "first_name": "Ambrou",
    "handle": AMBROU_HANDLE,
    "platform": "Instagram",
    "niche": "Danse, couple, tenues",
    "followers": 1122,
    "source": "TikTok",
    "offer": service.MAIN_OFFER,
    "value": 149,
    "strength": "ton Reel à 267K vues, après seulement 4 jours sur Insta",
    "problem": "ta bio renvoie vers TikTok mais ne dit pas ce qu'on va trouver sur ton Insta",
    "tags": "tiktok, danse, bêta",
    "notes": ("TikTok ambrouu1 : 19K abonnés. Instagram ouvert il y a 4 jours : 1 122 abonnés, un Reel à 267K vues.\n"
              "Bio actuelle : « TikTok : ambrouu1 (19k) | 24yo ».\n"
              "L'audience TikTok est là, le Reel viral prouve que le format plaît. Tout se joue sur ce que voient "
              "les gens en arrivant sur le profil."),
    "next_action": "Envoyer le mini-audit puis proposer la Vitrine",
}

AMBROU_AUDIT: dict[str, Any] = {
    "current_bio": "TikTok : ambrouu1 (19k) | 24yo",
    "intro": ("Ton compte a un truc rare : un Reel qui a cartonné dès la première semaine. Le problème n'est pas "
              "ton contenu, c'est ce que voient les gens quand ils arrivent sur ton profil après ce Reel. "
              "C'est ça qu'on règle."),
    "good": [
        "Un Reel à 267K vues en 4 jours : le format accroche, la preuve est là.",
        "19K abonnés sur TikTok, une audience qui te connaît déjà et peut te suivre ici.",
        "Une niche lisible : danse, couple, tenues. Trois sujets qui se regardent très bien en vidéo courte.",
    ],
    "blocking": [
        "La bio renvoie vers TikTok au lieu de donner une raison de s'abonner ici.",
        "« 24yo » n'apporte rien à quelqu'un qui découvre le compte.",
        "Aucun highlight : rien pour retenir les gens qui arrivent du Reel viral.",
        "Pas de lien ni d'appel à l'action.",
        "Le feed est encore trop court pour qu'on comprenne ce qui va suivre.",
    ],
    "scores": {"bio": 3, "photo": 6, "highlights": 2, "feed": 5, "cta": 2, "regularite": 5},
    "score_notes": {
        "bio": "Renvoie vers TikTok, ne dit pas ce qu'on trouve ici.",
        "photo": "Correcte. À vérifier en tout petit : le visage doit rester lisible.",
        "highlights": "Aucun pour l'instant.",
        "feed": "Trop jeune pour avoir une ligne, mais les sujets sont cohérents.",
        "cta": "Pas de lien, pas d'appel à l'action.",
        "regularite": "Bon démarrage, tout l'enjeu est de tenir.",
    },
    "priorities": [
        "Réécrire la bio : dire ce qu'on trouve ici (danse, couple, tenues) et donner une raison de s'abonner.",
        "Créer 3 highlights simples : Danse, Nous deux, Tenues. Couvertures sobres, même style.",
        "Épingler le Reel à 267K vues et publier 2 Reels dans le même format cette semaine.",
    ],
    "bios": [
        {"title": "Version A", "text": "Danse, couple et tenues assorties\nUne chorée par semaine, des idées de looks à deux\n19K sur TikTok, la suite se passe ici"},
        {"title": "Version B", "text": "On danse à deux, on s'habille assortis\nChorés faciles à refaire + inspi tenues\nNouvelle vidéo mardi et vendredi"},
    ],
    "plan": [
        {"format": "Reel", "topic": "Même format que le Reel à 267K, nouvelle tenue", "hook": "Vous avez été 267 000 à regarder celle-là, alors on la refait"},
        {"format": "Story", "topic": "Sondage : quelle chorée pour la prochaine vidéo ?", "hook": "Vous choisissez, on danse"},
        {"format": "Carrousel", "topic": "5 façons d'être assortis sans faire uniforme", "hook": "Assortis, pas déguisés"},
        {"format": "Reel", "topic": "Tuto de la chorée en 3 étapes, au ralenti", "hook": "Apprends-la en 30 secondes"},
        {"format": "Story", "topic": "Coulisses du tournage et les ratés", "hook": "Ce que vous ne voyez jamais"},
        {"format": "Reel", "topic": "Trend du moment, version à deux", "hook": "On a testé la trend… à deux"},
        {"format": "Repos", "topic": "Pas de post : répondre aux commentaires et aux DM", "hook": ""},
        {"format": "Reel", "topic": "Transition tenue de jour / tenue de soirée", "hook": "Même couple, deux ambiances"},
        {"format": "Carrousel", "topic": "Les 3 erreurs qui gâchent une photo à deux", "hook": "Arrêtez de poser comme ça"},
        {"format": "Reel", "topic": "Réponse à la question la plus posée sous le Reel viral", "hook": "Vous êtes nombreux à nous demander ça"},
        {"format": "Story", "topic": "Questions-réponses : comment on s'est rencontrés", "hook": "Posez vos questions"},
        {"format": "Reel", "topic": "Chorée facile à refaire avec son ou sa partenaire", "hook": "Si vous la réussissez du premier coup, c'est le bon"},
        {"format": "Carrousel", "topic": "Récap des tenues de la semaine, avec les marques", "hook": "Toutes les tenues de la semaine en un post"},
        {"format": "Reel", "topic": "Bilan des 2 semaines et annonce du prochain format", "hook": "Deux semaines sur Insta, voilà ce qu'on a appris"},
    ],
    "reels": [
        {"idea": "Refaire le Reel viral avec une autre tenue, même musique", "hook": "La version que vous avez demandée"},
        {"idea": "Chorée en miroir : l'un commence, l'autre finit", "hook": "Regarde bien la fin"},
        {"idea": "Tenue choisie par l'autre sans voir", "hook": "Il m'a habillée les yeux fermés"},
        {"idea": "Avant / après d'une répétition", "hook": "Jour 1 contre jour 5"},
        {"idea": "3 looks assortis avec un seul budget", "hook": "Trois looks, 50 € chacun"},
        {"idea": "Réaction à une vieille vidéo TikTok", "hook": "On a retrouvé notre toute première vidéo"},
        {"idea": "Chorée sur un son qui monte en ce moment", "hook": "Celle-là, tout le monde va la faire"},
        {"idea": "Le ratage le plus drôle du mois", "hook": "Ça devait être une vidéo sérieuse"},
        {"idea": "Préparer une tenue de soirée en accéléré", "hook": "De jogging à soirée en 15 secondes"},
        {"idea": "Apprendre la chorée à un ami ou à un parent", "hook": "On a appris la danse à ma mère"},
    ],
    "acquisition": (
        "Ton atout, c'est TikTok : 19K personnes te connaissent déjà. L'objectif n'est pas de tout déplacer, "
        "c'est de leur donner une vraie raison de te suivre aussi ici.\n\n"
        "1. Sur TikTok, parle d'Insta seulement quand il y a une raison : coulisses, détails des tenues, "
        "chorées en avant-première. Une fois par semaine suffit.\n"
        "2. Sur Insta, mise sur les Reels qu'on a envie d'envoyer à quelqu'un : chorées à refaire à deux, "
        "idées de tenues. Ce sont les partages en DM qui amènent de nouveaux abonnés.\n"
        "3. Réponds aux commentaires dans la première heure après chaque post.\n"
        "4. Collabs : propose une chorée en duo à 3 comptes couple ou mode de taille proche (1K à 20K).\n\n"
        "Ce qu'il ne faut pas attendre : un Reel à 267K à chaque fois. Ce Reel prouve que le format plaît. "
        "Le travail maintenant, c'est d'être régulière pour que ceux qui arrivent restent."
    ),
    "followup": [{"task": t} for t in audit.DEFAULT_FOLLOWUP],
}


def _ago(days: int, hour: int = 11) -> str:
    d = datetime.combine(date.today() - timedelta(days=days), datetime.min.time()).replace(hour=hour)
    return d.isoformat(timespec="seconds")


def create_ambrou() -> int:
    data = dict(AMBROU, next_action_date=(date.today() + timedelta(days=1)).isoformat())
    cid = service.create_contact(data, at=_ago(3, 9))
    service.add_event(cid, "dm", "DM envoyé : premier contact", "Compliment sur le Reel à 267K vues, "
                      "proposition de mini-audit gratuit.", at=_ago(3, 10))
    service.add_event(cid, "reponse", "Réponse reçue", "Intéressée, demande ce que je regarderais en premier.",
                      at=_ago(2, 18))
    service.move(cid, "audit", at=_ago(1, 14))
    service.add_event(cid, "note", "Audit offert", "Mini-audit en préparation, livrable pré-rempli.", at=_ago(1, 14))
    audit.save_audit(cid, AMBROU_AUDIT)
    return cid


def seed_initial(force: bool = False) -> bool:
    """Crée Ambrou une seule fois (drapeau en base). Désactivable : réglage clients.seed=false ou JOS_CLIENTS_SEED=0."""
    if not force and not service.seed_enabled():
        return False
    if service.meta_get("seeded"):
        return False
    if not db.row("SELECT id FROM clients_contacts WHERE handle=?", (AMBROU_HANDLE,)):
        create_ambrou()
    service.meta_set("seeded", service.now_iso())
    return True


# ---------------------------------------------------------------- Jeu d'exemple

EXAMPLES: list[dict[str, Any]] = [
    {"name": "Maëlle (Atelier Terre Douce)", "first_name": "Maëlle", "handle": "@atelier.terredouce",
     "niche": "Céramique artisanale", "followers": 2300, "source": "DM", "stage": "repere",
     "strength": "tes bols en grès émaillé, les photos sont superbes",
     "problem": "on ne sait pas si on peut acheter tes pièces, ni où",
     "next_action": "Envoyer le premier DM", "next_in": 0, "tags": "artisanat", "created": 2},
    {"name": "Studio Kinetic", "first_name": "Clara", "handle": "@kinetic.pilates", "niche": "Pilates",
     "followers": 4800, "source": "DM", "created": 6,
     "strength": "tes cours filmés en plongée, très propres",
     "problem": "la bio ne dit pas dans quelle ville est le studio",
     "events": [("dm", 4, "DM envoyé : premier contact")]},
    {"name": "Hugo Martin", "first_name": "Hugo", "handle": "@hugo.runcoach", "niche": "Coaching running",
     "followers": 860, "source": "TikTok", "created": 8,
     "strength": "tes conseils d'allure en 20 secondes", "problem": "aucun lien pour réserver un coaching",
     "next_action": "Lui envoyer le mini-audit", "next_in": -1,
     "events": [("dm", 6, "DM envoyé : premier contact"), ("reponse", 4, "Réponse reçue")]},
    {"name": "Inès Benali", "first_name": "Inès", "handle": "@ines.mua", "niche": "Maquillage", "followers": 12400,
     "source": "Recommandation", "created": 10, "stage": "proposition", "tags": "beauté",
     "strength": "tes tutos lumière naturelle", "problem": "tes highlights mélangent perso et pro",
     "next_action": "Relancer sur la proposition", "next_in": 2,
     "events": [("dm", 9, "DM envoyé"), ("reponse", 8, "Réponse reçue"), ("appel", 5, "Appel de 20 min")]},
    {"name": "Nora Pâtisserie", "first_name": "Nora", "handle": "@nora.patisse", "niche": "Pâtisserie maison",
     "followers": 3100, "source": "DM", "created": 12, "won": 2,
     "strength": "tes vidéos de glaçage en plan serré", "problem": "pas de highlights recettes",
     "events": [("dm", 11, "DM envoyé"), ("reponse", 10, "Réponse reçue")]},
    {"name": "Tom Rivière", "first_name": "Tom", "handle": "@tomriviere.prod", "niche": "Beatmaking",
     "followers": 5200, "source": "Inbound (il m'a écrit)", "created": 20, "won": 14, "delivered": 7,
     "strength": "tes cook-ups en une prise", "problem": "le lien en bio mène à une page vide",
     "tags": "musique", "events": [("reponse", 19, "Il m'a écrit après un Reel")]},
    {"name": "Léa Flow", "first_name": "Léa", "handle": "@lea.yogaflow", "niche": "Yoga", "followers": 1900,
     "source": "DM", "created": 18, "lost": 3, "lost_reason": "Pas de réponse après 2 relances",
     "events": [("dm", 15, "DM envoyé"), ("relance", 12, "Relance 1"), ("relance", 8, "Relance 2")]},
    {"name": "Cabinet Ancrage (acupuncture)", "first_name": "Sophie", "handle": "", "platform": "Site web",
     "niche": "Acupuncture", "followers": 0, "source": "Recommandation", "created": 9, "stage": "discussion",
     "offer": "Site web", "value": 500, "tags": "site",
     "next_action": "Envoyer 2 maquettes de page d'accueil", "next_in": 3,
     "events": [("appel", 7, "Appel découverte")]},
]


def load_example() -> int:
    """Charge le jeu d'exemple (fiches marquées « exemple »). Idempotent : ne fait rien s'il est déjà là."""
    if db.row("SELECT id FROM clients_contacts WHERE is_example=1 LIMIT 1"):
        return 0
    today = date.today()
    for ex in EXAMPLES:
        data = {k: v for k, v in ex.items() if k in service.FIELDS}
        if "next_in" in ex:
            data["next_action_date"] = (today + timedelta(days=ex["next_in"])).isoformat()
        cid = service.create_contact(data, at=_ago(ex.get("created", 3), 9), is_example=True)
        for kind, days, label in ex.get("events", []):
            service.add_event(cid, kind, label, at=_ago(days))
        if ex.get("stage") and ex["stage"] not in ("repere",):
            service.move(cid, ex["stage"], at=_ago(max(0, ex.get("created", 3) - 4), 15))
        if ex.get("won"):
            service.move(cid, "proposition", at=_ago(ex["won"] + 1))
            service.move(cid, "gagne", at=_ago(ex["won"]))
        if ex.get("delivered"):
            service.move(cid, "livre", at=_ago(ex["delivered"], 17))
        if ex.get("lost"):
            service.move(cid, "perdu", at=_ago(ex["lost"]))
        if "next_action" in ex:  # remet l'action prévue après les effets de bord des changements d'étape
            service.update_contact(cid, {"next_action": data.get("next_action", ""),
                                         "next_action_date": data.get("next_action_date")})
    return len(EXAMPLES)


def clear_example() -> int:
    with db.tx() as conn:
        return conn.execute("DELETE FROM clients_contacts WHERE is_example=1").rowcount


def has_example() -> bool:
    return bool(db.row("SELECT id FROM clients_contacts WHERE is_example=1 LIMIT 1"))
