# -*- coding: utf-8 -*-
"""
Construit les deux modeles GSA du treillis 10 barres de la litterature
(Venkayya 1971 ; Schmit & Farshi 1974 ; Rajeev & Krishnamoorthy 1992 pour la
version discrete), dans GSA_model/ :

  Treillis_10_barres_litterature.gwb   aluminium, aires seules (barres BAR a
                                       section pleine circulaire d'aire A) —
                                       le probleme publie, pour valider les
                                       algorithmes contre 5 490,74 lb ;
  Treillis_10_barres_EC3.gwb           acier S355, tubes CHS du catalogue,
                                       memes geometrie et charges — verifie a
                                       l'EC3 (section + flambement).

Geometrie et numerotation standard (unites du benchmark : in, kips) :

      5 ─────(1)───── 3 ─────(2)───── 1        z = 360 in (9,144 m)
      ▲ ╲            ╱│╲            ╱ │
      │  (7)      (8) │ (9)     (10)  │
      │    ╲      ╱  (5)  ╲    ╱     (6)
      ▲     ╲  ╱      │     ╲╱        │
      6 ─────(3)───── 4 ─────(4)───── 2        z = 0
      0             360 in          720 in
                      ↓ 100 kips      ↓ 100 kips   (noeuds 4 et 2)

  barres : 1 (5-3), 2 (3-1), 3 (6-4), 4 (4-2), 5 (3-4), 6 (1-2),
           7 (5-4), 8 (6-3), 9 (3-2), 10 (4-1) ; appuis articules en 5 et 6.

Chaque barre a SA section GSA (section k = barre k) : 10 variables
independantes, comme dans la litterature. Un seul cas de charge (« Litt »,
444,82 kN aux noeuds 2 et 4, pas de poids propre) et une seule combinaison
C1 = A1.

Le modele est plan : Y, XX, YY, ZZ bloques a tous les noeuds (des barres
articulees n'ont aucune raideur en rotation), X et Z en plus aux appuis.

    python creer_modeles.py
"""
from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge import dotnet_runtime  # noqa: E402

dotnet_runtime.ensure()
import GsaAPI  # noqa: E402
from System.Collections.Generic import Dictionary, List  # noqa: E402
from System.Collections.ObjectModel import ReadOnlyCollection, ReadOnlyDictionary  # noqa: E402

IN = 0.0254                      # m
KIP = 4448.2216152605            # N
KSI = 6.894757293168361e6        # Pa
LB_IN3 = 0.45359237 / IN ** 3    # kg/m3 par lb/in3

NOEUDS_IN = {1: (720, 360), 2: (720, 0), 3: (360, 360), 4: (360, 0),
             5: (0, 360), 6: (0, 0)}
BARRES = {1: (5, 3), 2: (3, 1), 3: (6, 4), 4: (4, 2), 5: (3, 4), 6: (1, 2),
          7: (5, 4), 8: (6, 3), 9: (3, 2), 10: (4, 1)}
APPUIS = (5, 6)
NOEUDS_CHARGES = (2, 4)
CHARGE_N = 100 * KIP

E_ALU_PA = 1e4 * KSI                    # 68,95 GPa
RHO_ALU = 0.1 * LB_IN3                  # 2 768 kg/m3

CIBLE_LITT = ROOT / "GSA_model" / "Treillis_10_barres_litterature.gwb"
CIBLE_EC3 = ROOT / "GSA_model" / "Treillis_10_barres_EC3.gwb"
CHS = ROOT / "catalogues" / "CHS.csv"


def profil_cercle_plein(aire_m2: float) -> str:
    """Section pleine circulaire d'aire donnee (seule l'aire compte pour une
    barre BAR)."""
    d_mm = 1000.0 * math.sqrt(4.0 * aire_m2 / math.pi)
    return f"STD C(mm) {d_mm:.6f}"


