"""Pré-remplissage du catalogue à partir des titres présents dans le Drive de Loïs.

Idempotent à deux niveaux : un drapeau `seed_v1` dans `sorties_meta` (le seed ne repasse pas, même si un
titre a été supprimé volontairement) et des `seed_key` uniques (INSERT OR IGNORE si le drapeau est perdu).
Aucun ISRC ni date de sortie n'est inventé : ces champs restent vides.
"""
from __future__ import annotations

from jos import db

from . import planner, service

SEED_FLAG = "seed_v1"

# seed_key, titre, artistes principaux, featurings, producteurs, BPM, statut, notes
TRACKS = [
    ("case-depart", "Case Départ", "Jédusor", "", "", None, "masterise", ""),
    ("time", "Time", "Jédusor", "", "Nomad", None, "mixe", "Titre dans le Drive : « Time (prod. Nomad) »."),
    ("jaime-quand", "J'aime quand", "Jédusor", "", "Pepi'to", None, "enregistre",
     "Titre dans le Drive : « J'aime quand (prod. Pepi'to) »."),
    ("cartonner", "Cartonner", "Jédusor", "", "", None, "enregistre", ""),
    ("seul", "Seul", "Jédusor", "", "", None, "ecriture", ""),
    ("lecon-de-vie", "Leçon de vie", "Jédusor", "", "", None, "enregistre", ""),
    ("freestyle-drip-1", "Freestyle - Drip #1", "Jédusor", "", "", None, "enregistre",
     "Freestyle : format court, idéal pour du contenu vertical."),
    ("rage", "RAGE", "", "Jédusor", "", None, "enregistre",
     "Featuring de Jédusor (« RAGE feat. Jédusor »). Artiste principal à renseigner."),
    ("memories", "Memories", "Jédusor", "", "Jédusor", 151, "ecriture",
     "Titre dans le Drive : « Memories (151 bpm) »."),
    ("type-beat-iver-dls", "Type beat Iver x Jédusor DLS", "Jédusor", "", "Jédusor", None, "idee",
     "Instrumentale type beat, pensée pour SXN / Iver. Peut aussi se vendre en licence."),
    ("encore-malcolm-x", "Encore Malcolm X", "SXN / Iver", "Jédusor", "", None, "enregistre",
     "Morceau du projet « Jeune Star II » avec SXN / Iver. Répartition des rôles à confirmer."),
]

PROJECTS = [
    ("jeune-star-2", "Jeune Star II", "ep", "SXN / Iver, Jédusor",
     "Projet avec l'artiste SXN / Iver. Format (EP ou mixtape) à confirmer.", ["encore-malcolm-x"]),
]


def _flag_set() -> bool:
    return db.row("SELECT 1 AS x FROM sorties_meta WHERE key = ?", [SEED_FLAG]) is not None


def seed(force: bool = False) -> bool:
    """Insère le catalogue de départ et les modèles de plan. Renvoie True si le seed a tourné."""
    if _flag_set() and not force:
        return False
    stamp = service.now()
    with db.tx() as conn:
        for key, title, main, feat, prod, bpm, status, notes in TRACKS:
            conn.execute("""INSERT OR IGNORE INTO sorties_tracks (seed_key, title, main_artists, feat_artists,
                            producers, bpm, status, notes, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         (key, title, main, feat, prod, bpm, status, notes, stamp, stamp))
        for key, title, kind, artists, notes, track_keys in PROJECTS:
            conn.execute("""INSERT OR IGNORE INTO sorties_projects (seed_key, title, kind, artists, notes,
                            created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                         (key, title, kind, artists, notes, stamp, stamp))
            pid = conn.execute("SELECT id FROM sorties_projects WHERE seed_key = ?", (key,)).fetchone()[0]
            for pos, tkey in enumerate(track_keys):
                row = conn.execute("SELECT id FROM sorties_tracks WHERE seed_key = ?", (tkey,)).fetchone()
                if row:
                    conn.execute("INSERT OR IGNORE INTO sorties_project_tracks (project_id, track_id, position) "
                                 "VALUES (?, ?, ?)", (pid, row[0], pos))
        conn.execute("INSERT OR REPLACE INTO sorties_meta (key, value) VALUES (?, ?)", (SEED_FLAG, stamp))
    for preset in planner.TEMPLATE_PRESETS:
        if db.row("SELECT 1 AS x FROM sorties_templates WHERE seed_key = ?", [preset["key"]]):
            continue
        service.save_template(None, {"name": preset["name"], "description": preset["description"],
                                     "is_default": preset["is_default"] and service.default_template_id() is None,
                                     "tasks": planner.preset_tasks(preset["key"])}, seed_key=preset["key"])
    return True
