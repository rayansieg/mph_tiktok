import json
import os
import queue
import shutil
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "moteur"))
import auto
import donnees

DONNEES = os.environ.get("RESUMES_DONNEES", os.path.join(ICI, "..", "donnees"))
CLE = os.environ.get("RESUMES_API_KEY", "")
PORT = int(os.environ.get("PORT", "3008"))
LANGUES = ("fr", "en")
FILE = queue.Queue()
VERROU = threading.Lock()


def chemin(ident, *reste):
    return os.path.join(DONNEES, ident, *reste)


def lire(ident):
    try:
        return json.load(open(chemin(ident, "resume.json")))
    except (OSError, ValueError):
        return None


def ecrire(resume):
    with VERROU:
        resume["maj"] = int(time.time())
        tmp = chemin(resume["id"], "resume.json.tmp")
        json.dump(resume, open(tmp, "w"), ensure_ascii=False, indent=1)
        os.replace(tmp, chemin(resume["id"], "resume.json"))


def tous():
    out = []
    if os.path.isdir(DONNEES):
        for ident in os.listdir(DONNEES):
            r = lire(ident)
            if r:
                out.append(r)
    return sorted(out, key=lambda r: -r["cree"])


def sous_titres(ident):
    try:
        return json.load(open(chemin(ident, "travail", "sous_titres.json")))
    except (OSError, ValueError):
        return None


def suivre(resume):
    def suivi(etape, part=None):
        resume["etape"] = etape
        resume["avancement"] = None if part is None else round(part, 3)
        ecrire(resume)
    return suivi


def traiter(ident, phase):
    resume = lire(ident)
    if not resume:
        return
    travail = chemin(ident, "travail")
    try:
        if phase == "preparer":
            resume["etat"] = "preparation"
            ecrire(resume)
            etat = auto.preparer(resume["match"], travail, resume["langue"], None, resume["commentaire"], resume["sousTitres"], None, suivre(resume))
            resume.update(titre=etat["titre"], etapeMatch=etat["etape"], commentaire=bool(etat["audio"]), sousTitres=bool(etat["sous_titres"]))
            if resume["validation"]:
                resume["etat"] = "a_valider"
                resume["etape"] = "en attente de validation"
                ecrire(resume)
                return
        resume["etat"] = "rendu"
        ecrire(resume)
        auto.rendre(travail, chemin(ident, "resume.mp4"), suivre(resume))
        resume.update(etat="termine", etape="terminé", avancement=1.0, taille=os.path.getsize(chemin(ident, "resume.mp4")))
        ecrire(resume)
    except donnees.Signalee as erreur:
        resume.update(etat="erreur", erreur=str(erreur))
        ecrire(resume)
    except Exception as erreur:
        traceback.print_exc()
        resume.update(etat="erreur", erreur="La fabrication a échoué pendant l'étape « %s »." % resume.get("etape"), detail=str(erreur)[:1500])
        ecrire(resume)


def ouvrier():
    while True:
        ident, phase = FILE.get()
        traiter(ident, phase)
        FILE.task_done()


def reprendre():
    for r in tous():
        if r["etat"] in ("en_attente", "preparation"):
            FILE.put((r["id"], "preparer"))
        elif r["etat"] == "rendu":
            FILE.put((r["id"], "rendre"))


