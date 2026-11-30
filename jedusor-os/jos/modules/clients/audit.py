"""Audit / livrable Vitrine Insta Premium : structure des données, radar SVG, version « message »,
mini-audit express de prospection."""
from __future__ import annotations

import json
import math
from typing import Any

from markupsafe import Markup, escape

from jos import db

from . import service

AXES: list[tuple[str, str]] = [
    ("bio", "Bio"),
    ("photo", "Photo de profil"),
    ("highlights", "Highlights"),
    ("feed", "Cohérence du feed"),
    ("cta", "CTA / lien"),
    ("regularite", "Régularité"),
]
AXIS_LABELS = dict(AXES)
AXIS_SHORT = {"bio": "Bio", "photo": "Photo", "highlights": "Highlights", "feed": "Feed", "cta": "CTA / lien",
              "regularite": "Régularité"}

PLAN_DAYS = 14
REEL_IDEAS = 10
FOLLOWUP_DAYS = 7
BIO_LIMIT = 150
FORMATS = ["Reel", "Carrousel", "Story", "Post photo", "Live", "Repos"]

CHECKLIST: list[tuple[str, str]] = [
    ("pdf", "PDF envoyé"),
    ("gdoc", "Google Doc partagé"),
    ("loom", "Vidéo Loom envoyée"),
    ("suivi", "Suivi J+7 planifié"),
    ("temoignage", "Témoignage demandé"),
]
CHECKLIST_LABELS = dict(CHECKLIST)

# Suivi type, proposé dans l'éditeur (bouton « Suivi type »).
DEFAULT_FOLLOWUP = [
    "Nouvelle bio et photo en ligne. Je vérifie que tout s'affiche bien sur mobile.",
    "Highlights créés et renommés. Point rapide en DM sur les couvertures.",
    "Premier Reel du plan publié. Je regarde le hook et la rétention des 3 premières secondes.",
    "Point à mi-parcours : ce qui est fait, ce qui coince, on ajuste le plan si besoin.",
    "Deuxième Reel publié. On compare avec le premier : vues, partages, abonnements.",
    "Réponses aux questions de la semaine, retouches éventuelles de la bio.",
    "Bilan de la semaine : ce qui a marché, ce qu'on garde pour la suite.",
]


def empty_audit() -> dict[str, Any]:
    return {
        "current_bio": "",
        "intro": "",
        "good": [],
        "blocking": [],
        "scores": {k: None for k, _ in AXES},
        "score_notes": {k: "" for k, _ in AXES},
        "priorities": ["", "", ""],
        "bios": [{"title": "Version A", "text": ""}, {"title": "Version B", "text": ""}],
        "plan": [{"day": i + 1, "format": "", "topic": "", "hook": ""} for i in range(PLAN_DAYS)],
        "reels": [{"idea": "", "hook": ""} for _ in range(REEL_IDEAS)],
        "acquisition": "",
        "followup": [{"day": i + 1, "task": "", "done": False} for i in range(FOLLOWUP_DAYS)],
        "checklist": {k: False for k, _ in CHECKLIST},
    }


