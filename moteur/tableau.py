import base64
import io
import json
import os
import sys

from PIL import Image

TITRES = {"Quart": "QUARTS DE FINALE", "Demi": "DEMI-FINALES", "Finale": "FINALE"}


def logo(dossier, chemin):
    if not chemin:
        return None
    fichier = os.path.join(dossier, os.path.basename(chemin))
    if not os.path.exists(fichier):
        return None
    im = Image.open(fichier).convert("RGBA")
    im.thumbnail((160, 160))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def main():
    brut = json.load(open(sys.argv[1]))
    dossier, courant = sys.argv[2], int(sys.argv[3])
    rang_courant = next(m["roundRank"] for m in brut if m["id"] == courant)
    colonnes = {}
    for m in sorted(brut, key=lambda x: (x["roundRank"], x["renderOrder"])):
        joue = bool(m["result"]) and m["id"] != courant and m["roundRank"] <= rang_courant
        gagnant = None
        if joue and m["winnerId"] is not None:
            gagnant = "home" if m["winnerId"] == m["homeTeamId"] else "away"
        tab = "t.a.b. %d - %d" % (m["homeShootout"], m["awayShootout"]) if joue and m["homeShootout"] is not None else None
        colonnes.setdefault(m["type"], []).append({
            "home": m["homeName"].strip(), "away": m["awayName"].strip(), "homeLogo": logo(dossier, m["homeImage"]), "awayLogo": logo(dossier, m["awayImage"]),
            "score": "%d - %d" % (m["homeGoals"], m["awayGoals"]) if joue else "-", "tab": tab, "gagnant": gagnant, "joue": joue, "courant": m["id"] == courant})
    out = [{"titre": TITRES.get(t, t.upper()), "matchs": ms} for t, ms in colonnes.items()]
    if "Finale" not in colonnes and len(out[-1]["matchs"]) == 2:
        out.append({"titre": "FINALE", "matchs": [{"home": "Vainqueur demi 1", "away": "Vainqueur demi 2", "homeLogo": None, "awayLogo": None, "score": "-", "tab": None, "gagnant": None, "joue": False, "courant": False}]})
    json.dump({"badge": "CE MATCH", "colonnes": out}, open(sys.argv[4], "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
