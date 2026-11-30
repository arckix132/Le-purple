"""Référentiels du module Réseaux : plateformes, formats, statuts du planning, piliers éditoriaux."""
from __future__ import annotations

SLUG = "social"

# auto = une API officielle est branchée (le reste passe par import CSV / saisie manuelle).
PLATFORMS: dict[str, dict] = {
    "instagram": {"name": "Instagram", "icon": "instagram", "color": "#D6457A", "auto": True,
                  "views": "Vues", "help": "Graph API (compte pro ou créateur) ou import CSV"},
    "tiktok": {"name": "TikTok", "icon": "tiktok", "color": "#1FA7A2", "auto": False,
               "views": "Vues", "help": "Import CSV de TikTok Studio ou saisie rapide"},
    "youtube": {"name": "YouTube", "icon": "youtube", "color": "#E5372B", "auto": True,
                "views": "Vues", "help": "YouTube Data API v3 avec une simple clé API"},
    "spotify": {"name": "Spotify", "icon": "spotify", "color": "#1DB954", "auto": False,
                "views": "Écoutes", "help": "Import CSV de Spotify for Artists (auditeurs, streams, followers)"},
    "x": {"name": "X", "icon": "send", "color": "#6E6E76", "auto": False,
          "views": "Impressions", "help": "Import CSV des statistiques X ou saisie rapide"},
    "facebook": {"name": "Facebook", "icon": "users", "color": "#3B6FD8", "auto": False,
                 "views": "Vues", "help": "Import CSV (Meta Business Suite) ou saisie rapide"},
    "autre": {"name": "Autre", "icon": "link", "color": "#A08C6E", "auto": False,
              "views": "Vues", "help": "Saisie rapide ou import CSV"},
}

FORMATS: dict[str, str] = {
    "reel": "Reel",
    "short": "Short",
    "video": "Vidéo",
    "carrousel": "Carrousel",
    "photo": "Photo",
    "story": "Story",
    "son": "Son",
    "texte": "Texte",
}

STATUSES: list[tuple[str, str]] = [
    ("idee", "Idée"),
    ("a_tourner", "À tourner"),
    ("monte", "Monté"),
    ("programme", "Programmé"),
    ("publie", "Publié"),
]
STATUS_LABELS = dict(STATUSES)

PILLARS: list[str] = [
    "Audit Instagram",
    "Contenu qui vend",
    "Acquisition",
    "Build in public",
    "IA appliquée au business",
    "Musique / Jédusor",
]

IDEA_KINDS = {"idee": "Idée", "hook": "Hook"}
TARGETS = {"lois.build": "@lois.build", "musique": "Musique", "": "Tous"}

PERIODS: list[tuple[str, str]] = [("7", "7 j"), ("30", "30 j"), ("90", "90 j"), ("all", "Tout")]

ENGAGEMENT_HELP = ("Engagement = (likes + commentaires + partages + enregistrements) / vues. "
                   "Pour un post sans vues connues, on divise par le nombre d'abonnés du compte. "
                   "Moyenne pondérée sur les posts publiés pendant la période.")
VIEWS_HELP = ("Vues de la période : vues quotidiennes si elles sont importées, sinon progression des vues "
              "totales du compte, sinon vues des posts publiés sur la période.")


def platform(key: str | None) -> dict:
    return PLATFORMS.get(key or "", PLATFORMS["autre"])
