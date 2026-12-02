# -*- coding: utf-8 -*-
"""
Poutre bi-encastree de 5 m a 10 sous-sections SYMETRIQUES (5 familles).

Meme geometrie que `GSA_model/Poutre_ENCASTR.gwb` (poutre de 5 m encastree aux
deux bouts, charge uniforme vers le bas, S235), mais decoupee en 10 elements de
0,5 m au lieu de 20 de 0,25 m, et avec la symetrie imposee. Charge : 15 kN/m
par defaut (3 x les 5 kN/m de Poutre_ENCASTR, cf. CHARGE) :

    element   1    2    3    4    5  |  6    7    8    9    10
    famille  F1   F2   F3   F4   F5  | F5   F4   F3   F2   F1
             ^ encastrement      centre (x = 2,5 m)     encastrement ^

Une famille = UNE propriete de section GSA portee par ses deux elements
symetriques : changer la section de F2 change donc les elements 2 et 9 a la
fois, la symetrie est garantie par construction (pas par une contrainte).

Criteres (combinaison unique C1 = A1, charge CHARGE non ponderee, pour l'ELU ET l'ELS) :
  - ELU : von Mises max GSA <= fy = 235 MPa sur les 10 elements (pas de
    stabilite : flambement / deversement ecartes pour cette etude) ;
  - ELS : |Uz| au noeud central (noeud 6, x = 2,5 m) <= L/300 = 16,67 mm.

Espace de recherche : chaque famille prend une section du catalogue IPE du
projet (`catalogues/IPE.csv` : IPE, IPEA, IPEAA, IPEO...) de masse <= IPE200,
soit 24 sections, de IPE200 (indice 0, ORIGINE) a IPEAA80 (indice 23). Une
configuration = un 5-uplet d'indices (i1, ..., i5), F1 -> F5.

    venv\\Scripts\\python.exe "Etude poutre 10 sections\\modele.py"

(variable d'environnement CHARGE_KN_M pour une autre charge, ex. 5)
cree `resultats_q<charge>kN/poutre_10_sections_q<charge>kN.gwb` (origine, IPE200
partout, analyse).
"""
from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge import dotnet_runtime  # noqa: E402

dotnet_runtime.ensure()
import GsaAPI  # noqa: E402
from System.Collections.Generic import Dictionary  # noqa: E402
from System.Collections.ObjectModel import ReadOnlyDictionary  # noqa: E402

# ------------------------------------------------------------------ donnees
PORTEE = 5.0                      # m
N_ELEMENTS = 10
LONGUEUR_ELEMENT = PORTEE / N_ELEMENTS
N_FAMILLES = N_ELEMENTS // 2      # 5
# N/m, vers le bas. 5 kN/m = Poutre_ENCASTR (1er passage, resultats_q5kN/) :
# quasi tout l'espace passe. 15 kN/m (x3) : IPE200 uniforme a ~70 % de fy
# (l'origine reste admissible), mais seules les ~5 sections uniformes les plus
# lourdes passent encore -> frontiere admissible / non admissible bien visible.
CHARGE = float(os.environ.get("CHARGE_KN_M", "15")) * 1e3   # defaut 15 kN/m
# tous les resultats d'une charge dans leur propre dossier (cache, modele,
# projections, animations, optimum) : changer CHARGE ne melange jamais rien
RESULTATS = ICI / f"resultats_q{CHARGE / 1e3:g}kN"
NUANCE = "S235"
FY = 235.0                        # MPa
FLECHE_LIM_MM = PORTEE * 1e3 / 300          # 16,67 mm
NOEUD_CENTRE = N_ELEMENTS // 2 + 1          # noeud 6, x = 2,5 m
SECTION_ORIGINE = "IPE200"

FICHIER_MODELE = RESULTATS / f"poutre_10_sections_q{CHARGE / 1e3:g}kN.gwb"
CATALOGUE = ROOT / "catalogues" / "IPE.csv"


def famille_de(element: int) -> int:
    """Element 1..10 -> famille 1..5 (1 = extremites, 5 = centre)."""
    return min(element, N_ELEMENTS + 1 - element)


def elements_de(famille: int) -> tuple[int, int]:
    return famille, N_ELEMENTS + 1 - famille


def _charger_sections() -> list[dict]:
    """Sections candidates, de la plus LOURDE (IPE200, indice 0 = origine) a
    la plus LEGERE (IPEAA80, indice 23). Ordre stable sur la masse puis le nom."""
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        lignes = list(csv.DictReader(f))
    lignes.sort(key=lambda r: (-float(r["masse_kg_m"]), r["nom"]))
    origine = next(r for r in lignes if r["nom"] == SECTION_ORIGINE)
    m0 = float(origine["masse_kg_m"])
    garde = [r for r in lignes if float(r["masse_kg_m"]) <= m0]
    # IPE200 en tete meme si une autre section avait exactement la meme masse
    garde.sort(key=lambda r: (r["nom"] != SECTION_ORIGINE, -float(r["masse_kg_m"]), r["nom"]))
    return [{"indice": i, "nom": r["nom"], "profil_gsa": r["profil_gsa"],
             "masse_kg_m": float(r["masse_kg_m"]), "h_m": float(r["h_m"]),
             "b_m": float(r["b_m"]), "tw_m": float(r["tw_m"]), "tf_m": float(r["tf_m"]),
             "aire_m2": float(r["aire_m2"]), "Iyy_m4": float(r["Iyy_m4"]),
             "Wel_y_m3": float(r["Wel_y_m3"])}
            for i, r in enumerate(garde)]


