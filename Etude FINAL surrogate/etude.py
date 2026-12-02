# -*- coding: utf-8 -*-
"""
Definitions communes de l'etude des reseaux de neurones sur les trois modeles
FINAL (portique 10 etages, poutres de 48 m Pratt et Vierendeel) : modeles,
plans d'echantillonnage, entrees et sorties des reseaux, lecture des journaux.
AUCUN acces a GSA ici : les processus d'entrainement ne chargent ni .NET ni
GsaAPI, tout ce qu'il faut sur les modeles est dans donnees/<modele>/meta.json
(ecrit une fois par `lancer.py meta`).

ENTREES : (log A, log Iy, log Iz) de la section de chaque famille (3 x G),
comme l'etude Pratt d'octobre (l'indice de catalogue donnait une erreur 6 fois
plus grande).

SORTIES : log des taux de chaque famille et critere (ELU, stabilite, membre)
et des criteres ELS. Taux bornes a [1e-3, 20] avant le log : un taux infini
(section de classe 4 refusee) ou tres grand devient 20, un taux nul (barre
toujours tendue) 1e-3. Le seuil d'admissibilite vaut 0 en log. La masse n'est
pas apprise : elle est exacte.
"""
from __future__ import annotations

import json
import math
import os
import re
import zlib
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
RES = Path(os.environ.get("FS_RESULTATS", ICI / "resultats"))
# FS_TEST=1 : budgets reduits pour verifier la chaine (avec FS_RESULTATS)
TEST = os.environ.get("FS_TEST") == "1"

MODELES = ("final10", "pratt", "vierendeel")
METHODES_GSA = ("aleatoire", "lhs", "lhs_cd", "sobol", "halton", "local")
METHODES = METHODES_GSA + ("journaux",)
EMBOITEES = ("aleatoire", "sobol", "halton", "local")    # les N premiers points suffisent
TAILLES = (32, 64) if TEST else (256, 512, 1024, 2048)
REPLICATS = 1 if TEST else 3
N_TEST_UNIFORME = 64 if TEST else 2000
N_TEST_JOURNAUX = 64 if TEST else 2000
GRAINES_JOURNAUX_TEST = 20                 # graines genetiques >= 20 : jeu de test
PLANCHER, PLAFOND = 1e-3, 20.0
PART_LOCAL = 0.10                          # demi-largeur de la boite locale / catalogue

JOURNAUX = {
    "final10": [ROOT / "Etude FINAL 10 etages" / "resultats" / d for d in ("pezeshk", "uniforme")],
    "pratt": [ROOT / "Etude FINAL treillis" / "resultats" / "pratt"],
    "vierendeel": [ROOT / "Etude FINAL treillis" / "resultats" / "vierendeel"],
}
DEPARTS = {
    "final10": ROOT / "Etude FINAL 10 etages" / "resultats" / "depart_uniforme.json",
    "pratt": ROOT / "Etude FINAL treillis" / "resultats" / "pratt" / "depart_uniforme.json",
    "vierendeel": ROOT / "Etude FINAL treillis" / "resultats" / "vierendeel" / "depart_uniforme.json",
}


def dossier_modele(modele: str) -> Path:
    return RES / "donnees" / modele


