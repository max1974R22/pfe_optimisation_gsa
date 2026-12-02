# -*- coding: utf-8 -*-
"""
Tipi a 3 barres, tout articule — le cas « deux zones » (cf. README.md).

                    P = 400 kN (ELU = ELS)
                        |
                        v
                        D (0 ; 1 m)
                      / | \\
            F2 1,41 m /  |  \\ F2 1,41 m
                    /    |F1  \\
                  / 45°  |1 m  45° \\
                 A       B       C
                 △       △       △        A (-1 ; 0)  B (0 ; 0)  C (1 ; 0)

  F1 = montant B-D (section GSA 1), F2 = les deux diagonales A-D et C-D
  (section GSA 2, la meme pour les deux). Elements BAR (articules aux deux
  bouts), appuis articules, modele plan XZ : Y bloque partout (maintien hors
  plan au sommet), rotations bloquees aux noeuds (sans raideur : barres).

DEUX fichiers, parce que la famille F1 a une option « montant ABSENT » :
  resultats/tipi_3_barres.gwb      elements 1 = montant, 2 = diag. A-D, 3 = diag. C-D
  resultats/tipi_sans_montant.gwb  elements 1 = diag. A-D, 2 = diag. C-D (pas de noeud B)

Pourquoi l'option « absent » (Sved & Ginos 1968, treillis a 3 barres) : dans
une barre articulee, la contrainte vaut E x la deformation imposee par le
sommet, sigma_montant = P / (A_montant + A_diag/sqrt(2)) = 2 sigma_diag, et
NE TEND PAS VERS 0 quand A_montant -> 0. Un petit montant casse (contrainte
double, flambement) la ou « pas de montant du tout » passe : deux zones.

    python "Etude tipi 3 barres\\modele.py"     -> les deux .gwb
"""
from __future__ import annotations

import csv
import math
import re
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge import dotnet_runtime  # noqa: E402

dotnet_runtime.ensure()
import GsaAPI  # noqa: E402
from System.Collections.Generic import Dictionary, List  # noqa: E402
from System.Collections.ObjectModel import (ReadOnlyCollection,  # noqa: E402
                                            ReadOnlyDictionary)

# ------------------------------------------------------------------ donnees
H_MONTANT = 1.0                       # m
DEMI_BASE = 1.0                       # m : diagonales a 45°
L_DIAG = math.hypot(DEMI_BASE, H_MONTANT)
CHARGE = 400e3                        # N, verticale vers le bas au sommet
NUANCE = "S235"
RESULTATS = ICI / "resultats"
FICHIER_3_BARRES = RESULTATS / "tipi_3_barres.gwb"
FICHIER_SANS_MONTANT = RESULTATS / "tipi_sans_montant.gwb"
CATALOGUE = ROOT / "catalogues" / "IPE.csv"
SECTION_ORIGINE = "IPE200"            # section posee dans les .gwb enregistres

# noeuds (x, z) — B n'existe que dans le modele a 3 barres
NOEUDS = {"A": (-DEMI_BASE, 0.0), "B": (0.0, 0.0), "C": (DEMI_BASE, 0.0),
          "D": (0.0, H_MONTANT)}
ABSENT = "absent"                     # nom de l'option « pas de montant »

MOTIF_SERIE = re.compile(r"^IPE\d+$")  # serie IPE PURE : masse, aire, iz croissent ensemble


def _classe4_compression(r: dict) -> bool:
    """Ame en compression pure de classe 4 (EC3 Tableau 5.2, c/t > 42 eps) :
    l'appli refuse ces sections (taux infini), on les retire du catalogue —
    meme regle que les etudes Pratt et treillis (classes 4 exclues)."""
    eps = math.sqrt(235.0 / 235.0)
    h, tf, tw, rr = (float(r[k]) for k in ("h_m", "tf_m", "tw_m", "r_m"))
    return (h - 2 * tf - 2 * rr) / tw > 42 * eps


def charger_sections() -> list[dict]:
    """Serie IPE pure de la plus LEGERE (indice 0) a la plus LOURDE, sans les
    classes 4 en compression pure."""
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        lignes = [r for r in csv.DictReader(f)
                  if MOTIF_SERIE.match(r["nom"]) and not _classe4_compression(r)]
    lignes.sort(key=lambda r: (float(r["masse_kg_m"]), r["nom"]))
    return [{"indice": i, "nom": r["nom"], "profil_gsa": r["profil_gsa"],
             "masse_kg_m": float(r["masse_kg_m"]), "aire_m2": float(r["aire_m2"]),
             "iz_m": float(r["iz_m"])}
            for i, r in enumerate(lignes)]