def _noeud(x: float, z: float, appui: bool) -> GsaAPI.Node:
    n = GsaAPI.Node()
    p = n.Position
    p.X, p.Y, p.Z = x, 0.0, z
    n.Position = p
    r = n.Restraint
    r.Y = r.XX = r.YY = r.ZZ = True
    if appui:
        r.X = r.Z = True
    n.Restraint = r
    return n


def construire(profil_initial: str, nuance: str, e_pa: float | None,
               densite: float | None) -> GsaAPI.Model:
    # ordre (code beton, code acier) : sans codes, CreateSteelMaterial echoue
    model = GsaAPI.Model("EC2 (FR)", "EN 1993-1-1:2005")
    mat = model.CreateSteelMaterial(nuance)
    if e_pa is not None:
        am = mat.AnalysisMaterial
        am.ElasticModulus = e_pa
        am.Density = densite
        mat.AnalysisMaterial = am
        mat.Name = "Aluminium (benchmark : E = 10 000 ksi, 0,1 lb/in3)"
    mat_id = model.AddSteelMaterial(mat)
    for k in BARRES:
        s = GsaAPI.Section()
        s.Name = f"Barre {k}"
        s.Profile = profil_initial
        s.MaterialType = GsaAPI.MaterialType.STEEL
        s.MaterialGradeProperty = mat_id
        if model.AddSection(s) != k:
            raise RuntimeError("numerotation des sections inattendue")
    for k, (x, z) in NOEUDS_IN.items():
        if model.AddNode(_noeud(x * IN, z * IN, k in APPUIS)) != k:
            raise RuntimeError("numerotation des noeuds inattendue")
    # elements crees DIRECTEMENT, sans membres : les diagonales de chaque
    # panneau se croisent en leur milieu SANS y etre liees, et
    # CreateElementsFromMembers les y couperait (14 elements au lieu de 10)
    for k, (a, b) in BARRES.items():
        e = GsaAPI.Element()
        e.Type = GsaAPI.ElementType.BAR
        noeuds = List[int]()
        noeuds.Add(a)
        noeuds.Add(b)
        e.Topology = ReadOnlyCollection[int](noeuds)
        e.Property = k
        e.Group = 1
        e.Name = f"Barre {k}"
        if model.AddElement(e) != k:
            raise RuntimeError("numerotation des elements inattendue")
    el = model.Elements()
    trouve = {int(k): (el[k].Property, el[k].TypeAsString()) for k in el.Keys}
    if trouve != {k: (k, "BAR") for k in BARRES}:
        raise RuntimeError(f"elements generes != barres : {trouve}")

    lc = GsaAPI.LoadCase()
    lc.Name = "Litt"
    lc.CaseType = GsaAPI.LoadCaseType.Dead
    d = Dictionary[int, GsaAPI.LoadCase]()
    d[1] = lc
    model.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](d))
    nl = GsaAPI.NodeLoad()
    nl.Case = 1
    nl.Nodes = " ".join(map(str, NOEUDS_CHARGES))
    nl.Direction = GsaAPI.Direction.Z
    nl.Value = -CHARGE_N
    nl.Name = "100 kips"
    model.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)

    tid = model.AddAnalysisTask(
        GsaAPI.AnalysisTaskFactory.CreateStaticAnalysisTask("Statique lineaire"))
    model.AddAnalysisCaseToTask(tid, "Litt", "L1")
    model.AddCombinationCase("ELU", "A1")
    return model


def _plus_lourd_chs() -> str:
    with open(CHS, encoding="utf-8-sig") as f:
        lignes = list(csv.DictReader(f))
    return max(lignes, key=lambda r: float(r["masse_kg_m"]))["profil_gsa"]


def main() -> None:
    for cible, model in (
            (CIBLE_LITT, construire(profil_cercle_plein(33.5 * IN ** 2), "S235",
                                    E_ALU_PA, RHO_ALU)),
            (CIBLE_EC3, construire(_plus_lourd_chs(), "S355", None, None))):
        model.SaveAs(str(cible))
        if not cible.exists():
            raise RuntimeError(f"echec de l'enregistrement : {cible}")
        model.Close()
        print(f"ecrit : {cible}")


if __name__ == "__main__":
    main()