def charger_meta(modele: str) -> dict:
    return json.loads((dossier_modele(modele) / "meta.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ entrees, masse
class Grandeurs:
    """Tableaux par section du catalogue et longueurs par famille."""

    def __init__(self, meta: dict):
        cat = meta["catalogue"]
        self.log_a = np.log([s["aire_m2"] for s in cat])
        self.log_iy = np.log([s["Iyy_m4"] for s in cat])
        self.log_iz = np.log([s["Izz_m4"] for s in cat])
        self.mu = np.array([s["masse_kg_m"] for s in cat])
        self.longueurs = np.array(meta["longueurs_m"])

    def entrees(self, designs: np.ndarray) -> np.ndarray:
        return np.concatenate([self.log_a[designs], self.log_iy[designs],
                               self.log_iz[designs]], axis=1)

    def masses(self, designs: np.ndarray) -> np.ndarray:
        return (self.mu[designs] * self.longueurs).sum(axis=1)


# ------------------------------------------------------------------ plans
def graine(modele: str, methode: str, rep: int) -> int:
    return zlib.crc32(f"{modele}|{methode}|{rep}".encode()) & 0x7fffffff


def _unites(methode: str, n: int, d: int, g: int) -> np.ndarray:
    from scipy.stats import qmc
    if methode == "aleatoire":
        return np.random.default_rng(g).random((n, d))
    if methode == "lhs":
        return qmc.LatinHypercube(d=d, seed=g).random(n)
    if methode == "lhs_cd":
        return qmc.LatinHypercube(d=d, optimization="random-cd", seed=g).random(n)
    if methode in ("sobol", "local"):
        return qmc.Sobol(d=d, scramble=True, seed=g).random_base2(int(math.ceil(math.log2(n))))[:n]
    if methode == "halton":
        return qmc.Halton(d=d, scramble=True, seed=g).random(n)
    raise KeyError(methode)


def plans(modele: str, methode: str, rep: int, meta: dict) -> dict[int, np.ndarray]:
    """{N: designs (indices de catalogue)}, un plan par taille. Les methodes
    emboitees reutilisent les N premiers points du plus grand plan ; un LHS
    tronque n'etant plus un LHS, il est tire a part pour chaque taille."""
    d, ns = len(meta["familles"]), len(meta["catalogue"])
    g = graine(modele, methode, rep)

    def indices(u: np.ndarray) -> np.ndarray:
        if methode != "local":
            return np.minimum((u * ns).astype(int), ns - 1)
        k = max(1, round(PART_LOCAL * ns))
        dep = np.array(meta["depart"])
        bas, haut = np.maximum(dep - k, 0), np.minimum(dep + k, ns - 1)
        return bas + np.minimum((u * (haut - bas + 1)).astype(int), haut - bas)

    if methode in EMBOITEES:
        u = _unites(methode, max(TAILLES), d, g)
        return {n: indices(u[:n]) for n in TAILLES}
    return {n: indices(_unites(methode, n, d, g + n)) for n in TAILLES}


def plan_test(modele: str, meta: dict) -> np.ndarray:
    d, ns = len(meta["familles"]), len(meta["catalogue"])
    u = np.random.default_rng(graine(modele, "test", 999)).random((N_TEST_UNIFORME, d))
    return np.minimum((u * ns).astype(int), ns - 1)


# ------------------------------------------------------------------ journaux
def sorties_ligne(ligne: dict, meta: dict) -> np.ndarray:
    """Log des taux bornes d'une ligne de journal, dans l'ordre de meta."""
    fam, els = ligne.get("familles") or {}, ligne.get("els_max") or {}
    v = [(fam.get(str(s["famille"]), {}).get(s["critere"]) if s["genre"] == "famille"
          else els.get(s["critere"])) for s in meta["sorties"]]
    t = np.array([math.inf if x is None else float(x) for x in v])
    return np.log(np.clip(t, PLANCHER, PLAFOND))


def lire_journal(chemin: Path, meta: dict, sans_echecs: bool = False):
    """{design: (sorties, ok, masse, taux_max)} d'un fichier evaluations.jsonl.
    `sans_echecs` : ignore les lignes d'analyses GSA en echec."""
    out = {}
    with open(chemin, encoding="utf-8") as f:
        for l in f:
            r = json.loads(l)
            if sans_echecs and "echec" in (r.get("par_cas") or {}):
                continue
            out[tuple(r["design"])] = (sorties_ligne(r, meta), bool(r["ok"]), float(r["masse_kg"]),
                                       float(r["taux_max"]))
    return out


def assembler(lignes: dict, designs: np.ndarray) -> dict:
    """Tableaux (designs, Y, ok, masse) dans l'ordre du plan."""
    t = [lignes[tuple(int(i) for i in d)] for d in designs]
    return {"designs": designs, "y": np.stack([x[0] for x in t]),
            "ok": np.array([x[1] for x in t]), "masse": np.array([x[2] for x in t])}


def donnees_gsa(modele: str, methode: str, rep: int, meta: dict) -> tuple[dict, dict]:
    """({N: tableaux}, bilan) d'un plan evalue dans GSA."""
    dossier = dossier_modele(modele) / f"{methode}_r{rep}"
    lignes = lire_journal(dossier / "evaluations.jsonl", meta)
    bilan = json.loads((dossier / "bilan.json").read_text(encoding="utf-8"))
    with np.load(dossier / "plan.npz") as z:
        return {int(k[1:]): assembler(lignes, z[k]) for k in z.files}, bilan


def construire_pool(modele: str, meta: dict) -> None:
    """Les designs visites par les genetiques de la campagne, une fois chacun :
    graines >= 20 -> jeu de test « zone utile » (taux max entre 0,5 et 2),
    graines < 20 -> reserve d'apprentissage (methode « journaux »), privee des
    designs du jeu de test."""
    tous = {}
    for racine in JOURNAUX[modele]:
        for f in sorted(racine.glob("genetique_g*/evaluations.jsonl")):
            g = int(re.search(r"genetique_g(\d+)", str(f)).group(1))
            for d, v in lire_journal(f, meta, sans_echecs=True).items():
                if d not in tous or g >= GRAINES_JOURNAUX_TEST:
                    tous[d] = (v, g)
    test = [d for d, (v, g) in tous.items() if g >= GRAINES_JOURNAUX_TEST and 0.5 <= v[3] <= 2.0]
    rng = np.random.default_rng(graine(modele, "pool", 0))
    choix = rng.permutation(len(test))[:N_TEST_JOURNAUX]
    d_test = {test[i] for i in choix}
    d_train = [d for d, (_v, g) in tous.items() if g < GRAINES_JOURNAUX_TEST and d not in d_test]

    def tableau(ds):
        return {"designs": np.array(ds, dtype=int), "y": np.stack([tous[d][0][0] for d in ds]),
                "ok": np.array([tous[d][0][1] for d in ds]),
                "masse": np.array([tous[d][0][2] for d in ds])}

    a, b = tableau(sorted(d_test)), tableau(d_train)
    np.savez(dossier_modele(modele) / "pool_journaux.npz",
             **{f"test_{k}": v for k, v in a.items()}, **{f"train_{k}": v for k, v in b.items()})


def charger_pool(modele: str) -> tuple[dict, dict]:
    with np.load(dossier_modele(modele) / "pool_journaux.npz") as z:
        return ({k: z[f"test_{k}"] for k in ("designs", "y", "ok", "masse")},
                {k: z[f"train_{k}"] for k in ("designs", "y", "ok", "masse")})


def donnees_journaux(modele: str, rep: int) -> dict[int, dict]:
    """{N: tableaux} tires dans la reserve d'apprentissage."""
    _t, train = charger_pool(modele)
    ordre = np.random.default_rng(graine(modele, "journaux", rep)).permutation(len(train["y"]))
    return {n: {k: v[ordre[:n]] for k, v in train.items()} for n in TAILLES}
