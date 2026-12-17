import json
import sys

MAX_MOTS = 3
MAX_LETTRES = 16
PAUSE = 0.45
TENUE = 0.35


def fusion(mots):
    out = []
    for m in mots:
        brut = m["w"]
        if not brut.strip():
            continue
        ponct = all(ch in "!?.,;:…" for ch in brut.strip())
        if out and ponct:
            out[-1] = dict(out[-1], w=out[-1]["w"] + " " + brut.strip() if brut.strip()[0] in "!?" else out[-1]["w"] + brut.strip())
        elif ponct:
            continue
        elif out and (brut.strip()[0] in "'-" or out[-1]["w"][-1] in "'-"):
            out[-1] = {"w": out[-1]["w"] + brut.strip(), "s": out[-1]["s"], "e": m["e"]}
        else:
            out.append({"w": brut.strip(), "s": m["s"], "e": m["e"]})
    return out


def groupes(mots):
    out, cur = [], []
    for m in fusion(mots):
        lettres = sum(len(x["w"]) for x in cur) + len(m["w"])
        if cur and (len(cur) >= MAX_MOTS or lettres > MAX_LETTRES or m["s"] - cur[-1]["e"] > PAUSE or cur[-1]["w"][-1] in ".?!" or cur[-1]["e"] - cur[0]["s"] > 1.6):
            out.append(cur)
            cur = []
        cur.append(m)
    for g in out + [cur]:
        for m in g:
            m["w"] = m["w"].strip(",.;:") if len(m["w"].strip(",.;:")) else m["w"]
    return [g for g in out + [cur] if g]


def morceaux(texte, limite=26):
    out, cur = [], []
    for mot in texte.split():
        if cur and len(" ".join(cur + [mot])) > limite:
            out.append(cur)
            cur = []
        cur.append(mot)
    if cur:
        out.append(cur)
    return out


def phrases(plan, lignes, pos):
    fps = plan["fps"]
    frames = plan["frames"]
    for st in frames:
        st.pop("sous", None)
    for n, ligne in enumerate(lignes):
        fin = ligne["a"] if n + 1 == len(lignes) else min(ligne["a"], lignes[n + 1]["de"])
        parts = morceaux(ligne["texte"])
        poids = [len(" ".join(x)) for x in parts]
        t = ligne["de"]
        for part, w in zip(parts, poids):
            duree = (fin - ligne["de"]) * w / sum(poids)
            for i in range(max(0, int(t * fps + 0.999)), min(len(frames), int((t + duree) * fps + 0.999))):
                if not frames[i].get("final"):
                    frames[i]["sous"] = {"mots": part, "actif": len(part), "pop": 0, "alpha": round(min(1.0, (i / fps - t) / 0.08 + 0.4), 3), "pos": pos}
            t += duree


def main():
    if sys.argv[3] == "phrases":
        plan = json.load(open(sys.argv[1]))
        phrases(plan, json.load(open(sys.argv[2])), "terrain")
        json.dump(plan, open(sys.argv[4], "w"))
        return
    plan = json.load(open(sys.argv[1]))
    voix = json.load(open(sys.argv[2]))
    pos = {"remplace": "carte", "ajoute": "terrain"}[sys.argv[3]]
    fps = plan["fps"]
    frames = plan["frames"]
    for st in frames:
        st.pop("sous", None)
    for c in voix:
        gs = groupes(c["mots"])
        for k, g in enumerate(gs):
            fin = g[-1]["e"] + TENUE
            if k + 1 < len(gs):
                fin = min(fin, gs[k + 1][0]["s"])
            fin = min(fin, c["out"] + c["len"] + 0.2)
            for i in range(max(0, int(g[0]["s"] * fps + 0.999)), min(len(frames), int(fin * fps) + 1)):
                t = i / fps
                if frames[i].get("final"):
                    continue
                actif = max(n for n, m in enumerate(g) if m["s"] <= t + 1e-6) if g[0]["s"] <= t + 1e-6 else 0
                age = t - g[actif]["s"]
                frames[i]["sous"] = {"mots": [m["w"] for m in g], "actif": actif, "pop": round(min(1.0, max(0.0, 1 - age / 0.18)), 3),
                                     "alpha": round(min(1.0, max(0.0, t - g[0]["s"]) / 0.08 + 0.4), 3), "pos": pos}
    json.dump(plan, open(sys.argv[4], "w"))


if __name__ == "__main__":
    main()
