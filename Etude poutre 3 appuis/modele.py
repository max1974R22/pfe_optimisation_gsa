# -*- coding: utf-8 -*-
"""
Poutre continue sur 3 appuis : une travee principale CHARGEE et une travee
d'ancrage NON chargee — l'exemple « evident » de non-convexite / non-connexite
du domaine admissible (cf. README.md).

    q = 30 kN/m (ELU = ELS)
    ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
    A══════════════════════════B═══════C
    △            8 m           △  2 m  △
           famille F1              F2
      (section GSA 1)        (section GSA 2)

Maillage : elements de 0,5 m — 16 sur la travee principale (elements 1..16),
4 sur la travee d'ancrage (17..20), 21 noeuds (A = 1, B = 17, C = 21).

Ce que le MODELE porte lui-meme (meme convention que l'appv2, donc il s'ouvre
tel quel dans l'appli) :
  - criteres ELS par NOMS DE NOEUDS (commun/els_noeuds.py) :
      ELS_glob_1 = noeuds interieurs de la travee principale, |Uz| <= L1/200 = 40 mm
      ELS_glob_2 = noeuds interieurs de la travee d'ancrage, |Uz| <= L2/200 = 10 mm
    (les appuis ne bougent pas : deplacement absolu = fleche de la travee) ;
  - criteres de stabilite GLOBALE par NOMS D'ELEMENTS (commun/stabilite_globale.py) :
      instab_bar_1 = les 16 elements de la travee principale (chaine de 8 m)
      instab_bar_2 = les 4 elements de la travee d'ancrage (chaine de 2 m)
    -> le deversement est verifie sur la PORTEE REELLE, avec le diagramme de
       moment de toute la travee (C1/C2 de l'Annexe MCR), pas element par
       element de 0,5 m ;
  - combinaisons nommees « ELU » et « ELS » (config/dimensionnement.json),
    toutes deux = le cas unique de 30 kN/m (demande : meme charge ELU/ELS).

Appuis « en fourche » : translations Y, Z et rotation de torsion XX bloquees
aux trois appuis (+ X en A), rotations de flexion libres — hypothese standard
du moment critique de deversement (k = kw = 1). Aucun maintien lateral en
travee. Pas de poids propre (seule la charge de 30 kN/m).

    python "Etude poutre 3 appuis\\modele.py"     -> resultats/poutre_3_appuis.gwb
"""
from __future__ import annotations

import csv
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
L1, L2 = 8.0, 2.0                  # m : travee principale, travee d'ancrage
LONGUEUR_ELEMENT = 0.5             # m
N1 = round(L1 / LONGUEUR_ELEMENT)  # 16 elements
N2 = round(L2 / LONGUEUR_ELEMENT)  # 4 elements
N_ELEMENTS = N1 + N2               # 20
CHARGE = 30e3                      # N/m, vers le bas, travee principale seule
NUANCE = "S235"
DENOMINATEUR_ELS = 200             # fleche <= L / 200, par travee
LIMITES_ELS_MM = {"ELS_glob_1": L1 * 1e3 / DENOMINATEUR_ELS,     # 40 mm
                  "ELS_glob_2": L2 * 1e3 / DENOMINATEUR_ELS}     # 10 mm
NOEUD_B = N1 + 1                   # 17
RESULTATS = ICI / "resultats"
FICHIER_MODELE = RESULTATS / "poutre_3_appuis.gwb"
CATALOGUE = ROOT / "catalogues" / "IPE.csv"
SECTION_ORIGINE = "IPE400"         # section posee dans le .gwb enregistre

# serie IPE PURE (IPE80 ... IPE600) : rangee par masse = rangee par raideur,
# pas d'artefact de catalogue (IPEA/IPEAA/IPEO ecartees, cf. README)
MOTIF_SERIE = re.compile(r"^IPE\d+$")


