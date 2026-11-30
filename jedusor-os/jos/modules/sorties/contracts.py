"""Contrat de licence de beat : préréglages et rédaction des articles (texte pur, réutilisé en HTML et PDF)."""
from __future__ import annotations

from datetime import date
from typing import Any

DISCLAIMER = ("Modèle indicatif fourni par Jédusor OS. Il ne remplace pas un conseil juridique : pour une licence "
              "exclusive, des montants importants ou une situation particulière (samples, label, éditeur), "
              "fais relire le contrat par un juriste ou un avocat spécialisé en droit de la musique.")

LICENSE_TYPES: dict[str, dict[str, Any]] = {
    "mp3": {
        "label": "Licence non exclusive MP3", "short": "MP3", "exclusive": False,
        "files": "un fichier MP3 (320 kbit/s) de l'Instrumental, sans tag vocal",
        "defaults": {"price": 29, "stream_limit": 50_000, "sales_limit": 2_000, "video_limit": 1,
                     "radio": False, "duration_years": 5, "producer_music_share": 50,
                     "producer_publishing_share": 0, "producer_master_share": 0},
    },
    "wav": {
        "label": "Licence non exclusive WAV", "short": "WAV", "exclusive": False,
        "files": "un fichier WAV (24 bits) et un fichier MP3 de l'Instrumental, sans tag vocal",
        "defaults": {"price": 49, "stream_limit": 200_000, "sales_limit": 5_000, "video_limit": 1,
                     "radio": False, "duration_years": 5, "producer_music_share": 50,
                     "producer_publishing_share": 0, "producer_master_share": 0},
    },
    "stems": {
        "label": "Licence non exclusive stems (pistes séparées)", "short": "Stems", "exclusive": False,
        "files": "les pistes séparées (stems) en WAV, ainsi que l'Instrumental complet en WAV et en MP3",
        "defaults": {"price": 99, "stream_limit": 500_000, "sales_limit": 10_000, "video_limit": 2,
                     "radio": True, "duration_years": 10, "producer_music_share": 50,
                     "producer_publishing_share": 0, "producer_master_share": 0},
    },
    "exclusive": {
        "label": "Licence exclusive", "short": "Exclusive", "exclusive": True,
        "files": "les pistes séparées (stems) en WAV, ainsi que l'Instrumental complet en WAV et en MP3",
        "defaults": {"price": 500, "stream_limit": None, "sales_limit": None, "video_limit": None,
                     "radio": True, "duration_years": None, "producer_music_share": 50,
                     "producer_publishing_share": 50, "producer_master_share": 0},
    },
}

DIRECTIONS = {"vente": "Je vends une prod", "achat": "J'achète une prod"}


def fmt_int(value: Any) -> str:
    return f"{int(value):,}".replace(",", " ")


def fmt_pct(value: Any) -> str:
    v = float(value or 0)
    return (f"{v:.2f}".rstrip("0").rstrip(".")).replace(".", ",") + " %"


def fmt_eur(value: Any) -> str:
    v = float(value or 0)
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + " €"


MONTHS_LONG = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
               "octobre", "novembre", "décembre"]


def fmt_date(value: Any) -> str:
    from .planner import as_date
    d = as_date(value)
    return f"{d.day} {MONTHS_LONG[d.month - 1]} {d.year}" if d else "____________"


def limit_text(value: Any, unit: str) -> str:
    return f"{fmt_int(value)} {unit}" if value not in (None, "") else f"{unit} en nombre illimité"


def party(name_legal: str, name_artist: str, email: str, address: str, role: str) -> str:
    who = name_legal.strip() or "____________________"
    if name_artist.strip():
        who += f", dit « {name_artist.strip()} »"
    extra = []
    if address.strip():
        extra.append(f"demeurant {address.strip()}")
    if email.strip():
        extra.append(f"joignable à l'adresse {email.strip()}")
    return f"{who}{', ' + ', '.join(extra) if extra else ''}, ci-après « le {role} »."


def contract_title(lic: dict[str, Any]) -> str:
    return LICENSE_TYPES.get(lic.get("license_type"), LICENSE_TYPES["mp3"])["label"]


def credit(lic: dict[str, Any]) -> str:
    return (lic.get("credit_text") or "").strip() or f"prod. {lic.get('producer_artist') or lic.get('producer_legal') or 'X'}"


