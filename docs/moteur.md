# Moteur : état au 16/12/2026

Chaîne testée de bout en bout sur un match (PDV – Rhoades, J4, 6-3). Prérequis : Node 20+, Python 3.11+, ffmpeg, Chrome ou Chromium (`CHROME_PATH` si besoin), `npm install`, `pip install -r requirements.txt`.

```bash
node moteur/extract.js match.hbr2 travail/match.json
python3 moteur/analyse.py travail/match.json travail/moments.json <pseudo d'un joueur à domicile>
python3 moteur/plan.py travail/match.json travail/moments.json selection.json travail/plan.json
node moteur/render.js match.hbr2 travail/plan.json travail/video.mp4
MPH_SONS=sons python3 moteur/mixage.py travail/plan.json travail/match.json travail/video.mp4 resume.mp4 <pseudo domicile> [voix.json]
```

| Fichier | Rôle |
| --- | --- |
| `extract.js` | Rejoue le `.hbr2` avec node-haxball et écrit positions, vitesses, touches, score et chrono à chaque image |
| `analyse.py` | Détecte buts, occasions, poteaux, arrêts, dribbles, feintes, « il fallait frapper » et les note |
| `plan.py` | Transforme la sélection en plan image par image : caméra, bandeau de score, cartes, ralentis, carte de fin |
| `render.js` | Filme `page/index.html` (vrai rendu Haxball + habillage MPH) image par image et encode en H.264 |
| `mixage.py` | Pose bruitages, ambiance et commentaire calé, normalise à −14 LUFS |
| `sync_son.py` | Cherche le décalage entre le son d'un stream et le replay d'après les réactions aux buts |
| `page/` | Page de rendu ; `api.js` et `defaultRenderer.js` viennent de `mph/public/replay-player` |

`docs/exemple-selection.json` montre le format de la sélection de moments.

## Limites connues

- Un seul rec par match ; les camps sont déduits d'un pseudo, pas de l'API du site.
- `sync_son.py` et l'intégration du commentaire ne sont pas encore testés sur un match complet.
- Les sons ne sont pas dans le dépôt : `mixage.py` attend un dossier `sons/` (à remplacer par les sons de Haxball).
- Pas encore de service, d'accroche, de mise en contexte, de sous-titres ni d'écrans de fin.
