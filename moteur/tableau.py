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


COURTS = {"Quart": "quart", "Demi": "demi", "Finale": "finale"}


def main():
    brut = json.load(open(sys.argv[1]))
    dossier, courant = sys.argv[2], int(sys.argv[3])
    par_id = {m["id"]: m for m in brut}
    rang = par_id[courant]["roundRank"]
    ordre = {}
    for m in sorted(brut, key=lambda x: (x["roundRank"], x["renderOrder"])):
        ordre[m["id"]] = sum(1 for x in ordre if par_id[x]["type"] == m["type"]) + 1

    def avant(m):
        return bool(m["result"]) and m["roundRank"] < rang

    def camp(m, cote):
        parent = par_id.get(m.get("parentMatch%sId" % cote))
        if parent is not None and not avant(parent):
            return "Vainqueur %s %d" % (COURTS.get(parent["type"], parent["type"].lower()), ordre[parent["id"]]), None
        return m["%sName" % cote.lower()].strip(), logo(dossier, m["%sImage" % cote.lower()])
    colonnes = {}
    for m in sorted(brut, key=lambda x: (x["roundRank"], x["renderOrder"])):
        joue = avant(m)
        gagnant = None
        if joue and m["winnerId"] is not None:
            gagnant = "home" if m["winnerId"] == m["homeTeamId"] else "away"
        tab = "t.a.b. %d - %d" % (m["homeShootout"], m["awayShootout"]) if joue and m["homeShootout"] is not None else None
        (home, home_logo), (away, away_logo) = camp(m, "Home"), camp(m, "Away")
        colonnes.setdefault(m["type"], []).append({
            "home": home, "away": away, "homeLogo": home_logo, "awayLogo": away_logo,
            "score": "%d - %d" % (m["homeGoals"], m["awayGoals"]) if joue else "-", "tab": tab, "gagnant": gagnant, "joue": joue, "courant": m["id"] == courant})
    out = [{"titre": TITRES.get(t, t.upper()), "matchs": ms} for t, ms in colonnes.items()]
    if "Finale" not in colonnes and len(out[-1]["matchs"]) == 2:
        out.append({"titre": "FINALE", "matchs": [{"home": "Vainqueur demi 1", "away": "Vainqueur demi 2", "homeLogo": None, "awayLogo": None, "score": "-", "tab": None, "gagnant": None, "joue": False, "courant": False}]})
    json.dump({"badge": "CE MATCH", "colonnes": out}, open(sys.argv[4], "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
