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
| `calage.py` | Cale chaque rec dans l'audio du direct en y cherchant le son de frappe de Haxball |
| `sous_titres.py` | Ajoute au plan les sous-titres mot à mot du commentaire |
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
- Pas encore de service, d'accroche, de mise en contexte, de sous-titres ni d'écrans de fin.

## Commentaire et sous-titres

1. `python3 moteur/calage.py <dossier du match> <audio du direct> calage.json` : retrouve, rec par rec, où il se place dans le direct en cherchant le son de frappe de Haxball dans l'audio. Un rec marqué `"sur": false` (moins de trois frappes, comme un tir au but) se cale à la main sur les pics de frappe.
2. Transcription mot à mot de l'audio (Whisper) dans `transcript.json` ; les trous de plus de 25 s sont à retranscrire à part.
3. `docs/exemple-voix.json` : passages gardés par séquence (`bornes`, en secondes depuis le début de la séquence), séquences muettes (`muet`), passage libre sur l'écran de fin (`libres`), corrections de sous-titres par numéro de mot (`retouches`, une chaîne vide retire le mot).
4. `docs/exemple-meta.json`, `reglages` : allonge une séquence pour laisser finir une phrase (`apres`, `avant`, en secondes) ; `fin` : durée de l'écran de fin.
5. `python3 moteur/mixage.py plan.json <dossier> - - voix.json` écrit `voix.json` (mots et instants dans la vidéo) sans mixer ; `python3 moteur/sous_titres.py plan.json voix.json <remplace|ajoute> plan_st.json` ajoute les sous-titres mot à mot au plan (`remplace` : à la place de la carte du moment, `ajoute` : au bas du terrain, carte conservée).
6. Rendu de `plan_st.json`, puis `mixage.py plan_st.json <dossier> video.mp4 sortie.mp4 voix.json`.

## Arrêts et longueur des séquences

- `analyse.arrets` repère les arrêts sur la trajectoire de la balle : balle qui file vers le but (dans le cadre, à moins de 50 images de la ligne) et touchée par un défenseur. Le score monte avec la vitesse et la proximité du but.
- `docs/exemple-meta.json` : `limites` fixe le nombre de moments hors buts par type (`occasion`, `dribble`, `feinte`, `fallait_frapper`), `marges` la durée montrée avant et après l'action par type (`avant`, `apres`, en secondes), `reglages` la même chose pour une séquence précise.

## Version anglaise

- `python3 moteur/langue.py plan.json en plan_en.json` traduit tous les textes à l'écran (titres des cartes, périodes, étape, écran de fin) ; les règles sont dans `langue.py`, une liste par langue.
- Sous-titres traduits : `docs/exemple-sous-titres-en.json` liste les phrases (`de`, `a` en secondes de la vidéo, `texte`) ; `python3 moteur/sous_titres.py plan_en.json sous_titres_en.json phrases plan_en_st.json` les pose au bas du terrain, découpées en morceaux de 26 caractères au plus.
- Son du direct en continu : `"continu": true` dans la configuration de la voix, `"gain_sons": 0` pour ne pas doubler les sons du jeu déjà présents dans le direct.

## Accroche

`"accroche": true` dans la configuration du match ouvre la vidéo sur une action coupée juste avant son dénouement, score masqué (« ? - ? »). Le moteur prend le but décisif le plus tardif (égalisation ou prise d'avantage), montre 3 s d'approche, fige l'image 0,3 s avant le but, puis enchaîne sur le résumé.

## Mise en contexte : tableau de phase finale

- `python3 moteur/tableau.py <matchs de phase finale du site>.json <dossier des logos> <id du match> tableau.json` prépare le tableau tel qu'il était avant le match : résultats des tours précédents, match du jour mis en avant, suite du tableau en attente. Les logos sont réduits et intégrés au fichier.
- `"tableau": "tableau.json"` dans la configuration du match ajoute l'écran après l'accroche (`duree_contexte`, 4,5 s par défaut). L'écran reprend l'affichage du site (`knockout-stage-view.tsx` et `match-card.tsx` de `mph`) : cartes de match, vainqueur en gras orange, tirs au but sous le score, titres de tour en majuscules.
- L'accroche se fige deux images avant la dernière frappe qui mène au but, pour ne pas montrer une balle déjà partie vers la cage.

## Tout automatique

`python3 moteur/auto.py <id du match> <dossier de travail> sortie.mp4 [--langue en] [--audio fichier] [--sans-commentaire] [--reglages fichier.json]` fait tout sans intervention :

1. `donnees.py` lit le site : équipes, noms courts, couleurs, étape, pistes, événements, recs, tableau de phase finale et logos.
2. `direct.py` retrouve la rediffusion Twitch du match par son titre et en télécharge le son (`--audio` pour fournir un enregistrement, par exemple celui de la cabine du studio).
3. `calage.py` place chaque rec dans le son : recherche des frappes pour les mi-temps et prolongations, puis chaîne ordonnée pour les tirs au but (frappe du tireur, son de but présent ou absent, écart borné entre deux tirs).
4. `parole.py` repère les silences du commentaire et allonge chaque séquence jusqu'à la pause la plus proche, dans des limites fixées ; les ralentis vont aux buts où le commentaire continue le plus longtemps après le but (`replays_max`).
5. `tableau.py` montre le tableau tel qu'il était avant le match : tours précédents joués, même tour et suite en attente.
6. Plan, traduction des textes, rendu, mixage avec le son du direct en continu.

Sans son exploitable, la vidéo sort avec les sons du jeu. Les valeurs par défaut sont dans `REGLAGES` de `auto.py`. Variables : `MPH_SITE`, `MPH_TWITCH`, `CHROME_PATH`.
