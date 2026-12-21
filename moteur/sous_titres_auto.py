import json
import os
import subprocess
import sys

import numpy as np

SR = 16000
MODELE_VOIX = os.environ.get("MPH_WHISPER", "small")
MODELE_TRADUCTION = os.environ.get("MPH_TRADUCTION", "")


def piste_voix(voix, audio, duree):
    piste = np.zeros(int(duree * SR) + SR, np.float32)
    for c in voix:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.3f" % c["src"], "-t", "%.3f" % c["len"], "-i", audio, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
        clip = np.frombuffer(raw, np.float32)
        i = max(0, int(c["out"] * SR))
        n = min(len(clip), len(piste) - i)
        piste[i:i + n] = clip[:n]
    return piste


def noms_propres(dossier, meta):
    noms = {meta["domicile"]["nom"], meta["exterieur"]["nom"]}
    for f in os.listdir(dossier):
        if f.endswith(".json") and f[:-5].isdigit():
            for p in json.load(open(os.path.join(dossier, f))).get("players", {}).values():
                noms.add(p["name"])
    return sorted(noms)


def transcrire(piste, noms):
    from faster_whisper import WhisperModel
    modele = WhisperModel(MODELE_VOIX, device="cpu", compute_type="int8", cpu_threads=0)
    segs, _ = modele.transcribe(piste, language="fr", task="transcribe", vad_filter=True, beam_size=5, condition_on_previous_text=False,
                                initial_prompt="Commentaire d'un match de Haxball. Joueurs et équipes : " + ", ".join(noms) + ".")
    out = []
    for s in segs:
        texte = s.text.strip()
        if texte and s.avg_logprob > -1.0 and s.no_speech_prob < 0.8:
            out.append({"de": round(s.start, 2), "a": round(s.end, 2), "fr": texte})
    return out


def traduire(textes):
    if not MODELE_TRADUCTION or not os.path.isdir(MODELE_TRADUCTION):
        return None
    import ctranslate2
    import sentencepiece
    source = sentencepiece.SentencePieceProcessor(os.path.join(MODELE_TRADUCTION, "source.spm"))
    cible = sentencepiece.SentencePieceProcessor(os.path.join(MODELE_TRADUCTION, "target.spm"))
    traducteur = ctranslate2.Translator(MODELE_TRADUCTION, device="cpu")
    jetons = [source.encode(t, out_type=str) + ["</s>"] for t in textes]
    res = traducteur.translate_batch(jetons, beam_size=4)
    return [cible.decode(r.hypotheses[0]) for r in res]


def main():
    plan = json.load(open(sys.argv[1]))
    voix = json.load(open(sys.argv[2]))
    audio, dossier, meta = sys.argv[3], sys.argv[4], json.load(open(sys.argv[5]))
    langue, sortie = sys.argv[6], sys.argv[7]
    lignes = transcrire(piste_voix(voix, audio, len(plan["frames"]) / plan["fps"]), noms_propres(dossier, meta))
    traduit = False
    if langue != "fr":
        textes = traduire([x["fr"] for x in lignes])
        traduit = textes is not None
        for x, t in zip(lignes, textes or []):
            x["texte"] = t
    for x in lignes:
        x.setdefault("texte", x["fr"])
    json.dump({"langue": langue if traduit or langue == "fr" else "fr", "traduit": traduit, "lignes": lignes}, open(sortie, "w"), ensure_ascii=False, indent=1)
    print(len(lignes), "phrases", "traduites" if traduit else "non traduites")


if __name__ == "__main__":
    main()
