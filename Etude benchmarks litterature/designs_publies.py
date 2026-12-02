# -*- coding: utf-8 -*-
"""
Les designs PUBLIES du portique 1 travee x 10 etages, verifies avec NOS
criteres (EC3, ELS, membres continus) — pour savoir si l'ecart de masse avec
la litterature vient des algorithmes ou des criteres.

Designs lus dans le tableau 1 de Baradaran & Madhkhan (2019), qui reprend
Pezeshk et al. (2000) et Camp et al. (2005) ; le chiffre apres la section y
est le nombre de barres du groupe (3, 3, 3, 1 pour les poutres ; 4 pour
chaque groupe de poteaux), ce qui fixe l'ordre des groupes :

    poutres  : etages 1-3, 4-6, 7-9, toiture
    poteaux  : etages 1-2, 3-4, 5-6, 7-8, 9-10

Les profils imperiaux (W33x118...) sont convertis vers le catalogue metrique
W du projet : hauteur nominale (W33 -> W840...) et masse la plus proche de
lb/ft x 1,488 kg/m.

    python designs_publies.py
"""
from __future__ import annotations

import json
import re
import sys

import cas as cs
from evaluation import Evaluateur, resume

HAUTEUR_MM = {"W33": 840, "W30": 760, "W27": 690, "W24": 610, "W21": 530, "W18": 460,
              "W14": 360, "W12": 310}
LBFT_KGM = 1.48816
DESIGNS = {
    "Pezeshk et al. 2000 (AG)": {"poteaux": ["W14x233", "W14x176", "W14x159", "W14x99", "W12x79"],
                                 "poutres": ["W33x118", "W30x90", "W27x84", "W24x55"],
                                 "poids_kN": 289.72},
    "Camp et al. 2005 (colonie de fourmis)": {
        "poteaux": ["W14x233", "W14x176", "W14x145", "W14x99", "W12x65"],
        "poutres": ["W30x108", "W30x90", "W27x54", "W21x44"], "poids_kN": 278.5},
}


def convertir(cas: cs.Cas, imperial: str) -> int:
    serie, lbft = imperial.split("x")
    h = HAUTEUR_MM[serie]
    cible = float(lbft) * LBFT_KGM
    candidats = [s for s in cas.catalogue if re.match(rf"W{h}x", s["nom"])]
    return min(candidats, key=lambda s: abs(s["masse_kg_m"] - cible))["indice"]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cas = cs.charger("portique")
    sortie = {}
    with Evaluateur(cas, "publies") as ev:
        for nom, d in DESIGNS.items():
            design = tuple(convertir(cas, p) for p in d["poteaux"] + d["poutres"])
            r = ev.evaluer(design)
            gouv = sorted(((l[0] if len(l) == 2 else f"F{l[0]} {l[1]}", l[-1])
                           for k in ("ruine", "stab_glob", "els") for l in r["taux"][k]),
                          key=lambda t: -t[1])[:6]
            print(f"{nom} : {cas.noms(design)} -> {r['masse_kg']:,.0f} kg "
                  f"({'admissible' if r['ok'] else 'NON admissible'}), pires taux {gouv}")
            sortie[nom] = {**resume(cas, r), "imperial": d["poteaux"] + d["poutres"],
                           "poids_publie_kN": d["poids_kN"], "pires": gouv}
    (cs.ICI / "resultats" / "portique").mkdir(parents=True, exist_ok=True)
    (cs.ICI / "resultats" / "portique" / "designs_publies.json").write_text(
        json.dumps(sortie, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
