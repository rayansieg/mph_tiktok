import json
import math
import sys

import numpy as np

BALL_R = 5.8
PLAYER_R = 15.0
GOAL_X = 700.0
GOAL_HALF = 85.0
POST_R = 5.4
DAMP = 0.99
FPS = 60
KICK_BIT = 16


def load(path):
    with open(path) as f:
        return json.load(f)


class Match:
    def __init__(self, m, home_player):
        self.m = m
        self.players = {int(k): v for k, v in m["players"].items()}
        t = m["ticks"]
        self.frame = np.array([x[0] for x in t])
        self.red = np.array([x[1] for x in t])
        self.blue = np.array([x[2] for x in t])
        self.clock = np.array([x[3] for x in t])
        self.state = np.array([x[4] for x in t])
        self.bpos = np.array([[x[5], x[6]] for x in t])
        self.bvel = np.array([[x[7], x[8]] for x in t])
        ids = sorted({p[0] for x in t for p in x[9]})
        self.ids = ids
        n, k = len(t), len(ids)
        self.ppos = np.full((n, k, 2), np.nan)
        self.pvel = np.zeros((n, k, 2))
        self.pteam = np.zeros((n, k), dtype=int)
        self.pinput = np.zeros((n, k), dtype=int)
        col = {pid: i for i, pid in enumerate(ids)}
        for i, x in enumerate(t):
            for p in x[9]:
                j = col[p[0]]
                self.pteam[i, j] = p[1]
                self.ppos[i, j] = (p[2], p[3])
                self.pvel[i, j] = (p[4], p[5])
                self.pinput[i, j] = p[6]
        self.col = col
        self.n = n
        self.period = np.where(self.frame < self.period_split(), 1, 2)
        hp = col[home_player]
        self.home_team_at = np.where(self.pteam[:, hp] > 0, self.pteam[:, hp], 1)

    def period_split(self):
        resets = np.where((self.state[1:] == 0) & (self.clock[1:] == 0) & (self.clock[:-1] > 0))[0]
        return self.frame[resets[0] + 1] if len(resets) else 10 ** 9

    def name(self, pid):
        return self.players[pid]["name"]

    def team_of(self, i, j):
        return self.pteam[i, j]

    def side_is_home(self, i, team):
        return team == self.home_team_at[i]

    def attack_dir(self, team):
        return 1 if team == 1 else -1

    def cumulative_score(self, i):
        split = self.period_split()
        home, away = 0, 0
        if self.frame[i] >= split:
            j = np.searchsorted(self.frame, split) - 1
            h1 = self.home_team_at[j]
            home += self.red[j] if h1 == 1 else self.blue[j]
            away += self.blue[j] if h1 == 1 else self.red[j]
        h = self.home_team_at[i]
        home += self.red[i] if h == 1 else self.blue[i]
        away += self.blue[i] if h == 1 else self.red[i]
        return int(home), int(away)


def touches(mt):
    out = []
    pred = mt.bvel[:-1] * DAMP
    dv = mt.bvel[1:] - pred
    dvn = np.linalg.norm(dv, axis=1)
    for i in range(1, mt.n):
        if mt.state[i] != 1 or dvn[i - 1] < 0.25:
            continue
        d = np.linalg.norm(mt.ppos[i - 1] - mt.bpos[i - 1], axis=1)
        d = np.where(np.isnan(d), 1e9, d)
        j = int(np.argmin(d))
        if d[j] > PLAYER_R + BALL_R + 6:
            continue
        kick = bool(mt.pinput[i - 1, j] & KICK_BIT) and dvn[i - 1] > 2.0
        out.append({"i": i, "j": j, "pid": mt.ids[j], "team": int(mt.pteam[i, j]), "dv": float(dvn[i - 1]), "kick": kick})
    merged = []
    for t in out:
        if merged and merged[-1]["j"] == t["j"] and t["i"] - merged[-1]["i"] <= 3:
            if t["dv"] > merged[-1]["dv"]:
                merged[-1].update({"dv": t["dv"], "kick": t["kick"] or merged[-1]["kick"]})
            continue
        merged.append(t)
    return merged


