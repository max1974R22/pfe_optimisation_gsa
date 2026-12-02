# -*- coding: utf-8 -*-
"""
Construit GSA_model/FINAL_24_story_frame_20f.gwb et _60f.gwb : le portique
3 travees x 24 etages de 168 barres (voir `portique_24.py`), avec un cas issu
de la litterature et quatre cas calibres, comme FINAL_10_story_frame.

  A1 Litt               6 kN/m sur toutes les poutres, 25 kN par niveau (+x)
  A2 Damier             charge verticale une travee sur deux, en quinconce
  A3 Vent triangulaire  verticales de A1 + meme effort tranchant a la base,
                        reparti proportionnellement a la hauteur
  A4 Vent seul          horizontales de A1
  A5 Ponctuelles        P = qL/2 a mi-portee de chaque poutre

CALIBRAGE. Comme pour le 10 etages : chaque cas A2..A5 est mis a l'echelle
pour que son pire taux (ELU §6.2 et drift h/300) egale celui de A1 sur un
design de reference. Aucun design publie n'etant lisible dans nos sources, la
reference est un design equilibre sous les cinq cas a l'echelle 1 : genetique
rapide sur 4 graines depuis la plus legere section uniforme admissible, ELU
§6.2 et drift seulement. (Un premier essai sous A1 seul donnait des poteaux de
classe 4 en compression pure, au taux infini sous les cas gravitaires.)

E = 210 GPa (EC3), la valeur du moteur de stabilite ; le 10 etages garde les
200 GPa du benchmark (audit du 10/11/2026).

    python creer_FINAL_24_story_frame.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
ETUDE = ROOT / "Etude FINAL 24 etages"
for p in (str(ETUDE), str(ICI), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import portique_24 as p24  # noqa: E402

BILAN = ICI / "FINAL_24_story_frame.json"
DOSSIER_REF = ICI / "reference_24"
REGLAGES_REF = {"population": 50, "generations": 40, "stagnation": 15}


def construire(decoupage: int, profils: dict[int, str], echelles: dict[int, float]) -> Path:
    from commun.gsa_bridge import dotnet_runtime
    dotnet_runtime.ensure()
    import GsaAPI
    from System.Collections.Generic import Dictionary, List
    from System.Collections.ObjectModel import ReadOnlyCollection, ReadOnlyDictionary

    cible = ROOT / "GSA_model" / f"FINAL_24_story_frame_{decoupage}f.gwb"
    num = p24.numerotation()
    noms = p24.noms_els(num)
    familles = p24.familles(decoupage)
    model = GsaAPI.Model("EC2 (FR)", "EN 1993-1-1:2005")
    mat = model.CreateSteelMaterial("S235")
    am = mat.AnalysisMaterial
    am.ElasticModulus = 210e9          # EC3 §3.2.6, la valeur du moteur de stabilite
    mat.AnalysisMaterial = am
    mat_id = model.AddSteelMaterial(mat)
    for f, nom in familles.items():
        s = GsaAPI.Section()
        s.Name = nom
        s.Profile = profils[f]
        s.MaterialType = GsaAPI.MaterialType.STEEL
        s.MaterialGradeProperty = mat_id
        if model.AddSection(s) != f:
            raise RuntimeError("numerotation des sections inattendue")

    inv = {v: k for k, v in num["noeuds"].items()}
    for nid in sorted(inv):
        n = GsaAPI.Node()
        q = n.Position
        q.X, q.Z = p24.position(inv[nid])
        q.Y = 0.0
        n.Position = q
        r = n.Restraint
        r.Y = r.XX = r.ZZ = True
        if inv[nid][0] == "pied":
            r.X = r.Z = r.YY = True
        n.Restraint = r
        n.Name = noms.get(nid, "")
        if model.AddNode(n) != nid:
            raise RuntimeError("numerotation des noeuds inattendue")

    poutres: dict = {}
    for eid, (genre, etage, idx, a, b) in num["elements"].items():
        e = GsaAPI.Element()
        e.Type = GsaAPI.ElementType.BEAM
        topo = List[int]()
        topo.Add(a)
        topo.Add(b)
        e.Topology = ReadOnlyCollection[int](topo)
        if genre == "poteau":
            e.Property = p24.famille_poteau(decoupage, etage, idx)
            e.Group = 1
            e.Name = ""
        else:
            e.Property = p24.famille_poutre(decoupage, etage, idx)
            e.Group = 2
            e.Name = f"instab_bar_{(etage - 1) * p24.N_TRAVEES + idx + 1}"
            poutres.setdefault((etage, idx), []).append(eid)
        if model.AddElement(e) != eid:
            raise RuntimeError("numerotation des elements inattendue")

    d = Dictionary[int, GsaAPI.LoadCase]()
    for c, nom in p24.CAS.items():
        lc = GsaAPI.LoadCase()
        lc.Name = nom
        lc.CaseType = GsaAPI.LoadCaseType.Wind if c == 4 else GsaAPI.LoadCaseType.Live
        d[c] = lc
    model.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](d))

    n = num["noeuds"]
    for c, ch in p24.charges(echelles).items():
        for (etage, b), q in ch["q"].items():
            bl = GsaAPI.BeamLoad()
            bl.Case = c
            bl.EntityType = GsaAPI.EntityType.Element
            bl.EntityList = " ".join(map(str, poutres[(etage, b)]))
            bl.Type = GsaAPI.BeamLoadType.UNIFORM
            bl.Direction = GsaAPI.Direction.Z
            bl.AxisProperty = 0
            bl.IsProjected = False
            bl.SetValue(0, -q)
            bl.Name = f"q etage {etage} travee {b + 1}"
            model.AddBeamLoad(bl)
        for etage, h in ch["H"].items():
            nl = GsaAPI.NodeLoad()
            nl.Case = c
            nl.Nodes = str(n[(etage, "c", 0)])
            nl.Direction = GsaAPI.Direction.X
            nl.Value = h
            nl.Name = f"H etage {etage}"
            model.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)
        for (etage, b), p in ch["P"].items():
            nl = GsaAPI.NodeLoad()
            nl.Case = c
            nl.Nodes = str(n[(etage, "mi", b)])
            nl.Direction = GsaAPI.Direction.Z
            nl.Value = -p
            nl.Name = f"P etage {etage} travee {b + 1}"
            model.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)

    tid = model.AddAnalysisTask(
        GsaAPI.AnalysisTaskFactory.CreateStaticAnalysisTask("Statique lineaire"))
    for c, nom in p24.CAS.items():
        model.AddAnalysisCaseToTask(tid, nom, f"L{c}")
    for c, nom in p24.CAS.items():
        model.AddCombinationCase(nom, f"A{c}")
    model.AddCombinationCase("ELU", f"C1 to C{len(p24.CAS)}")
    model.AddCombinationCase("ELS", f"C1 to C{len(p24.CAS)}")
    model.SaveAs(str(cible))
    model.Close()
    if not cible.exists():
        raise RuntimeError(f"echec de l'enregistrement : {cible}")
    return cible


def _catalogue():
    import cas_24 as c24
    return c24.charger("f24_20").catalogue


def uniforme(section: str, decoupage: int) -> dict[int, str]:
    prof = next(s["profil_gsa"] for s in _catalogue() if s["nom"] == section)
    return {f: prof for f in p24.familles(decoupage)}


def ga_reference(graine: int, i_uniforme: int) -> None:
    """Un genetique rapide sous les cinq cas a l'echelle 1, ELU §6.2 + drift."""
    import cas_24 as c24
    from algos_final import genetique
    cas = c24.charger("f24_20")
    with c24.Evaluateur24(cas, "reference", calage=True) as ev:
        r = genetique(ev, graine, (i_uniforme,) * cas.n_familles, REGLAGES_REF)
        ma = r["meilleur_admissible"]
        sortie = {"graine": graine, "n_gsa": ev.n_gsa, "masse_kg": ma["masse_kg"] if ma else None,
                  "design": list(ma["design"]) if ma else None}
    (DOSSIER_REF / f"ga_{graine}.json").write_text(json.dumps(sortie), encoding="utf-8")


