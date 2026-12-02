# -*- coding: utf-8 -*-
"""
Construit GSA_model/FINAL_Pratt.gwb et GSA_model/FINAL_Vierendeel.gwb : les
deux poutres de 48 m (8 panneaux de 6 m, h = 6 m, encastrees aux 4 coins,
noeuds 1, 9, 18, 19) avec les CINQ MEMES cas de charge, aux memes valeurs.

  A1 Litt              20 kN/m sur la membrure superieure (cas d'origine)
  A2 Ponctuelle        P vers le bas, noeud sup. x = 24 m
  A3 Demi-travee       q sur la membrure sup., x de 0 a 24 m
  A4 Suspendues        P vers le bas aux noeuds inf. x = 12 et 36 m
  A5 Oblique           V vers le bas + H = V/2 vers +x, noeud sup. x = 12 m

Les valeurs de A2..A5 sont RELUES dans Vierendeel_48m_encastre_5cas.gwb (ou
elles ont ete calibrees, cf. Etude Vierendeel surrogate/variantes.py) : les
deux modeles recoivent exactement les memes charges. Pas de poids propre.
C1..C5 = A1..A5 (coefficient 1,0) ; ELU = ELS = « C1 to C5 ».

Les modeles d'origine (Pratt_30_bar_truss.gwb, Vierendeel_48m_encastre.gwb)
ne sont pas modifies : on part d'une copie (GsaModel), sections, noeuds,
appuis, elements et noeud ELS_glob_1 (noeud 5, mi-portee inf.) inchanges.

    python creer_FINAL_pratt_vierendeel.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge import dotnet_runtime  # noqa: E402
from commun.gsa_bridge.bridge import GsaModel  # noqa: E402

dotnet_runtime.ensure()
import GsaAPI  # noqa: E402
from System.Collections.Generic import Dictionary  # noqa: E402
from System.Collections.ObjectModel import ReadOnlyDictionary  # noqa: E402

GSA = ROOT / "GSA_model"
SOURCES = {"FINAL_Pratt": GSA / "Pratt_30_bar_truss.gwb",
           "FINAL_Vierendeel": GSA / "Vierendeel_48m_encastre.gwb"}
REFERENCE_5CAS = GSA / "Vierendeel_48m_encastre_5cas.gwb"
CAS = {2: "Ponctuelle mi-portee", 3: "Demi-travee", 4: "Suspendues", 5: "Oblique quart"}
NOMS_COMB = {1: "Litt", 2: "Ponctuelle", 3: "Demi-travee", 4: "Suspendues", 5: "Oblique"}
HAUT, BAS = 6.0, 0.0


def valeurs_reference() -> dict:
    """Les charges des cas 2..5 telles qu'elles sont dans le modele 5 cas."""
    m = GsaModel(REFERENCE_5CAS)
    try:
        api = m.model
        v = {}
        for nl in api.NodeLoads(GsaAPI.NodeLoadType.NODE_LOAD):
            v.setdefault(nl.Case, []).append((str(nl.Direction), float(nl.Value)))
        for bl in api.BeamLoads():
            if bl.Case == 3:
                v[3] = [("Z", float(bl.Value(0)))]
        return {"P_mi": -dict(v[2])["Z"], "q_demi": -dict(v[3])["Z"],
                "P_susp": -dict(v[4])["Z"], "V_obl": -dict(v[5])["Z"],
                "H_obl": dict(v[5])["X"]}
    finally:
        m.close()


def _noeud(noeuds: list[dict], x: float, z: float) -> int:
    n = [r["node"] for r in noeuds if abs(r["x"] - x) < 1e-6 and abs(r["z"] - z) < 1e-6]
    if len(n) != 1:
        raise RuntimeError(f"noeud ({x}, {z}) : {n}")
    return n[0]


