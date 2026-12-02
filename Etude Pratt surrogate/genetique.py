# -*- coding: utf-8 -*-
"""
Methode 2 — ALGORITHME GENETIQUE de l'appli (`appv2/server.py::
_algo_genetique`), porte a l'identique sur l'evaluateur de l'etude, avec les
reglages par defaut de l'appli (`GENETIQUE_DEFAUTS`) :

  population 24, 60 generations au plus, arret apres 10 generations sans
  amelioration du meilleur cout, mutation 15 % par gene, croisement 90 %.

  - individu = un allele par famille : -1 = section d'ORIGINE (la plus lourde
    du catalogue, comme le depart de la descente), sinon indice dans
    `candidats` (sections plus legeres, de la plus lourde a la plus legere) ;
  - population initiale = l'origine + 23 individus tires au hasard ;
  - selection par tournoi a 3, croisement uniforme, mutation par « fluage »
    (+-1 cran, 70 %) ou tirage complet (30 %), elitisme (1 individu) ;
  - FITNESS = cout.py (parametres = 1) : un individu admissible coute sa masse.

Le resultat de l'appli est l'individu de MEILLEUR COUT (`figer_famille` sur
ses genes) ; on rapporte aussi le meilleur ADMISSIBLE vu, les deux pouvant
differer (une penalite faible pres de la frontiere peut faire gagner un
individu legerement non admissible).

Differences avec l'appli :
  - un individu deja evalue n'est pas reanalyse (memo de l'evaluateur —
    l'appli rejoue l'elite a chaque generation) : le nombre d'analyses GSA
    rapporte est celui des individus DISTINCTS (temps = borne basse) ;
  - FONCTION COUT : celle de l'etude (12 parametres = 1, stabilite TOUJOURS
    penalisee). Avec celle de l'appli (`PARAMS_COUT` par defaut, b = b_ELS =
    2, stabilite comptee seulement si ELU et ELS passent), la relecture du
    27/10/2026 l'a vu converger vers un individu NON admissible de 4 000 kg
    (montants a 15–39 en flambement, ignores car l'ELU echouait de 0,2 %),
    sans trouver mieux que le depart parmi les admissibles.

`REGLAGES_LONG` : meme algorithme avec un budget plus grand — avec les
reglages de l'appli il s'arrete sur son plafond de 60 generations sans avoir
converge (relecture du 27/10/2026).
"""
from __future__ import annotations

import math
import random

import modele as mo
from evaluation import Evaluateur

REGLAGES = {"population": 24, "generations": 60, "stagnation": 10,
            "mutation_pct": 15.0, "croisement_pct": 90.0}
REGLAGES_LONG = {**REGLAGES, "generations": 250, "stagnation": 30}


def genetique(ev: Evaluateur, graine: int, reglages: dict | None = None,
              origine: int = mo.INDICE_ORIGINE, familles: tuple[int, ...] | None = None,
              base: tuple[int, ...] | None = None) -> dict:
    """`familles` : les familles portees par l'individu (par defaut toutes) ;
    les autres gardent leur section de `base` (design complet)."""
    reg = {**REGLAGES, **(reglages or {})}
    rng = random.Random(graine)
    familles = list(familles or mo.FAMILLES)
    base = tuple(base or (origine,) * mo.N_FAMILLES)
    cand = mo.candidats(origine)
    n = len(cand)
    p_mut = reg["mutation_pct"] / 100.0
    p_crois = reg["croisement_pct"] / 100.0

    def design(ind: dict[int, int]) -> tuple[int, ...]:
        return tuple((origine if ind[f] < 0 else cand[ind[f]]) if f in ind else base[k]
                     for k, f in enumerate(mo.FAMILLES))

    def aleatoire() -> dict[int, int]:
        return {f: rng.randint(-1, n - 1) for f in familles}

    def tournoi(evalues):
        return min(rng.sample(evalues, min(3, len(evalues))), key=lambda t: t[0])[1]

    def croiser(a, b):
        if rng.random() > p_crois:
            return dict(a)
        return {f: (a[f] if rng.random() < 0.5 else b[f]) for f in a}

    def muter(ind):
        res = dict(ind)
        for f in familles:
            if rng.random() >= p_mut:
                continue
            if rng.random() < 0.7:
                res[f] = max(-1, min(n - 1, res[f] + rng.choice((-1, 1))))
            else:
                res[f] = rng.randint(-1, n - 1)
        return res

    population = [{f: -1 for f in familles}]
    while len(population) < reg["population"]:
        population.append(aleatoire())

    meilleur_cout, meilleur = math.inf, None
    meilleur_adm = None
    stagnation = generations = 0
    for _g in range(1, reg["generations"] + 1):
        generations += 1
        ev.phase = f"génération {generations}"
        evalues = []
        for ind in population:
            r = ev.evaluer(design(ind))
            evalues.append((r["cout_kg"], ind))
            if r["ok"] and (meilleur_adm is None or r["masse_kg"] < meilleur_adm["masse_kg"]):
                meilleur_adm = r
        evalues.sort(key=lambda t: t[0])
        if evalues[0][0] < meilleur_cout - 1e-9:
            meilleur_cout, meilleur = evalues[0]
            stagnation = 0
        else:
            stagnation += 1
        if stagnation >= reg["stagnation"]:
            break
        nouvelle = [evalues[0][1]]
        while len(nouvelle) < len(population):
            nouvelle.append(muter(croiser(tournoi(evalues), tournoi(evalues))))
        population = nouvelle

    ev.phase = "résultat"
    final = ev.evaluer(design(meilleur))
    return {"methode": "genetique", "graine": graine, "design": design(meilleur),
            "final": final, "meilleur_admissible": meilleur_adm,
            "generations": generations}
