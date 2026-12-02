# -*- coding: utf-8 -*-
"""
Definition pure (sans GSA) du portique 3 travees x 24 etages, 168 barres :
geometrie, charges de reference, et les deux decoupages en familles.

Source de la geometrie et des charges : Baradaran & Madhkhan (2019), Period.
Polytech. Civ. Eng. 63(1), fig. 8 (le portique de Davison & Adams, 1974) :
3 travees de 20, 12 et 28 ft (6,09 / 3,65 / 8,53 m), 24 etages de 12 ft
(3,65 m), 6 kN/m sur les poutres, 25 kN par niveau. Les valeurs en pieds sont
converties exactement.

DECOUPAGES
  20 familles : celui des publications, 16 groupes de poteaux (8 tranches de 3
                etages x files de rive / files interieures) et 4 groupes de
                poutres (une par travee sur les etages 1-23, plus la toiture).
                Le nombre de groupes est verifie (20 = 16 + 4) ; leur contenu
                exact vient d'une figure non lisible dans nos sources : c'est
                le decoupage usuel, a ne pas citer comme publie a l'identique.
  60 familles : 48 groupes de poteaux (12 tranches de 2 etages x 4 files) et
                12 groupes de poutres (4 bandes de 6 etages x 3 travees).
"""
from __future__ import annotations

FT = 0.3048
TRAVEES = (20 * FT, 12 * FT, 28 * FT)
N_TRAVEES = len(TRAVEES)
N_FILES = N_TRAVEES + 1
X_FILES = (0.0, TRAVEES[0], TRAVEES[0] + TRAVEES[1], sum(TRAVEES))
HAUTEUR = 12 * FT
N_ETAGES = 24
Z = tuple(i * HAUTEUR for i in range(N_ETAGES + 1))
Q_POUTRE = 6e3                             # N/m
H_NIVEAU = 25e3                            # N
DECOUPAGES = (20, 60)
CAS = {1: "Litt", 2: "Damier", 3: "Vent triangulaire", 4: "Vent seul", 5: "Ponctuelles"}
TRANCHE_20, TRANCHE_60, BANDE_60 = 3, 2, 6
QUARTS = {"q1": 0.25, "mi": 0.5, "q3": 0.75}


def _plage(debut: int, pas: int) -> str:
    return f"{debut}-{min(debut + pas - 1, N_ETAGES)}"


def familles(decoupage: int) -> dict[int, str]:
    out = {}
    if decoupage == 20:
        n = N_ETAGES // TRANCHE_20
        for t in range(n):
            out[1 + t] = f"Poteaux rive {_plage(1 + t * TRANCHE_20, TRANCHE_20)}"
            out[1 + n + t] = f"Poteaux interieurs {_plage(1 + t * TRANCHE_20, TRANCHE_20)}"
        for b in range(N_TRAVEES):
            out[17 + b] = f"Poutres travee {b + 1} (1-23)"
        out[20] = "Poutres toiture"
        return dict(sorted(out.items()))
    if decoupage == 60:
        n = N_ETAGES // TRANCHE_60
        for t in range(n):
            for j in range(N_FILES):
                out[1 + t * N_FILES + j] = f"Poteaux file {j + 1} {_plage(1 + t * TRANCHE_60, TRANCHE_60)}"
        nb = N_ETAGES // BANDE_60
        for t in range(nb):
            for b in range(N_TRAVEES):
                out[1 + n * N_FILES + t * N_TRAVEES + b] = (
                    f"Poutres travee {b + 1} {_plage(1 + t * BANDE_60, BANDE_60)}")
        return dict(sorted(out.items()))
    raise KeyError(decoupage)