def construire(nom: str, source: Path, val: dict) -> None:
    m = GsaModel(source)
    try:
        api = m.model
        for t in api.AnalysisTasks().Keys:       # sinon .gwb illisible (cf. Vierendeel)
            api.DeleteResults(t)
        if list(api.LoadCases().Keys) != [1]:
            raise RuntimeError(f"{source.name} : cas existants {list(api.LoadCases().Keys)}")
        noeuds = m.nodes()
        n_mi = _noeud(noeuds, 24.0, HAUT)
        n_quart = _noeud(noeuds, 12.0, HAUT)
        n_susp = [_noeud(noeuds, 12.0, BAS), _noeud(noeuds, 36.0, BAS)]
        pos = {r["node"]: (r["x"], r["z"]) for r in noeuds}
        sup_gauche = [e["element"] for e in m.elements()
                      if all(abs(pos[n][1] - HAUT) < 1e-6 for n in e["topologie"][:2])
                      and max(pos[n][0] for n in e["topologie"][:2]) <= 24.0 + 1e-6]
        if len(sup_gauche) != 4:
            raise RuntimeError(f"membrure sup. gauche : {sup_gauche}")

        cas = Dictionary[int, GsaAPI.LoadCase]()
        existants = api.LoadCases()
        cas[1] = existants[1]
        for k, nom_cas in CAS.items():
            lc = GsaAPI.LoadCase()
            lc.Name = nom_cas
            lc.CaseType = GsaAPI.LoadCaseType.Live
            cas[k] = lc
        api.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](cas))

        def ponctuelle(c, noeuds_, direction, valeur, libelle):
            nl = GsaAPI.NodeLoad()
            nl.Case = c
            nl.Nodes = " ".join(map(str, noeuds_))
            nl.Direction = direction
            nl.Value = valeur
            nl.Name = libelle
            api.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)

        Z, X = GsaAPI.Direction.Z, GsaAPI.Direction.X
        ponctuelle(2, [n_mi], Z, -val["P_mi"], "P mi-portee")
        b = GsaAPI.BeamLoad()
        b.Case = 3
        b.EntityType = GsaAPI.EntityType.Element
        b.EntityList = " ".join(map(str, sup_gauche))
        b.Type = GsaAPI.BeamLoadType.UNIFORM
        b.Direction = Z
        b.AxisProperty = 0
        b.IsProjected = False
        b.SetValue(0, -val["q_demi"])
        b.Name = "q demi-travee"
        api.AddBeamLoad(b)
        ponctuelle(4, n_susp, Z, -val["P_susp"], "P suspendues")
        ponctuelle(5, [n_quart], Z, -val["V_obl"], "V oblique")
        ponctuelle(5, [n_quart], X, val["H_obl"], "H oblique")

        taches = list(api.AnalysisTasks().Keys)
        if len(taches) != 1:
            raise RuntimeError(f"taches d'analyse : {taches}")
        for k, nom_cas in CAS.items():
            api.AddAnalysisCaseToTask(taches[0], nom_cas, f"L{k}")
        # C1 existe deja sous le nom « ELU » (= A1) : la table est REECRITE en
        # entier (CombinationCase est en lecture seule), pour qu'« ELU » et
        # « ELS » designent l'enveloppe des cinq cas
        combis = api.CombinationCases()
        if list(combis.Keys) != [1] or combis[1].Definition.strip() != "A1":
            raise RuntimeError(f"combinaisons existantes inattendues : {list(combis.Keys)}")
        defs = ([(NOMS_COMB[k], f"A{k}") for k in sorted(NOMS_COMB)]
                + [("ELU", "C1 to C5"), ("ELS", "C1 to C5")])
        d = Dictionary[int, GsaAPI.CombinationCase]()
        for i, (n, df) in enumerate(defs, 1):
            d[i] = GsaAPI.CombinationCase(n, df)
        api.SetCombinationCases(ReadOnlyDictionary[int, GsaAPI.CombinationCase](d))
        cible = GSA / f"{nom}.gwb"
        m.save_to(cible)
        print(f"ecrit : {cible}")
    finally:
        m.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    val = valeurs_reference()
    print("charges relues (N, N/m) : " + ", ".join(f"{k} {v:.3f}" for k, v in val.items()))
    for nom, source in SOURCES.items():
        construire(nom, source, val)


if __name__ == "__main__":
    main()