TOUCH_DISTANCE = 15 + 5.8 + 4


def proximity_last_touch(mt, i):
    for f in range(i, max(0, i - 20 * FPS), -1):
        d = np.linalg.norm(mt.ppos[f] - mt.bpos[f], axis=1)
        d = np.where(np.isnan(d) | (mt.pteam[f] == 0), 1e9, d)
        j = int(np.argmin(d))
        if d[j] <= TOUCH_DISTANCE:
            return f, j
    return None


def goal_events(mt, tch):
    goals = []
    for i in range(1, mt.n):
        if mt.state[i] == 2 and mt.state[i - 1] == 1:
            scored_red = mt.red[i] > mt.red[i - 1]
            team = 1 if scored_red else 2
            before = [t for t in tch if t["i"] <= i]
            last = before[-1] if before else None
            prox = proximity_last_touch(mt, i)
            scorer = {"pid": mt.ids[prox[1]], "team": int(mt.pteam[prox[0], prox[1]]), "i": prox[0]} if prox else last
            own = bool(scorer and scorer["team"] != team)
            if scorer and last and last["pid"] != scorer["pid"]:
                last = dict(last, pid=scorer["pid"], team=scorer["team"])
            assist = None
            if last and not own:
                for t in reversed(before[:-1]):
                    if t["pid"] == last["pid"]:
                        continue
                    if t["team"] == team and last["i"] - t["i"] < 6 * FPS:
                        assist = t
                    break
            start = i - 5 * FPS
            for t in reversed(before):
                if t["team"] != team and t["i"] < (last["i"] if last else i) - 20:
                    start = max(t["i"] - FPS, i - 9 * FPS)
                    break
            start = max(start, i - 9 * FPS)
            shooter = None
            for t in reversed(before):
                if t["kick"] and t["team"] == team and i - t["i"] < 4 * FPS:
                    shooter = t["pid"]
                    break
            goals.append({"shooter": shooter,
                "kind": "but", "i": i, "start": int(start), "end": int(min(mt.n - 1, i + int(1.2 * FPS))),
                "team": team, "home": bool(mt.side_is_home(i, team)), "scorer": scorer["pid"] if scorer else None,
                "own": own, "assist": assist["pid"] if assist else None, "shot_i": last["i"] if last else i,
                "shot_speed": float(np.linalg.norm(mt.bvel[last["i"]])) if last else 0.0,
            })
    return goals


def project_to_goal(pos, vel, gx):
    dx = gx - pos[0]
    if abs(vel[0]) < 1e-6 or dx * vel[0] <= 0:
        return None, None
    r = DAMP
    k = 1 - dx * (1 - r) / vel[0]
    if k <= 0:
        return None, None
    t = math.log(k) / math.log(r)
    y = pos[1] + vel[1] * (1 - r ** t) / (1 - r)
    return y, t


def shots(mt, tch, goals):
    goal_shots = {g["shot_i"] for g in goals}
    out = []
    for idx, t in enumerate(tch):
        if not t["kick"]:
            continue
        i = t["i"]
        d = mt.attack_dir(t["team"])
        gx = GOAL_X * d
        vel = mt.bvel[i]
        speed = float(np.linalg.norm(vel))
        y, steps = project_to_goal(mt.bpos[i], vel, gx)
        if y is None or speed < 4 or abs(y) > GOAL_HALF + 60:
            continue
        nxt = tch[idx + 1] if idx + 1 < len(tch) else None
        end = min(mt.n - 1, i + int(steps or 90) + 30)
        outcome = "rate"
        stopper = None
        if t["i"] in goal_shots or any(abs(g["shot_i"] - i) <= 3 for g in goals):
            continue
        if any(g["i"] > i and g["i"] - i < 150 and g["team"] == t["team"] for g in goals):
            continue
        post = False
        for k in range(i + 1, min(end, mt.n - 1)):
            b = mt.bpos[k]
            for py in (-GOAL_HALF, GOAL_HALF):
                if math.hypot(b[0] - gx, b[1] - py) < POST_R + BALL_R + 1.5:
                    post = True
            if post:
                break
        if nxt and nxt["i"] < end and nxt["team"] != t["team"]:
            stopper = nxt
            outcome = "arret" if abs(y) <= GOAL_HALF else "contre"
        if post:
            outcome = "poteau"
        if outcome == "rate" and abs(y) <= GOAL_HALF:
            outcome = "cadre"
        dist = math.hypot(gx - mt.bpos[i][0], mt.bpos[i][1])
        out.append({"i": i, "pid": t["pid"], "team": t["team"], "speed": speed, "y": float(y), "dist": float(dist),
                    "outcome": outcome, "stopper": stopper["pid"] if stopper else None, "stop_i": stopper["i"] if stopper else None})
    return out


