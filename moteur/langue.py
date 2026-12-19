import json
import re
import sys

EN = [
    (r"^BUT CONTRE SON CAMP$", "OWN GOAL"),
    (r"^BUT !$", "GOAL!"),
    (r"^QUARTS DE FINALE$", "QUARTER-FINALS"),
    (r"^DEMI-FINALES$", "SEMI-FINALS"),
    (r"^CE MATCH$", "THIS MATCH"),
    (r"^Vainqueur demi (\d)$", r"Winner semi-final \1"),
    (r"^Vainqueur quart (\d)$", r"Winner quarter-final \1"),
    (r"^t\.a\.b\. ", "pens "),
    (r"^LE MOMENT DU MATCH$", "THE MOMENT OF THE MATCH"),
    (r"^FIN DU MATCH$", "FULL TIME"),
    (r"^QUEL ARRÊT$", "WHAT A SAVE"),
    (r"^ARRÊT$", "SAVE"),
    (r"^POTEAU !$", "OFF THE POST!"),
    (r"^GROSSE OCCASION$", "BIG CHANCE"),
    (r"^FRAPPE CADRÉE$", "SHOT ON TARGET"),
    (r"^FRAPPE CONTRÉE$", "BLOCKED SHOT"),
    (r"^IL FALLAIT FRAPPER$", "SHOULD'VE SHOT"),
    (r"^DRIBBLE$", "SKILL"),
    (r"^PARTI DANS LE VENT$", "SENT THE WRONG WAY"),
    (r"^TIR AU BUT (\d+)$", r"PENALTY \1"),
    (r"^MARQUÉ$", "SCORED"),
    (r"^RATÉ$", "MISSED"),
    (r"^1RE MT$", "1ST HALF"),
    (r"^2E MT$", "2ND HALF"),
    (r"^PROL (\d)$", r"EXTRA TIME \1"),
    (r"^PÉNALTY$", "PENALTY"),
    (r"T\.A\.B\.", "PENS"),
    (r"^DEMI-FINALE\b", "SEMI-FINAL"),
    (r"^QUART DE FINALE\b", "QUARTER-FINAL"),
    (r"^QUART\b", "QUARTER-FINAL"),
    (r"^DEMI\b", "SEMI-FINAL"),
    (r"^FINALE\b", "FINAL"),
    (r"^JOURNÉE (\d+)", r"MATCHDAY \1"),
    (r"^PHASE DE GROUPES\b", "GROUP STAGE"),
    (r"^passe de ", "assist: "),
    (r"^devant ", "denies "),
    (r"^élimine (.*) et ", r"beats \1 & "),
    (r"^élimine ", "beats "),
    (r"^feinte de ", "fooled by "),
    (r"\(csc\)", "(og)"),
    (r"(\d+)e$", r"\1'"),
]

LANGUES = {"en": EN}


def traduire(texte, regles):
    for motif, remplacement in regles:
        texte = re.sub(motif, remplacement, texte)
    return texte


def parcourir(x, regles):
    if isinstance(x, str):
        return traduire(x, regles)
    if isinstance(x, list):
        return [parcourir(v, regles) for v in x]
    if isinstance(x, dict):
        return {k: (v if k in ("text", "label", "kind", "homeName", "awayName", "homeColor", "awayColor", "color") else parcourir(v, regles)) for k, v in x.items()}
    return x


def main():
    plan = json.load(open(sys.argv[1]))
    json.dump(parcourir(plan, LANGUES[sys.argv[2]]), open(sys.argv[3], "w"))


if __name__ == "__main__":
    main()
