# -*- coding: utf-8 -*-
"""
Les deux algorithmes compares, sur l'evaluateur commun (`evaluation.py`).

DESCENTE « le plus sollicite d'abord » (appv2/server.py::_algo_plus_sollicite,
portee comme dans l'etude Pratt) :
  - depart : la section la plus lourde du catalogue partout (admissible dans
    les trois cas) ; candidats d'une famille = sections d'aire plus petite,
    de la plus lourde a la plus legere ;
  - a chaque tour, la famille ACTIVE dont le pire taux NON GLOBAL (ELU ou
    stabilite par element ; jamais l'ELS ni les membres continus) est le plus
    grand descend d'UNE section ; essai admissible -> garde, sinon retour ;
    une famille sort apres 10 echecs consecutifs ou catalogue epuise.

GENETIQUE, reglages valides le 28/10/2026 d'apres la litterature :
  population 50 ; croisement uniforme avec probabilite 0,9 ; mutation de
  probabilite 1 / (nombre de familles) PAR GENE (70 % : +-1 cran, 30 % :
  tirage complet) ; selection par tournoi a 3 ; elitisme 2 ; arret apres 200
  generations ou 30 generations sans amelioration du meilleur cout. Un gene
  = l'indice de la section dans le catalogue trie par masse. Population
  initiale = la plus lourde partout + 49 individus tires au hasard. Fitness =
  la fonction cout calibree ; le RESULTAT est le meilleur design ADMISSIBLE
  vu (archive de l'evaluateur), pas le meilleur cout.
"""
from __future__ import annotations

import math
import random

from evaluation import Evaluateur

PROFONDEUR = 10
REGLAGES_GENETIQUE = {"population": 50, "generations": 200, "stagnation": 30,
                      "croisement": 0.9, "elites": 2, "tournoi": 3,
                      "part_fluage": 0.7}


def descente(ev: Evaluateur) -> dict:
    cas = ev.cas
    familles = list(cas.familles)
    courant = [cas.n_sections - 1] * cas.n_familles
    ev.phase = "départ"
    etat = ev.evaluer(courant)
    if not etat["ok"]:
        raise RuntimeError(f"depart non admissible : {cas.noms(courant)}")
    candidats = {f: cas.candidats(courant[k]) for k, f in enumerate(familles)}
    index = {f: 0 for f in familles}
    ko = {f: 0 for f in familles}
    epuisees: set[int] = set()
    n_essais = 0
    while True:
        actives = [f for f in familles if f not in epuisees and index[f] < len(candidats[f])]
        if not actives:
            break
        ev.phase = "classement"
        etat = ev.evaluer(courant)
        f = max(actives, key=lambda g: etat["par_famille"][g])
        k = familles.index(f)
        essai = list(courant)
        essai[k] = candidats[f][index[f]]
        index[f] += 1
        n_essais += 1
        ev.phase = f"essai {n_essais} (F{f})"
        r = ev.evaluer(essai)
        if r["ok"]:
            courant, ko[f] = essai, 0
            continue
        ko[f] += 1
        if ko[f] >= PROFONDEUR or index[f] >= len(candidats[f]):
            epuisees.add(f)
    final = ev.evaluer(courant)
    return {"final": final, "meilleur_admissible": ev.meilleur_admissible,
            "n_essais": n_essais}


def genetique(ev: Evaluateur, graine: int, reglages: dict | None = None) -> dict:
    reg = {**REGLAGES_GENETIQUE, **(reglages or {})}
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

    population = [[n_s - 1] * n_g] + [aleatoire() for _ in range(reg["population"] - 1)]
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
                           "meilleure_masse_admissible": ma["masse_kg"] if ma else None})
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