def arrets(mt, tch, goals):
    out = []
    for n, t in enumerate(tch):
        i = t["i"]
        if n == 0 or i < 2 or mt.state[i] != 1:
            continue
        prev = tch[n - 1]
        if prev["team"] == t["team"]:
            continue
        gx = -GOAL_X * mt.attack_dir(t["team"])
        vel = mt.bvel[i - 1]
        speed = float(np.linalg.norm(vel))
        y, steps = project_to_goal(mt.bpos[i - 1], vel, gx)
        if y is None or speed < 4.5 or abs(y) > GOAL_HALF - 2 or steps > 50:
            continue
        if any(0 <= g["i"] - i < 150 for g in goals):
            continue
        if out and i - out[-1]["i"] < 90:
            continue
        out.append({"i": i, "pid": t["pid"], "team": t["team"], "shooter": prev["pid"], "speed": speed, "steps": float(steps),
                    "score": 50 + speed * 4 + (50 - steps) * 0.6})
    return out


def score_shot(s):
    base = {"poteau": 70, "arret": 55, "cadre": 40, "contre": 30, "rate": 20}[s["outcome"]]
    base += min(25, max(0, (s["speed"] - 6) * 4))
    base += max(0, (350 - s["dist"]) / 350 * 20)
    if s["outcome"] == "rate":
        base += max(0, (GOAL_HALF + 40 - abs(s["y"])) / 40 * 15)
    return base


def owner_track(mt, tch):
    owner = np.full(mt.n, -1)
    cur = -1
    ti = 0
    for i in range(mt.n):
        while ti < len(tch) and tch[ti]["i"] <= i:
            cur = tch[ti]["j"]
            ti += 1
        if mt.state[i] != 1:
            cur = -1
        owner[i] = cur
    return owner


def xg(mt, i, j):
    team = mt.pteam[i, j]
    if team == 0:
        return 0.0
    d = mt.attack_dir(team)
    gx = GOAL_X * d
    b = mt.bpos[i]
    dist = math.hypot(gx - b[0], b[1])
    if dist > 380 or (gx - b[0]) * d < 40:
        return 0.0
    a1 = math.atan2(GOAL_HALF - b[1], gx - b[0])
    a2 = math.atan2(-GOAL_HALF - b[1], gx - b[0])
    angle = abs(a1 - a2)
    if angle > math.pi:
        angle = 2 * math.pi - angle
    base = min(1.0, angle / 0.9) * max(0.0, 1 - dist / 400)
    block = 0.0
    press = 1e9
    for k in range(len(mt.ids)):
        if mt.pteam[i, k] == 0 or mt.pteam[i, k] == team or np.isnan(mt.ppos[i, k, 0]):
            continue
        p = mt.ppos[i, k]
        press = min(press, math.hypot(*(p - b)))
        ab = np.array([gx - b[0], -b[1]])
        L = np.linalg.norm(ab)
        u = ab / L
        proj = float(np.dot(p - b, u))
        if 0 < proj < L:
            perp = abs(float(u[0] * (p - b)[1] - u[1] * (p - b)[0]))
            if perp < PLAYER_R + BALL_R + 4:
                block += 0.55
            elif perp < 45:
                block += 0.2
    if press < 25:
        base *= 0.6
    return max(0.0, base * max(0.0, 1 - block))


