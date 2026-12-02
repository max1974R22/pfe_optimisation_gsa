# -*- coding: utf-8 -*-
"""
Comparaison des methodes sur le treillis Pratt — calcule TOUT et ecrit
resultats/ (les figures sont faites par figures.py, a partir de ces fichiers).

    python comparer.py                      # etude complete (~1 h)
    python comparer.py --rapide             # verification de bout en bout (~5 min)

Executions (une instance d'Evaluateur NEUVE par execution : aucune methode ne
profite des analyses d'une autre ; chrono = de la creation de l'evaluateur a
la fin de la methode, ouverture du modele GSA comprise). Une evaluation de
CHAUFFE non chronometree ouvre d'abord le runtime .NET / GsaAPI (sinon la
premiere methode lancee paie seule ~0,9 s de demarrage). Les methodes sont
ALTERNEES graine par graine (pas enchainees par blocs) pour repartir les
variations de charge de la machine :
  - descente « plus sollicité »            : deterministe, repetee 3 fois (temps)
  - genetique de l'appli                   : graines 0..G-1 (reglages de l'appli)
  - genetique « long »                     : graines 0..2, 250 generations,
                                             stagnation 30 (budget plus grand)
  - surrogate + genetique sur le reseau    : graines 0..G-1, N = 560 points LHS
  - surrogate + gradient sur le reseau     : graines 0..G-1, N = 560 (memes LHS
                                             et meme reseau initial a graine
                                             egale : comparaison APPARIEE)
  - surrogate 1 x 64 + genetique           : graines 0..G-1, N = 560 — meme
                                             pipeline avec UNE couche cachee
                                             (la relecture l'a trouvee plus
                                             precise que le 2 x 64 retenu)
  - courbe d'apprentissage (surrogate + genetique) : N in COURBE, graines
    0..GC-1 (N = 560 reutilise les executions principales de memes graines)

La mesure ROBUSTE est le nombre d'analyses GSA ; le temps varie de 25 a 40 %
d'une execution identique a l'autre selon la charge de la machine.

Sorties :
  resultats/journal_evaluations.csv   toutes les analyses GSA reelles
  resultats/executions.json           le detail de chaque execution
  resultats/synthese.csv              une ligne par execution
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import time

import numpy as np

import modele as mo
import surrogate as sg
from descente import descente
from evaluation import Evaluateur
from genetique import REGLAGES_LONG, genetique

COURBE = (112, 280, 560, 1120, 2240)


def _resume(r: dict | None) -> dict | None:
    if r is None:
        return None
    return {"design": list(r["design"]), "noms": mo.noms(r["design"]),
            "masse_kg": r["masse_kg"], "cout_kg": r["cout_kg"], "ok": r["ok"],
            "critere_gouvernant": r["critere_gouvernant"],
            "taux": {s: r[s] for s in mo.SORTIES}, "els_1_mm": r["els_1_mm"]}


def executer(methode: str, graine: int | None, journal, **kw) -> dict:
    etiquette = methode + ("" if graine is None else f"_g{graine}") + \
        (f"_N{kw['n_lhs']}" if "n_lhs" in kw else "") + \
        (f"_r{kw['repetition']}" if "repetition" in kw else "")
    print(f"--- {etiquette}", flush=True)
    t0 = time.perf_counter()
    with Evaluateur(etiquette, journal) as ev:
        if methode == "descente":
            r = descente(ev)
        elif methode == "genetique":
            r = genetique(ev, graine)
        elif methode == "genetique_long":
            r = genetique(ev, graine, REGLAGES_LONG)
        else:
            reg = {"n_lhs": kw["n_lhs"]} if "n_lhs" in kw else {}
            optimiseur = methode.split("_")[1]
            if methode.endswith("_1x64"):            # variante d'architecture
                reg["couches"] = (64,)
            r = sg.surrogate(ev, graine, optimiseur, reg)
        duree = time.perf_counter() - t0
        trace = ev.trace
        sortie = {
            "etiquette": etiquette, "methode": methode, "graine": graine,
            "n_lhs": kw.get("n_lhs"), "repetition": kw.get("repetition"),
            "duree_s": duree, "n_gsa": ev.n_gsa,
            "n_demandes": ev.n_demandes, "t_gsa_s": ev.t_gsa,
            "final": _resume(r["final"]),
            "meilleur_admissible": _resume(r["meilleur_admissible"]),
            "trace": [list(x) for x in trace],
        }
    for cle in ("generations", "n_essais", "temps", "tours", "lhs_admissibles",
                "metriques_test", "metriques_test_final", "references_regression",
                "parite"):
        if cle in r:
            sortie[cle] = r[cle]
    ma = sortie["meilleur_admissible"]
    print(f"    {duree:.1f} s, {ev.n_gsa} analyses GSA, meilleur admissible "
          f"{ma['masse_kg']:.1f} kg" if ma else f"    {duree:.1f} s, aucun admissible",
          flush=True)
    return sortie


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--graines", type=int, default=5)
    ap.add_argument("--graines-courbe", type=int, default=3)
    ap.add_argument("--rapide", action="store_true",
                    help="1 graine, 112 points LHS, pas de courbe : verification")
    a = ap.parse_args()

    mo.RESULTATS.mkdir(exist_ok=True)
    nom = "rapide_" if a.rapide else ""
    journal = mo.RESULTATS / f"{nom}journal_evaluations.csv"
    if journal.exists():
        journal.unlink()
    graines = range(1 if a.rapide else a.graines)
    n_principal = 112 if a.rapide else 560
    n_long = 0 if a.rapide else 3
    n_descente = 1 if a.rapide else 3

    # chauffe NON chronometree : runtime .NET + GsaAPI + moteur de stabilite
    with Evaluateur("chauffe") as ev:
        ev.evaluer((mo.INDICE_ORIGINE,) * mo.N_FAMILLES)

    execs = []
    for g in graines:
        if g < n_descente:
            execs.append(executer("descente", None, journal, repetition=g))
        execs.append(executer("genetique", g, journal))
        if g < n_long:
            execs.append(executer("genetique_long", g, journal))
        for opt in ("surrogate_ga", "surrogate_gradient") + \
                (() if a.rapide else ("surrogate_ga_1x64",)):
            execs.append(executer(opt, g, journal, n_lhs=n_principal))
    if not a.rapide:
        for g in range(a.graines_courbe):
            for n in COURBE:
                if n != n_principal:
                    execs.append(executer("surrogate_ga", g, journal, n_lhs=n))

    with open(mo.RESULTATS / f"{nom}executions.json", "w", encoding="utf-8") as f:
        json.dump(execs, f, ensure_ascii=False, indent=1,
                  default=lambda o: o.item() if isinstance(o, np.generic) else str(o))
    champs = ["etiquette", "methode", "graine", "n_lhs", "repetition", "duree_s",
              "n_gsa", "t_gsa_s",
              "masse_admissible_kg", "final_masse_kg", "final_cout_kg", "final_ok",
              "final_gouvernant"] + [f"F{f}" for f in mo.FAMILLES]
    with open(mo.RESULTATS / f"{nom}synthese.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, champs, delimiter=";")
        w.writeheader()
        for e in execs:
            ma, fi = e["meilleur_admissible"], e["final"]
            w.writerow({"etiquette": e["etiquette"], "methode": e["methode"],
                        "graine": e["graine"], "n_lhs": e["n_lhs"],
                        "repetition": e["repetition"],
                        "duree_s": round(e["duree_s"], 2), "n_gsa": e["n_gsa"],
                        "t_gsa_s": round(e["t_gsa_s"], 2),
                        "masse_admissible_kg": round(ma["masse_kg"], 1) if ma else math.nan,
                        "final_masse_kg": round(fi["masse_kg"], 1) if fi else math.nan,
                        "final_cout_kg": round(fi["cout_kg"], 1) if fi else math.nan,
                        "final_ok": fi["ok"] if fi else None,
                        "final_gouvernant": fi["critere_gouvernant"] if fi else None,
                        **{f"F{f}": (ma["noms"][k] if ma else "")
                           for k, f in enumerate(mo.FAMILLES)}})
    print("ecrit :", mo.RESULTATS)


if __name__ == "__main__":
    main()
