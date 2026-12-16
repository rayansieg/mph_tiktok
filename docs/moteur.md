# Moteur : état au 16/12/2026

Chaîne testée de bout en bout sur un match (PDV – Rhoades, J4, 6-3). Prérequis : Node 20+, Python 3.11+, ffmpeg, Chrome ou Chromium (`CHROME_PATH` si besoin), `npm install`, `pip install -r requirements.txt`.

```bash
node moteur/extract.js match.hbr2 travail/match.json
python3 moteur/analyse.py travail/match.json travail/moments.json <pseudo d'un joueur à domicile>
python3 moteur/plan.py travail/match.json travail/moments.json selection.json travail/plan.json
node moteur/render.js match.hbr2 travail/plan.json travail/video.mp4
python3 moteur/mixage.py travail/plan.json travail/match.json travail/video.mp4 resume.mp4 [voix.json]
```

| Fichier | Rôle |
| --- | --- |
| `extract.js` | Rejoue le `.hbr2` avec node-haxball et écrit positions, vitesses, touches, score et chrono à chaque image |
| `analyse.py` | Détecte buts, occasions, poteaux, arrêts, dribbles, feintes, « il fallait frapper » et les note |
| `plan.py` | Transforme la sélection en plan image par image : caméra, bandeau de score, cartes, ralentis, carte de fin |
| `render.js` | Filme `page/index.html` (vrai rendu Haxball + habillage MPH) image par image et encode en H.264 |
| `mixage.py` | Pose les sons du jeu (frappe et but, sans foule) et le commentaire calé |
| `sons/`, `page/img/` | Sons et textures du client Haxball (`res.dat` de haxball.com) |
| `sync_son.py` | Cherche le décalage entre le son d'un stream et le replay d'après les réactions aux buts |
| `page/` | Page de rendu ; `api.js` et `defaultRenderer.js` viennent de `mph/public/replay-player` |

`docs/exemple-selection.json` montre le format de la sélection de moments.

## Match officiel en plusieurs recs

Le site sert publiquement les matchs validés : `GET /api/matches/<id>/replay` (pistes, buts officiels) et `GET /api/replays/<id>` (fichier `.hbr2`). Avec ce JSON (`officiel.json`), les recs et leur extraction dans un même dossier :

```bash
for r in dossier/*.hbr2; do node moteur/extract.js $r ${r%.hbr2}.json; done
python3 moteur/officiel.py dossier/officiel.json dossier docs/exemple-meta.json dossier/plan.json
node moteur/render.js dossier dossier/plan.json travail/video.mp4
python3 moteur/mixage.py dossier/plan.json dossier travail/video.mp4 resume.mp4
```

`officiel.py` prend les buts, buteurs et passeurs du site, déduit le camp de chaque équipe piste par piste, gère prolongations et tirs au but, et ajoute les meilleurs moments hors buts.

## Limites connues

- Les pénaltys accordés en cours de match (piste « Penalty ») ne sont pas encore montés ; un match saisi sans replay sur le site ne peut pas être résumé.
- Tags, couleurs et étape viennent d'un fichier `meta.json` écrit à la main.
- `sync_son.py` et l'intégration du commentaire ne sont pas encore testés sur un match complet.
- Pas encore de service, d'accroche, de mise en contexte, de sous-titres ni d'écrans de fin.