def profil_de(nom: str) -> str:
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        return next(r["profil_gsa"] for r in csv.DictReader(f) if r["nom"] == nom)


# ------------------------------------------------------ construction GsaAPI
def _noeud(x: float, z: float, appui: bool) -> GsaAPI.Node:
    n = GsaAPI.Node()
    p = n.Position
    p.X, p.Y, p.Z = x, 0.0, z
    n.Position = p
    r = n.Restraint
    r.Y = r.XX = r.YY = r.ZZ = True     # plan XZ ; rotations sans raideur (barres)
    if appui:
        r.X = r.Z = True                # articulation
    n.Restraint = r
    return n


def construire(profil_montant: str | None, profil_diag: str) -> GsaAPI.Model:
    """Modele complet (non analyse). `profil_montant` None = sans montant."""
    avec = profil_montant is not None
    # ordre (code beton, code acier) impose — cf. Etude poutre console
    model = GsaAPI.Model("EC2 (FR)", "EN 1993-1-1:2005")
    mat = model.AddSteelMaterial(model.CreateSteelMaterial(NUANCE))
    for fam, nom, profil in ((1, "F1 - montant 1 m", profil_montant or profil_diag),
                             (2, "F2 - diagonales 1,41 m", profil_diag)):
        s = GsaAPI.Section()
        s.Name = nom + ("" if avec or fam == 2 else " (inutilisee : montant absent)")
        s.Profile = profil
        s.MaterialType = GsaAPI.MaterialType.STEEL
        s.MaterialGradeProperty = mat
        if model.AddSection(s) != fam:
            raise RuntimeError("numerotation des sections inattendue")

    ids = {}
    for nom, (x, z) in NOEUDS.items():
        if nom == "B" and not avec:
            continue
        n = _noeud(x, z, appui=(nom != "D"))
        n.Name = nom
        ids[nom] = model.AddNode(n)

    barres = ([("montant", "B", "D", 1)] if avec else []) + \
        [("diagonale A-D", "A", "D", 2), ("diagonale C-D", "C", "D", 2)]
    for k, (nom, a, b, fam) in enumerate(barres, start=1):
        e = GsaAPI.Element()
        e.Type = GsaAPI.ElementType.BAR
        topo = List[int]()
        topo.Add(ids[a])
        topo.Add(ids[b])
        e.Topology = ReadOnlyCollection[int](topo)
        e.Property = fam
        e.Group = fam
        e.Name = nom
        if model.AddElement(e) != k:
            raise RuntimeError("numerotation des elements inattendue")

    lc = GsaAPI.LoadCase()
    lc.Name, lc.CaseType = f"P = {CHARGE / 1e3:.0f} kN au sommet", GsaAPI.LoadCaseType.Dead
    d = Dictionary[int, GsaAPI.LoadCase]()
    d[1] = lc
    model.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](d))
    nl = GsaAPI.NodeLoad()
    nl.Case = 1
    nl.Nodes = str(ids["D"])
    nl.Direction = GsaAPI.Direction.Z
    nl.Value = -CHARGE
    nl.Name = lc.Name
    model.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)

    tid = model.AddAnalysisTask(
        GsaAPI.AnalysisTaskFactory.CreateStaticAnalysisTask("Statique lineaire"))
    model.AddAnalysisCaseToTask(tid, lc.Name, "L1")
    model.AddCombinationCase("ELU", "A1")
    model.AddCombinationCase("ELS", "A1")
    return model


def analyser(model: GsaAPI.Model) -> None:
    for t in model.AnalysisTasks().Keys:
        if not model.Analyse(t):
            raise RuntimeError(f"Echec de l'analyse (tache {t})")


def main() -> None:
    p = profil_de(SECTION_ORIGINE)
    RESULTATS.mkdir(exist_ok=True)
    for fichier, profil_m in ((FICHIER_3_BARRES, p), (FICHIER_SANS_MONTANT, None)):
        model = construire(profil_m, p)
        try:
            analyser(model)
            model.SaveAs(str(fichier))
        finally:
            model.Close()
        print(f"modele : {fichier}")
    print("sections :", ", ".join(s["nom"] for s in charger_sections()))


if __name__ == "__main__":
    main()