SECTIONS = _charger_sections()
N_SECTIONS = len(SECTIONS)
ORIGINE = (0,) * N_FAMILLES


def noms(config) -> str:
    """(0, 3, 3, 5, 7) -> 'IPE200 / IPEA180 / ...' (F1 -> F5)."""
    return " / ".join(SECTIONS[i]["nom"] for i in config)


def masse_kg(config) -> float:
    """Masse d'acier de la poutre (kg) : 2 elements de 0,5 m par famille,
    masse lineique du CATALOGUE (la meme que les axes des graphiques)."""
    return sum(2 * LONGUEUR_ELEMENT * SECTIONS[i]["masse_kg_m"] for i in config)


# ------------------------------------------------------ construction GsaAPI
def _noeud(x: float, encastre: bool = False) -> GsaAPI.Node:
    n = GsaAPI.Node()
    p = n.Position
    p.X, p.Y, p.Z = x, 0.0, 0.0
    n.Position = p
    if encastre:
        r = n.Restraint
        r.X = r.Y = r.Z = r.XX = r.YY = r.ZZ = True
        n.Restraint = r
    return n


def construire(config=ORIGINE) -> GsaAPI.Model:
    """Modele complet (non analyse) : 11 noeuds, 10 membres/elements, une
    section GSA par famille (id = numero de famille), charge CHARGE, tache
    statique, combinaison C1 = A1."""
    # ordre (code beton, code acier) impose — cf. Etude poutre console
    model = GsaAPI.Model("EC2 (FR)", "EN 1993-1-1:2005")
    mat = model.AddSteelMaterial(model.CreateSteelMaterial(NUANCE))

    for fam in range(1, N_FAMILLES + 1):
        s = GsaAPI.Section()
        s.Name = f"F{fam}"
        s.Profile = SECTIONS[config[fam - 1]]["profil_gsa"]
        s.MaterialType = GsaAPI.MaterialType.STEEL
        s.MaterialGradeProperty = mat
        sid = model.AddSection(s)
        assert sid == fam, (sid, fam)

    for i in range(N_ELEMENTS + 1):
        model.AddNode(_noeud(i * LONGUEUR_ELEMENT, encastre=i in (0, N_ELEMENTS)))
    for e in range(1, N_ELEMENTS + 1):
        m = GsaAPI.Member()
        m.Type = GsaAPI.MemberType.BEAM
        m.Type1D = GsaAPI.ElementType.BEAM
        m.Topology = f"{e} {e + 1}"
        m.Property = famille_de(e)
        m.Group = famille_de(e)
        m.Name = f"E{e} F{famille_de(e)}"
        model.AddMember(m)
    model.CreateElementsFromMembers()
    nb = len(list(model.Elements().Keys))
    if nb != N_ELEMENTS:
        raise RuntimeError(f"{nb} elements generes au lieu de {N_ELEMENTS}")

    lc = GsaAPI.LoadCase()
    lc.Name, lc.CaseType = f"Charge {CHARGE / 1e3:g} kN/m", GsaAPI.LoadCaseType.Dead
    d = Dictionary[int, GsaAPI.LoadCase]()
    d[1] = lc
    model.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](d))

    b = GsaAPI.BeamLoad()
    b.Case = 1
    b.EntityType = GsaAPI.EntityType.Member
    b.EntityList = f"1 to {N_ELEMENTS}"
    b.Type = GsaAPI.BeamLoadType.UNIFORM
    b.Direction = GsaAPI.Direction.Z
    b.AxisProperty = 0
    b.IsProjected = False
    b.SetValue(0, -CHARGE)
    b.Name = f"q = {CHARGE / 1e3:g} kN/m"
    model.AddBeamLoad(b)

    tid = model.AddAnalysisTask(
        GsaAPI.AnalysisTaskFactory.CreateStaticAnalysisTask("Statique lineaire"))
    model.AddAnalysisCaseToTask(tid, lc.Name, "L1")
    model.AddCombinationCase(f"ELU = ELS : {CHARGE / 1e3:g} kN/m", "A1")
    return model


def poser(model: GsaAPI.Model, config) -> None:
    """Met chaque famille sur la section de `config` (sans analyser)."""
    secs = model.Sections()
    for fam in range(1, N_FAMILLES + 1):
        profil = SECTIONS[config[fam - 1]]["profil_gsa"]
        s = secs[fam]
        if s.Profile != profil:
            s.Profile = profil
            model.SetSection(fam, s)


def analyser(model: GsaAPI.Model) -> None:
    for t in model.AnalysisTasks().Keys:
        if not model.Analyse(t):
            raise RuntimeError(f"Echec de l'analyse (tache {t})")


def main() -> None:
    print(f"{N_SECTIONS} sections par famille, de {SECTIONS[0]['nom']} "
          f"({SECTIONS[0]['masse_kg_m']} kg/m) a {SECTIONS[-1]['nom']} "
          f"({SECTIONS[-1]['masse_kg_m']} kg/m)")
    for s in SECTIONS:
        print(f"  [{s['indice']:2d}] {s['nom']:<10} {s['masse_kg_m']:5.1f} kg/m")
    model = construire(ORIGINE)
    try:
        analyser(model)
        RESULTATS.mkdir(exist_ok=True)
        model.SaveAs(str(FICHIER_MODELE))
    finally:
        model.Close()
    print(f"modele : {FICHIER_MODELE}")


if __name__ == "__main__":
    main()