def _text(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _lines(v: Any) -> list[str]:
    if isinstance(v, str):
        v = v.splitlines()
    return [s for s in (_text(x).lstrip("-• ").strip() for x in (v or [])) if s]


def _score(v: Any) -> int | None:
    if v in (None, ""):
        return None
    try:
        return max(0, min(10, int(round(float(v)))))
    except (TypeError, ValueError):
        return None


def normalize(data: dict[str, Any] | None) -> dict[str, Any]:
    """Fusionne avec la structure vide, borne les scores, complète les listes à leur longueur."""
    data = data or {}
    out = empty_audit()
    out["current_bio"] = _text(data.get("current_bio"))
    out["intro"] = _text(data.get("intro"))
    out["good"] = _lines(data.get("good"))
    out["blocking"] = _lines(data.get("blocking"))
    scores = data.get("scores") or {}
    notes = data.get("score_notes") or {}
    for k, _ in AXES:
        out["scores"][k] = _score(scores.get(k))
        out["score_notes"][k] = _text(notes.get(k))
    prios = [_text(p) for p in (data.get("priorities") or [])][:3]
    out["priorities"] = prios + [""] * (3 - len(prios))
    for i, b in enumerate((data.get("bios") or [])[:2]):
        b = b if isinstance(b, dict) else {"text": b}
        out["bios"][i] = {"title": _text(b.get("title")) or out["bios"][i]["title"], "text": _text(b.get("text"))}
    for i, p in enumerate((data.get("plan") or [])[:PLAN_DAYS]):
        if isinstance(p, dict):
            out["plan"][i].update(format=_text(p.get("format")), topic=_text(p.get("topic")), hook=_text(p.get("hook")))
    for i, r in enumerate((data.get("reels") or [])[:REEL_IDEAS]):
        r = r if isinstance(r, dict) else {"idea": r}
        out["reels"][i] = {"idea": _text(r.get("idea")), "hook": _text(r.get("hook"))}
    out["acquisition"] = _text(data.get("acquisition"))
    for i, f in enumerate((data.get("followup") or [])[:FOLLOWUP_DAYS]):
        f = f if isinstance(f, dict) else {"task": f}
        out["followup"][i].update(task=_text(f.get("task")), done=bool(f.get("done")))
    checklist = data.get("checklist") or {}
    for k, _ in CHECKLIST:
        out["checklist"][k] = bool(checklist.get(k))
    return out


# ---------------------------------------------------------------- Persistance

def get_audit(cid: int) -> dict[str, Any]:
    r = db.row("SELECT data FROM clients_audits WHERE contact_id=?", (cid,))
    try:
        return normalize(json.loads(r["data"]) if r else None)
    except (json.JSONDecodeError, TypeError):
        return empty_audit()


def save_audit(cid: int, data: dict[str, Any]) -> dict[str, Any]:
    service._raw(cid)  # 404 si la fiche n'existe pas
    clean = normalize(data)
    db.execute("INSERT INTO clients_audits (contact_id, data, updated_at) VALUES (?,?,?) "
               "ON CONFLICT(contact_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
               (cid, json.dumps(clean, ensure_ascii=False), service.now_iso()))
    return clean


def set_checklist(cid: int, key: str, done: bool) -> dict[str, Any]:
    if key not in CHECKLIST_LABELS:
        raise ValueError("Étape de livraison inconnue")
    data = get_audit(cid)
    before = data["checklist"][key]
    data["checklist"][key] = bool(done)
    data = save_audit(cid, data)
    if done and not before:
        service.add_event(cid, "livraison", f"Livraison : {CHECKLIST_LABELS[key]}")
    return data


def audit_updated_at(cid: int) -> str | None:
    r = db.row("SELECT updated_at FROM clients_audits WHERE contact_id=?", (cid,))
    return r["updated_at"] if r else None


# ---------------------------------------------------------------- Indicateurs

def average(audit: dict[str, Any]) -> float | None:
    vals = [v for v in audit["scores"].values() if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def section_flags(audit: dict[str, Any]) -> dict[str, bool]:
    return {
        "constat": bool(audit["good"] or audit["blocking"]),
        "scores": any(v is not None for v in audit["scores"].values()),
        "priorites": any(audit["priorities"]),
        "bios": any(b["text"] for b in audit["bios"]),
        "plan": any(p["topic"] or p["hook"] for p in audit["plan"]),
        "reels": any(r["idea"] for r in audit["reels"]),
        "acquisition": bool(audit["acquisition"]),
        "suivi": any(f["task"] for f in audit["followup"]),
    }


SECTION_TITLES = {
    "constat": "Constat", "scores": "Scores", "priorites": "Les 3 priorités", "bios": "Nouvelle bio",
    "plan": "Plan de contenu 14 jours", "reels": "10 idées de Reels", "acquisition": "Stratégie d'acquisition",
    "suivi": "Suivi 7 jours",
}


def completion(audit: dict[str, Any]) -> int:
    flags = section_flags(audit)
    return round(100 * sum(flags.values()) / len(flags))


def is_empty(audit: dict[str, Any]) -> bool:
    return not any(section_flags(audit).values())


# ---------------------------------------------------------------- Radar SVG

def radar_points(scores: dict[str, Any], cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    pts = []
    n = len(AXES)
    for i, (k, _) in enumerate(AXES):
        a = -math.pi / 2 + 2 * math.pi * i / n
        v = (scores.get(k) or 0) / 10
        pts.append((round(cx + r * v * math.cos(a), 2), round(cy + r * v * math.sin(a), 2)))
    return pts


def radar_svg(scores: dict[str, Any], size: int = 340, labels: bool = True) -> Markup:
    """Radar à 6 axes, dessiné à la main (aucune librairie). Classes CSS : radar-grid, radar-axis, radar-area…"""
    pad = 74 if labels else 8
    w = size + 2 * pad
    h = size + 40 if labels else size + 2 * pad
    cx, cy, r = w / 2, (h / 2), size / 2 - 8
    n = len(AXES)
    out = [f'<svg class="radar" viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="Scores sur 10 par axe" '
           f'xmlns="http://www.w3.org/2000/svg">']
    for ring in (2, 4, 6, 8, 10):
        pts = []
        for i in range(n):
            a = -math.pi / 2 + 2 * math.pi * i / n
            pts.append(f"{cx + r * ring / 10 * math.cos(a):.2f},{cy + r * ring / 10 * math.sin(a):.2f}")
        cls = "radar-grid outer" if ring == 10 else "radar-grid"
        out.append(f'<polygon class="{cls}" points="{" ".join(pts)}"/>')
    for i in range(n):
        a = -math.pi / 2 + 2 * math.pi * i / n
        out.append(f'<line class="radar-axis" x1="{cx:.2f}" y1="{cy:.2f}" x2="{cx + r * math.cos(a):.2f}" '
                   f'y2="{cy + r * math.sin(a):.2f}"/>')
    pts = radar_points(scores, cx, cy, r)
    if any(scores.get(k) is not None for k, _ in AXES):
        out.append(f'<polygon class="radar-area" points="{" ".join(f"{x},{y}" for x, y in pts)}"/>')
        for x, y in pts:
            out.append(f'<circle class="radar-dot" cx="{x}" cy="{y}" r="3.5"/>')
    if labels:
        for i, (k, _) in enumerate(AXES):
            a = -math.pi / 2 + 2 * math.pi * i / n
            lx, ly = cx + (r + 16) * math.cos(a), cy + (r + 16) * math.sin(a)
            anchor = "middle" if abs(math.cos(a)) < .3 else ("start" if math.cos(a) > 0 else "end")
            dy = -6 if math.sin(a) < -.5 else (14 if math.sin(a) > .5 else 4)
            v = scores.get(k)
            score = "—" if v is None else str(v)
            out.append(f'<text class="radar-label" x="{lx:.1f}" y="{ly + dy:.1f}" text-anchor="{anchor}">'
                       f'{escape(AXIS_SHORT[k])} <tspan class="radar-score">{score}</tspan></text>')
    out.append("</svg>")
    return Markup("".join(out))


# ---------------------------------------------------------------- Version « message »

def to_message(contact: dict[str, Any], audit: dict[str, Any]) -> str:
    """Texte long, naturel, à envoyer en DM ou à lire en vocal. Les sections vides sont sautées."""
    prenom = service.first_name_of(contact) or "toi"
    parts: list[str] = [f"Salut {prenom} !"]
    parts.append(audit["intro"] or "Comme promis, voilà ton audit Vitrine Insta. Je te fais la version courte ici, "
                                   "tout le détail est dans le PDF et le Google Doc.")
    if audit["good"]:
        parts.append("Ce qui marche déjà :\n" + "\n".join(f"- {g}" for g in audit["good"]))
    if audit["blocking"]:
        parts.append("Ce qui bloque aujourd'hui :\n" + "\n".join(f"- {b}" for b in audit["blocking"]))
    scored = [(AXIS_SHORT[k], v) for k, v in audit["scores"].items() if v is not None]
    if scored:
        avg = average(audit)
        avg_txt = f"{avg:.1f}".replace(".", ",")
        parts.append("Mes notes sur 10 : " + " · ".join(f"{label} {v}" for label, v in scored)
                     + f". Moyenne {avg_txt}. Ce n'est pas un jugement, c'est juste pour savoir par où commencer.")
    prios = [p for p in audit["priorities"] if p]
    if prios:
        parts.append("Si tu ne fais que 3 choses, fais celles-là, dans l'ordre :\n"
                     + "\n".join(f"{i}. {p}" for i, p in enumerate(prios, 1)))
    bios = [b for b in audit["bios"] if b["text"]]
    if bios:
        txt = "Ta nouvelle bio, deux versions au choix (copie-colle celle qui te ressemble le plus) :"
        for b in bios:
            txt += f"\n\n{b['title']} :\n{b['text']}"
        parts.append(txt)
    plan = [p for p in audit["plan"] if p["topic"]]
    if plan:
        lines = []
        for p in plan[:3]:
            line = f"J{p['day']} : {p['format'] + ' — ' if p['format'] else ''}{p['topic']}"
            if p["hook"]:
                line += f" (hook : « {p['hook']} »)"
            lines.append(line)
        parts.append("Le plan sur 14 jours est dans le doc. Pour démarrer :\n" + "\n".join(lines))
    reels = [r for r in audit["reels"] if r["idea"]]
    if reels:
        parts.append(f"Je t'ai aussi mis {len(reels)} idées de Reels avec leurs hooks. Ma préférée : {reels[0]['idea']}"
                     + (f" — « {reels[0]['hook']} »" if reels[0]["hook"] else "") + ".")
    if audit["acquisition"]:
        first = audit["acquisition"].split("\n\n")[0].strip()
        parts.append(f"Pour faire venir du monde : {first}")
    parts.append("Je reste dispo 7 jours pour tes questions, même les petites. Commence par la bio : "
                 "ça prend 5 minutes et c'est ce qui change le plus vite la première impression.\n\nLoïs")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- Mini-audit express

EXPRESS_CHECKS: list[tuple[str, str, str]] = [
    # (clé, ce qu'on vérifie, conseil si ça coince)
    ("bio", "La bio dit ce que tu fais et pour qui",
     "ta bio : en une ligne, dis ce qu'on trouve sur ton compte et pourquoi s'abonner. Là, on doit deviner."),
    ("photo", "Photo de profil nette et reconnaissable",
     "ta photo de profil : un visage net, cadré serré, fond simple. C'est ce qu'on voit dans chaque commentaire."),
    ("highlights", "Highlights rangés (3 à 5, noms clairs)",
     "tes highlights : 3 ou 4 maximum, avec des noms simples. C'est ta vitrine pour ceux qui arrivent d'un Reel."),
    ("feed", "Feed cohérent (on comprend le thème en 3 secondes)",
     "ton feed : épingle tes 3 meilleurs Reels en haut, c'est la première chose que les gens regardent."),
    ("cta", "Un CTA ou un lien qui mène quelque part",
     "ton lien : un seul lien vers un endroit précis, avec une phrase qui dit pourquoi cliquer."),
    ("regularite", "Publication régulière (au moins 3 fois par semaine)",
     "la régularité : 3 posts par semaine tenus valent mieux que 7 d'un coup puis plus rien."),
]


def mini_audit_message(prenom: str, checks: dict[str, Any], point_fort: str = "", probleme: str = "",
                       handle: str = "") -> str:
    """5 à 8 lignes, prêtes à coller en DM. `checks[k]` vrai = ce point est OK."""
    prenom = (prenom or "").strip() or "toi"
    point_fort = (point_fort or "").strip().rstrip(".")
    probleme = (probleme or "").strip().rstrip(".")
    ok = [label for k, label, _ in EXPRESS_CHECKS if checks.get(k)]
    fixes = [fix for k, _, fix in EXPRESS_CHECKS if not checks.get(k)]
    where = f" {handle}" if handle else " ton profil"
    lines = [f"Salut {prenom}, voilà ton mini-audit comme promis. J'ai regardé{where} comme quelqu'un qui le découvre."]
    if point_fort:
        lines.append(f"Ce qui marche : {point_fort}. Garde ça.")
    elif ok:
        lines.append(f"Ce qui marche déjà : {ok[0].lower()}.")
    if probleme:
        lines.append(f"Ce qui bloque le plus : {probleme}.")
    if fixes:
        lines.append(f"Premier truc à changer, {fixes[0]}")
        if len(fixes) > 1:
            lines.append(f"Ensuite, {fixes[1]}")
        if len(fixes) > 2:
            lines.append(f"J'ai repéré {len(fixes) - 2} autre{'s' if len(fixes) - 2 > 1 else ''} point{'s' if len(fixes) - 2 > 1 else ''} "
                         "mais ces deux-là auront le plus d'effet.")
    else:
        lines.append("Honnêtement la base est solide : la marge de progrès est surtout dans les hooks et le rythme.")
    if len(lines) < 5:
        lines.append("Rien de compliqué, tu peux le faire toi-même en une heure." if fixes else
                     "Je regarderais surtout les 3 premières secondes de tes Reels : c'est là que tout se joue.")
    lines.append("Si tu veux, je peux te faire le diagnostic complet avec la nouvelle bio et un plan de contenu "
                 "sur 14 jours. Sinon, applique déjà ça, ce sera un vrai plus.")
    return "\n".join(lines[:8])
