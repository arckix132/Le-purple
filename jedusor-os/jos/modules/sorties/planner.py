"""Rétroplanning de sortie : logique pure (aucun accès base), testable seule.

Une tâche est définie par un décalage en jours par rapport au jour J (`offset_days`, négatif avant la
sortie) et une durée indicative (`span_days`) : la barre de la timeline va de `due - span + 1` à `due`.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]

CATEGORIES = ["Organisation", "Production", "Visuel", "Métadonnées", "Droits", "Distribution",
              "Promo", "Contenu", "Vidéo", "Presse", "Jour J", "Suivi"]

TASK_STATUSES = {"a_faire": "À faire", "en_cours": "En cours", "fait": "Fait", "ignore": "Ignorée"}

FRIDAY = 4
DISTRIBUTOR_LEAD = 28   # envoi au distributeur : 3 à 4 semaines avant
PITCH_MIN = 7           # Spotify for Artists : 7 jours minimum avant la sortie

# (décalage J, durée en jours, catégorie, titre, note)
SINGLE_TASKS: list[tuple[int, int, str, str, str]] = [
    (-42, 3, "Organisation", "Fixer la date de sortie et choisir le distributeur",
     "DistroKid, TuneCore, Believe, Spinnup… Vérifier les délais de validation du distributeur choisi."),
    (-35, 7, "Production", "Finaliser le master",
     "WAV 24 bits / 44,1 kHz minimum, sans clipping. Garder une version instrumentale et une version clean si besoin."),
    (-35, 10, "Visuel", "Pochette 3000 × 3000 px",
     "JPG ou PNG en RVB, 3000 × 3000 px. Pas de logo de plateforme, pas d'URL, texte lisible en petit format."),
    (-30, 3, "Métadonnées", "Métadonnées, crédits complets et ISRC",
     "Titre exact, artistes principaux et featurings, producteurs, auteurs, compositeurs, genre, langue, "
     "explicite ou non. ISRC fourni par le distributeur si tu n'en as pas."),
    (-30, 5, "Droits", "Split sheet signée par tous les contributeurs",
     "Répartition paroles / musique / master validée à 100 % et signée avant l'envoi."),
    (-28, 1, "Distribution", "Envoi au distributeur",
     "Au moins 3 à 4 semaines avant la sortie : le temps de validation et de livraison aux plateformes."),
    (-27, 2, "Droits", "Déclarer l'œuvre à la SACEM",
     "Bulletin de déclaration avec les mêmes pourcentages que la split sheet."),
    (-24, 1, "Distribution", "Vérifier le titre à venir dans Spotify for Artists",
     "Le morceau doit apparaître dans « À venir » pour pouvoir être pitché."),
    (-21, 3, "Promo", "Pitch Spotify for Artists",
     "Minimum 7 jours avant la sortie, idéalement 3 à 4 semaines. Genre, ambiance, histoire du morceau, plan promo."),
    (-21, 2, "Promo", "Lien de pré-save",
     "Pré-save Spotify / pré-add Apple Music (HyperFollow, Feature.fm, ToneDen…). Le mettre en bio."),
    (-18, 4, "Visuel", "Canvas Spotify",
     "Boucle verticale 9:16 de 3 à 8 secondes, sans texte ni logo. À poser dans Spotify for Artists."),
    (-14, 1, "Contenu", "Annonce : pochette, date et pré-save",
     "Post + stories. Début de la campagne de teasing."),
    (-12, 1, "Contenu", "Snippet TikTok / Reels n° 1 : le refrain",
     "Format 9:16, 10 à 20 s, sous-titré. Publier sur TikTok, Reels et Shorts."),
    (-10, 5, "Presse", "Communiqué et EPK à jour",
     "Bio courte, visuels, lien privé d'écoute, crédits. Voir le kit presse du module."),
    (-10, 1, "Contenu", "Snippet n° 2 : coulisses studio",
     "Extrait de session, prise de voix, beat qui se construit."),
    (-8, 4, "Presse", "DM et mails aux médias et playlists indé",
     "Blogs, médias rap, curateurs de playlists indépendantes (Groover, SubmitHub, contacts directs)."),
    (-7, 14, "Vidéo", "Clip ou visualizer prêt et programmé",
     "Export 16:9 + version verticale. Programmer la première YouTube le jour J."),
    (-7, 1, "Contenu", "Compte à rebours J-7",
     "Story avec sticker compte à rebours + rappel du pré-save."),
    (-5, 1, "Contenu", "Snippet n° 3 : la punchline",
     "La phrase la plus forte du morceau, en texte à l'écran."),
    (-3, 1, "Contenu", "Snippet n° 4 : extrait du clip ou du visualizer", ""),
    (-2, 1, "Contenu", "Préparer les stories et le post du jour J",
     "Visuels prêts, légende écrite, liens courts testés."),
    (-1, 1, "Contenu", "Dernier rappel : « demain minuit »", "Story + post éphémère."),
    (0, 1, "Jour J", "Sortie : stories, post, lien en bio",
     "Post à minuit ou le matin, stories toute la journée, épingler le post, mettre à jour le lien en bio."),
    (0, 1, "Jour J", "Partager le lien aux proches, collaborateurs et curateurs",
     "Message perso aux featurings, producteurs, curateurs qui ont répondu."),
    (1, 1, "Suivi", "Remercier et repartager les stories des auditeurs", ""),
    (3, 1, "Suivi", "Premières stats : Spotify for Artists, playlists",
     "Écoutes, sauvegardes, playlists algorithmiques (Radar des sorties, Release Radar)."),
    (7, 1, "Contenu", "Contenu « behind the scenes »", "Making-of, écriture, studio, tournage."),
    (7, 1, "Suivi", "Bilan semaine 1", "Streams, ratio de sauvegarde, sources d'écoute, abonnés gagnés."),
    (10, 2, "Presse", "Relance des curateurs et médias", "Avec les premiers chiffres et les retours."),
    (14, 3, "Contenu", "Deuxième vague de contenu",
     "Version live, acoustique, trend, challenge, réaction : relancer l'algorithme."),
    (28, 1, "Suivi", "Bilan à 4 semaines",
     "Streams, playlists, audience, coût / résultat. Noter ce qui a marché pour la prochaine sortie."),
]

EP_EXTRA: list[tuple[int, int, str, str, str]] = [
    (-56, 5, "Organisation", "Valider la tracklist et le titre focus",
     "Ordre des titres, durée totale, morceau mis en avant pour le pitch et le clip."),
    (-49, 14, "Production", "Mix de tous les titres",
     "Mêmes références de niveaux d'un titre à l'autre."),
    (-42, 7, "Visuel", "Direction artistique du projet",
     "Pochette, typographie, photos presse, déclinaisons pour les réseaux."),
    (-35, 1, "Production", "Master de l'ensemble du projet",
     "Master pensé pour l'écoute enchaînée : niveaux, blancs, fondus."),
    (-21, 5, "Contenu", "Annonce de la tracklist", "Visuel tracklist + crédits, un titre dévoilé par jour."),
    (21, 3, "Vidéo", "Second clip ou visualizer", "Sur le deuxième titre le plus écouté de la première semaine."),
]

TEMPLATE_PRESETS = [
    {"key": "single-standard", "name": "Single — sortie indé standard", "is_default": True,
     "description": "Rétroplanning de 6 semaines pour un single en distribution indépendante.",
     "tasks": SINGLE_TASKS},
    {"key": "ep-album", "name": "EP / album — 8 semaines", "is_default": False,
     "description": "Single standard plus tracklist, mix d'ensemble, direction artistique et second clip.",
     "tasks": sorted(SINGLE_TASKS + EP_EXTRA, key=lambda t: (t[0], t[2]))},
]


def preset_tasks(key: str = "single-standard") -> list[dict[str, Any]]:
    preset = next((p for p in TEMPLATE_PRESETS if p["key"] == key), TEMPLATE_PRESETS[0])
    return [{"offset_days": o, "span_days": s, "category": c, "title": t, "note": n, "position": i}
            for i, (o, s, c, t, n) in enumerate(preset["tasks"])]


# ---------- Dates ----------

def as_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def is_friday(d: date) -> bool:
    return d.weekday() == FRIDAY


def next_friday(start: date | None = None, min_days: int = DISTRIBUTOR_LEAD + 7) -> date:
    """Premier vendredi au moins `min_days` jours après `start` (par défaut : de quoi tenir le planning)."""
    d = (start or date.today()) + timedelta(days=min_days)
    return d + timedelta(days=(FRIDAY - d.weekday()) % 7)


def day_fr(d: date) -> str:
    return f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]} {d.year}"


def jlabel(offset: int) -> str:
    if offset == 0:
        return "Jour J"
    return f"J{offset:+d}"


def release_warnings(release: date, today: date | None = None) -> list[dict[str, str]]:
    """Alertes sur la date choisie : jour de la semaine et délais (distributeur, pitch)."""
    today = today or date.today()
    out: list[dict[str, str]] = []
    if not is_friday(release):
        friday_after = release + timedelta(days=(FRIDAY - release.weekday()) % 7)
        out.append({"level": "warn", "code": "not_friday",
                    "text": f"Le {day_fr(release)} n'est pas un vendredi. Les sorties se font le vendredi "
                            f"(Release Radar, playlists éditoriales, classements hebdomadaires). "
                            f"Vendredi suivant : {day_fr(friday_after)}."})
    lead = (release - today).days
    if lead < 0:
        out.append({"level": "info", "code": "past", "text": "Date passée : le plan sert d'historique."})
    elif lead < PITCH_MIN:
        out.append({"level": "bad", "code": "no_pitch",
                    "text": f"Sortie dans {lead} jour(s) : trop tard pour le pitch Spotify for Artists "
                            f"(7 jours minimum) et pour la plupart des distributeurs."})
    elif lead < DISTRIBUTOR_LEAD:
        out.append({"level": "warn", "code": "short_lead",
                    "text": f"Sortie dans {lead} jours : moins de 4 semaines. Envoi au distributeur et pitch "
                            f"à faire tout de suite, certaines tâches sont déjà en retard."})
    return out


# ---------- Tâches ----------

def build_tasks(release: date, template_tasks: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Instancie les tâches d'un modèle pour une date de sortie donnée."""
    out = []
    for i, t in enumerate(sorted(template_tasks, key=lambda t: (int(t["offset_days"]), t.get("position", 0)))):
        offset = int(t["offset_days"])
        out.append({
            "title": t["title"], "category": t.get("category") or "Organisation",
            "offset_days": offset, "span_days": max(1, int(t.get("span_days") or 1)),
            "due_date": (release + timedelta(days=offset)).isoformat(),
            "note": t.get("note") or "", "status": "a_faire", "position": i,
        })
    return out


