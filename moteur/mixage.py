import json
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse

OV = os.environ.get("MPH_SONS", "sons") + "/"
SND = {
    "kick": (OV + "impact__frappe_balle__418552.mp3", 0.84, 0.6),
    "kick2": (OV + "impact__frappe_balle__261267.mp3", 0.05, 0.6),
    "post": (OV + "impact__poteau__57918.mp3", 0.0, 1.0),
    "cheer": (OV + "ambiance__stade__528799.mp3", 3.3, 6.5),
    "aww": (OV + "foule__deception__124996.mp3", 0.1, 1.9),
    "whistle": (OV + "sifflet__arbitre__538422.mp3", 0.02, 0.5),
    "whoosh": (OV + "whoosh__rapide__719637.mp3", 0.03, 0.5),
    "whoosh_long": (OV + "whoosh__rapide__171321.mp3", 0.9, 1.0),
    "bed": (OV + "ambiance__stade__274516.mp3", 0.0, 8.2),
}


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
        n0 = int(round(t0 * fps))
        src0 = frames[n0]["f"] / 60.0 + offset - lead
        dur = t1 - t0
        src1 = src0 + dur
        inside = [w for w in words if w["s"] >= src0 - 0.05 and w["e"] <= src1]
        if not inside:
            continue
        cut_end = inside[-1]["e"] + 0.12
        straddle = [w for w in words if w["s"] < src0 < w["e"]]
        a = src0 if not straddle else straddle[0]["e"]
        out.append({"out": t0 + (a - src0), "src": a, "len": min(cut_end, src1) - a, "seg": k, "texte": " ".join(w["w"] for w in inside)})
    return out