def balayer_uniformes() -> int:
    """Plus legere section uniforme admissible sous les cinq cas a l'echelle 1
    (ELU §6.2 + drift)."""
    import cas_24 as c24
    cas = c24.charger("f24_20")
    with c24.Evaluateur24(cas, "uniformes", calage=True) as ev:
        for i in range(cas.n_sections):
            if ev.evaluer((i,) * cas.n_familles)["ok"]:
                print(f"uniforme de depart : {cas.catalogue[i]['nom']}", flush=True)
                return i
    raise RuntimeError("aucune section uniforme admissible")


def taux_calage(design) -> dict[str, dict]:
    import cas_24 as c24
    cas = c24.charger("f24_20")
    with c24.Evaluateur24(cas, "calibrage", calage=True) as ev:
        ev.evaluer(design)
        return {k: {"calage": max(v["par_genre"].values()), **v["par_genre"]}
                for k, v in ev._dernier_par_cas.items()}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    DOSSIER_REF.mkdir(exist_ok=True)
    echelles = {c: 1.0 for c in p24.CAS}
    construire(20, uniforme("W920x420x368", 20), echelles)
    i_u = balayer_uniformes()
    procs = [subprocess.Popen([sys.executable, str(Path(__file__)), "ga", str(g), str(i_u)], cwd=str(ICI))
             for g in range(4)]
    if any(p.wait() != 0 for p in procs):
        raise RuntimeError("genetique de reference en echec")
    res = [json.loads((DOSSIER_REF / f"ga_{g}.json").read_text(encoding="utf-8")) for g in range(4)]
    res = [r for r in res if r["masse_kg"]]
    meilleur = min(res, key=lambda r: r["masse_kg"])
    print("reference : " + ", ".join(f"g{r['graine']} {r['masse_kg']:,.0f} kg" for r in res), flush=True)
    design = tuple(meilleur["design"])
    catalogue = _catalogue()
    fam20 = list(p24.familles(20))
    profils20 = {f: catalogue[i]["profil_gsa"] for f, i in zip(fam20, design)}
    taux = {}
    for passe in (1, 2):
        construire(20, profils20, echelles)
        taux = taux_calage(design)
        cible = taux["C1"]["calage"]
        print(f"passe {passe} : " + ", ".join(f"{k} {v['calage']:.3f}" for k, v in taux.items()), flush=True)
        if passe == 1:
            for c in p24.CAS:
                if c != 1:
                    echelles[c] *= cible / taux[f"C{c}"]["calage"]
    ecart = max(abs(taux[f"C{c}"]["calage"] / cible - 1) for c in p24.CAS)
    if ecart > 0.01:
        raise RuntimeError(f"calibrage non converge (ecart {ecart:.3%})")

    # le 60 familles part des memes sections, barre par barre
    num = p24.numerotation()
    profils60 = {}
    for _eid, (genre, etage, idx, _a, _b) in num["elements"].items():
        if genre == "poteau":
            profils60.setdefault(p24.famille_poteau(60, etage, idx), profils20[p24.famille_poteau(20, etage, idx)])
        else:
            profils60.setdefault(p24.famille_poutre(60, etage, idx), profils20[p24.famille_poutre(20, etage, idx)])
    construire(60, profils60, echelles)
    BILAN.write_text(json.dumps({
        "modeles": ["GSA_model/FINAL_24_story_frame_20f.gwb", "GSA_model/FINAL_24_story_frame_60f.gwb"],
        "barres": 168, "elements": len(num["elements"]), "noeuds": len(num["noeuds"]),
        "reference": {"section_uniforme_depart": catalogue[i_u]["nom"], "masse_kg": meilleur["masse_kg"],
                      "design": [catalogue[i]["nom"] for i in design],
                      "genetiques": res, "reglages": REGLAGES_REF},
        "echelles": {p24.CAS[c]: round(e, 4) for c, e in echelles.items()},
        "taux_reference": taux, "limites_els_mm": p24.limites_els_mm(),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("echelles : " + ", ".join(f"{p24.CAS[c]} x{e:.3f}" for c, e in echelles.items()), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "ga":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        ga_reference(int(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
