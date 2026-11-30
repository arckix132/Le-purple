"""Modèles de messages (DM et e-mails) écrits comme Loïs parle : tutoiement, phrases courtes, honnête.

Variables : {prenom} {handle} {niche} {point_fort} {probleme}, plus {date_livraison} pour la confirmation.
`point_fort` et `probleme` sont des bouts de phrase :
  point_fort = « ton Reel à 267K vues sur les tenues assorties »
  probleme   = « ta bio parle de TikTok mais ne dit pas ce qu'on trouve ici »
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from . import service

VARIABLES: list[tuple[str, str, str]] = [
    ("prenom", "Prénom", "Ambrou"),
    ("handle", "Handle", "@ambrouu1"),
    ("niche", "Niche", "danse et tenues de couple"),
    ("point_fort", "Point fort", "ton Reel à 267K vues sur les tenues assorties"),
    ("probleme", "Problème", "ta bio parle de TikTok mais ne dit pas ce qu'on trouve ici"),
    ("date_livraison", "Date de livraison", "lundi 7 décembre"),
]
VAR_LABELS = {k: label for k, label, _ in VARIABLES}

GROUPS = ["Prospection", "Relances", "Vente", "Production", "Après-vente"]

TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "premier_contact_a", "group": "Prospection", "channel": "DM",
        "label": "Premier contact · A · compliment précis",
        "body": (
            "Salut {prenom} ! Je suis tombé sur {point_fort}, franchement c'est bien fait.\n"
            "Par contre en arrivant sur ton profil, {probleme}. Du coup quelqu'un qui découvre ton contenu "
            "ne sait pas trop pourquoi s'abonner.\n"
            "C'est exactement ce sur quoi je bosse : rendre un profil Insta clair pour que les gens qui passent restent.\n"
            "Si ça t'intéresse, je te fais un mini-audit gratuit de ton profil, 5 points concrets. "
            "Aucune obligation, dis-moi juste."
        ),
    },
    {
        "key": "premier_contact_b", "group": "Prospection", "channel": "DM",
        "label": "Premier contact · B · court et direct",
        "body": (
            "Salut {prenom}, moi c'est Loïs, j'aide les créateurs à transformer leur profil Insta en vraie vitrine.\n"
            "J'ai regardé {handle} : {point_fort}, le contenu est là.\n"
            "Ce qui coince à mon avis : {probleme}.\n"
            "Je peux t'envoyer 3 ou 4 pistes concrètes, gratuitement. Ça te prend 2 minutes à lire. Ça te dit ?"
        ),
    },
    {
        "key": "premier_contact_c", "group": "Prospection", "channel": "DM",
        "label": "Premier contact · C · question ouverte",
        "body": (
            "Hello {prenom} ! Je suis ton contenu {niche} depuis peu, et {point_fort}, ça m'a arrêté.\n"
            "Petite question : ton Insta, tu t'en sers pour quoi aujourd'hui ? Juste pour exister à côté de "
            "tes autres réseaux, ou tu aimerais qu'il te ramène des abonnés, des collabs ?\n"
            "Je demande parce que je fais des audits de profils, et j'ai remarqué un truc sur le tien "
            "qui peut te faire perdre des gens. Je t'explique si tu veux."
        ),
    },
    {
        "key": "relance_1", "group": "Relances", "channel": "DM",
        "label": "Relance 1 · J+3",
        "body": (
            "Hey {prenom}, je reviens vers toi au cas où mon message serait passé à la trappe.\n"
            "Le mini-audit gratuit tient toujours, c'est rapide et sans engagement.\n"
            "Et si ce n'est pas le moment, aucun souci, dis-le moi simplement."
        ),
    },
    {
        "key": "relance_2", "group": "Relances", "channel": "DM",
        "label": "Relance 2 · dernière",
        "body": (
            "Dernier message de ma part, promis {prenom}.\n"
            "Je te laisse quand même la piste principale pour {handle} : {probleme}. "
            "En général ça se règle en retravaillant la bio et les highlights, tu peux le faire toi-même.\n"
            "Si un jour tu veux en parler, je suis là. Bonne continuation !"
        ),
    },
    {
        "key": "mini_audit", "group": "Vente", "channel": "DM",
        "label": "Envoi du mini-audit gratuit",
        "body": (
            "Voilà ton mini-audit comme promis {prenom}.\n"
            "Ce qui marche : {point_fort}. Garde ça, c'est ta force.\n"
            "Ce qui bloque le plus : {probleme}.\n"
            "Premier truc à faire : réécrire ta bio pour qu'on comprenne en 3 secondes ce qu'on trouve sur ton compte "
            "et pourquoi s'abonner.\n"
            "Ensuite : ranger tes highlights (3 ou 4 max, noms clairs) et épingler tes meilleurs Reels.\n"
            "Tu peux appliquer ça toi-même. Et si tu veux que je m'en occupe en entier, dis-moi, je t'explique ce que je propose."
        ),
    },
    {
        "key": "proposition", "group": "Vente", "channel": "DM",
        "label": "Proposition de l'offre Vitrine Insta Premium",
        "body": (
            "Du coup {prenom}, voilà ce que je te propose concrètement : la Vitrine Insta Premium.\n\n"
            "- un diagnostic complet de ton profil\n"
            "- ta nouvelle bio, en 2 versions\n"
            "- un plan de contenu sur 14 jours\n"
            "- 10 idées de Reels avec leurs hooks\n"
            "- une stratégie pour faire venir du monde, adaptée à {niche}\n\n"
            "Tu reçois tout en PDF et en Google Doc, avec une vidéo où je t'explique tout. "
            "Et je te suis pendant 7 jours après la livraison.\n\n"
            "C'est 149 €, le prix bêta pour mes 5 premiers clients. Livré en 5 jours ouvrés.\n\n"
            "Je ne vais pas te promettre de faire exploser tes vues, personne ne peut promettre ça honnêtement. "
            "Par contre tu sauras exactement quoi poster et pourquoi. Et si le livrable ne te donne pas "
            "une direction claire, je le retravaille gratuitement.\n\n"
            "Ça te parle ?"
        ),
    },
    {
        "key": "proposition_email", "group": "Vente", "channel": "E-mail",
        "label": "Proposition par e-mail",
        "subject": "Vitrine Insta Premium pour {handle}",
        "body": (
            "Salut {prenom},\n\n"
            "Suite à notre échange, voilà le détail de ce que je te propose pour {handle}.\n\n"
            "Vitrine Insta Premium, 149 € (prix bêta, réservé à mes 5 premiers clients) :\n"
            "- diagnostic complet du profil\n"
            "- nouvelle bio en 2 versions\n"
            "- plan de contenu sur 14 jours\n"
            "- 10 idées de Reels avec leurs hooks\n"
            "- stratégie d'acquisition adaptée à ta niche\n"
            "- livrable en PDF + Google Doc, vidéo explicative, 7 jours de suivi\n\n"
            "Délai : 5 jours ouvrés à partir de ta confirmation.\n\n"
            "Ce que je ne promets pas : un nombre de vues ou d'abonnés. Ce que je promets : une direction claire. "
            "Si ce n'est pas le cas, je retravaille le livrable sans frais.\n\n"
            "Si c'est bon pour toi, réponds simplement à ce mail et je t'envoie le devis.\n\n"
            "Loïs\n@lois.build"
        ),
    },
    {
        "key": "confirmation", "group": "Production", "channel": "DM",
        "label": "Confirmation de commande",
        "body": (
            "Top, c'est validé {prenom} ! Je commence aujourd'hui.\n"
            "Pour bien faire le travail, j'ai besoin de 3 infos :\n"
            "1. Ce que tu veux que ton Insta t'apporte dans les 3 prochains mois (abonnés, collabs, clients…)\n"
            "2. 2 ou 3 comptes que tu aimes bien dans ta niche\n"
            "3. Ce que tu ne veux surtout pas faire ou montrer\n"
            "Tu reçois ton livrable au plus tard le {date_livraison}."
        ),
    },
    {
        "key": "livraison", "group": "Production", "channel": "DM",
        "label": "Livraison",
        "body": (
            "{prenom}, ton livrable est prêt !\n"
            "Je t'envoie le PDF ici, le lien du Google Doc pour que tu puisses le modifier, et une vidéo "
            "où je t'explique tout en une dizaine de minutes.\n"
            "Commence par la partie Priorités : c'est ce qui aura le plus d'effet en premier. "
            "La bio, tu peux la changer dès aujourd'hui.\n"
            "Je reste dispo pendant 7 jours pour tes questions, même si ça te paraît un petit détail."
        ),
    },
    {
        "key": "livraison_email", "group": "Production", "channel": "E-mail",
        "label": "Livraison par e-mail",
        "subject": "Ta Vitrine Insta est prête",
        "body": (
            "Salut {prenom},\n\n"
            "Ton livrable Vitrine Insta Premium pour {handle} est prêt. Tu trouveras :\n"
            "- le PDF en pièce jointe\n"
            "- le Google Doc (modifiable) : [lien]\n"
            "- la vidéo explicative : [lien]\n\n"
            "Mon conseil : commence par les 3 priorités, puis la bio. Le plan de 14 jours peut démarrer dès demain.\n\n"
            "Je reste disponible pendant 7 jours pour toutes tes questions.\n\n"
            "Loïs"
        ),
    },
    {
        "key": "temoignage", "group": "Après-vente", "channel": "DM",
        "label": "Demande de témoignage · J+7",
        "body": (
            "Hello {prenom}, ça fait une semaine ! Tu as pu mettre en place quelques trucs ? "
            "Je suis curieux de voir ce que ça donne.\n"
            "Petite demande : si le livrable t'a aidé, est-ce que tu pourrais m'écrire 2 ou 3 phrases sur ce que "
            "ça t'a apporté ? Je lance mon activité, ça m'aide énormément.\n"
            "Et si quelque chose t'a manqué, dis-le moi aussi, je préfère le savoir."
        ),
    },
    {
        "key": "upsell", "group": "Après-vente", "channel": "DM",
        "label": "Proposition d'accompagnement (upsell)",
        "body": (
            "{prenom}, je vois que tu as commencé à appliquer le plan, c'est cool.\n"
            "Si tu veux aller plus loin, je propose un accompagnement mensuel : Croissance Insta, 249 € par mois.\n"
            "Concrètement : un point chaque semaine, de l'aide sur tes hooks et tes Reels avant de les poster, "
            "et on ajuste la stratégie selon tes stats.\n"
            "Aucune obligation : le plan que tu as suffit déjà pour avancer de ton côté. "
            "C'est juste si tu préfères qu'on avance à deux là-dessus."
        ),
    },
]
BY_KEY = {t["key"]: t for t in TEMPLATES}

_VAR = re.compile(r"\{(\w+)\}")


def context_for(contact: dict[str, Any] | None, today: date | None = None) -> dict[str, str]:
    """Valeurs des variables depuis une fiche. Les vides restent vides (affichés comme [à compléter])."""
    today = today or date.today()
    contact = contact or {}
    deadline = service.delivery_deadline(contact) or service.add_business_days(today, service.DELIVERY_BUSINESS_DAYS)
    return {
        "prenom": service.first_name_of(contact) if contact else "",
        "handle": service.normalize_handle(contact.get("handle")) if contact.get("handle") else "",
        "niche": (contact.get("niche") or "").strip().lower(),
        "point_fort": (contact.get("strength") or "").strip().rstrip("."),
        "probleme": (contact.get("problem") or "").strip().rstrip("."),
        "date_livraison": service.day_fr(deadline),
    }


def fill(text: str, ctx: dict[str, str]) -> tuple[str, list[str]]:
    """Remplace les {variables}. Une variable vide devient « [prénom] » etc. pour sauter aux yeux.
    Renvoie (texte, variables manquantes). Les accolades inconnues sont laissées telles quelles."""
    missing: list[str] = []

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in VAR_LABELS:
            return m.group(0)
        value = (ctx.get(key) or "").strip()
        if not value:
            if key not in missing:
                missing.append(key)
            return f"[{VAR_LABELS[key].lower()}]"
        return value

    return _VAR.sub(sub, text), missing


def render(key: str, contact: dict[str, Any] | None = None, today: date | None = None) -> dict[str, Any]:
    tpl = BY_KEY.get(key)
    if not tpl:
        raise KeyError(key)
    ctx = context_for(contact, today)
    body, missing = fill(tpl["body"], ctx)
    subject, missing_s = fill(tpl.get("subject", ""), ctx)
    return {**tpl, "text": body, "subject": subject, "missing": missing + [m for m in missing_s if m not in missing],
            "missing_labels": [VAR_LABELS[m] for m in missing + missing_s]}


def render_all(contact: dict[str, Any] | None = None, today: date | None = None) -> list[dict[str, Any]]:
    return [render(t["key"], contact, today) for t in TEMPLATES]


def suggested_key(contact: dict[str, Any]) -> str:
    """Le modèle le plus probable pour l'étape actuelle."""
    stage = contact.get("stage")
    fu = contact.get("followup") or {}
    if fu.get("template"):
        return fu["template"]
    return {"repere": "premier_contact_a", "contacte": "relance_1", "discussion": "mini_audit",
            "audit": "proposition", "proposition": "proposition", "gagne": "confirmation",
            "livre": "temoignage"}.get(stage, "premier_contact_a")


def copy_kind(key: str) -> tuple[str, str]:
    """(type d'interaction, libellé) à journaliser quand on copie un modèle."""
    tpl = BY_KEY[key]
    what = "E-mail copié" if tpl["channel"] == "E-mail" else "DM copié"
    if key.startswith("premier_contact"):
        return "dm", f"{what} : {tpl['label']}"
    if key.startswith("relance_"):
        return "relance", f"{what} : {tpl['label']}"
    return "copie", f"{what} : {tpl['label']}"
