# lois.build — page de vente Vitrine Insta Premium

Site statique (2 fichiers HTML, aucune dépendance). À héberger tel quel.

Avant de mettre en ligne :
1. `index.html` : remplacer `CONTACT_EMAIL` par l'adresse pro ; ajuster `PLACES_RESTANTES` en bas du fichier à chaque client signé.
2. `mentions-legales.html` : compléter SIRET, adresse et e-mail (obligatoire pour un site pro en France).

Mise en ligne sur le VPS Hostinger (nginx) :
```bash
scp index.html mentions-legales.html root@srv1715716.hstgr.cloud:/var/www/lois-build/
```
Ou, plus simple : glisser le dossier dans Netlify Drop / Cloudflare Pages (gratuit) et brancher le domaine.
