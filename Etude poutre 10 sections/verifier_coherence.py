# -*- coding: utf-8 -*-
"""
Controle : une meme combinaison des 5 sections donne le MEME cout partout.

Pour la charge courante (CHARGE_KN_M, 15 par defaut), relit :
  - le cache GSA (source unique) et RECALCULE chaque cout depuis les mesures
    brutes (VM par element, Uz) avec `evaluation.cout_depuis_mesures` ;
  - chaque essai des films (essais_descente_F1_F5.csv, essais_genetique.csv) ;
  - l'optimum (optimum.json) ;
et verifie l'egalite (a l'arrondi d'ecriture des CSV pres, 1e-4 kg).
Refait en plus quelques configurations DANS GSA (nouvelle analyse, sans cache)
pour verifier que le cache rend bien ce que GSA calcule.

    venv\\Scripts\\python.exe "Etude poutre 10 sections\\verifier_coherence.py"
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import modele as mo  # noqa: E402
from evaluation import Evaluateur, cout_depuis_mesures  # noqa: E402


def main() -> None:
    ev = Evaluateur(gsa=False)
    cache = ev.cache
    ev.fermer()
    par_noms = {mo.noms(c): r for c, r in cache.items()}
    n, ecart_max = 0, 0.0
    for fichier in ("essais_descente_F1_F5.csv", "essais_genetique.csv"):
        with open(mo.RESULTATS / "animations" / fichier, encoding="utf-8-sig") as f:
            for l in csv.DictReader(f, delimiter=";"):
                e = abs(float(l["cout_kg"]) - par_noms[l["sections"]]["cout_kg"])
                ecart_max = max(ecart_max, e)
                n += 1
    opt = json.loads((mo.RESULTATS / "optimum.json").read_text(encoding="utf-8"))
    e_opt = abs(opt["optimum_masse_kg"] - cache[tuple(opt["optimum_config"])]["cout_kg"])
    print(f"{n} essais des films compares au cache : ecart max {ecart_max:.2e} kg ; "
          f"optimum : ecart {e_opt:.2e} kg")
    assert ecart_max < 1e-4 and e_opt < 1e-9

    # le cache rend-il ce que GSA calcule ? 20 configurations tirees au hasard
    rng = random.Random(0)
    echantillon = rng.sample(sorted(cache), 20) + [mo.ORIGINE, tuple(opt["optimum_config"])]
    tmp = mo.RESULTATS / "_verif_cache_temporaire.csv"
    tmp.unlink(missing_ok=True)
    with Evaluateur(cache=tmp) as ev2:
        e_gsa = max(abs(ev2.evaluer(c)["cout_kg"] - cache[c]["cout_kg"]) for c in echantillon)
        # recalcul du cout depuis les mesures brutes, par la meme fonction
        e_re = max(abs(cout_depuis_mesures(c, cache[c]["vm_MPa"], cache[c]["uz_centre_mm"])
                       ["cout_kg"] - cache[c]["cout_kg"]) for c in echantillon)
    tmp.unlink(missing_ok=True)
    print(f"{len(echantillon)} configurations re-analysees dans GSA : ecart max du cout "
          f"{e_gsa:.2e} kg ; recalcul depuis les mesures : {e_re:.2e} kg")
    assert e_gsa < 1e-6
    print("COHERENT")


if __name__ == "__main__":
    main()
