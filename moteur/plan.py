import json
import math
import sys

import numpy as np

FPS_SIM = 60
FPS_OUT = 30
CANVAS_W = 1080
CANVAS_H = 1180
PERIOD_SECONDS = 540
STADIUM_W = 800
STADIUM_H = 350

VIEW_WIDE = 700
VIEW_BASE = 600
VIEW_CLOSE = 470
VIEW_REPLAY = 400


def fmt(sec):
    s = max(0, int(sec))
    return "%02d:%02d" % (s // 60, s % 60)


class Timeline:
    def __init__(self, m, a):
        t = m["ticks"]
        self.frame = np.array([x[0] for x in t])
        self.red = np.array([x[1] for x in t])
        self.blue = np.array([x[2] for x in t])
        self.clock = np.array([x[3] for x in t])
        self.state = np.array([x[4] for x in t])
        self.ball = np.array([[x[5], x[6]] for x in t])
        self.bvel = np.array([[x[7], x[8]] for x in t])
        self.players = {int(k): v["name"] for k, v in m["players"].items()}
        self.pos = {}
        for i, x in enumerate(t):
            for p in x[9]:
                self.pos.setdefault(p[0], {})[i] = (p[2], p[3])
        self.split = a["period_split"]
        self.home_team = a["home_team_period"]
        self.n = len(t)
        si = int(np.searchsorted(self.frame, self.split))
        h1 = self.home_team["1"]
        p1_home = self.red[si - 1] if h1 == 1 else self.blue[si - 1]
        p1_away = self.blue[si - 1] if h1 == 1 else self.red[si - 1]
        self.home = np.zeros(self.n, dtype=int)
        self.away = np.zeros(self.n, dtype=int)
        for i in range(self.n):
            if i < si:
                self.home[i] = self.red[i] if h1 == 1 else self.blue[i]
                self.away[i] = self.blue[i] if h1 == 1 else self.red[i]
            else:
                h2 = self.home_team["2"]
                self.home[i] = p1_home + (self.red[i] if h2 == 1 else self.blue[i])
                self.away[i] = p1_away + (self.blue[i] if h2 == 1 else self.red[i])
        self.si = si

    def idx(self, frame):
        return int(min(self.n - 1, max(0, np.searchsorted(self.frame, frame))))

    def period(self, i):
        return 1 if i < self.si else 2

    def hud(self, i):
        p = self.period(i)
        sec = self.clock[i] + (PERIOD_SECONDS if p == 2 else 0)
        home_red = self.home_team[str(p)] == 1
        return {"home": int(self.home[i]), "away": int(self.away[i]), "time": fmt(sec), "period": "1RE MT" if p == 1 else "2E MT",
                "progress": round(min(1.0, self.clock[i] / PERIOD_SECONDS), 4),
                "homeColor": "var(--red)" if home_red else "var(--blue)", "awayColor": "var(--blue)" if home_red else "var(--red)"}

    def minute(self, i):
        p = self.period(i)
        sec = self.clock[i] + (PERIOD_SECONDS if p == 2 else 0)
        return int(sec // 60) + 1


class Camera:
    def __init__(self, tl):
        self.tl = tl

    def target(self, i, focus_pid=None):
        b = self.tl.ball[i] + self.tl.bvel[i] * 14
        if focus_pid is not None and i in self.tl.pos.get(focus_pid, {}):
            p = np.array(self.tl.pos[focus_pid][i])
            b = 0.55 * b + 0.45 * p
        return b

    def path(self, i0, i1, view_fn, focus_fn=None):
        out = {}
        c = None
        w = None
        v = np.zeros(2)
        k = 3.2 / FPS_SIM
        for i in range(i0, i1 + 1):
            tgt = self.target(i, focus_fn(i) if focus_fn else None)
            wt = view_fn(i)
            if c is None:
                c = tgt.copy()
                w = wt
            c = c + (tgt - c) * 0.075
            w = w + (wt - w) * 0.06
            out[i] = (float(c[0]), float(c[1]), float(w))
        return out


def zoom_of(view_w):
    return CANVAS_W / view_w


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class Builder:
    def __init__(self, tl, cam):
        self.tl = tl
        self.cam = cam
        self.frames = []
        self.sfx = []
        self.segments = []

    def t(self):
        return len(self.frames) / FPS_OUT

    def add_sfx(self, name, gain=1.0, at=None):
        self.sfx.append({"t": round(self.t() if at is None else at, 3), "name": name, "gain": gain})

    def play(self, i0, i1, speed_fn, path, caption_fn=None, extra_fn=None, flash_in=True, replay=False):
        t_start = len(self.frames)
        pos = float(i0)
        k = 0
        while pos <= i1:
            i = int(pos)
            frac = pos - i
            cx, cy, w = path[min(i, max(path))]
            st = {"f": int(self.tl.frame[i]), "ext": round(frac * 1000 / FPS_SIM, 3), "cx": cx, "cy": cy, "zoom": round(zoom_of(w), 4),
                  "hud": self.tl.hud(i), "caption": None, "replay": replay}
            if flash_in and k < 6:
                st["flash"] = round(0.75 * (1 - k / 6), 3)
            if caption_fn:
                st["caption"] = caption_fn(i, k)
            if extra_fn:
                extra_fn(st, i, k)
            self.frames.append(st)
            pos += speed_fn(i) * FPS_SIM / FPS_OUT
            k += 1
        return t_start

    def hold(self, i, n, path, caption=None, extra=None):
        cx, cy, w = path[i]
        for k in range(n):
            st = {"f": int(self.tl.frame[i]), "ext": 0, "cx": cx, "cy": cy, "zoom": round(zoom_of(w), 4), "hud": self.tl.hud(i), "caption": caption, "replay": False}
            if extra:
                extra(st, k)
            self.frames.append(st)


def caption_after(start_i, pill, text, sub, color=None, fade_frames=6):
    def fn(i, k):
        if i < start_i:
            return None
        return {"pill": pill, "text": text, "sub": sub, "alpha": 1.0, "color": color}
    return fn


def team_name(home_scored, names):
    return names[0] if home_scored else names[1]


TIR_VITESSE = 9.0


def cible_libre(tl, focus, balle, gx, equipe):
    side = getattr(tl, "side", None)
    if side is None:
        return max(-55.0, min(55.0, balle[1] * 0.3))
    adversaires = [pid for pid, t in side.items() if t != equipe and t != 0]
    meilleur, choix = -1.0, 0.0
    for gy in range(-72, 73, 4):
        dx, dy = gx - balle[0], gy - balle[1]
        norme = math.hypot(dx, dy) or 1.0
        libre, k = 1e9, 1
        while True:
            parcouru = TIR_VITESSE * (1 - 0.99 ** k) / 0.01
            if parcouru >= norme or k > 120:
                break
            bx, by = balle[0] + dx * parcouru / norme, balle[1] + dy * parcouru / norme
            for pid in adversaires:
                pos = tl.pos.get(pid, {}).get(min(tl.n - 1, focus + k))
                if pos is not None:
                    libre = min(libre, math.hypot(pos[0] - bx, pos[1] - by))
            k += 1
        if libre > meilleur:
            meilleur, choix = libre, float(gy)
    return choix


def segment(b, tl, cam, mo, names):
    kind = mo["kind"]
    focus = tl.idx(mo["frame"])
    b.segments.append({"t": round(b.t(), 2), "kind": kind, "label": mo["label"]})
    b.add_sfx("transition")
    if kind == "but":
        i0 = max(0, focus - int(mo.get("avant", 3.8) * FPS_SIM))
        st = mo.get("start")
        if st is not None and "avant" not in mo:
            i0 = max(i0, st)
        i1 = min(tl.n - 1, focus + int(mo.get("apres", 1.1) * FPS_SIM))
        shot = focus - int(1.0 * FPS_SIM)
        path = cam.path(i0, i1, lambda i: VIEW_CLOSE if i >= shot else VIEW_BASE)
        who = mo["scorer"] or "?"
        own = mo["own"]
        pill = "BUT CONTRE SON CAMP" if own else "BUT !"
        scored_by = team_name(mo["home_scored"], names)
        sub = scored_by + " · " + str(tl.minute(focus)) + "e"
        if mo.get("assist") and not own:
            sub = "passe de " + mo["assist"] + " · " + sub
        cap = caption_after(focus, pill, who, sub)
        b.play(i0, i1, lambda i: 1.0, path, cap)
        b.add_sfx("goal", at=(len(b.frames) - (i1 - focus) / 2) / FPS_OUT)
        if mo.get("replay"):
            r0 = focus - int(1.9 * FPS_SIM)
            r1 = focus + int(0.25 * FPS_SIM)
            rpath = cam.path(r0 - 60, r1, lambda i: VIEW_REPLAY)
            b.add_sfx("replay")
            after_hud = tl.hud(min(tl.n - 1, focus + 2))
            b.play(r0, r1, lambda i: 0.45, rpath, caption_after(r0, pill, who, sub), replay=True,
                   extra_fn=lambda st, i, k, h=after_hud: st.update({"hud": dict(h)}))
    elif kind in ("occasion", "dribble", "feinte", "fallait_frapper"):
        pre = {"occasion": 2.4, "dribble": 1.0, "feinte": 2.0, "fallait_frapper": 2.2}[kind]
        post = {"occasion": 1.2, "dribble": 0.6, "feinte": 1.3, "fallait_frapper": 1.0}[kind]
        i0 = max(0, focus - int(mo.get("avant", pre) * FPS_SIM))
        post = mo.get("apres", post)
        end = mo["end"] if kind == "dribble" else focus + int(post * FPS_SIM)
        i1 = min(tl.n - 1, end)
        slow0, slow1 = focus - int(0.3 * FPS_SIM), focus + int(0.9 * FPS_SIM)
        if kind == "dribble":
            slow0, slow1 = -1, -1
        focus_pid = mo.get("victim_pid") if kind == "feinte" else None
        path = cam.path(i0, i1, lambda i: VIEW_CLOSE if abs(i - focus) < 70 else VIEW_BASE,
                        (lambda i: focus_pid) if focus_pid else None)
        pill = {"occasion": mo["label"].split(" — ")[0].upper(), "dribble": "DRIBBLE", "feinte": "PARTI DANS LE VENT", "fallait_frapper": "IL FALLAIT FRAPPER"}[kind]
        if kind == "occasion" and pill == "ARRÊT":
            pill = "QUEL ARRÊT"
        if kind == "occasion" and pill == "POTEAU":
            pill = "POTEAU !"
        text = mo["label"].split(" — ")[-1]
        sub = None
        if kind == "feinte":
            text = tl.players[mo["victim_pid"]]
            sub = "feinte de " + tl.players[mo["pid"]]
        if kind == "occasion" and " / arrêt de " in text:
            shooter, keeper = text.split(" / arrêt de ")
            text = keeper
            sub = "devant " + shooter
        if kind == "dribble" and " élimine " in text:
            text, beaten = text.split(" élimine ")
            sub = "élimine " + beaten.replace(", ", " et ")
        sub = (sub + " · " if sub else "") + str(tl.minute(focus)) + "e"
        speed = (lambda i: 0.4 if slow0 <= i <= slow1 else 1.0)
        ring = {}

        def extra(st, i, k, focus_pid=focus_pid):
            if focus_pid and slow0 <= i <= slow1 + 30 and i in tl.pos.get(focus_pid, {}):
                st["ring"] = list(tl.pos[focus_pid][i])
                st["ringR"] = 26
        if kind == "fallait_frapper":
            b.play(i0, focus, lambda i: 1.0, path, None)
            bx, by = tl.ball[focus]
            gx = 700 if mo["team"] == 1 else -700
            gy = cible_libre(tl, focus, (float(bx), float(by)), gx, mo["team"])
            b.add_sfx("freeze")
            b.hold(focus, int(1.5 * FPS_OUT), path, {"pill": pill, "text": text, "sub": sub, "alpha": 1.0, "color": "#c9a227"},
                   lambda st, k: st.update({"arrow": [[float(bx), float(by)], [gx, gy]] if k > 4 else None}))
            b.play(focus + 1, i1, lambda i: 1.0, path, caption_after(focus, pill, text, sub, "#c9a227"), flash_in=False)
        else:
            if kind == "feinte":
                b.add_sfx("whoosh", at=b.t() + (focus - i0) / 2 / FPS_OUT)
            if kind == "occasion" and pill.startswith("POTEAU"):
                b.add_sfx("post", at=b.t() + (focus - i0) / 2 / FPS_OUT + 0.4)
            b.play(i0, i1, speed, path, caption_after(slow0 if slow0 > 0 else i0 + 20, pill, text, sub), extra)


def build(m, a, names, tags, selection):
    tl = Timeline(m, a)
    cam = Camera(tl)
    b = Builder(tl, cam)
    for mo in selection:
        segment(b, tl, cam, mo, names)
    last_i = tl.n - 1
    fpath = cam.path(last_i - 200, last_i, lambda i: VIEW_WIDE)
    b.add_sfx("final")
    b.play(last_i - 120, last_i, lambda i: 1.0, fpath, None)
    fin = {"homeName": names[0], "awayName": names[1], "home": int(tl.home[last_i]), "away": int(tl.away[last_i]),
           "homeColor": "var(--red)", "awayColor": "var(--blue)", "homeScorers": [], "awayScorers": [], "alpha": 1}
    for mo in a["moments"]:
        if mo["kind"] != "but":
            continue
        i = tl.idx(mo["frame"])
        txt = (mo["scorer"] or "?") + (" (csc)" if mo["own"] else "") + " " + str(tl.minute(i)) + "'"
        (fin["homeScorers"] if mo["home_scored"] else fin["awayScorers"]).append(txt)
    b.hold(last_i, int(3.2 * FPS_OUT), fpath, None, lambda st, k: st.update({"final": dict(fin, alpha=min(1, k / 8))}))
    return b


def main():
    m = json.load(open(sys.argv[1]))
    a = json.load(open(sys.argv[2]))
    sel = json.load(open(sys.argv[3]))
    names = sel["names"]
    tags = sel["tags"]
    chosen = []
    by_frame = {mo["frame"]: mo for mo in a["moments"]}
    for item in sel["moments"]:
        mo = dict(by_frame[item["frame"]])
        mo.update(item)
        chosen.append(mo)
    chosen.sort(key=lambda x: x["frame"])
    b = build(m, a, names, tags, chosen)
    prev = None
    since = {"h": 99, "a": 99}
    for st in b.frames:
        h = st["hud"]
        if prev is not None:
            since["h"] = 0 if h["home"] == prev["home"] + 1 else since["h"] + 1
            since["a"] = 0 if h["away"] == prev["away"] + 1 else since["a"] + 1
        h["popH"] = round(max(0.0, 1 - since["h"] / 24), 3)
        h["popA"] = round(max(0.0, 1 - since["a"] / 24), 3)
        prev = h
    out = {"frames": b.frames, "sfx": b.sfx, "segments": b.segments, "fps": FPS_OUT, "meta": {"homeTag": tags[0], "awayTag": tags[1], "stage": sel["stage"]}}
    json.dump(out, open(sys.argv[4], "w"))
    print("frames", len(b.frames), "duree %.1fs" % (len(b.frames) / FPS_OUT))
    for s in b.segments:
        print("%6.1fs %-16s %s" % (s["t"], s["kind"], s["label"]))


if __name__ == "__main__":
    main()