def main():
    plan = json.load(open(sys.argv[1]))
    m = json.load(open(sys.argv[2]))
    video, out = sys.argv[3], sys.argv[4]
    fps = plan["fps"]
    frames = plan["frames"]
    dur = len(frames) / fps
    home_pid = next(int(k) for k, v in m["players"].items() if v["name"] == sys.argv[5])
    mt = analyse.Match(m, home_pid)
    tch = analyse.touches(mt)
    kicks = {}
    for t in tch:
        if t["kick"] or t["dv"] > 3.5:
            kicks[int(mt.frame[t["i"]])] = t["dv"]
    post_frames = set()
    for i in range(mt.n):
        b = mt.bpos[i]
        for gx in (-analyse.GOAL_X, analyse.GOAL_X):
            for py in (-analyse.GOAL_HALF, analyse.GOAL_HALF):
                if np.hypot(b[0] - gx, b[1] - py) < analyse.POST_R + analyse.BALL_R + 1.5:
                    post_frames.add(int(mt.frame[i]))
    ev = []
    prev = None
    last_kick_t = -1
    last_post_t = -5
    for n, st in enumerate(frames):
        t = n / fps
        f = st["f"]
        if st.get("final"):
            prev = None
            continue
        if prev is not None and 0 < f - prev <= 3:
            for kf in range(prev + 1, f + 1):
                if kf in kicks and t - last_kick_t > 0.12:
                    g = min(1.0, 0.35 + kicks[kf] / 10)
                    ev.append((t, "kick" if kicks[kf] > 4 else "kick2", g * (0.8 if st.get("replay") else 1.0)))
                    last_kick_t = t
                if kf in post_frames and t - last_post_t > 0.6:
                    ev.append((t, "post", 0.9))
                    last_post_t = t
        prev = f
    seg_times = [s["t"] for s in plan["segments"]]
    for k, s in enumerate(plan["segments"]):
        if k > 0:
            ev.append((s["t"], "whoosh", 0.45))
    prev_h = None
    for n, st in enumerate(frames):
        h = st["hud"]
        sc = (h["home"], h["away"])
        if prev_h is not None and sc != prev_h and not st.get("replay"):
            ev.append((n / fps - 0.25, "cheer", 0.9))
        prev_h = sc
    for k, s in enumerate(plan["segments"]):
        end = seg_times[k + 1] if k + 1 < len(seg_times) else None
        if s["kind"] in ("occasion", "fallait_frapper") and end:
            ev.append((end - 1.6, "aww", 0.55))
        if s["kind"] == "feinte":
            first = next(n for n in range(int(s["t"] * fps), len(frames)) if frames[n].get("caption"))
            ev.append((first / fps, "whoosh_long", 0.8))
    fin = next(n for n, st in enumerate(frames) if st.get("final")) / fps
    ev += [(fin - 0.9, "whistle", 0.8), (fin - 0.45, "whistle", 0.8), (fin, "whistle", 0.9), (fin + 0.1, "cheer", 0.8)]
    voice = None
    if len(sys.argv) > 6:
        cfg = json.load(open(sys.argv[6]))
        tr = json.load(open(cfg["transcript"]))
        words = [w for sg in tr["segments"] for w in sg.get("words", [])]
        for w in words:
            w["s"] += cfg.get("transcript_base", 0)
            w["e"] += cfg.get("transcript_base", 0)
        voice = voice_cuts(plan, cfg["offset"], words, set(cfg.get("muet", [])), cfg.get("avance", 0.0))
        json.dump(voice, open("/tmp/voice_cuts.json", "w"), ensure_ascii=False, indent=1)
    args = ["ffmpeg", "-y", "-loglevel", "error", "-i", video]
    filt = []
    labels = []
    bed, s0, d0 = SND["bed"]
    args += ["-stream_loop", "-1", "-i", bed]
    filt.append("[1:a]atrim=0:%.2f,volume=4.5,afade=t=in:d=0.5,afade=t=out:st=%.2f:d=1.5,aresample=48000,aformat=channel_layouts=stereo[bed]" % (dur, dur - 1.5))
    labels.append("[bed]")
    idx = 2
    for k, (t, name, g) in enumerate(sorted(ev)):
        f, start, ln = SND[name]
        args += ["-i", f]
        ms = int(max(0, t) * 1000)
        fade = ",afade=t=out:st=%.2f:d=1.2" % (ln - 1.2) if ln > 2 else ""
        filt.append("[%d:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS%s,volume=%.2f,aresample=48000,aformat=channel_layouts=stereo,adelay=%d|%d[s%d]" % (idx, start, start + ln, fade, g, ms, ms, k))
        labels.append("[s%d]" % k)
        idx += 1
    if voice:
        filt.append("".join(labels) + "amix=inputs=%d:normalize=0:dropout_transition=0[fx]" % len(labels))
        vl = []
        for j, v in enumerate(voice):
            args += ["-i", cfg["audio"]]
            ms = int(max(0, v["out"]) * 1000)
            filt.append("[%d:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,afade=t=in:d=0.08,afade=t=out:st=%.3f:d=0.12,volume=%.2f,aresample=48000,aformat=channel_layouts=stereo,adelay=%d|%d[v%d]"
                        % (idx, v["src"], v["src"] + v["len"], max(0, v["len"] - 0.12), cfg.get("gain_voix", 1.6), ms, ms, j))
            vl.append("[v%d]" % j)
            idx += 1
        filt.append("".join(vl) + "amix=inputs=%d:normalize=0:dropout_transition=0,apad,atrim=0:%.2f,asplit=2[voix][cle]" % (len(vl), dur))
        filt.append("[fx][cle]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[fxd]")
        filt.append("[fxd][voix]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:%.2f[a]" % dur)
    else:
        filt.append("".join(labels) + "amix=inputs=%d:normalize=0:dropout_transition=0,loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:%.2f[a]" % (len(labels), dur))
    script = "/tmp/filt.txt"
    open(script, "w").write(";".join(filt))
    args += ["-filter_complex_script", script, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out]
    subprocess.run(args, check=True)
    counts = {}
    for _, n, _ in ev:
        counts[n] = counts.get(n, 0) + 1
    print("ok", out, counts)


if __name__ == "__main__":
    main()
