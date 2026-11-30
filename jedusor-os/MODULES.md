# Écrire un module Jédusor OS

Un module = un dossier `jos/modules/<slug>/`. Il est branché tout seul au démarrage (aucun fichier du noyau à toucher).

```
jos/modules/<slug>/
  __init__.py          # expose MODULE (voir jos/modules/__init__.py pour le contrat complet)
  router.py            # APIRouter : pages HTML sous /<slug>, JSON sous /api/<slug>
  service.py           # logique métier pure (testable sans HTTP)
  templates/<slug>/    # gabarits Jinja, qui étendent "base.html"
  static/              # servi sous /static/<slug>/ (JS/CSS propres au module)
  tests/test_<slug>.py # pytest, utilise la fixture `client` (conftest.py à la racine)
  requirements.txt     # dépendances pip propres au module (installées par start.sh)
```

## Noyau disponible

- `jos.db` : `register_schema` n'est pas à appeler soi-même, mettre le SQL dans `MODULE["schema"]`.
  Lecture/écriture : `db.rows(sql, params)`, `db.row(...)`, `db.execute(...)` (renvoie lastrowid), `with db.tx() as conn:`.
  Préfixer les tables par le slug : `beats_tracks`, `inv_invoices`…
- `jos.config` : `module_dir(slug)` (dossier de fichiers du module dans ~/JedusorOS), `get_setting(section, key, default)`, `save_settings(section, dict)`.
- `jos.ui.render(request, "slug/page.html", title="…", **ctx)`.
- Filtres Jinja : `eur`, `num`, `compact`, `date_fr`, `date_long`, `duration`. Global : `icon('nom', taille)` (liste dans `jos/icons.py`).
- JS global `OS` (static/os.js) : `api()`, `toast()`, `formData()`, `fillForm()`, `busy()`, `eur()`, `num()`, `compact()`, `date()`, `ago()`, `isoDay()`, `html\`\`` (échappé), `raw()`, `copy()`, `debounce()`.
  Dialogs : `<dialog class="modal" id="x">` + boutons `data-open="x"` / `data-close`. Tri : `<th data-sort="num|text">`.
- Graphiques : `<script src="/static/charts.js"></script>` puis `Charts.line(el, {labels, series:[{name, values}]})`, `Charts.bar(...)`, `Charts.spark(el, values)`.

## Gabarit de page

```jinja
{% extends "base.html" %}
{% block title %}Factures{% endblock %}
{% block heading %}Factures{% endblock %}
{% block actions %}<button class="btn primary" data-open="new">{{ icon('plus', 16) }} Nouvelle facture</button>{% endblock %}
{% block content %} … {% endblock %}
{% block scripts %}<script type="module" src="/static/factures/factures.js"></script>{% endblock %}
```

Composants CSS (static/os.css) : `.card`, `.card-head`, `.card-title`, `.stat` (`.stat-label/.stat-value/.stat-delta.up|down`),
`.btn` (`.primary .dark .ghost .danger .sm .lg`), `.input .select .textarea`, `.field`, `.form-grid`, `.table` (+`.num`, `.actions`),
`.badge` (`.good .warn .bad .info .accent .outline`), `.chip(.on)`, `.tabs/.tab(.on)`, `.seg`, `.kanban/.lane/.ticket`,
`.empty`, `.progress > i`, `.kv`, `.callout(.warn|.bad)`, `.grid .grid-2/3/4`, `.split`, `.stack`, `.row`, `.muted`, `.small`.

## Règles de style

- Français partout, ton direct et pro. Pas d'emoji dans l'interface. Pas de texte de remplissage.
- Toujours un état vide utile (ce que fait la page + le bouton pour commencer), des erreurs lisibles, un état de chargement.
- Chiffres en `tabular-nums`, montants avec le filtre `eur`, dates en français.
- Tout marche hors ligne ; les intégrations externes (API, réseau) échouent proprement avec un message clair.
- Une seule couleur d'accent (`var(--accent)`). Pas de dégradés décoratifs.
