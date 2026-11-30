# Jédusor OS

Ta boîte à outils personnelle, sur ton Mac : musique, business, contenu. Une seule app locale, une seule base de données, rien dans le cloud.

| Module | À quoi ça sert |
| --- | --- |
| **Aujourd'hui** | Ce qui demande ton attention : prods du jour, relances, factures en retard, prochaines sorties, prélèvements. |
| **Beat Digger** | Télécharge depuis YouTube, détecte BPM et tonalité (avec Camelot), et sélectionne chaque matin des prods selon tes sources. |
| **Sorties** | Catalogue Jédusor, rétroplanning de sortie, split sheets et contrats de licence en PDF, EPK. |
| **Carnet** | Atelier d'écriture : coloration des rimes, syllabes par ligne, dictionnaire de rimes, métronome, contrainte du jour. |
| **Réseaux** | Stats de tous tes comptes dans un seul tableau de bord, planning de contenu, banque de hooks, rapports clients. |
| **Clients** | Pipeline de prospection Vitrine Insta Premium, modèles de DM, relances, livrable d'audit imprimable. |
| **Factures** | Devis, factures, avoirs aux normes micro-entreprise, PDF + Factur-X, CA et cotisations URSSAF, plafonds. |
| **Dépenses** | Abonnements (avec alertes avant prélèvement) et dépenses pro/perso. |

## Lancer

Une seule fois, installe les outils (Terminal) :

```bash
brew install python@3.12 ffmpeg
```

Puis, depuis ce dossier :

```bash
./start.sh
```

ou double-clic sur **Jédusor OS.command** dans le Finder. Le premier lancement installe les dépendances (2–3 minutes), les suivants démarrent en quelques secondes. L'app s'ouvre sur <http://127.0.0.1:7777>.

Raccourci partout : **⌘K** pour chercher une prod, un client, une facture, un texte.

## Tes données

Tout est dans `~/JedusorOS/` : la base `jedusor.db` (SQLite) et les fichiers de chaque module (MP3 téléchargés, PDF générés…).

- Sauvegarde : `scripts/backup.sh` crée une archive datée dans `~/Documents/Sauvegardes JedusorOS` (garde les 20 dernières ; `FULL=1` pour inclure les MP3).
- Changer d'emplacement : `JOS_HOME=/chemin ./start.sh`.
- Autre port : `JOS_PORT=8000 ./start.sh`.

## Sélection de prods automatique

Beat Digger prépare la sélection du jour tout seul quand l'app est ouverte. Pour qu'elle soit prête même si l'app est fermée :

```bash
jos/modules/beats/launchd/install_daily.sh
```

## Développement

```bash
.venv/bin/python -m pytest          # tous les tests
JOS_HOME=/tmp/jos-dev .venv/bin/python -m jos   # base jetable
```

Ajouter un module : voir [MODULES.md](MODULES.md). Un dossier dans `jos/modules/`, il est branché automatiquement.
