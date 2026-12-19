import json
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse

SR = 8000
PAS = 80
SONS = os.environ.get("MPH_SONS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sons"))


def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def detection(audio, motif):
    m = motif - motif.mean()
    m /= np.linalg.norm(m) + 1e-9
    n = len(audio) + len(m) - 1
    size = 1 << int(np.ceil(np.log2(n)))
    corr = np.fft.irfft(np.fft.rfft(audio, size) * np.conj(np.fft.rfft(m, size)), size)[:len(audio)]
    energie = np.sqrt(np.convolve(audio ** 2, np.ones(len(m)), "full")[len(m) - 1:len(m) - 1 + len(audio)] + 1e-6)
    score = np.clip(corr / energie, 0, 1)
    k = len(score) // PAS
    return score[:k * PAS].reshape(k, PAS).max(axis=1)


def evenements(m):
    mt = analyse.Match(m, sorted({p[0] for x in m["ticks"] for p in x[9]})[0])
    frappes = [mt.frame[t["i"]] / 60.0 for t in analyse.touches(mt) if t["kick"]]
    buts = [mt.frame[i] / 60.0 for i in range(1, mt.n) if mt.state[i] == 2 and mt.state[i - 1] == 1]
    return np.array(frappes), np.array(buts), mt.frame[-1] / 60.0


def meilleur(det, temps, debut, fin):
    rate = SR / PAS
    idx0 = (temps * rate).astype(int)
    lo, hi = int(debut * rate), int(fin * rate)
    hi = min(hi, len(det) - idx0.max() - 2)
    if hi <= lo:
        return None
    lisse = np.maximum(det, np.maximum(np.roll(det, 1), np.roll(det, -1)))
    scores = np.zeros(hi - lo)
    for i in idx0:
        scores += lisse[lo + i:hi + i]
    scores /= len(idx0)
    k = int(np.argmax(scores))
    masque = np.ones(len(scores), bool)
    masque[max(0, k - int(2 * rate)):k + int(2 * rate)] = False
    second = float(scores[masque].max()) if masque.any() else 0.0
    return (lo + k) / rate, float(scores[k]), second


def tirs_courts(m):
    t = m["ticks"]
    vit = [float(np.hypot(x[7], x[8])) for x in t]
    sauts = [x[0] / 60.0 for i, x in enumerate(t) if i >= 2 and x[4] == 1 and vit[i] - vit[i - 2] > 3]
    propres = [x for n, x in enumerate(sauts) if n == 0 or x - sauts[n - 1] > 0.2]
    buts = [x[0] / 60.0 for i, x in enumerate(t) if i and x[4] == 2 and t[i - 1][4] != 2]
    return propres, (buts[0] if buts else None), t[-1][0] / 60.0


def candidats(det, det_but, sauts, but, debut, fin):
    rate = SR / PAS
    tir = sauts[0]
    lo = int((debut + tir) * rate)
    hi = min(len(det) - int(4 * rate) - int((sauts[-1] - tir) * rate), int((fin + tir) * rate))
    out = []
    for i in range(lo + 1, hi):
        if det[i] > 0.5 and det[i] >= det[i - 1] and det[i] >= det[i + 1]:
            note = float(det[i])
            for autre in sauts[1:]:
                j = i + int((autre - tir) * rate)
                note += 0.5 * float(det[j - 30:j + 31].max())
            if but is not None:
                j = i + int((but - tir) * rate)
                note += float(det_but[max(0, j - 15):j + 15].max())
            else:
                note += 1.0 - float(det_but[i:i + int(1.6 * rate)].max())
            out.append((i / rate - tir, note))
    return out


def chaine(det, det_but, courts, debut, ecart=45.0, fenetre=600.0):
    listes = [candidats(det, det_but, sauts, but, debut, debut + fenetre) for sauts, but, _ in courts]
    table = []
    for k, liste in enumerate(listes):
        ligne = {}
        for n, (off, note) in enumerate(liste):
            if k == 0:
                ligne[n] = (note, None)
                continue
            duree = courts[k - 1][2]
            avant = [(v[0], m) for m, v in table[k - 1].items() if listes[k - 1][m][0] + duree - 1 <= off <= listes[k - 1][m][0] + duree + ecart]
            if avant:
                total, m = max(avant)
                ligne[n] = (total + note, m)
        if not ligne:
            return None
        table.append(ligne)
    n = max(table[-1], key=lambda m: table[-1][m][0])
    out = []
    for k in range(len(listes) - 1, -1, -1):
        out.append(listes[k][n])
        n = table[k][n][1]
    return out[::-1]


def caler(dossier, audio_path):
    officiel = json.load(open(os.path.join(dossier, "officiel.json")))
    audio = decode(audio_path)
    det = detection(audio, decode(os.path.join(SONS, "kick.wav")))
    det_but = detection(audio, decode(os.path.join(SONS, "goal.wav")))
    res = {}
    curseur = 0.0
    vus = []
    courts = []
    for tr in officiel["tracks"]:
        rec = tr["source"]
        if rec in vus:
            continue
        vus.append(rec)
        m = json.load(open(os.path.join(dossier, rec + ".json")))
        frappes, buts, duree = evenements(m)
        if len(frappes) >= 8:
            r = meilleur(det, frappes, curseur, len(audio) / SR)
            if r is None:
                continue
            off, score, second = r
            sur = score > 0.25 and score > second * 1.25
            res[rec] = {"offset": round(off, 3), "score": round(score, 3), "sur": bool(sur), "methode": "frappes"}
            if sur:
                curseur = off + duree - 5
            continue
        sauts, but, duree = tirs_courts(m)
        if sauts:
            courts.append((rec, sauts, but, duree))
    if courts:
        suite = chaine(det, det_but, [c[1:] for c in courts], curseur)
        for c, v in zip(courts, suite or []):
            res[c[0]] = {"offset": round(v[0], 3), "score": round(v[1], 3), "sur": True, "methode": "tirs"}
    return res


def main():
    res = caler(sys.argv[1], sys.argv[2])
    json.dump(res, open(sys.argv[3], "w"), indent=1)
    for rec, v in res.items():
        print(rec, v)


if __name__ == "__main__":
    main()