def famille_poteau(decoupage: int, etage: int, file_: int) -> int:
    if decoupage == 20:
        t = (etage - 1) // TRANCHE_20
        return 1 + t + (0 if file_ in (0, N_FILES - 1) else N_ETAGES // TRANCHE_20)
    t = (etage - 1) // TRANCHE_60
    return 1 + t * N_FILES + file_


def famille_poutre(decoupage: int, etage: int, travee: int) -> int:
    if decoupage == 20:
        return 20 if etage == N_ETAGES else 17 + travee
    t = (etage - 1) // BANDE_60
    return 1 + (N_ETAGES // TRANCHE_60) * N_FILES + t * N_TRAVEES + travee


def numerotation() -> dict:
    """Noeuds et elements, numerotes dans l'ordre de creation. Poteaux de bas
    en haut, poutres de gauche a droite, coupees en 4 (noeuds L/4, L/2, 3L/4)."""
    noeuds: dict = {}
    k = 0
    for j in range(N_FILES):
        k += 1
        noeuds[("pied", j)] = k
    for i in range(1, N_ETAGES + 1):
        for j in range(N_FILES):
            k += 1
            noeuds[(i, "c", j)] = k
        for b in range(N_TRAVEES):
            for c in QUARTS:
                k += 1
                noeuds[(i, c, b)] = k
    elements: dict = {}
    e = 0
    for i in range(1, N_ETAGES + 1):
        for j in range(N_FILES):
            bas = noeuds[("pied", j)] if i == 1 else noeuds[(i - 1, "c", j)]
            e += 1
            elements[e] = ("poteau", i, j, bas, noeuds[(i, "c", j)])
        for b in range(N_TRAVEES):
            chaine = [noeuds[(i, "c", b)], noeuds[(i, "q1", b)], noeuds[(i, "mi", b)],
                      noeuds[(i, "q3", b)], noeuds[(i, "c", b + 1)]]
            for a, z in zip(chaine, chaine[1:]):
                e += 1
                elements[e] = ("poutre", i, b, a, z)
    return {"noeuds": noeuds, "elements": elements}


def position(cle) -> tuple[float, float]:
    if cle[0] == "pied":
        return X_FILES[cle[1]], 0.0
    i, c, idx = cle
    if c == "c":
        return X_FILES[idx], Z[i]
    return X_FILES[idx] + QUARTS[c] * TRAVEES[idx], Z[i]


def noms_els(num: dict) -> dict[int, str]:
    """Un noeud ne porte qu'un nom. Drift : travee 1, L/4 aux etages impairs,
    3L/4 aux pairs. Fleche 3 points : travees 1 et 3 seulement, car les noeuds
    de poteau de la travee centrale sont deja pris par ses voisines ; elle est
    verifiee quand meme par l'evaluateur. Tete : L/4 de la travee 1 en toiture."""
    n = num["noeuds"]
    noms: dict[int, str] = {}
    k = 0
    for i in range(1, N_ETAGES + 1):
        for b, (g, d) in ((0, (0, 1)), (2, (2, 3))):
            k += 1
            for nid in (n[(i, "c", g)], n[(i, "mi", b)], n[(i, "c", d)]):
                noms[nid] = f"ELS_3pts_{k}"
        cote = "q1" if i % 2 else "q3"
        bas = n[("pied", 0)] if i == 1 else n[(i - 1, cote, 0)]
        noms[n[(i, cote, 0)]] = noms[bas] = f"ELS_drift_{i}"
    noms[n[(N_ETAGES, "q1", 0)]] = "ELS_glob_1"
    return noms


def charges(echelles: dict[int, float]) -> dict[int, dict]:
    """Par cas : 'q' {(etage, travee): N/m}, 'H' {etage: N} au noeud de la file
    1 suivant +x, 'P' {(etage, travee): N} a mi-portee vers le bas."""
    toutes = [(i, b) for i in range(1, N_ETAGES + 1) for b in range(N_TRAVEES)]
    h_litt = {i: H_NIVEAU for i in range(1, N_ETAGES + 1)}
    v_base = sum(h_litt.values())
    h_tri = {i: v_base * Z[i] / sum(Z[1:]) for i in h_litt}
    q_litt = {c: Q_POUTRE for c in toutes}
    brut = {
        1: {"q": q_litt, "H": h_litt, "P": {}},
        2: {"q": {(i, b): Q_POUTRE for i, b in toutes if (i + b) % 2 == 1}, "H": {}, "P": {}},
        3: {"q": q_litt, "H": h_tri, "P": {}},
        4: {"q": {}, "H": h_litt, "P": {}},
        5: {"q": {}, "H": {}, "P": {(i, b): Q_POUTRE * TRAVEES[b] / 2 for i, b in toutes}},
    }
    return {c: {t: {k: v * echelles[c] for k, v in d.items()} for t, d in brut[c].items()}
            for c in brut}


def limites_els_mm() -> dict[str, float]:
    return {"drift": round(1000 * HAUTEUR / 300, 2),
            "tete": round(1000 * Z[-1] / 500, 2),
            **{f"fleche_travee_{b + 1}": round(1000 * t / 250, 2) for b, t in enumerate(TRAVEES)}}
