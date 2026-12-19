import json
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse

SR = 48000
SONS = os.environ.get("MPH_SONS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sons"))


def decode(path, start=None, length=None):
    cmd = ["ffmpeg", "-v", "error"]
    if start is not None:
        cmd += ["-ss", "%.3f" % start]
    cmd += ["-i", path]
    if length is not None:
        cmd += ["-t", "%.3f" % length]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).copy()


def add(track, clip, t, gain):
    i = int(max(0.0, t) * SR)
    n = min(len(clip), len(track) - i)
    if n > 0:
        track[i:i + n] += clip[:n] * gain


def smooth(x, seconds, rate):
    k = max(1, int(seconds * rate))
    return np.convolve(np.pad(x, (k, k), mode="edge"), np.ones(k) / k, "same")[k:-k]


def voice_cuts(plan, offsets, words, mute, lead=0.0, bornes=None, libres=None, continu=False):
    fps = plan["fps"]
    frames = plan["frames"]
    segs = plan["segments"]
    fin = next(n for n, st in enumerate(frames) if st.get("final")) / fps
    out = []

    def passage(k, t0, src0, src1):
        inside = [w for w in words if w["s"] >= src0 - 0.05 and w["e"] <= src1 + 0.05]
        if not inside:
            return
        straddle = [w for w in words if w["s"] < src0 < w["e"]]
        a = src0 if not straddle else straddle[0]["e"]
        a = min(a, inside[0]["s"]) if straddle else max(src0, inside[0]["s"] - 0.15)
        out.append({"out": t0 + (a - src0), "src": a, "len": min(inside[-1]["e"] + 0.15, src1 + 0.15) - a, "seg": k,
                    "mots": [{"w": w["w"], "s": t0 + (w["s"] - src0), "e": t0 + (w["e"] - src0)} for w in inside]})

    for k, s in enumerate(segs):
        if k in mute:
            continue
        t0 = s["t"]
        t1 = segs[k + 1]["t"] if k + 1 < len(segs) else fin
        st = frames[int(round(t0 * fps))]
        offset = offsets.get(str(st.get("rec", 0)))
        if offset is None:
            continue
        src0 = st["f"] / 60.0 + offset - lead
        if continu and str(k) not in (bornes or {}):
            duree = min(t1 - t0, s.get("voix", 1e9))
            if k + 1 == len(segs):
                duree += len(frames) / fps - fin - 0.3
            if duree > 0.2:
                out.append({"out": t0, "src": src0, "len": duree, "seg": k, "mots": []})
            continue
        for de, a in (bornes or {}).get(str(k), [[0.0, t1 - t0]]):
            passage(k, t0 + de, src0 + de, src0 + a)
    for lib in libres or []:
        passage("fin" if lib["sortie"] == "fin" else "libre", (fin if lib["sortie"] == "fin" else 0.0) + lib.get("decalage", 0.0), lib["de"], lib["a"])
    return out


def main():
    plan = json.load(open(sys.argv[1]))
    source, video, out = sys.argv[2], sys.argv[3], sys.argv[4]
    cfg = json.load(open(sys.argv[5])) if len(sys.argv) > 5 else None
    fps = plan["fps"]
    frames = plan["frames"]
    n = len(frames)
    dur = n / fps
    kicks, buts = {}, {}
    for rec in plan.get("recs", [0]):
        m = json.load(open(os.path.join(source, "%s.json" % rec) if os.path.isdir(source) else source))
        mt = analyse.Match(m, sorted({p[0] for x in m["ticks"] for p in x[9]})[0])
        kicks[rec] = {int(mt.frame[t["i"]]) for t in analyse.touches(mt) if t["kick"]}
        buts[rec] = {int(mt.frame[i]) for i in range(1, mt.n) if mt.state[i] == 2 and mt.state[i - 1] == 1}
    kick, goal = decode(os.path.join(SONS, "kick.wav")), decode(os.path.join(SONS, "goal.wav"))
    fx = np.zeros(int(dur * SR) + SR, np.float32)
    prev, last_kick = None, -1.0
    for i, st in enumerate(frames):
        t = i / fps
        rec, f = st.get("rec", 0), st["f"]
        if st.get("final"):
            prev = None
            continue
        if prev is not None and prev[0] == rec and 0 < f - prev[1] <= 3:
            for kf in range(prev[1] + 1, f + 1):
                if kf in kicks[rec] and t - last_kick > 0.1:
                    add(fx, kick, t, 0.8 if not st.get("replay") else 0.5)
                    last_kick = t
                if kf in buts[rec] and not st.get("replay"):
                    add(fx, goal, t, 1.0)
        prev = (rec, f)
    voice = np.zeros_like(fx)
    cuts = []
    if cfg:
        tr = json.load(open(cfg["transcript"])) if cfg.get("transcript") else {"segments": []}
        words = [dict(w, s=w["s"] + cfg.get("transcript_base", 0), e=w["e"] + cfg.get("transcript_base", 0)) for sg in tr["segments"] for w in sg.get("words", [])]
        offsets = {k: v["offset"] for k, v in json.load(open(cfg["calage"])).items()} if cfg.get("calage") else {"0": cfg["offset"]}
        cuts = voice_cuts(plan, offsets, words, set(cfg.get("muet", [])), cfg.get("avance", 0.0), cfg.get("bornes"), cfg.get("libres"), cfg.get("continu", False))
        for c in cuts:
            clip = decode(cfg["audio"], c["src"], c["len"])
            k = min(len(clip) // 2, int(0.08 * SR))
            if k:
                clip[:k] *= np.linspace(0, 1, k)
                clip[-k:] *= np.linspace(1, 0, k)
            add(voice, clip, c["out"], cfg.get("gain_voix", 1.6))
        vus = {}
        for c in cuts:
            n = vus.get(c["seg"], 0)
            for i, txt in cfg.get("retouches", {}).get(str(c["seg"]), {}).items():
                if n <= int(i) < n + len(c["mots"]):
                    c["mots"][int(i) - n]["w"] = txt
            vus[c["seg"]] = n + len(c["mots"])
        if cfg.get("sortie_voix"):
            json.dump(cuts, open(cfg["sortie_voix"], "w"), ensure_ascii=False, indent=1)
        if video == "-":
            print("voix", len(cuts))
            return
        duck = smooth((np.abs(voice) > 0.02).astype(np.float32)[::480], 0.3, 100)
        duck = np.interp(np.arange(len(fx)), np.arange(len(duck)) * 480, duck)
        fx *= 1 - 0.35 * duck
        fx *= cfg.get("gain_sons", 1.0)
    mix = (fx + voice)[:int(dur * SR)]
    tmp = out + ".wav.tmp"
    mix.astype(np.float32).tofile(tmp)
    src = ["-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", tmp]
    log = subprocess.run(["ffmpeg", "-hide_banner"] + src + ["-af", "ebur128=framelog=quiet", "-f", "null", "-"], capture_output=True, text=True).stderr
    mesure = float(log.split("I:")[-1].split("LUFS")[0])
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", video] + src +
                   ["-af", "volume=%.2fdB,alimiter=limit=0.84:level=false,aformat=channel_layouts=stereo" % (-14.0 - mesure), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-movflags", "+faststart", out], check=True)
    os.remove(tmp)
    print("ok", out, "voix", len(cuts))


if __name__ == "__main__":
    main()