def missed_shots(mt, tch, owner, shot_list):
    shot_frames = sorted(t["i"] for t in tch if t["kick"])
    out = []
    i = 0
    while i < mt.n:
        j = owner[i]
        if j < 0 or mt.state[i] != 1:
            i += 1
            continue
        if np.isnan(mt.ppos[i, j, 0]) or np.linalg.norm(mt.ppos[i, j] - mt.bpos[i]) > 32:
            i += 1
            continue
        v = xg(mt, i, j)
        if v < 0.32:
            i += 1
            continue
        k = i
        best, best_i = v, i
        while k < mt.n and owner[k] == j and mt.state[k] == 1:
            if not np.isnan(mt.ppos[k, j, 0]) and np.linalg.norm(mt.ppos[k, j] - mt.bpos[k]) <= 32:
                vv = xg(mt, k, j)
                if vv > best:
                    best, best_i = vv, k
            k += 1
        shot_soon = any(best_i <= s <= k + 5 for s in shot_frames if s in {t["i"] for t in tch if t["pid"] == mt.ids[j]})
        if not shot_soon and k - best_i > 8:
            nxt_team = None
            for t in tch:
                if t["i"] >= k:
                    nxt_team = t["team"]
                    break
            lost = nxt_team is not None and nxt_team != mt.pteam[best_i, j]
            out.append({"i": int(best_i), "end": int(k), "pid": mt.ids[j], "team": int(mt.pteam[best_i, j]), "xg": float(best), "lost": bool(lost)})
        i = k + 1
    return out


def carries(mt, tch):
    segs = []
    cur = None
    for t in tch:
        if cur and t["j"] == cur["j"] and t["i"] - cur["last"] < 75:
            cur["last"] = t["i"]
            cur["n"] += 1
            continue
        if cur:
            segs.append(cur)
        cur = {"j": t["j"], "pid": t["pid"], "team": t["team"], "first": t["i"], "last": t["i"], "n": 1}
    if cur:
        segs.append(cur)
    return [s for s in segs if s["last"] - s["first"] >= 45 and s["n"] >= 2]


def dribbles(mt, segs):
    out = []
    for s in segs:
        a, b = s["first"], s["last"] + 10
        b = min(b, mt.n - 1)
        team = s["team"]
        d = mt.attack_dir(team)
        beaten = []
        for k in range(len(mt.ids)):
            if mt.pteam[a, k] in (0, team):
                continue
            near = False
            ahead_before = None
            for f in range(a, b, 3):
                if np.isnan(mt.ppos[f, k, 0]):
                    continue
                gap = (mt.ppos[f, k, 0] - mt.bpos[f, 0]) * d
                dist = np.linalg.norm(mt.ppos[f, k] - mt.bpos[f])
                if dist < 55:
                    near = True
                    if ahead_before is None and gap > 5:
                        ahead_before = f
            if not near or ahead_before is None:
                continue
            gap_end = (mt.ppos[b, k, 0] - mt.bpos[b, 0]) * d
            if gap_end < -25:
                beaten.append(mt.ids[k])
        vel = mt.bvel[a:b]
        ang = np.arctan2(vel[:, 1], vel[:, 0])
        turns = 0
        last = None
        for f in range(0, len(ang), 6):
            if np.linalg.norm(vel[f]) < 1.2:
                continue
            if last is not None:
                da = abs((ang[f] - last + math.pi) % (2 * math.pi) - math.pi)
                if da > 1.1:
                    turns += 1
            last = ang[f]
        prog = float((mt.bpos[b, 0] - mt.bpos[a, 0]) * d)
        sc = len(beaten) * 30 + turns * 8 + max(0, prog) / 20
        if beaten or turns >= 3:
            out.append({"i": int(a), "end": int(b), "pid": s["pid"], "team": team, "beaten": beaten, "turns": turns, "prog": prog, "score": sc})
    return out


