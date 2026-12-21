import argparse
import json
import os
import re
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import calage
import direct
import donnees

REGLAGES = {
    "extras": 5,
    "limites": {"occasion": 4, "dribble": 0, "feinte": 0, "fallait_frapper": 1},
    "marges": {"but": {"avant": 5.0, "apres": 2.4}, "occasion": {"avant": 3.2, "apres": 1.4}, "fallait_frapper": {"avant": 3.0, "apres": 1.5}},
    "replays": "auto",
    "replays_max": 3,
    "accroche": True,
    "fin": 5.3,
}


def lancer(*commande, suivi=None):
    p = subprocess.Popen(list(commande), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    sortie = []
    for ligne in p.stdout:
        sortie.append(ligne)
        m = re.match(r"image (\d+) / (\d+)", ligne)
        if m and suivi:
            suivi("rendu", int(m.group(1)) / max(1, int(m.group(2))))
    if p.wait() != 0:
        raise RuntimeError("%s : %s" % (os.path.basename(commande[1]) if len(commande) > 1 else commande[0], "".join(sortie)[-1500:]))
    return "".join(sortie)


def muet(_etape, _part=None):
    return None


def preparer(match, dossier, langue="fr", audio=None, commentaire=True, sous_titres=False, reglages=None, suivi=muet):
    d = os.path.abspath(dossier)
    suivi("données du site")
    meta = donnees.charger(match, d)
    meta.update(REGLAGES)
    meta.update(reglages or {})
    if os.path.exists(os.path.join(d, "tableau_brut.json")):
        lancer(sys.executable, os.path.join(ICI, "tableau.py"), os.path.join(d, "tableau_brut.json"), os.path.join(d, "logos"), str(match), os.path.join(d, "tableau.json"))
        meta["tableau"] = os.path.join(d, "tableau.json")
    if commentaire:
        suivi("son du direct")
        if not audio:
            url = direct.trouver(meta)
            audio = direct.telecharger(url, d) if url else None
        if audio:
            suivi("calage du son")
            cal = {k: v for k, v in calage.caler(d, audio).items() if v["sur"]}
            if any(v["methode"] == "frappes" for v in cal.values()):
                json.dump(cal, open(os.path.join(d, "calage.json"), "w"), indent=1)
                meta["direct"] = {"audio": audio, "calage": os.path.join(d, "calage.json")}
            else:
                audio = None
    else:
        audio = None
    suivi("plan de montage")
    json.dump(meta, open(os.path.join(d, "meta.json"), "w"), ensure_ascii=False, indent=1)
    plan = os.path.join(d, "plan.json")
    lancer(sys.executable, os.path.join(ICI, "officiel.py"), os.path.join(d, "officiel.json"), d, os.path.join(d, "meta.json"), plan)
    if langue != "fr":
        lancer(sys.executable, os.path.join(ICI, "langue.py"), plan, langue, plan)
    etat = {"match": match, "langue": langue, "audio": audio, "sous_titres": False, "titre": "%s - %s" % (meta["domicile"]["nom"], meta["exterieur"]["nom"]), "etape": meta["etape"]}
    if audio:
        json.dump({"audio": audio, "calage": os.path.join(d, "calage.json"), "continu": True, "gain_sons": 0.0, "gain_voix": 1.5, "sortie_voix": os.path.join(d, "coupes.json")},
                  open(os.path.join(d, "voix.json"), "w"), indent=1)
        if sous_titres:
            suivi("transcription du commentaire")
            lancer(sys.executable, os.path.join(ICI, "mixage.py"), plan, d, "-", "-", os.path.join(d, "voix.json"))
            lancer(sys.executable, os.path.join(ICI, "sous_titres_auto.py"), plan, os.path.join(d, "coupes.json"), audio, d, os.path.join(d, "meta.json"), langue, os.path.join(d, "sous_titres.json"))
            etat["sous_titres"] = True
    json.dump(etat, open(os.path.join(d, "etat.json"), "w"), ensure_ascii=False, indent=1)
    suivi("prêt")
    return etat


def rendre(dossier, sortie, suivi=muet):
    d = os.path.abspath(dossier)
    etat = json.load(open(os.path.join(d, "etat.json")))
    plan = os.path.join(d, "plan.json")
    final = plan
    if etat.get("sous_titres") and os.path.exists(os.path.join(d, "sous_titres.json")):
        lignes = [x for x in json.load(open(os.path.join(d, "sous_titres.json")))["lignes"] if x.get("texte", "").strip()]
        json.dump(lignes, open(os.path.join(d, "lignes.json"), "w"), ensure_ascii=False)
        final = os.path.join(d, "plan_final.json")
        lancer(sys.executable, os.path.join(ICI, "sous_titres.py"), plan, os.path.join(d, "lignes.json"), "phrases", final)
    suivi("rendu", 0.0)
    video = os.path.join(d, "video.mp4")
    lancer("node", os.path.join(ICI, "render.js"), d, final, video, suivi=suivi)
    suivi("mixage")
    commande = [sys.executable, os.path.join(ICI, "mixage.py"), final, d, video, sortie]
    if etat.get("audio"):
        commande.append(os.path.join(d, "voix.json"))
    lancer(*commande)
    suivi("terminé")
    return sortie


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("match", type=int)
    ap.add_argument("dossier")
    ap.add_argument("sortie")
    ap.add_argument("--langue", default="fr")
    ap.add_argument("--audio")
    ap.add_argument("--sans-commentaire", action="store_true")
    ap.add_argument("--sous-titres", action="store_true")
    ap.add_argument("--reglages")
    ap.add_argument("--phase", choices=["tout", "preparer", "rendre"], default="tout")
    a = ap.parse_args()

    def suivi(etape, part=None):
        if part is None or int(part * 100) % 10 == 0:
            print(etape if part is None else "%s %d %%" % (etape, part * 100), flush=True)
    if a.phase in ("tout", "preparer"):
        preparer(a.match, a.dossier, a.langue, a.audio, not a.sans_commentaire, a.sous_titres, json.load(open(a.reglages)) if a.reglages else None, suivi)
    if a.phase in ("tout", "rendre"):
        rendre(a.dossier, a.sortie, suivi)


if __name__ == "__main__":
    main()
