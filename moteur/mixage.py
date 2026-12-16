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


def voice_cuts(plan, offset, words, mute, lead=0.0):
    fps = plan["fps"]
    frames = plan["frames"]
    segs = plan["segments"]
    fin = next(n for n, st in enumerate(frames) if st.get("final")) / fps
    out = []
    for k, s in enumerate(segs):
        if k in mute:
            continue
        t0 = s["t"]
        t1 = segs[k + 1]["t"] if k + 1 < len(segs) else fin
        src0 = frames[int(round(t0 * fps))]["f"] / 60.0 + offset - lead
        src1 = src0 + (t1 - t0)
        inside = [w for w in words if w["s"] >= src0 - 0.05 and w["e"] <= src1]
        if not inside:
            continue
        straddle = [w for w in words if w["s"] < src0 < w["e"]]
        a = src0 if not straddle else straddle[0]["e"]
        out.append({"out": t0 + (a - src0), "src": a, "len": min(inside[-1]["e"] + 0.12, src1) - a, "seg": k,
                    "mots": [{"w": w["w"], "s": t0 + (w["s"] - src0), "e": t0 + (w["e"] - src0)} for w in inside]})
    return out


def main():
    plan = json.load(open(sys.argv[1]))
    m = json.load(open(sys.argv[2]))
    video, out, home = sys.argv[3], sys.argv[4], sys.argv[5]
    cfg = json.load(open(sys.argv[6])) if len(sys.argv) > 6 else None
    fps = plan["fps"]
    frames = plan["frames"]
    n = len(frames)
    dur = n / fps
    home_pid = next(int(k) for k, v in m["players"].items() if v["name"] == home)
    mt = analyse.Match(m, home_pid)
    kicks = {int(mt.frame[t["i"]]): t["dv"] for t in analyse.touches(mt) if t["kick"]}
    ball_x = {int(f): float(x) for f, x in zip(mt.frame, mt.bpos[:, 0])}
    kick, goal, crowd = decode(os.path.join(SONS, "kick.wav")), decode(os.path.join(SONS, "goal.wav")), decode(os.path.join(SONS, "crowd.ogg"))
    fx = np.zeros(int(dur * SR) + SR, np.float32)
    level = np.zeros(n)
    boost = np.zeros(n)
    prev_f, prev_score, last_kick = None, None, -1.0
    for i, st in enumerate(frames):
        t = i / fps
        f = st["f"]
        h = st["hud"]
        score = (h["home"], h["away"])
        if st.get("final"):
            level[i] = 0.35
            prev_f = None
            continue
        level[i] = 0.3 + 0.7 * min(1.0, abs(ball_x.get(f, 0.0)) / analyse.GOAL_X) ** 2
        if prev_f is not None and 0 < f - prev_f <= 3:
            for kf in range(prev_f + 1, f + 1):
                if kf in kicks and t - last_kick > 0.1:
                    add(fx, kick, t, 0.5 if not st.get("replay") else 0.35)
                    last_kick = t
        if prev_score is not None and score != prev_score and not st.get("replay"):
            add(fx, goal, t, 0.7)
            j = min(n, i + int(3.5 * fps))
            boost[i:j] = np.maximum(boost[i:j], np.linspace(1.0, 0.0, j - i))
        prev_f, prev_score = f, score
    env = np.clip(smooth(level, 0.6, fps) * 0.55 + smooth(boost, 0.25, fps) * 0.9, 0, 1.6)
    loop = np.tile(crowd, int(len(fx) / len(crowd)) + 2)[:len(fx)]
    gain = np.interp(np.arange(len(fx)) / SR, np.arange(n) / fps, env)
    bed = loop * gain * 1.5
    voice = np.zeros_like(fx)
    cuts = []
    if cfg:
        tr = json.load(open(cfg["transcript"]))
        words = [dict(w, s=w["s"] + cfg.get("transcript_base", 0), e=w["e"] + cfg.get("transcript_base", 0)) for sg in tr["segments"] for w in sg.get("words", [])]
        cuts = voice_cuts(plan, cfg["offset"], words, set(cfg.get("muet", [])), cfg.get("avance", 0.0))
        for c in cuts:
            clip = decode(cfg["audio"], c["src"], c["len"])
            k = min(len(clip) // 2, int(0.08 * SR))
            if k:
                clip[:k] *= np.linspace(0, 1, k)
                clip[-k:] *= np.linspace(1, 0, k)
            add(voice, clip, c["out"], cfg.get("gain_voix", 1.6))
        if cfg.get("sortie_voix"):
            json.dump(cuts, open(cfg["sortie_voix"], "w"), ensure_ascii=False, indent=1)
        duck = smooth((np.abs(voice) > 0.02).astype(np.float32)[::480], 0.3, 100)
        duck = np.interp(np.arange(len(fx)), np.arange(len(duck)) * 480, duck)
        bed *= 1 - 0.65 * duck
        fx *= 1 - 0.35 * duck
    mix = (bed + fx + voice)[:int(dur * SR)]
    tmp = out + ".wav.tmp"
    mix.astype(np.float32).tofile(tmp)
    src = ["-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", tmp]
    log = subprocess.run(["ffmpeg", "-hide_banner"] + src + ["-af", "ebur128=framelog=quiet", "-f", "null", "-"], capture_output=True, text=True).stderr
    mesure = float(log.split("I:")[-1].split("LUFS")[0])
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", video] + src +
                   ["-af", "volume=%.2fdB,alimiter=limit=0.84:level=false,aformat=channel_layouts=stereo" % (-14.0 - mesure), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-movflags", "+faststart", out], check=True)
    os.remove(tmp)
    print("ok", out, "frappes", sum(1 for _ in kicks), "voix", len(cuts))


if __name__ == "__main__":
    main()
