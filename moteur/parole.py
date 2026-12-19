import json
import subprocess

import numpy as np

SR = 8000
PAS = 400
CADENCE = SR / PAS


class Parole:
    def __init__(self, audio, calage):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", audio, "-ac", "1", "-ar", str(SR), "-af", "highpass=f=180,lowpass=f=3400", "-f", "f32le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, np.float32)
        n = len(x) // PAS
        rms = np.sqrt((x[:n * PAS].reshape(n, PAS) ** 2).mean(axis=1) + 1e-9)
        db = 20 * np.log10(rms)
        bas, haut = np.percentile(db, 20), np.percentile(db, 92)
        self.parle = db > bas + 0.45 * (haut - bas)
        self.offsets = {k: v["offset"] for k, v in json.load(open(calage)).items()} if isinstance(calage, str) else calage

    def silence(self, t, duree=0.3):
        i = int(t * CADENCE)
        k = max(1, int(duree * CADENCE))
        return i < 0 or i + k >= len(self.parle) or not self.parle[i:i + k].any()

    def avant(self, rec, f, maxi):
        if str(rec) not in self.offsets:
            return 0.0
        t = f / 60.0 + self.offsets[str(rec)]
        d = 0.0
        while d <= maxi:
            if self.silence(t - d - 0.3):
                return d
            d += 0.05
        return 0.0

    def apres(self, rec, f, maxi):
        if str(rec) not in self.offsets:
            return 0.0
        t = f / 60.0 + self.offsets[str(rec)]
        d = 0.0
        while d <= maxi:
            if self.silence(t + d):
                return d
            d += 0.05
        return maxi

    def besoin(self, rec, f):
        return self.apres(rec, f, 6.0)
