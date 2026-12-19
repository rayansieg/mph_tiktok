import argparse
import json
import os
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


def lancer(*commande):
    r = subprocess.run(list(commande), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("%s\n%s" % (" ".join(commande[:3]), r.stderr[-2000:]))
    return r.stdout


def etape(nom, journal):
    print(nom, flush=True)
    journal.append(nom)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("match", type=int)
    ap.add_argument("dossier")
    ap.add_argument("sortie")
    ap.add_argument("--langue", default="fr")
    ap.add_argument("--audio")
    ap.add_argument("--sans-commentaire", action="store_true")
    ap.add_argument("--reglages")
    a = ap.parse_args()
    d = os.path.abspath(a.dossier)
    journal = []

    etape("données du site", journal)
    meta = donnees.charger(a.match, d)
    meta.update(REGLAGES)
    if a.reglages:
        meta.update(json.load(open(a.reglages)))
    if os.path.exists(os.path.join(d, "tableau_brut.json")):
        lancer(sys.executable, os.path.join(ICI, "tableau.py"), os.path.join(d, "tableau_brut.json"), os.path.join(d, "logos"), str(a.match), os.path.join(d, "tableau.json"))
        meta["tableau"] = os.path.join(d, "tableau.json")

    audio = None
    if not a.sans_commentaire:
        etape("son du direct", journal)
        audio = a.audio
        if not audio:
            url = direct.trouver(meta)
            audio = direct.telecharger(url, d) if url else None
        if audio:
            etape("calage du son sur les recs", journal)
            cal = {k: v for k, v in calage.caler(d, audio).items() if v["sur"]}
            longs = [k for k, v in cal.items() if v["methode"] == "frappes"]
            if longs:
                json.dump(cal, open(os.path.join(d, "calage.json"), "w"), indent=1)
                meta["direct"] = {"audio": audio, "calage": os.path.join(d, "calage.json")}
            else:
                audio = None
        if not audio:
            etape("pas de son du direct exploitable : sons du jeu seuls", journal)

    etape("plan de montage", journal)
    json.dump(meta, open(os.path.join(d, "meta.json"), "w"), ensure_ascii=False, indent=1)
    plan = os.path.join(d, "plan.json")
    print(lancer(sys.executable, os.path.join(ICI, "officiel.py"), os.path.join(d, "officiel.json"), d, os.path.join(d, "meta.json"), plan))
    if a.langue != "fr":
        lancer(sys.executable, os.path.join(ICI, "langue.py"), plan, a.langue, plan)

    etape("rendu", journal)
    video = os.path.join(d, "video.mp4")
    lancer("node", os.path.join(ICI, "render.js"), d, plan, video)

    etape("mixage", journal)
    commande = [sys.executable, os.path.join(ICI, "mixage.py"), plan, d, video, a.sortie]
    if audio:
        json.dump({"audio": audio, "calage": os.path.join(d, "calage.json"), "continu": True, "gain_sons": 0.0, "gain_voix": 1.5}, open(os.path.join(d, "voix.json"), "w"), indent=1)
        commande.append(os.path.join(d, "voix.json"))
    lancer(*commande)
    etape("terminé : " + a.sortie, journal)


if __name__ == "__main__":
    main()
