# -*- coding: utf-8 -*-
"""Fonction cout « lissee » d'une configuration, PURE (aucun GSA/Excel ici —
cf. `extraction.py` pour construire ses arguments depuis un modele reel).

    cout = masse_reelle * (1 + a*K)^b * (1 + a_ELS*K_ELS)^b_ELS

    K     = Σ_{permutations ELU, positions, elements} coef_ELU * max(0, taux_ELU - 1)^exposant_ELU
          + Σ_{permutations ELU, elements}             coef_stab * max(0, taux_stab - 1)^exposant_stab
          + Σ_{criteres instab_bar_X}                  coef_stab_glob * max(0, taux_stab_glob - 1)^exposant_stab_glob
    K_ELS = Σ_{criteres ELS_glob_X / ELS_drift_X}      coef_ELS * max(0, taux_ELS - 1)^exposant_ELS

Si TOUS les elements respectent TOUS les criteres (tous les taux <= 1), K = 0,
K_ELS = 0 et le cout retombe exactement sur `masse_reelle` — aucune penalite.
Des que des elements depassent, le(s) facteur(s) concerne(s) augmentent :
d'autant plus que le depassement est grand (exposant) et que le poids qu'on
lui donne est grand (coefficient).

K_ELS EST UN FACTEUR SEPARE DE K, PAS FONDU DEDANS (choix delibere, cf. la
discussion qui a precede ce module) : l'ELU et la stabilite sont des modes de
RUINE (K, une seule puissance b — un element limite sur les deux a la fois
coute plus cher que la somme des deux pris isolement, terme croise du
developpement de (1+aK)^b) ; l'ELS est une exigence de SERVICE (confort,
dommage aux elements non structuraux), pas un risque de ruine — la melanger
dans le meme K ferait dire a la formule qu'un depassement de confort aggrave
le risque de ruine, ce qui n'est pas le message physique voulu. Un facteur
multiplicatif separe garde les deux signaux independants : `K_ELS` peut etre
juge et calibre sans se soucier de l'ELU/la stabilite, et reciproquement.

12 PARAMETRES :

    a, b              enveloppe multiplicative de K (ELU + stabilite par
                      barre + stabilite globale) ;
    coef_ELU,
    exposant_ELU      poids et exposant du terme ELU (contrainte de section,
                      commun/criteres.py::taux_par_permutation, critere
                      « combine » — cf. extraction.py) ;
    coef_stab,
    exposant_stab     poids et exposant du terme stabilite EC3 §6.3 PAR BARRE
                      (commun/stabilite_ec3, taux_stabilite) ;
    coef_stab_glob,
    exposant_stab_glob
                      poids et exposant du terme stabilite EC3 §6.3 GLOBALE :
                      un taux par critere `instab_bar_X` (chaine d'elements
                      qui forment UN membre physique, verifiee sur sa
                      longueur totale — cf. commun/stabilite_globale.py).
                      Ajoute le 12/10/2026 : jusque-la la stabilite globale
                      gatait seulement le verdict `ok` de l'appli, sans
                      entrer dans le cout. C'est un mode de RUINE, il va donc
                      dans K, pas dans K_ELS ;
    a_ELS, b_ELS      enveloppe multiplicative separee de K_ELS ;
    coef_ELS,
    exposant_ELS      poids et exposant du terme ELS — UN SEUL couple pour
                      ELS_glob_X et ELS_drift_X confondus : les deux sont deja
                      normalises en taux = deplacement/limite avant d'arriver
                      ici (cf. extraction.py::taux_els_x), donc directement
                      comparables sans pondération séparée.

Les coefficients (`coef_ELU`, `coef_stab`, `coef_stab_glob`, `coef_ELS`) sont exprimes en
kg-equivalent (comme `masse_reelle`, puisqu'ils entrent dans K/K_ELS, eux-
memes mis a l'echelle par `masse_reelle` via `a`/`a_ELS` : ce n'est pas leur
UNITE qui compte, seul le produit a*coef_x importe en pratique) — les valeurs
par defaut n'ont pas ete calibrees sur un modele reel, ce sont des points de
depart pour `test_10_story_frame.py`, pas une recommandation.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class ParametresCout:
    """Les 12 parametres de la fonction cout (cf. docstring du module)."""
    a: float = 1.0
    b: float = 2.0
    coef_elu: float = 1.0
    exposant_elu: float = 1.0
    coef_stab: float = 1.0
    exposant_stab: float = 1.0
    a_els: float = 1.0
    b_els: float = 2.0
    coef_els: float = 1.0
    exposant_els: float = 1.0
    coef_stab_glob: float = 1.0
    exposant_stab_glob: float = 1.0


def penalite(taux: float, coef: float, exposant: float) -> float:
    """coef * max(0, taux - 1)^exposant — 0.0 si `taux` respecte le critere
    (taux <= 1) ou est indisponible (None, cf. `extraction.py`)."""
    if taux is None:
        return 0.0
    d = taux - 1.0
    return coef * d ** exposant if d > 0.0 else 0.0


def k_total(taux_elu: Iterable[float], taux_stab: Iterable[float],
           params: ParametresCout, taux_stab_glob: Iterable[float] = ()) -> float:
    """K = somme des penalites ELU (une par triplet permutation/position/
    element) + somme des penalites stabilite par barre (une par couple
    permutation/element — la position n'est pas un axe independant pour la
    stabilite, cf. `extraction.py::taux_stabilite_par_permutation`) + somme
    des penalites stabilite GLOBALE (une par critere instab_bar_X, la pire
    case de la chaine)."""
    k = sum(penalite(t, params.coef_elu, params.exposant_elu) for t in taux_elu)
    k += sum(penalite(t, params.coef_stab, params.exposant_stab) for t in taux_stab)
    k += sum(penalite(t, params.coef_stab_glob, params.exposant_stab_glob)
             for t in taux_stab_glob)
    return k


def k_els_total(taux_els: Iterable[float], params: ParametresCout) -> float:
    """K_ELS = somme des penalites ELS (une par critere ELS_glob_X/
    ELS_drift_X exploitable — pas de permutation/position/element ici,
    `commun/els_noeuds.py::evaluer` a deja retenu la pire permutation par
    critere)."""
    return sum(penalite(t, params.coef_els, params.exposant_els) for t in taux_els)


def cout_configuration(masse_reelle_kg: float, taux_elu: Iterable[float],
                       taux_stab: Iterable[float], taux_els: Iterable[float] = (),
                       params: ParametresCout = ParametresCout(),
                       taux_stab_glob: Iterable[float] = ()) -> dict:
    """cout = masse_reelle * (1 + a*K)^b * (1 + a_ELS*K_ELS)^b_ELS.

    `taux_els` facultatif (defaut : aucun critere) — un modele sans nœud
    ELS_glob_X/ELS_drift_X en x n'a pas de facteur ELS a appliquer, le second
    facteur retombe alors a 1 (K_ELS = 0), meme parti pris que pour K.

    `taux_stab_glob` facultatif (defaut : aucun critere instab_bar_X), en
    DERNIER pour ne pas decaler les appels positionnels existants (qui passent
    `params` en 5e argument). Comme les autres taux, il doit arriver deja
    normalise par le seuil de SON critere (`taux / coefficient_effectif`) : la
    penalite demarre a 1.

    Renvoie {"cout_kg", "masse_reelle_kg", "K", "K_ELS", "params", ...}
    plutot que le seul cout : ce sont ces valeurs qu'on veut lire en premier
    pour juger si un jeu de parametres est raisonnable sur un modele donne
    (cf. `test_10_story_frame.py`)."""
    taux_elu = list(taux_elu)
    taux_stab = list(taux_stab)
    taux_els = list(taux_els)
    taux_stab_glob = list(taux_stab_glob)
    k = k_total(taux_elu, taux_stab, params, taux_stab_glob)
    k_els = k_els_total(taux_els, params)
    cout = (masse_reelle_kg * (1.0 + params.a * k) ** params.b
           * (1.0 + params.a_els * k_els) ** params.b_els)
    return {
        "cout_kg": cout,
        "masse_reelle_kg": masse_reelle_kg,
        "K": k,
        "K_ELS": k_els,
        "n_triplets_elu": len(taux_elu),
        "n_couples_stab": len(taux_stab),
        "n_criteres_stab_glob": len(taux_stab_glob),
        "n_criteres_els": len(taux_els),
        "n_elu_en_depassement": sum(1 for t in taux_elu if t is not None and t > 1.0),
        "n_stab_en_depassement": sum(1 for t in taux_stab if t is not None and t > 1.0),
        "n_stab_glob_en_depassement": sum(1 for t in taux_stab_glob
                                          if t is not None and t > 1.0),
        "n_els_en_depassement": sum(1 for t in taux_els if t is not None and t > 1.0),
        "params": params,
    }
