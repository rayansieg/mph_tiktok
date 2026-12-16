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


def main():
    plan_dir, audio_path, sortie = sys.argv[1], sys.argv[2], sys.argv[3]
    officiel = json.load(open(os.path.join(plan_dir, "officiel.json")))
    audio = decode(audio_path)
    det = detection(audio, decode(os.path.join(SONS, "kick.wav")))
    res = {}
    curseur = 0.0
    vus = []
    for tr in officiel["tracks"]:
        rec = tr["source"]
        if rec in vus:
            continue
        vus.append(rec)
        frappes, buts, duree = evenements(json.load(open(os.path.join(plan_dir, rec + ".json"))))
        if len(frappes) < 1:
            continue
        r = meilleur(det, frappes, curseur, len(audio) / SR)
        if r is None:
            continue
        off, score, second = r
        sur = score > 0.25 and score > second * 1.25
        res[rec] = {"offset": round(off, 3), "score": round(score, 3), "second": round(second, 3), "frappes": int(len(frappes)), "sur": bool(sur)}
        print(rec, res[rec], "fin", round(off + duree, 1))
        if sur:
            curseur = off + duree - 5
    json.dump(res, open(sortie, "w"), indent=1)


if __name__ == "__main__":
    main()