def feints(mt, owner):
    out = []
    last_frame = -1000
    for i in range(30, mt.n - 60, 2):
        j = owner[i]
        if j < 0 or mt.state[i] != 1:
            continue
        team = mt.pteam[i, j]
        for k in range(len(mt.ids)):
            if mt.pteam[i, k] in (0, team) or np.isnan(mt.ppos[i, k, 0]):
                continue
            rel = mt.bpos[i] - mt.ppos[i, k]
            dist = np.linalg.norm(rel)
            if dist > 45:
                continue
            v = mt.pvel[i, k]
            sp = np.linalg.norm(v)
            if sp < 2.2:
                continue
            toward = float(np.dot(v, rel) / (dist * sp))
            if toward < 0.75:
                continue
            ok = True
            far = 0.0
            away_frames = 0
            close_frames = 0
            for f in range(i + 1, i + 60):
                if owner[f] != j or mt.state[f] != 1:
                    ok = False
                    break
                if np.linalg.norm(mt.ppos[f, j] - mt.bpos[f]) < 38:
                    close_frames += 1
                rel2 = mt.bpos[f] - mt.ppos[f, k]
                d2 = np.linalg.norm(rel2)
                far = max(far, d2)
                v2 = mt.pvel[f, k]
                if np.linalg.norm(v2) > 1 and np.dot(v2, rel2) < 0:
                    away_frames += 1
            touched_by_k = False
            end_d = np.linalg.norm(mt.ppos[min(i + 59, mt.n - 1), k] - mt.bpos[min(i + 59, mt.n - 1)])
            turned = False
            wrong_way = False
            if ok:
                v0 = mt.bvel[max(0, i - 6):i + 1].mean(axis=0)
                v1 = mt.bvel[i + 12:i + 30].mean(axis=0)
                if np.linalg.norm(v0) > 0.8 and np.linalg.norm(v1) > 0.8:
                    cosang = float(np.dot(v0, v1) / (np.linalg.norm(v0) * np.linalg.norm(v1)))
                    turned = cosang < 0.5
                vk = mt.pvel[i + 20, k]
                wrong_way = bool(np.linalg.norm(vk) > 1.5 and float(np.dot(vk, mt.bpos[i + 20] - mt.ppos[i + 20, k])) < 0)
            if ok and turned and wrong_way and close_frames >= 30 and end_d > 90 and away_frames > 15 and not touched_by_k:
                if i - last_frame > 90:
                    kick_try = bool(mt.pinput[i, k] & KICK_BIT) or any(mt.pinput[f, k] & KICK_BIT for f in range(i, i + 12))
                    sc = 30 + min(40, (far - 90) / 3) + away_frames * 0.6 + (15 if kick_try else 0)
                    out.append({"i": int(i), "end": int(i + 60), "pid": mt.ids[j], "team": int(team), "victim": mt.ids[k], "far": float(far), "kick_try": kick_try, "score": sc})
                    last_frame = i
    return out


