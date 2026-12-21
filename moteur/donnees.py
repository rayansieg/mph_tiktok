import json
import os
import re
import subprocess
import sys

SITE = os.environ.get("MPH_SITE", "https://monpetithaxball.fr")
ETAPES = {"Quart": "QUART DE FINALE", "Demi": "DEMI-FINALE", "Finale": "FINALE"}
ICI = os.path.dirname(os.path.abspath(__file__))


class Signalee(RuntimeError):
    pass


def lire(chemin, binaire=False):
    r = subprocess.run(["curl", "-sS", "--fail", "-L", "--max-time", "120", SITE + chemin], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("lecture impossible : %s (%s)" % (chemin, r.stderr.decode().strip()))
    return r.stdout if binaire else r.stdout.decode("utf8")


def flux(html):
    motif = r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)'
    return "".join(json.loads(m.group(1)) for m in re.finditer(motif, html))


def objets(texte, cle):
    out, i, dec = [], 0, json.JSONDecoder()
    motif = '"' + cle + '":'
    while True:
        j = texte.find(motif, i)
        if j < 0:
            return out
        b = texte.rfind("{", 0, j)
        trouve = False
        while b >= 0 and j - b < 6000:
            try:
                o, fin = dec.raw_decode(texte[b:])
                if b + fin > j:
                    out.append(o)
                    i = b + fin
                    trouve = True
                    break
            except ValueError:
                pass
            b = texte.rfind("{", 0, b)
        if not trouve:
            i = j + 1


def etape(type_match):
    if type_match in ETAPES:
        return ETAPES[type_match]
    m = re.match(r"J(\d+)$", type_match or "")
    return "JOURNÉE " + m.group(1) if m else (type_match or "").upper()


def charger(match_id, dossier):
    os.makedirs(dossier, exist_ok=True)
    try:
        page = flux(lire("/resultats/%d" % match_id))
        match = next(o for o in objets(page, "homeTeamId") if o.get("id") == match_id)
    except (RuntimeError, StopIteration):
        raise Signalee("Match %d introuvable sur le site." % match_id) from None
    equipes = {o["id"]: o for o in objets(page, "shortName") if "homeColor" in o}
    try:
        officiel = json.loads(lire("/api/matches/%d/replay" % match_id))
    except RuntimeError:
        raise Signalee("Ce match n'a pas de replay sur le site : sa feuille n'est pas validée, ou elle l'a été sans enregistrement.") from None
    if not officiel.get("files"):
        raise Signalee("Ce match n'a aucun enregistrement sur le site.")
    json.dump(officiel, open(os.path.join(dossier, "officiel.json"), "w"))
    for f in officiel["files"]:
        rec = os.path.join(dossier, "%s.hbr2" % f["id"])
        if not os.path.exists(rec):
            open(rec, "wb").write(lire(f["url"], True))
        sortie = os.path.join(dossier, "%s.json" % f["id"])
        if not os.path.exists(sortie):
            subprocess.run(["node", os.path.join(ICI, "extract.js"), rec, sortie], check=True, capture_output=True)

    def equipe(i):
        e = equipes[i]
        return {"id": i, "nom": e["name"].strip(), "tag": e["shortName"], "couleur": e["homeColor"], "couleur2": e["awayColor"], "logo": e.get("image")}
    meta = {"match": match_id, "etape": etape(match["type"]), "type": match["type"], "joue": match.get("playedAt"),
            "domicile": equipe(match["homeTeamId"]), "exterieur": equipe(match["awayTeamId"])}
    if meta["domicile"]["couleur"].lower() == meta["exterieur"]["couleur"].lower():
        meta["exterieur"]["couleur"] = meta["exterieur"]["couleur2"]
    if match.get("isKnockout"):
        brut = []
        vus = set()
        for o in objets(flux(lire("/resultats?phase=finale")), "roundRank"):
            if o.get("bracketType") and o["id"] not in vus and not re.match(r"J\d+$", o.get("type") or ""):
                vus.add(o["id"])
                brut.append(o)
        logos = os.path.join(dossier, "logos")
        os.makedirs(logos, exist_ok=True)
        for o in brut:
            for cle in ("homeImage", "awayImage"):
                if o.get(cle) and not os.path.exists(os.path.join(logos, os.path.basename(o[cle]))):
                    open(os.path.join(logos, os.path.basename(o[cle])), "wb").write(lire(o[cle], True))
        json.dump(brut, open(os.path.join(dossier, "tableau_brut.json"), "w"), ensure_ascii=False)
    return meta


if __name__ == "__main__":
    print(json.dumps(charger(int(sys.argv[1]), sys.argv[2]), ensure_ascii=False, indent=1))
