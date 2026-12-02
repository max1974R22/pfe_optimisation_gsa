# -*- coding: utf-8 -*-
"""
Pre-test ANALYTIQUE (sans GSA) de la variante ecartee : montant encastre en
pied (poutre), diagonales articulees (barres), charge H horizontale (+ P
vertical) au sommet. Solveur de raideur 2D exact au noeud D (u, w, rotation
du montant en tete). Serie IPE pure, flambement EC3 (courbe b, axe faible).

Resultat (13/11/2026) : aucune « bande interdite » (une colonne
admissible / refusee / admissible) sur 15 des 16 couples (P, H) testes —
1 colonne sur 18 au cas le plus charge. La contrainte du montant vaut ~3h/L
fois celle des diagonales (deformations imposees par le meme deplacement u),
et avec L = 1 m le chemin axial des diagonales reste toujours le plus raide :
le montant n'attire jamais assez de moment pour casser.

    python "Etude tipi 3 barres\\pretest_variante_encastree.py"
"""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path

import numpy as np

CATALOGUE = Path(__file__).resolve().parent.parent / "catalogues" / "IPE.csv"
FY, E = 235e6, 210e9
L, LD = 1.0, math.sqrt(2)
C45 = 1 / math.sqrt(2)


def charger():
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        r = [x for x in csv.DictReader(f) if re.match(r"^IPE\d+$", x["nom"])]
    r.sort(key=lambda x: float(x["masse_kg_m"]))
    g = lambda k: np.array([float(x[k]) for x in r])   # noqa: E731
    return g("aire_m2"), g("Iyy_m4"), g("Wpl_y_m3"), g("iz_m")


def chi(lc, i, a=0.34):
    lb = (lc / i) / 93.9
    ph = 0.5 * (1 + a * (lb - 0.2) + lb ** 2)
    return min(1.0, 1.0 / (ph + math.sqrt(ph ** 2 - lb ** 2)))


def resoudre(av, iv, ad, h, p):
    k = np.zeros((3, 3))
    k[0, 0], k[0, 2], k[2, 0], k[2, 2] = 12 * E * iv / L**3, -6 * E * iv / L**2, \
        -6 * E * iv / L**2, 4 * E * iv / L
    k[1, 1] = E * av / L
    for c in (C45, -C45):
        k[:2, :2] += E * ad / LD * np.array([[c * c, c * C45], [c * C45, C45 * C45]])
    u, w, t = np.linalg.solve(k, [h, -p, 0.0])
    nv = E * av / L * w
    mb = 6 * E * iv / L**2 * u - 2 * E * iv / L * t
    nd = [E * ad / LD * (c * u + C45 * w) for c in (C45, -C45)]
    return nv, mb, nd


def main():
    a, i, w, iz = charger()
    n = len(a)
    for p in (0.0, 200e3):
        for h in (50e3, 100e3, 200e3, 400e3, 700e3, 1000e3, 1500e3, 2500e3):
            ok = np.zeros((n, n), bool)
            for v in range(n):
                for d in range(n):
                    nv, mb, nd = resoudre(a[v], i[v], a[d], h, p)
                    tv = abs(nv) / (a[v] * FY) + abs(mb) / (w[v] * FY)
                    if nv < 0:
                        tv = max(tv, -nv / (chi(L, iz[v]) * a[v] * FY) + abs(mb) / (w[v] * FY))
                    td = max(x / (a[d] * FY) if x >= 0 else -x / (chi(LD, iz[d]) * a[d] * FY)
                             for x in nd)
                    ok[v, d] = max(tv, td) <= 1
            bandes = sum(1 for d in range(n)
                         if re.search("10+1", "".join("1" if x else "0" for x in ok[:, d])))
            print(f"P = {p / 1e3:4.0f} kN  H = {h / 1e3:5.0f} kN : {ok.sum():3d} admissibles, "
                  f"colonnes a bande interdite : {bandes}")


if __name__ == "__main__":
    main()