def task_state(task: dict[str, Any], today: date | None = None) -> str:
    """done | skipped | late | today | doing | todo"""
    today = today or date.today()
    if task.get("status") == "fait":
        return "done"
    if task.get("status") == "ignore":
        return "skipped"
    due = as_date(task.get("due_date"))
    if due and due < today:
        return "late"
    if due and due == today:
        return "today"
    if task.get("status") == "en_cours":
        return "doing"
    return "todo"


def progress(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    counted = [t for t in tasks if t.get("status") != "ignore"]
    done = sum(1 for t in counted if t.get("status") == "fait")
    total = len(counted)
    late = sum(1 for t in tasks if task_state(t) == "late")
    return {"done": done, "total": total, "late": late, "pct": round(100 * done / total) if total else 0}


def decorate(tasks: list[dict[str, Any]], today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    for t in tasks:
        t["state"] = task_state(t, today)
        t["jlabel"] = jlabel(int(t.get("offset_days") or 0))
        t["status_label"] = TASK_STATUSES.get(t.get("status"), t.get("status"))
    return tasks


def group_by_week(tasks: list[dict[str, Any]], release: date) -> list[dict[str, Any]]:
    """Regroupe par semaine (lundi → dimanche), avec la position relative au jour J."""
    weeks: dict[date, list[dict[str, Any]]] = {}
    for t in sorted(tasks, key=lambda t: (t["due_date"], t.get("position", 0))):
        d = as_date(t["due_date"])
        monday = d - timedelta(days=d.weekday())
        weeks.setdefault(monday, []).append(t)
    release_monday = release - timedelta(days=release.weekday())
    out = []
    for monday, items in sorted(weeks.items()):
        delta = (monday - release_monday).days // 7
        if delta == 0:
            rel = "Semaine de sortie"
        elif delta < 0:
            rel = f"S{delta}"
        else:
            rel = f"S+{delta}"
        out.append({"start": monday, "end": monday + timedelta(days=6), "rel": rel, "tasks": items,
                    "done": sum(1 for t in items if t.get("status") in ("fait", "ignore")),
                    "current": monday <= date.today() <= monday + timedelta(days=6)})
    return out


def shift_tasks(tasks: list[dict[str, Any]], release: date) -> list[dict[str, Any]]:
    """Recale toutes les échéances sur une nouvelle date de sortie (en gardant les J-x)."""
    for t in tasks:
        t["due_date"] = (release + timedelta(days=int(t["offset_days"]))).isoformat()
    return tasks


def gantt(tasks: list[dict[str, Any]], release: date, today: date | None = None) -> dict[str, Any]:
    """Géométrie de la timeline (en % de la largeur), rendue en HTML/CSS sans bibliothèque."""
    today = today or date.today()
    if not tasks:
        return {"rows": [], "ticks": [], "today": None, "release": None}
    starts, ends = [], []
    for t in tasks:
        due = as_date(t["due_date"])
        span = max(1, int(t.get("span_days") or 1))
        starts.append(due - timedelta(days=span - 1))
        ends.append(due)
    first = min(starts + [release]) - timedelta(days=2)
    last = max(ends + [release]) + timedelta(days=3)
    total = (last - first).days or 1
    pct = lambda d: round(100 * (d - first).days / total, 3)  # noqa: E731
    day_w = 100 / total
    rows = []
    for t, s, e in sorted(zip(tasks, starts, ends), key=lambda x: (x[2], x[0].get("position", 0))):
        rows.append({"task": t, "left": pct(s), "width": round(max(day_w, ((e - s).days + 1) * day_w), 3),
                     "state": task_state(t, today)})
    ticks = []
    d = first + timedelta(days=(7 - first.weekday()) % 7)  # lundis
    while d <= last:
        ticks.append({"left": pct(d), "label": f"{d.day} {MONTHS[d.month - 1]}"})
        d += timedelta(days=7)
    return {"rows": rows, "ticks": ticks,
            "today": pct(today) if first <= today <= last else None,
            "release": pct(release) + day_w / 2, "day_w": day_w,
            "first": first, "last": last}