def build_articles(lic: dict[str, Any]) -> list[dict[str, Any]]:
    """Rédige le contrat en articles : [{"title": ..., "paragraphs": [...]}]."""
    kind = LICENSE_TYPES.get(lic.get("license_type"), LICENSE_TYPES["mp3"])
    exclusive = kind["exclusive"]
    beat = (lic.get("beat_title") or "").strip() or "____________"
    producer = (lic.get("producer_artist") or lic.get("producer_legal") or "le Concédant").strip()
    years = lic.get("duration_years")
    territory = (lic.get("territory") or "Monde entier").strip()
    price = fmt_eur(lic.get("price"))
    music_share = fmt_pct(lic.get("producer_music_share"))
    pub_share = float(lic.get("producer_publishing_share") or 0)
    master_share = float(lic.get("producer_master_share") or 0)
    cr = credit(lic)

    arts: list[dict[str, Any]] = []
    arts.append({"title": "Objet", "paragraphs": [
        f"Le Concédant est l'auteur, le compositeur et le producteur de l'œuvre musicale instrumentale intitulée "
        f"« {beat} » (ci-après « l'Instrumental »).",
        f"Le présent contrat a pour objet de définir les conditions dans lesquelles le Concédant autorise le "
        f"Licencié à utiliser l'Instrumental pour créer et exploiter une nouvelle œuvre enregistrée comprenant "
        f"sa voix et ses paroles (ci-après « le Morceau »). Conformément à l'article L131-3 du Code de la propriété "
        f"intellectuelle, chaque droit concédé est délimité ci-dessous quant à son étendue, sa destination, "
        f"son lieu et sa durée.",
    ]})
    if exclusive:
        nature = [
            "La licence est exclusive. À compter de la signature, le Concédant s'interdit de concéder toute "
            "nouvelle licence sur l'Instrumental et le retire de la vente (boutiques en ligne, plateformes de beats).",
            "Les licences non exclusives concédées avant la date du présent contrat restent valables jusqu'à leur "
            "terme ; le Concédant en communique la liste au Licencié sur simple demande.",
            "Le Concédant conserve sa qualité d'auteur et de compositeur de la musique.",
        ]
    else:
        nature = [
            "La licence est non exclusive : le Concédant reste propriétaire de l'Instrumental et peut continuer "
            "à le proposer et à concéder des licences à des tiers.",
            "La licence est personnelle au Licencié et ne peut être cédée, transférée ou sous-licenciée sans "
            "l'accord écrit du Concédant.",
        ]
    arts.append({"title": "Nature de la licence", "paragraphs": nature})
    arts.append({"title": "Fichiers livrés", "paragraphs": [
        f"Le Concédant remet au Licencié {kind['files']}, après réception du paiement prévu à l'article "
        f"« Rémunération »."]})
    arts.append({"title": "Droits concédés", "paragraphs": [
        "Le Licencié est autorisé à : enregistrer sa voix sur l'Instrumental, l'arranger et le monter pour les "
        "besoins du Morceau ; reproduire et distribuer le Morceau sur les plateformes de streaming et de "
        "téléchargement, en physique (CD, vinyle) ; l'interpréter en public lors de concerts et de "
        "représentations ; l'utiliser dans des contenus promotionnels sur les réseaux sociaux.",
        f"Territoire : {territory}.",
    ]})
    if exclusive:
        limits = ["Le nombre d'écoutes, de ventes et de vidéos n'est pas limité."]
    else:
        limits = [
            f"Les droits sont concédés dans les limites cumulées suivantes, toutes plateformes confondues : "
            f"{limit_text(lic.get('stream_limit'), 'écoutes en streaming')} ; "
            f"{limit_text(lic.get('sales_limit'), 'ventes ou téléchargements')} ; "
            f"{limit_text(lic.get('video_limit'), 'clip(s) vidéo monétisé(s)')}.",
            "Diffusion radio et télévision : " + ("autorisée." if lic.get("radio") else "non incluse dans la présente licence."),
            "Au-delà de l'une de ces limites, le Licencié doit acquérir une licence supérieure auprès du Concédant "
            "avant toute nouvelle exploitation.",
        ]
    arts.append({"title": "Limites d'exploitation", "paragraphs": limits})
    arts.append({"title": "Rémunération", "paragraphs": [
        f"En contrepartie des droits concédés, le Licencié verse au Concédant la somme forfaitaire de {price}, "
        f"payable à la signature. Les fichiers sont livrés après encaissement.",
        "Cette somme rémunère la licence d'exploitation ; elle ne se confond pas avec les droits d'auteur "
        "perçus via la société de gestion collective (article « Droits d'auteur »).",
    ]})
    arts.append({"title": "Crédit obligatoire", "paragraphs": [
        f"Le Licencié mentionne le Concédant sous la forme « {cr} » : dans les métadonnées et crédits transmis au "
        f"distributeur, dans la description des vidéos et, lorsque c'est possible, dans le titre du Morceau.",
    ]})
    sacem = [
        f"Le Concédant est co-compositeur du Morceau. Lors de la déclaration de l'œuvre à la SACEM (ou à toute "
        f"société de gestion équivalente), il est déclaré compositeur de la musique à hauteur de {music_share} "
        f"de la part musique. Les parts « paroles » reviennent au(x) auteur(s) du texte.",
    ]
    if pub_share > 0:
        sacem.append(f"Le Concédant, ou l'éditeur qu'il désigne, se réserve {fmt_pct(pub_share)} de la part "
                     f"éditoriale du Morceau.")
    else:
        sacem.append("Aucune part éditoriale n'est réservée au Concédant au titre du présent contrat.")
    sacem.append("Le Licencié s'engage à déclarer l'œuvre conformément à cet article et à transmettre au Concédant "
                 "une copie du bulletin de déclaration.")
    arts.append({"title": "Droits d'auteur et SACEM", "paragraphs": sacem})
    master = ("Le Licencié est propriétaire de l'enregistrement du Morceau (master) et en perçoit les revenus. "
              if master_share <= 0 else
              f"Le Licencié est propriétaire de l'enregistrement du Morceau (master). Le Concédant perçoit "
              f"{fmt_pct(master_share)} des revenus nets du master, versés au moins une fois par an avec un relevé. ")
    arts.append({"title": "Enregistrement (master)", "paragraphs": [
        master + "L'Instrumental seul reste la propriété du Concédant" + (
            "." if not exclusive else ", sous réserve de l'exclusivité accordée au Licencié.")]})
    arts.append({"title": "Durée", "paragraphs": [
        (f"La licence est consentie pour une durée de {years} an{'s' if int(years) > 1 else ''} à compter de la "
         f"signature. À son terme, le Morceau déjà distribué peut rester en ligne, mais toute nouvelle "
         f"exploitation nécessite un renouvellement.") if years else
        "La licence est consentie pour toute la durée de protection des droits d'auteur prévue par la loi "
        "et ses éventuelles prolongations."]})
    arts.append({"title": "Interdictions", "paragraphs": [
        "Le Licencié s'interdit de : revendre, louer ou céder l'Instrumental seul ; se déclarer compositeur de "
        "la musique ; enregistrer l'Instrumental seul ou le Morceau auprès d'un système d'identification de "
        "contenu (Content ID ou équivalent) " + ("sans l'accord écrit du Concédant" if not exclusive else
                                                 "avant d'avoir vérifié l'absence de licences antérieures en cours")
        + " ; utiliser l'Instrumental dans un contenu à caractère haineux, diffamatoire ou illicite."]})
    arts.append({"title": "Garanties", "paragraphs": [
        "Le Concédant garantit être l'auteur de l'Instrumental et disposer de tous les droits nécessaires à la "
        "présente licence. Si l'Instrumental contient des samples, le Concédant le signale par écrit avant la "
        "signature ; leur autorisation (clearance) reste alors à la charge de la partie désignée par écrit.",
        "Le Licencié garantit être l'auteur des paroles du Morceau ou disposer des autorisations nécessaires."]})
    arts.append({"title": "Résiliation", "paragraphs": [
        "En cas de manquement grave de l'une des parties (défaut de paiement, absence de crédit, dépassement des "
        "limites non régularisé), l'autre partie peut résilier le contrat quinze jours après une mise en demeure "
        "restée sans effet, adressée par écrit (courrier ou e-mail avec accusé de réception)."]})
    if (lic.get("extra_clauses") or "").strip():
        arts.append({"title": "Conditions particulières",
                     "paragraphs": [p.strip() for p in lic["extra_clauses"].split("\n\n") if p.strip()]})
    arts.append({"title": "Droit applicable", "paragraphs": [
        "Le présent contrat est soumis au droit français. Les parties recherchent d'abord une solution amiable ; "
        "à défaut, le litige est porté devant les tribunaux compétents."]})
    for i, a in enumerate(arts, 1):
        a["number"] = i
    return arts


