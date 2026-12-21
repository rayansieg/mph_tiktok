# Service de résumés

`service/serveur.py` expose le moteur en HTTP pour le studio. Une seule vidéo est fabriquée à la fois ; les autres attendent en file. L'état de chaque résumé est gardé sur disque (`RESUMES_DONNEES`) et survit à un redémarrage.

## Lancer

```bash
RESUMES_API_KEY=... RESUMES_DONNEES=/donnees PORT=3008 python3 service/serveur.py
```

| Variable | Rôle |
| --- | --- |
| `RESUMES_API_KEY` | Clé attendue dans `Authorization: Bearer <clé>` (obligatoire) |
| `RESUMES_DONNEES` | Dossier des résumés (travail et MP4) |
| `PORT` | Port d'écoute, 3008 par défaut |
| `MPH_SITE` | Adresse du site, `https://monpetithaxball.fr` par défaut |
| `MPH_TWITCH` | Page des rediffusions Twitch |
| `MPH_WHISPER` | Modèle de transcription (dossier ou nom faster-whisper) |
| `MPH_TRADUCTION` | Dossier du modèle de traduction français → anglais (CTranslate2, `source.spm` et `target.spm`) ; absent : les sous-titres restent en français |
| `CHROME_PATH`, `NODE_PATH` | Chrome et modules Node du rendu |

Le `Dockerfile` installe tout, modèles compris. Il n'a pas encore été construit ni essayé.

## Routes

Toutes sous `/api/resumes`, sauf `GET /health`.

| Route | Rôle |
| --- | --- |
| `GET /api/resumes` | Liste des résumés, du plus récent au plus ancien |
| `POST /api/resumes` | Crée un résumé : `{match, langue: "fr"|"en", commentaire, sousTitres, validation}` |
| `GET /api/resumes/<id>` | État d'un résumé et lignes de sous-titres |
| `PUT /api/resumes/<id>/sous-titres` | Remplace le texte des lignes : `{lignes: [texte, …]}`, une chaîne vide retire la ligne |
| `POST /api/resumes/<id>/rendu` | Lance le rendu d'un résumé en attente de validation |
| `GET /api/resumes/<id>/video` | Le MP4, une fois terminé |
| `DELETE /api/resumes/<id>` | Supprime un résumé qui n'est pas en cours de fabrication |

États : `en_attente`, `preparation`, `a_valider`, `rendu`, `termine`, `erreur`. Avec `validation` (par défaut), le résumé s'arrête à `a_valider` après la préparation : c'est là que les sous-titres se corrigent. `etape` décrit l'étape en cours et `avancement` la part du rendu déjà faite.

## Sous-titres

Le commentaire gardé dans la vidéo est d'abord transcrit en français (noms des joueurs et des équipes donnés au modèle), puis le texte est traduit. Les deux étapes se trompent : une phrase mal entendue reste fausse après traduction. Les sous-titres passent donc toujours par la validation avant le rendu.
