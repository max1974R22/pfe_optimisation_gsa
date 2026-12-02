# -*- coding: utf-8 -*-
"""
Methode 1 — DESCENTE « le plus sollicité d'abord » de l'appli
(`appv2/server.py::_algo_plus_sollicite`), portee a l'identique sur
l'evaluateur de l'etude.

  - depart : la section la plus lourde du catalogue partout (IPE750x220,
    admissible) ; candidats d'une famille = sections d'aire plus petite, de la
    plus lourde a la plus legere (`_CtxGlobal.candidats`) ;
  - a chaque tour, sur l'etat COURANT : la famille ACTIVE dont un critere NON
    global (ELU par famille, ou stabilite par barre — membrures et montants,
    jamais l'ELS) a le plus grand taux/seuil est descendue d'UNE section ;
  - essai admissible (TOUS les criteres <= 1) -> garde ; sinon retour a la
    derniere section acceptee ; une famille sort apres `PROFONDEUR` = 10
    echecs consecutifs ou catalogue epuise ; fin quand plus aucune n'est
    active.

Pas de gradient : c'est une descente DISCRETE, un cran de catalogue a la fois
(cf. la variante gradient sur le reseau dans surrogate.py).
"""
from __future__ import annotations

import modele as mo
from evaluation import Evaluateur

PROFONDEUR = 10                     # SEUIL_KO_CONSECUTIFS de l'appli


def _criteres_famille(r: dict, f: int) -> float:
    """Ratio taux/seuil (seuils = 1) le plus eleve des criteres NON globaux de
    la famille `f` — ce que compare `_famille_la_plus_sollicitee`."""
    v = r[f"elu_F{f}"]
    if f in mo.FAMILLES_STABILITE:
        v = max(v, r[f"stab_F{f}"])
    return v


def descente(ev: Evaluateur, depart: tuple[int, ...] | None = None,
             familles: tuple[int, ...] | None = None) -> dict:
    """`familles` : les familles que la descente a le droit de modifier (par
    defaut toutes) — les autres restent a leur section de `depart`, comme
    les familles hors perimetre de l'Opt. globale."""
    cat = mo.CATALOGUE_ETUDE
    libres = tuple(familles or mo.FAMILLES)
    courant = list(depart or (mo.INDICE_ORIGINE,) * mo.N_FAMILLES)
    ev.phase = "départ"
    etat = ev.evaluer(courant)
    if not etat["ok"]:
        raise RuntimeError(f"depart non admissible : {mo.noms(courant)}")
    pos = {f: k for k, f in enumerate(mo.FAMILLES)}
    candidats = {f: mo.candidats(courant[pos[f]]) for f in libres}
    index = {f: 0 for f in libres}
    ko = {f: 0 for f in libres}
    epuisees: set[int] = set()
    essais = []
    while True:
        actives = [f for f in libres
                   if f not in epuisees and index[f] < len(candidats[f])]
        if not actives:
            break
        # classement sur l'etat courant (cache : c'est le dernier etat accepte)
        ev.phase = "classement"
        etat = ev.evaluer(courant)
        f = max(actives, key=lambda g: _criteres_famille(etat, g))
        essai = list(courant)
        essai[pos[f]] = candidats[f][index[f]]
        index[f] += 1
        ev.phase = f"essai {len(essais) + 1} (F{f})"
        r = ev.evaluer(essai)
        essais.append({"famille": f, "section": cat[essai[pos[f]]]["nom"],
                       "ok": r["ok"], "masse_kg": r["masse_kg"]})
        if r["ok"]:
            courant, ko[f] = essai, 0
            continue
        ko[f] += 1
        if ko[f] >= PROFONDEUR or index[f] >= len(candidats[f]):
            epuisees.add(f)
    final = ev.evaluer(courant)
    return {"methode": "descente", "design": tuple(courant), "final": final,
            "meilleur_admissible": final, "n_essais": len(essais), "essais": essais}