def collect(mt):
    tch = touches(mt)
    gl = goal_events(mt, tch)
    sh = shots(mt, tch, gl)
    own = owner_track(mt, tch)
    ms = missed_shots(mt, tch, own, sh)
    dr = dribbles(mt, carries(mt, tch))
    fe = feints(mt, own)
    moments = []
    for g in gl:
        sc = cumulative = mt.cumulative_score(g["i"])
        label = ("CSC de " if g["own"] else "But de ") + (mt.name(g["scorer"]) if g["scorer"] else "?")
        if g["assist"]:
            label += " (passe de " + mt.name(g["assist"]) + ")"
        moments.append({"kind": "but", "score": 1000, "start": g["start"], "focus": g["i"], "end": g["end"], "label": label,
                        "why": "but, frappe à %.1f" % g["shot_speed"], "team": g["team"], "after": cumulative, "shot_i": g["shot_i"], "scorer": mt.name(g["scorer"]) if g["scorer"] else None, "own": g["own"], "shooter": mt.name(g["shooter"]) if g["shooter"] else None, "assist": mt.name(g["assist"]) if g["assist"] else None, "home_scored": g["home"]})
    for s in sh:
        if s["outcome"] in ("rate", "contre") and s["dist"] > 330:
            continue
        sc = score_shot(s)
        what = {"poteau": "Poteau", "arret": "Arrêt", "cadre": "Frappe cadrée", "contre": "Frappe contrée", "rate": "Grosse occasion"}[s["outcome"]]
        lab = what + " — " + mt.name(s["pid"])
        if s["stopper"] and s["outcome"] == "arret":
            lab += " / arrêt de " + mt.name(s["stopper"])
        moments.append({"kind": "occasion", "score": sc, "start": max(0, s["i"] - 150), "focus": s["i"], "end": min(mt.n - 1, (s["stop_i"] or s["i"]) + 70),
                        "label": lab, "why": "%s, frappe %.1f à %d px du but, arrive à y=%d" % (s["outcome"], s["speed"], s["dist"], s["y"]), "team": s["team"]})
    sauves = arrets(mt, tch, gl)
    moments = [m for m in moments if not (m["kind"] == "occasion" and m["label"].startswith("Arrêt") and any(abs(m["focus"] - x["i"]) < 120 for x in sauves))]
    for x in sauves:
        moments.append({"kind": "occasion", "score": x["score"], "start": max(0, x["i"] - 180), "focus": x["i"], "end": min(mt.n - 1, x["i"] + 90),
                        "label": "Arrêt — " + mt.name(x["shooter"]) + " / arrêt de " + mt.name(x["pid"]),
                        "why": "arrêt, balle à %.1f à %d images du but" % (x["speed"], x["steps"]), "team": x["team"]})
    goal_frames = [(g["i"], g["team"]) for g in gl]
    ms = [x for x in ms if not any(0 <= gi - x["i"] < 5 * FPS and gt == x["team"] for gi, gt in goal_frames)]
    for x in ms:
        sc = 25 + x["xg"] * 60 + (15 if x["lost"] else 0)
        moments.append({"kind": "fallait_frapper", "score": sc, "start": max(0, x["i"] - 150), "focus": x["i"], "end": min(mt.n - 1, x["end"] + 60),
                        "label": "Il fallait frapper — " + mt.name(x["pid"]), "why": "occasion %.2f non tentée%s" % (x["xg"], ", balle perdue" if x["lost"] else ""), "team": x["team"]})
    for d in dr:
        moments.append({"kind": "dribble", "score": d["score"], "start": max(0, d["i"] - 60), "focus": d["i"], "end": min(mt.n - 1, d["end"] + 40),
                        "label": "Dribble — " + mt.name(d["pid"]) + (" élimine " + ", ".join(mt.name(p) for p in d["beaten"]) if d["beaten"] else ""),
                        "why": "%d éliminé(s), %d crochets, %+d px" % (len(d["beaten"]), d["turns"], d["prog"]), "team": d["team"]})
    for f in fe:
        moments.append({"kind": "feinte", "score": f["score"], "start": max(0, f["i"] - 90), "focus": f["i"], "end": f["end"] + 30,
                        "label": mt.name(f["victim"]) + " part dans le vent (" + mt.name(f["pid"]) + ")", "why": "défenseur à %d px%s" % (f["far"], ", tacle dans le vide" if f["kick_try"] else ""), "team": f["team"]})
    for x in moments:
        x["victim"] = None
    for x, f in zip([m for m in moments if m["kind"] == "feinte"], fe):
        x["victim_pid"] = f["victim"]
        x["pid"] = f["pid"]
    for x in moments:
        x["frame"] = int(mt.frame[x["focus"]])
        x["clock"] = float(mt.clock[x["focus"]])
        x["period"] = int(mt.period[x["focus"]])
    moments.sort(key=lambda x: x["focus"])
    return moments, tch, sh


def main():
    m = load(sys.argv[1])
    home_name = sys.argv[3]
    home_pid = next(int(k) for k, v in m["players"].items() if v["name"] == home_name)
    mt = Match(m, home_pid)
    moments, tch, sh = collect(mt)
    split = mt.period_split()
    out = {"moments": moments, "touches": len(tch), "shots": len(sh), "period_split": int(split),
           "final": mt.cumulative_score(mt.n - 1), "home_team_period": {"1": int(mt.home_team_at[0]), "2": int(mt.home_team_at[-1])}}
    with open(sys.argv[2], "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for x in moments:
        print("%s P%d %5.1fs %-16s %5.0f  %s | %s" % (x["frame"], x["period"], x["clock"], x["kind"], x["score"], x["label"], x["why"]))


if __name__ == "__main__":
    main()
