# Polypolitique

Site d'information neutre sur la présidentielle 2027, mis à jour automatiquement chaque matin.

## Comment c'est rangé
- `src/data/*.json` : toutes les données (16 fichiers : candidats, sondages, agenda, test, programmes…).
- `src/template.html` : la maquette du site. Les données y sont injectées par `build/assemble.py` (qui produit `index.html`, l'aperçu).
- `build/build.py [ADRESSE]` : construit le site final dans `site/` (31 pages pré-rendues, sitemap, images, CNAME si domaine).
- `scripts/` : l'automatisation.
  - `quotidien.py` : chef d'orchestre (sondages → collecte → édition → construction → contrôle final). Rien n'est mis en ligne si le contrôle échoue : la version de la veille reste.
  - `maj_sondages.py` : sondages depuis le fichier public Sondax (data.gouv.fr) ; alerte si un candidat franchit 3 %.
  - `collecte.py` : articles des flux RSS de la liste blanche (`config.json`), texte complet.
  - `edition.py` : résumés et agenda rédigés par Claude puis vérifiés (garde-fous codés + 2e Claude vérificateur, 2 médias minimum, 3 pour le judiciaire, citations vérifiées mot à mot).
  - `liens.py` : chaque lundi, liens morts remplacés par leur archive (archive.org) ou signalés.
- `.github/workflows/` : `quotidien.yml` (chaque matin), `liens.yml` (chaque lundi).

## Règles automatiques
- Aucune mise à jour la veille et le jour du vote (loi de 1977) ; arrêt définitif après le 2 mai 2027 (archive).
- Plafond de dépense à régler dans la console Anthropic (environ 15 $/mois).
- Côme reçoit un e-mail de GitHub seulement si une mise à jour échoue, ou une « issue » s'il y a une décision à prendre (nouveau candidat ≥ 3 %, lien mort sans archive).

## Mise en place (une seule fois)
1. Dépôt `polypolitique.github.io` sur le compte GitHub « polypolitique », y déposer tout ce dossier.
2. Settings → Pages → Source : **GitHub Actions**.
3. Settings → Secrets and variables → Actions : secret `ANTHROPIC_API_KEY` ; variable `SITE_URL` (ex. `https://polypolitique.fr`) quand le domaine existe.
4. Actions → « Mise à jour quotidienne » → Run workflow, pour la première mise en ligne.

## Modifier le site à la main
Éditer `src/template.html` ou `src/data/*.json` (jamais `index.html`), puis `python3 build/build.py`.
