import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse
import parole
import plan

FPS_SIM = plan.FPS_SIM
FPS_OUT = plan.FPS_OUT
PERIODES = {"Mi-temps 1": "1RE MT", "Mi-temps 2": "2E MT", "Prolongation 1": "PROL 1", "Prolongation 2": "PROL 2"}


class Piste:
    def __init__(self, ordre, track, m):
        t = m["ticks"]
        self.ordre = ordre
        self.track = track
        self.rec = int(track["source"])
        self.label = track["label"]
        self.base = track["clockBase"]
        self.duree = track["periodSeconds"]
        self.tab = track["label"].startswith("Tirs au but")
        self.m = m
        self.frame = np.array([x[0] for x in t])
        self.clock = np.array([x[3] for x in t])
        self.state = np.array([x[4] for x in t])
        self.red = np.array([x[1] for x in t])
        self.blue = np.array([x[2] for x in t])
        self.ball = np.array([[x[5], x[6]] for x in t])
        self.bvel = np.array([[x[7], x[8]] for x in t])
        self.players = {int(k): v["name"] for k, v in m["players"].items()}
        self.pos = {}
        self.side = {}
        for i, x in enumerate(t):
            for p in x[9]:
                self.pos.setdefault(p[0], {})[i] = (p[2], p[3])
                self.side[p[0]] = p[1]
        self.n = len(t)
        self.red_team = None
        self.match = None

    def idx(self, frame):
        return int(min(self.n - 1, max(0, np.searchsorted(self.frame, frame))))

    def seconds(self, i):
        return self.base + (0 if self.duree == 0 else min(float(self.clock[i]), self.duree))

    def minute(self, i):
        return int(self.seconds(i) // 60) + 1

    def hud(self, i):
        return self.match.hud(self, i)


class Rencontre:
    def __init__(self, officiel, dossier, meta):
        self.meta = meta
        self.home, self.away = meta["domicile"]["id"], meta["exterieur"]["id"]
        self.pistes = []
        for k, tr in enumerate(officiel["tracks"]):
            p = Piste(k, tr, json.load(open(os.path.join(dossier, tr["source"] + ".json"))))
            p.match = self
            self.pistes.append(p)
        self.events = []
        for e in officiel["events"]:
            if e["trackId"] is None or e["frame"] is None:
                continue
            p = self.piste_de(e["trackId"], e["frame"])
            benef = e["teamId"] if e["type"] != "own_goal" else (self.away if e["teamId"] == self.home else self.home)
            self.events.append(dict(e, piste=p, i=p.idx(e["frame"]), benef=benef))
        self.events.sort(key=lambda e: (e["piste"].ordre, e["frame"]))
        self.equipe_de = {}
        for e in self.events:
            p, i = e["piste"], e["i"]
            j = max(1, i)
            while j < p.n - 1 and p.red[j] == p.red[j - 1] and p.blue[j] == p.blue[j - 1] and j < i + 30:
                j += 1
            red_scored = p.red[j] > p.red[j - 1]
            autre = self.away if e["benef"] == self.home else self.home
            p.red_team = e["benef"] if red_scored else autre
        for p in self.pistes:
            if p.red_team is not None:
                for pid, side in p.side.items():
                    if side in (1, 2):
                        self.equipe_de[p.players[pid]] = p.red_team if side == 1 else (self.away if p.red_team == self.home else self.home)
        for p in self.pistes:
            if p.red_team is None:
                votes = [self.equipe_de.get(p.players[pid]) for pid, side in p.side.items() if side == 1]
                votes = [v for v in votes if v]
                p.red_team = max(set(votes), key=votes.count) if votes else self.home
        self.tab = []
        for p in self.pistes:
            if p.tab:
                but = np.where(p.state == 2)[0]
                self.tab.append({"piste": p, "equipe": p.red_team, "but_i": int(but[0]) if len(but) else None})

    def piste_de(self, source, frame):
        cands = [p for p in self.pistes if str(p.rec) == str(source)]
        for p in cands:
            if p.track["start"] <= frame <= p.track["end"]:
                return p
        return cands[0]

    def score(self, piste, i):
        f = piste.frame[i]
        h = a = 0
        for e in self.events:
            if (e["piste"].ordre, e["frame"]) <= (piste.ordre, f):
                if e["benef"] == self.home:
                    h += 1
                else:
                    a += 1
        return h, a

    def score_tab(self, piste, i):
        h = a = 0
        for k in self.tab:
            p = k["piste"]
            if k["but_i"] is None or p.ordre > piste.ordre or (p.ordre == piste.ordre and k["but_i"] > i):
                continue
            if k["equipe"] == self.home:
                h += 1
            else:
                a += 1
        return h, a

    def hud(self, piste, i):
        h, a = self.score(piste, i)
        sec = piste.seconds(i)
        if piste.tab:
            th, ta = self.score_tab(piste, i)
            periode = "T.A.B. %d - %d" % (th, ta)
            prog = 1.0
        else:
            periode = PERIODES.get(piste.label, "PÉNALTY" if piste.duree == 0 else piste.label.upper())
            prog = 1.0 if piste.duree == 0 else round(min(1.0, float(piste.clock[i]) / piste.duree), 4)
        return {"home": h, "away": a, "time": plan.fmt(sec), "period": periode, "progress": prog,
                "homeColor": self.meta["domicile"]["couleur"], "awayColor": self.meta["exterieur"]["couleur"]}


def buts(rc):
    out = []
    for e in rc.events:
        p = e["piste"]
        mt = analyse.Match(p.m, sorted(p.side)[0])
        detect = [g for g in analyse.goal_events(mt, analyse.touches(mt)) if abs(g["i"] - e["i"]) <= 5]
        out.append({"kind": "but", "piste": p, "frame": e["frame"], "start": detect[0]["start"] if detect else None,
                    "label": e["type"] + " " + e["playerName"], "scorer": e["playerName"], "own": e["type"] == "own_goal",
                    "assist": e.get("assistName"), "home_scored": e["benef"] == rc.home, "penalty": e["type"] == "penalty"})
    return out


def extras(rc, nombre, limites):
    cands = []
    for p in rc.pistes:
        if p.duree == 0:
            continue
        mt = analyse.Match(p.m, sorted(p.side)[0])
        moments, _, _ = analyse.collect(mt)
        but_i = [e["i"] for e in rc.events if e["piste"] is p]
        for mo in moments:
            if mo["kind"] == "but" or any(abs(mo["focus"] - b) < 8 * FPS_SIM for b in but_i):
                continue
            if mo["kind"] == "feinte" and mo["score"] < 70:
                continue
            if mo["kind"] == "occasion" and not mo["label"].startswith(("Poteau", "Arrêt")):
                continue
            if mo["kind"] == "dribble" and " élimine " not in mo["label"]:
                continue
            cands.append(dict(mo, piste=p))
    cands.sort(key=lambda x: -x["score"])
    pris, par_type = [], {}
    for c in cands:
        if len(pris) >= nombre:
            break
        if par_type.get(c["kind"], 0) >= limites.get(c["kind"], 1):
            continue
        if any(c["piste"] is x["piste"] and abs(c["focus"] - x["focus"]) < 10 * FPS_SIM for x in pris):
            continue
        pris.append(c)
        par_type[c["kind"]] = par_type.get(c["kind"], 0) + 1
    return pris, cands


def choix_accroche(liste):
    h = a = 0
    meilleur, choix = -1.0, None
    for mo in liste:
        if mo["kind"] != "but":
            continue
        egal_avant = h == a
        if mo["home_scored"]:
            h += 1
        else:
            a += 1
        decisif = h == a or (egal_avant and abs(h - a) == 1)
        p = mo["piste"]
        note = p.ordre * 100 + p.minute(p.idx(mo["frame"])) + (1000 if decisif else 0)
        if note > meilleur:
            meilleur, choix = note, mo
    return choix


def accroche(b, mo, noms):
    p = mo["piste"]
    focus = p.idx(mo["frame"])
    b.tl = p
    mt = analyse.Match(p.m, sorted(p.side)[0])
    frappes = [t["i"] for t in analyse.touches(mt) if t["i"] < focus - 3]
    i1 = max(1, (frappes[-1] if frappes and focus - frappes[-1] < 3 * FPS_SIM else focus - int(0.8 * FPS_SIM)) - 2)
    i0 = max(0, i1 - int(3.2 * FPS_SIM))
    cam = plan.Camera(p)
    path = cam.path(i0, i1, lambda i: plan.VIEW_CLOSE if i >= i1 - 70 else plan.VIEW_BASE)
    cap = {"pill": "LE MOMENT DU MATCH", "text": "%s  ? - ?  %s" % (noms[0], noms[1]), "sub": None, "alpha": 1.0, "color": None}

    def masque(st, *_):
        st["hud"] = dict(st["hud"], home="?", away="?", time="--:--", period="", progress=0)
    n0 = len(b.frames)
    b.segments.append({"t": round(b.t(), 2), "kind": "accroche", "label": mo["label"], "voix": round((i1 - i0) / FPS_SIM, 2)})
    b.play(i0, i1, lambda i: 1.0, path, None, masque, flash_in=False)
    b.hold(i1, int(1.0 * FPS_OUT), path, cap, masque)
    for st in b.frames[n0:]:
        st["rec"] = p.rec


def contexte(b, rc, duree):
    p = rc.pistes[0]
    b.tl = p
    path = plan.Camera(p).path(0, 1, lambda i: plan.VIEW_WIDE)
    n = int(duree * FPS_OUT)
    n0 = len(b.frames)
    b.segments.append({"t": round(b.t(), 2), "kind": "contexte", "label": "tableau", "voix": 0})
    b.hold(0, n, path, None, lambda st, k: st.update({"contexte": {"alpha": round(min(1.0, k / 5, (n - k) / 5), 3)}}))
    for st in b.frames[n0:]:
        st["rec"] = p.rec


def tirs_au_but(b, rc, noms, reglages, base, voix=None):
    for n, k in enumerate(rc.tab):
        p = k["piste"]
        mt = analyse.Match(p.m, sorted(p.side)[0])
        frappes = [t["i"] for t in analyse.touches(mt) if t["kick"]]
        jeu = np.where(p.state == 1)[0]
        tir = frappes[0] if frappes else int(jeu[0]) if len(jeu) else 0
        vit = np.hypot(p.bvel[:, 0], p.bvel[:, 1])
        sauts = [int(i) for i in jeu if i >= 2 and vit[i] - vit[i - 2] > 3]
        if sauts:
            tir = sauts[0]
        reg = reglages.get(str(base + n), {})
        i0 = max(0, tir - int(0.7 * FPS_SIM))
        if len(jeu) and np.hypot(*(p.ball[tir] - p.ball[int(jeu[0])])) > 60:
            i0 = min(i0, max(int(jeu[0]), tir - int(2.0 * FPS_SIM)))
        if voix and str(base + n) not in reglages:
            fin0 = (k["but_i"] + int(0.8 * FPS_SIM)) if k["but_i"] is not None else tir + int(2.4 * FPS_SIM)
            reg = {"avant": voix.avant(p.rec, int(p.frame[i0]), 3.5), "apres": voix.apres(p.rec, int(p.frame[min(p.n - 1, fin0)]), 1.5)}
        if "avant" in reg:
            i0 = max(0, i0 - int(reg["avant"] * FPS_SIM))
        fin = (k["but_i"] + int(0.8 * FPS_SIM)) if k["but_i"] is not None else tir + int(2.4 * FPS_SIM)
        fin += int(reg.get("apres", 0) * FPS_SIM)
        i1 = min(p.n - 1, fin)
        verdict = k["but_i"] if k["but_i"] is not None else min(p.n - 1, tir + int(1.1 * FPS_SIM))
        tireur = next((p.players[pid] for pid, side in p.side.items() if side == 1), "?")
        tag = noms[0] if k["equipe"] == rc.home else noms[1]
        marque = k["but_i"] is not None

        def cap(i, kk, verdict=verdict, tireur=tireur, tag=tag, marque=marque, n=n):
            if i < verdict:
                return {"pill": "TIR AU BUT %d" % (n + 1), "text": tireur, "sub": tag, "alpha": 1.0, "color": None}
            return {"pill": "MARQUÉ" if marque else "RATÉ", "text": tireur, "sub": tag, "alpha": 1.0, "color": "#1f9d55" if marque else "#c0392b"}
        b.tl = p
        cam = plan.Camera(p)
        path = cam.path(i0, i1, lambda i: plan.VIEW_CLOSE)
        n0 = len(b.frames)
        b.segments.append({"t": round(b.t(), 2), "kind": "tir_au_but", "label": "%s %s" % (tireur, "marque" if marque else "rate")})
        b.play(i0, i1, lambda i: 1.0, path, cap)
        if marque:
            manque = int((1.6 + reg.get("apres", 0) - (i1 - k["but_i"]) / FPS_SIM) * FPS_OUT)
            if manque > 0:
                b.hold(i1, manque, path, cap(i1, 0))
        for st in b.frames[n0:]:
            st["rec"] = p.rec


def main():
    officiel = json.load(open(sys.argv[1]))
    dossier = sys.argv[2]
    meta = json.load(open(sys.argv[3]))
    sortie = sys.argv[4]
    rc = Rencontre(officiel, dossier, meta)
    noms = [meta["domicile"]["tag"], meta["exterieur"]["tag"]]
    liste = buts(rc)
    direct = meta.get("direct")
    voix = parole.Parole(direct["audio"], direct["calage"]) if direct else None
    if meta.get("replays") != "auto":
        for k in meta.get("replays", []):
            liste[k]["replay"] = True
    pris, cands = extras(rc, meta.get("extras", 2), meta.get("limites", {}))
    liste += pris
    liste.sort(key=lambda mo: (mo["piste"].ordre, mo["frame"]))
    reglages = meta.get("reglages", {})
    b = plan.Builder(rc.pistes[0], None)
    if meta.get("accroche"):
        mo = choix_accroche(liste)
        if mo:
            accroche(b, mo, noms)
    tableau = json.load(open(meta["tableau"])) if meta.get("tableau") else None
    if tableau:
        contexte(b, rc, meta.get("duree_contexte", 4.5))
    for k, mo in enumerate(liste):
        mo.update(meta.get("marges", {}).get(mo["kind"], {}))
        if voix and mo["kind"] in ("but", "occasion", "fallait_frapper"):
            rec = mo["piste"].rec
            avant, apres = mo.get("avant", 3.8 if mo["kind"] == "but" else 2.4), mo.get("apres", 1.1)
            mo["avant"] = avant + voix.avant(rec, mo["frame"] - avant * 60, 2.0)
            if mo["kind"] == "but":
                mo["besoin"] = voix.besoin(rec, mo["frame"] + apres * 60)
            else:
                mo["apres"] = apres + voix.apres(rec, mo["frame"] + apres * 60, 2.5)
        mo.update(reglages.get(str(k), {}))
    if meta.get("replays") == "auto":
        besoins = sorted([mo for mo in liste if mo["kind"] == "but" and mo.get("besoin", 0) >= 1.5], key=lambda mo: -mo["besoin"])
        for mo in besoins[:meta.get("replays_max", 3)]:
            mo["replay"] = True
    for mo in liste:
        p = mo["piste"]
        b.tl = p
        n0 = len(b.frames)
        plan.segment(b, p, plan.Camera(p), {k: v for k, v in mo.items() if k != "piste"}, noms)
        for st in b.frames[n0:]:
            st["rec"] = p.rec
    tirs_au_but(b, rc, noms, reglages, len(liste), voix)
    dern = rc.pistes[-1]
    li = dern.n - 1
    h, a = rc.score(dern, li)
    th, ta = rc.score_tab(dern, li)
    fin = {"homeName": noms[0], "awayName": noms[1], "home": h, "away": a, "homeColor": meta["domicile"]["couleur"], "awayColor": meta["exterieur"]["couleur"],
           "homeScorers": [], "awayScorers": [], "alpha": 1, "titre": "FIN DU MATCH", "note": meta["etape"] + (" · T.A.B. %d - %d" % (th, ta) if rc.tab else "")}
    for e in rc.events:
        txt = e["playerName"] + (" (csc)" if e["type"] == "own_goal" else " (pén.)" if e["type"] == "penalty" else "") + " %d'" % e["piste"].minute(e["i"])
        (fin["homeScorers"] if e["benef"] == rc.home else fin["awayScorers"]).append(txt)
    b.tl = dern
    path = plan.Camera(dern).path(max(0, li - 60), li, lambda i: plan.VIEW_WIDE)
    n0 = len(b.frames)
    b.hold(li, int(meta.get("fin", 3.5) * FPS_OUT), path, None, lambda st, k: st.update({"final": dict(fin, alpha=min(1, k / 8))}))
    for st in b.frames[n0:]:
        st["rec"] = dern.rec
    prev = None
    since = {"h": 99, "a": 99}
    for st in b.frames:
        hh = st["hud"]
        if hh["home"] == "?":
            hh["popH"] = hh["popA"] = 0.0
            continue
        if prev is not None:
            since["h"] = 0 if hh["home"] == prev["home"] + 1 else since["h"] + 1
            since["a"] = 0 if hh["away"] == prev["away"] + 1 else since["a"] + 1
        hh["popH"] = round(max(0.0, 1 - since["h"] / 24), 3)
        hh["popA"] = round(max(0.0, 1 - since["a"] / 24), 3)
        prev = hh
    out = {"frames": b.frames, "segments": b.segments, "fps": FPS_OUT, "recs": sorted({st["rec"] for st in b.frames}),
           "meta": {"homeTag": noms[0], "awayTag": noms[1], "stage": meta["etape"], "tableau": tableau}}
    json.dump(out, open(sortie, "w"))
    print("images", len(b.frames), "durée %.1f s" % (len(b.frames) / FPS_OUT))
    for s in b.segments:
        print("%6.1fs %-16s %s" % (s["t"], s["kind"], s["label"]))
    print("non retenus :", [(c["kind"], round(c["score"]), c["label"]) for c in cands if c not in pris][:8])


if __name__ == "__main__":
    main()
