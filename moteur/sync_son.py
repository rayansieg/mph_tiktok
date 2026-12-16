import json
import re
import subprocess
import sys

import numpy as np

FPS_SIM = 60
SR = 100


def replay_goals(match_path):
    m = json.load(open(match_path))
    out = []
    prev = None
    for t in m["ticks"]:
        if prev == 1 and t[4] == 2:
            out.append(t[0] / FPS_SIM)
        prev = t[4]
    return np.array(out)


def loudness(audio):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", audio, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    hop = 8000 // SR
    n = len(a) // hop
    e = np.sqrt((a[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-9)
    db = 20 * np.log10(e)
    k = SR * 30
    pad = np.pad(db, (k, k), mode="edge")
    base = np.array([np.median(pad[i:i + 2 * k:SR]) for i in range(len(db))])
    return np.clip(db - base, 0, 30)


def keyword_track(transcript, n, base):
    tr = json.load(open(transcript))
    kw = re.compile(r"^(but|buts|goal|ou+i+|oh+|ah+|o+h+|magnifique|incroyable|égalis\w*)$", re.I)
    t = np.zeros(n)
    for sg in tr["segments"]:
        for w in sg.get("words", []):
            if kw.match(re.sub(r"[^\w]", "", w["w"].lower())):
                i = int((w["s"] + base) * SR)
                if 0 <= i < n:
                    t[i] += 1
    return t


def main():
    match_path, audio, transcript, out = sys.argv[1:5]
    base = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
    goals = replay_goals(match_path)
    loud = loudness(audio)
    kw = keyword_track(transcript, len(loud), 0.0)
    win_l = np.convolve(loud, np.ones(int(3 * SR)), "full")[: len(loud)]
    win_k = np.convolve(kw, np.ones(int(4 * SR)), "full")[: len(kw)]
    dur = len(loud) / SR
    best = []
    for off in np.arange(-goals.min(), dur - goals.max() + 60, 0.1):
        idx = ((goals + off + 3.2) * SR).astype(int)
        ok = (idx >= 0) & (idx < len(loud))
        if ok.sum() < len(goals) * 0.6:
            continue
        s = win_l[idx[ok]].mean() / 30 + 2.0 * (win_k[np.clip(((goals + off + 4.2) * SR).astype(int), 0, len(kw) - 1)][ok] > 0).mean()
        best.append((s, off))
    best.sort(reverse=True)
    s, off = best[0]
    second = next((b for b in best if abs(b[1] - off) > 5), (0, None))
    res = {"offset": round(off + base, 2), "score": round(s, 3), "second_offset": second[1] and round(second[1] + base, 2),
           "second_score": round(second[0], 3), "goals": len(goals),
           "note": "temps_dans_audio_complet = frame/60 + offset"}
    json.dump(res, open(out, "w"), indent=1)
    print(res)


if __name__ == "__main__":
    main()
