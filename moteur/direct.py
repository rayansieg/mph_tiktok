import json
import os
import subprocess
import sys
import unicodedata

CHAINE = os.environ.get("MPH_TWITCH", "https://www.twitch.tv/monpetithaxball/videos?filter=archives")


def simple(texte):
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def trouver(meta):
    r = subprocess.run(["yt-dlp", "--flat-playlist", "-J", "--playlist-end", "60", CHAINE], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    a, b = simple(meta["domicile"]["nom"]), simple(meta["exterieur"]["nom"])
    cles_a, cles_b = [m for m in a.split() if len(m) > 3], [m for m in b.split() if len(m) > 3]
    meilleur, choix = 0, None
    for e in json.loads(r.stdout).get("entries", []):
        titre = simple(e.get("title") or "")
        note = sum(m in titre for m in cles_a) / max(1, len(cles_a)) + sum(m in titre for m in cles_b) / max(1, len(cles_b))
        if simple(meta["type"]) in titre.split():
            note += 0.5
        if note > meilleur:
            meilleur, choix = note, e
    return choix["url"] if choix and meilleur >= 1.5 else None


def telecharger(url, dossier):
    base = os.path.join(dossier, "direct")
    r = subprocess.run(["yt-dlp", "--no-playlist", "-q", "--no-progress", "-f", "Audio_Only/audio_only/bestaudio/worst", "-N", "8", "-o", base + ".%(ext)s", url], capture_output=True, text=True)
    for ext in ("mp4", "m4a", "webm", "mp3"):
        if os.path.exists(base + "." + ext):
            return base + "." + ext
    return None


if __name__ == "__main__":
    print(trouver(json.load(open(sys.argv[1]))))