def parties(lic: dict[str, Any]) -> dict[str, str]:
    return {
        "producer": party(lic.get("producer_legal", ""), lic.get("producer_artist", ""),
                          lic.get("producer_email", ""), lic.get("producer_address", ""), "Concédant"),
        "licensee": party(lic.get("licensee_legal", ""), lic.get("licensee_artist", ""),
                          lic.get("licensee_email", ""), lic.get("licensee_address", ""), "Licencié"),
    }


def summary_rows(lic: dict[str, Any]) -> list[tuple[str, str]]:
    kind = LICENSE_TYPES.get(lic.get("license_type"), LICENSE_TYPES["mp3"])
    years = lic.get("duration_years")
    rows = [
        ("Instrumental", lic.get("beat_title") or "—"),
        ("Licence", kind["label"]),
        ("Prix", fmt_eur(lic.get("price"))),
    ]
    if not kind["exclusive"]:
        rows += [("Streams", fmt_int(lic["stream_limit"]) if lic.get("stream_limit") else "Illimités"),
                 ("Ventes", fmt_int(lic["sales_limit"]) if lic.get("sales_limit") else "Illimitées"),
                 ("Clips monétisés", fmt_int(lic["video_limit"]) if lic.get("video_limit") else "Illimités")]
    rows += [
        ("Crédit", credit(lic)),
        ("Part SACEM producteur", f"{fmt_pct(lic.get('producer_music_share'))} de la musique"),
        ("Part éditoriale producteur", fmt_pct(lic.get("producer_publishing_share"))),
        ("Durée", f"{years} an{'s' if years and int(years) > 1 else ''}" if years else "Durée légale des droits"),
        ("Territoire", lic.get("territory") or "Monde entier"),
        ("Date d'effet", fmt_date(lic.get("effective_date") or date.today())),
    ]
    return rows
