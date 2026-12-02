# -*- coding: utf-8 -*-
"""
Les deux algorithmes, partant d'un design DONNE (admissible ou non).

DESCENTE DE GRADIENT DISCRETE (slide 22 de la v7, « a mettre en place ») :
  a chaque iteration, pour chaque famille, on evalue les sections a 1..p
  crans du catalogue (trie par masse), vers le haut ET vers le bas ; la
  pente d'un mouvement est la baisse du cout Phi par cran,
      pente = (Phi(courant) - Phi(voisin)) / nombre de crans ;
  on suit le mouvement de plus grande pente s'il est > 0, sinon on s'arrete
  (minimum local au sens du voisinage de profondeur p). Le cout Phi est la
  fonction calibree (masse penalisee) : depuis un depart non admissible, la
  descente commence donc par reparer. p = 1, 2 ou 3.

GENETIQUE : celui de l'etude benchmarks (reglages valides le 28/10/2026 :
  population 50, croisement uniforme 0,9, mutation 1/n par gene dont 70 %
  a +-1 cran, tournoi a 3, elitisme 2, 200 generations au plus, arret apres
  30 sans amelioration), avec une seule difference : la population initiale
  est le DESIGN DE DEPART + 49 individus tires au hasard (au lieu de « la
  plus lourde partout »).

Dans les deux cas le resultat est le meilleur design ADMISSIBLE vu (archive
de l'evaluateur), jamais le meilleur cout.
"""
from __future__ import annotations

import math
import os
import random

from algos import REGLAGES_GENETIQUE

# budgets reduits pour les essais seulement (variables d'environnement)
ITERATIONS_MAX = int(os.environ.get("FINAL_ITER_MAX", 1000))
GENERATIONS_MAX = int(os.environ.get("FINAL_GEN_MAX", REGLAGES_GENETIQUE["generations"]))


def descente_gradient(ev, depart: tuple[int, ...], profondeur: int) -> dict:
    cas = ev.cas
    n_s = cas.n_sections
    courant = list(depart)
    ev.phase = "départ"
    etat = ev.evaluer(courant)
    historique = [{"iteration": 0, "design": list(courant), "cout_kg": etat["cout_kg"],
                   "masse_kg": etat["masse_kg"], "ok": etat["ok"], "mouvement": None,
                   "n_gsa": ev.n_gsa}]
    for it in range(1, ITERATIONS_MAX + 1):
        ev.phase = f"itération {it}"
        meilleur = None
        for k in range(cas.n_familles):
            for sens in (-1, 1):
                for pas in range(1, profondeur + 1):
                    j = courant[k] + sens * pas
                    if not 0 <= j < n_s:
                        break
                    voisin = list(courant)
                    voisin[k] = j
                    r = ev.evaluer(voisin)
                    if not math.isfinite(r["cout_kg"]):
                        continue
                    pente = ((etat["cout_kg"] - r["cout_kg"]) / pas
                             if math.isfinite(etat["cout_kg"]) else -r["cout_kg"])
                    if meilleur is None or pente > meilleur[0]:
                        meilleur = (pente, voisin, r, (k, sens * pas))
        # depuis un cout infini (audit du 10/11/2026) : toutes les pentes valent
        # -Phi(voisin) < 0 et la descente s'arretait au depart au lieu de
        # reparer ; on suit alors le voisin fini le moins cher. Sans effet sur
        # les campagnes faites, toutes parties d'un cout fini.
        if meilleur is None or (math.isfinite(etat["cout_kg"]) and meilleur[0] <= 1e-9):
            break
        _p, courant, etat, (k, d) = meilleur
        historique.append({"iteration": it, "design": list(courant),
                           "cout_kg": etat["cout_kg"], "masse_kg": etat["masse_kg"],
                           "ok": etat["ok"], "mouvement": [list(cas.familles)[k], d],
                           "pente": meilleur[0], "n_gsa": ev.n_gsa})
    ev.phase = "résultat"
    final = ev.evaluer(courant)
    return {"final": final, "meilleur_admissible": ev.meilleur_admissible,
            "iterations": len(historique) - 1, "historique": historique}


def genetique(ev, graine: int, depart: tuple[int, ...], reglages: dict | None = None) -> dict:
    reg = {**REGLAGES_GENETIQUE, "generations": GENERATIONS_MAX, **(reglages or {})}
    cas = ev.cas
    rng = random.Random(graine)
    n_g, n_s = cas.n_familles, cas.n_sections
    p_mut = 1.0 / n_g

    def aleatoire() -> list[int]:
        return [rng.randrange(n_s) for _ in range(n_g)]

    def tournoi(evalues):
        return min(rng.sample(evalues, reg["tournoi"]), key=lambda t: t[0])[1]

    def croiser(a, b):
        if rng.random() > reg["croisement"]:
            return list(a)
        return [x if rng.random() < 0.5 else y for x, y in zip(a, b)]

    def muter(ind):
        out = list(ind)
        for k in range(n_g):
            if rng.random() >= p_mut:
                continue
            if rng.random() < reg["part_fluage"]:
                out[k] = max(0, min(n_s - 1, out[k] + rng.choice((-1, 1))))
            else:
                out[k] = rng.randrange(n_s)
        return out

    population = [list(depart)] + [aleatoire() for _ in range(reg["population"] - 1)]
    meilleur_cout, meilleur = math.inf, None
    stagnation = generations = 0
    historique = []
    for _g in range(reg["generations"]):
        generations += 1
        ev.phase = f"génération {generations}"
        evalues = sorted(((ev.evaluer(ind)["cout_kg"], ind) for ind in population),
                         key=lambda t: t[0])
        if evalues[0][0] < meilleur_cout - 1e-9:
            meilleur_cout, meilleur = evalues[0]
            stagnation = 0
        else:
            stagnation += 1
        ma = ev.meilleur_admissible
        historique.append({"generation": generations, "n_gsa": ev.n_gsa,
                           "meilleur_cout": meilleur_cout,
                           "meilleure_masse_admissible": ma["masse_kg"] if ma else None,
                           "cout_median": evalues[len(evalues) // 2][0]})
        if stagnation >= reg["stagnation"]:
            break
        nouvelle = [list(ind) for _c, ind in evalues[:reg["elites"]]]
        while len(nouvelle) < reg["population"]:
            nouvelle.append(muter(croiser(tournoi(evalues), tournoi(evalues))))
        population = nouvelle
    ev.phase = "résultat"
    final = ev.evaluer(meilleur)
    return {"final": final, "meilleur_admissible": ev.meilleur_admissible,
            "generations": generations, "historique": historique}