def charger_sections(serie_pure: bool = True) -> list[dict]:
    """Sections du catalogue IPE du projet, de la plus LEGERE (indice 0) a la
    plus LOURDE. `serie_pure` : IPE seuls (18 sections) ; sinon tout le
    fichier (IPE, IPEA, IPEAA, IPEO : 68 sections)."""
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        lignes = [r for r in csv.DictReader(f)
                  if not serie_pure or MOTIF_SERIE.match(r["nom"])]
    lignes.sort(key=lambda r: (float(r["masse_kg_m"]), r["nom"]))
    return [{"indice": i, "nom": r["nom"], "profil_gsa": r["profil_gsa"],
             "masse_kg_m": float(r["masse_kg_m"]), "Iyy_m4": float(r["Iyy_m4"])}
            for i, r in enumerate(lignes)]


def profil_de(nom: str) -> str:
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        return next(r["profil_gsa"] for r in csv.DictReader(f) if r["nom"] == nom)


# ------------------------------------------------------ construction GsaAPI
def _noeud(x: float, nom: str = "", fixe_x: bool = False,
           appui: bool = False) -> GsaAPI.Node:
    n = GsaAPI.Node()
    p = n.Position
    p.X, p.Y, p.Z = x, 0.0, 0.0
    n.Position = p
    if appui:
        r = n.Restraint
        r.X = fixe_x
        r.Y = r.Z = True
        r.XX = True                    # fourche : torsion bloquee a l'appui
        n.Restraint = r
    if nom:
        n.Name = nom
    return n


def construire(profil_f1: str, profil_f2: str) -> GsaAPI.Model:
    """Modele complet (non analyse)."""
    # ordre (code beton, code acier) impose — cf. Etude poutre console
    model = GsaAPI.Model("EC2 (FR)", "EN 1993-1-1:2005")
    mat = model.AddSteelMaterial(model.CreateSteelMaterial(NUANCE))

    for fam, profil in ((1, profil_f1), (2, profil_f2)):
        s = GsaAPI.Section()
        s.Name = f"F{fam} - " + ("travee principale 8 m" if fam == 1
                                  else "travee d'ancrage 2 m")
        s.Profile = profil
        s.MaterialType = GsaAPI.MaterialType.STEEL
        s.MaterialGradeProperty = mat
        sid = model.AddSection(s)
        assert sid == fam, (sid, fam)

    for i in range(N_ELEMENTS + 1):
        nid = i + 1
        x = i * LONGUEUR_ELEMENT
        if nid == 1:
            n = _noeud(x, appui=True, fixe_x=True)            # A
        elif nid in (NOEUD_B, N_ELEMENTS + 1):
            n = _noeud(x, appui=True)                         # B, C
        elif nid < NOEUD_B:
            n = _noeud(x, nom="ELS_glob_1")
        else:
            n = _noeud(x, nom="ELS_glob_2")
        model.AddNode(n)

    for e in range(1, N_ELEMENTS + 1):
        el = GsaAPI.Element()
        el.Type = GsaAPI.ElementType.BEAM
        topo = List[int]()
        topo.Add(e)
        topo.Add(e + 1)
        el.Topology = ReadOnlyCollection[int](topo)
        fam = 1 if e <= N1 else 2
        el.Property = fam
        el.Group = fam
        el.Name = f"instab_bar_{fam}"
        model.AddElement(el)

    lc = GsaAPI.LoadCase()
    lc.Name, lc.CaseType = "q = 30 kN/m travee principale", GsaAPI.LoadCaseType.Dead
    d = Dictionary[int, GsaAPI.LoadCase]()
    d[1] = lc
    model.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](d))

    b = GsaAPI.BeamLoad()
    b.Case = 1
    b.EntityType = GsaAPI.EntityType.Element
    b.EntityList = f"1 to {N1}"
    b.Type = GsaAPI.BeamLoadType.UNIFORM
    b.Direction = GsaAPI.Direction.Z
    b.AxisProperty = 0
    b.IsProjected = False
    b.SetValue(0, -CHARGE)
    b.Name = "q = 30 kN/m"
    model.AddBeamLoad(b)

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
    model = construire(p, p)
    try:
        analyser(model)
        RESULTATS.mkdir(exist_ok=True)
        model.SaveAs(str(FICHIER_MODELE))
    finally:
        model.Close()
    print(f"modele : {FICHIER_MODELE}")


if __name__ == "__main__":
    main()