class Requete(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return None

    def repondre(self, code, corps):
        data = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def corps(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2_000_000:
            return None
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return None

    def autorise(self):
        if CLE and self.headers.get("Authorization") == "Bearer " + CLE:
            return True
        self.repondre(401, {"error": "Clé refusée"})
        return False

    def parties(self):
        return [p for p in self.path.split("?")[0].split("/") if p]

    def do_GET(self):
        p = self.parties()
        if p == ["health"]:
            return self.repondre(200, {"status": "ok", "service": "mph_tiktok"})
        if not self.autorise():
            return None
        if p == ["api", "resumes"]:
            return self.repondre(200, {"resumes": tous(), "enFile": FILE.qsize()})
        if len(p) >= 3 and p[:2] == ["api", "resumes"] and p[2].isalnum():
            resume = lire(p[2])
            if not resume:
                return self.repondre(404, {"error": "Résumé introuvable"})
            if len(p) == 3:
                return self.repondre(200, dict(resume, lignes=(sous_titres(p[2]) or {}).get("lignes", [])))
            if p[3:] == ["video"] and resume["etat"] == "termine":
                fichier = chemin(p[2], "resume.mp4")
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(os.path.getsize(fichier)))
                self.end_headers()
                with open(fichier, "rb") as f:
                    shutil.copyfileobj(f, self.wfile)
                return None
        return self.repondre(404, {"error": "Introuvable"})

    def do_POST(self):
        p = self.parties()
        if not self.autorise():
            return None
        body = self.corps()
        if body is None:
            return self.repondre(400, {"error": "Requête illisible"})
        if p == ["api", "resumes"]:
            match = body.get("match")
            if not isinstance(match, int) or match <= 0:
                return self.repondre(400, {"error": "Match invalide"})
            langue = body.get("langue", "fr")
            if langue not in LANGUES:
                return self.repondre(400, {"error": "Langue inconnue"})
            ident = "%d%s%d" % (match, langue, int(time.time()))
            os.makedirs(chemin(ident, "travail"), exist_ok=True)
            resume = {"id": ident, "match": match, "langue": langue, "commentaire": body.get("commentaire", True) is not False,
                      "sousTitres": body.get("sousTitres") is True, "validation": body.get("validation", True) is not False,
                      "etat": "en_attente", "etape": "en file d'attente", "avancement": None, "erreur": None, "cree": int(time.time()), "titre": None, "etapeMatch": None}
            ecrire(resume)
            FILE.put((ident, "preparer"))
            return self.repondre(200, resume)
        if len(p) == 4 and p[:2] == ["api", "resumes"] and p[3] == "rendu":
            resume = lire(p[2])
            if not resume or resume["etat"] != "a_valider":
                return self.repondre(409, {"error": "Ce résumé n'attend pas de validation"})
            resume.update(etat="rendu", etape="en file d'attente", validation=False)
            ecrire(resume)
            FILE.put((p[2], "rendre"))
            return self.repondre(200, resume)
        return self.repondre(404, {"error": "Introuvable"})

    def do_PUT(self):
        p = self.parties()
        if not self.autorise():
            return None
        body = self.corps()
        if len(p) == 4 and p[:2] == ["api", "resumes"] and p[3] == "sous-titres" and body is not None:
            resume = lire(p[2])
            actuel = sous_titres(p[2])
            if not resume or resume["etat"] != "a_valider" or actuel is None:
                return self.repondre(409, {"error": "Sous-titres non modifiables"})
            lignes = body.get("lignes")
            if not isinstance(lignes, list) or len(lignes) != len(actuel["lignes"]) or not all(isinstance(x, str) and len(x) < 300 for x in lignes):
                return self.repondre(400, {"error": "Lignes invalides"})
            for x, texte in zip(actuel["lignes"], lignes):
                x["texte"] = texte.strip()
            json.dump(actuel, open(chemin(p[2], "travail", "sous_titres.json"), "w"), ensure_ascii=False, indent=1)
            return self.repondre(200, {"lignes": actuel["lignes"]})
        return self.repondre(404, {"error": "Introuvable"})

    def do_DELETE(self):
        p = self.parties()
        if not self.autorise():
            return None
        if len(p) == 3 and p[:2] == ["api", "resumes"] and p[2].isalnum():
            resume = lire(p[2])
            if not resume:
                return self.repondre(404, {"error": "Résumé introuvable"})
            if resume["etat"] in ("preparation", "rendu"):
                return self.repondre(409, {"error": "Résumé en cours de fabrication"})
            shutil.rmtree(chemin(p[2]), ignore_errors=True)
            return self.repondre(200, {"success": True})
        return self.repondre(404, {"error": "Introuvable"})


def main():
    if not CLE:
        raise SystemExit("RESUMES_API_KEY manquant")
    os.makedirs(DONNEES, exist_ok=True)
    threading.Thread(target=ouvrier, daemon=True).start()
    reprendre()
    ThreadingHTTPServer(("0.0.0.0", PORT), Requete).serve_forever()


if __name__ == "__main__":
    main()
