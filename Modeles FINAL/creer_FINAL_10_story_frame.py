# -*- coding: utf-8 -*-
"""
Construit GSA_model/FINAL_10_story_frame.gwb : le portique 1 travee x 10
etages de la litterature (Pezeshk, Camp & Chen 2000 ; Camp et al. 2005 ;
Degertekin 2008 ; Kaveh & Talatahari 2010...), avec le cas de charge publie
et QUATRE cas en plus, calibres (meme demarche que Vierendeel 5 cas).

GEOMETRIE (unites du benchmark converties exactement)
  travee 30 ft = 9,144 m ; etage 1 : 15 ft = 4,572 m ; etages 2-10 : 12 ft =
  3,6576 m ; H = 37,4904 m. Portique plan XZ, pieds encastres ; Y, XX, ZZ
  bloques partout ailleurs.
  Chaque poutre est coupee en 4 elements (noeuds a L/4, L/2, 3L/4) : il faut
  un noeud a mi-portee pour la fleche 3 points, et des noeuds de plancher
  libres pour le drift (un noeud ne porte qu'un nom). Les 4 elements d'une
  poutre forment la chaine `instab_bar_<etage>` (Lcr = Ldev = portee par
  defaut dans l'outil).

FAMILLES (sections 1..9, ordre de la litterature)
  1-5 : poteaux etages 1-2, 3-4, 5-6, 7-8, 9-10 (les deux files)
  6-9 : poutres etages 1-3, 4-6, 7-9, toiture
  Sections de depart : le design publie de Pezeshk et al. (2000), converti au
  catalogue W du projet (meme regle que designs_publies.py).

CAS DE CHARGE (sans poids propre, comme le cas publie)
  A1 Litt               87,56 kN/m planchers, 43,78 kN/m toiture,
                        44,48 kN par etage (22,24 kN en toiture) suivant +x
  A2 Damier             charge des planchers sur les etages impairs seulement
  A3 Vent triangulaire  charges verticales de A1 + meme effort tranchant a la
                        base, reparti proportionnellement a la hauteur
  A4 Vent seul          charges horizontales de A1, sans charge verticale
  A5 Ponctuelles        P = qL/2 au noeud de mi-portee de chaque poutre (meme
                        moment isostatique que la charge repartie)
  C1..C5 = A1..A5 (coefficient 1,0) ; ELU = ELS = enveloppe C1 to C5.

CALIBRAGE : chaque cas A2..A5 est mis a l'echelle pour que, sur le design de
Pezeshk, son pire taux egale celui de A1. Les taux retenus sont ceux de la
litterature, transposes : resistance de section EC3 §6.2 et drift h/300
(evaluateur de l'etude benchmarks). Ni la stabilite §6.3 (elle depend des
longueurs saisies dans l'outil), ni le deplacement en tete H/500 et la
fleche L/250 (absents des articles ; H/500 gouvernerait A1 a 1,48 sur ce
design). Tout est lineaire (pas de poids propre) : une passe suffit, la
seconde verifie.

NOEUDS ELS (limites a saisir dans l'outil)
  ELS_drift_i  etage i = 1..10, direction x, limite h_i/300 : etage impair
               -> noeuds a L/4, etage pair -> noeuds a 3L/4 (pied gauche pour
               l'etage 1). Le deplacement horizontal d'un noeud de poutre est
               celui du plancher (raccourcissement de la poutre negligeable).
  ELS_3pts_i   poutre de l'etage i : noeuds d'extremite + mi-portee,
               direction z, limite L/250.
  ELS_glob_1   noeud de toiture a L/4, direction x, limite H/500.

    python creer_FINAL_10_story_frame.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
BENCH = ROOT / "Etude benchmarks litterature"
for p in (str(BENCH), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import cas as cs  # noqa: E402  (ajoute appv2 et commun au chemin)
from commun.gsa_bridge import dotnet_runtime  # noqa: E402

dotnet_runtime.ensure()
import GsaAPI  # noqa: E402
from System.Collections.Generic import Dictionary, List  # noqa: E402
from System.Collections.ObjectModel import ReadOnlyCollection, ReadOnlyDictionary  # noqa: E402

FT = 0.3048
KIP = 4448.2216152605
KIP_FT = KIP / FT                          # N/m par kip/ft

PORTEE = 30 * FT
HAUTEURS = [15 * FT] + [12 * FT] * 9
Z = [0.0]
for h in HAUTEURS:
    Z.append(Z[-1] + h)
N_ETAGES = len(HAUTEURS)

Q_PLANCHER = 6 * KIP_FT                    # 87,56 kN/m
Q_TOITURE = 3 * KIP_FT                     # 43,78 kN/m
H_PLANCHER = 10 * KIP                      # 44,48 kN
H_TOITURE = 5 * KIP                        # 22,24 kN

CIBLE = ROOT / "GSA_model" / "FINAL_10_story_frame.gwb"
BILAN = ICI / "FINAL_10_story_frame.json"
W_CSV = ROOT / "catalogues" / "W.csv"

FAMILLES = {1: "Poteaux 1-2", 2: "Poteaux 3-4", 3: "Poteaux 5-6", 4: "Poteaux 7-8",
            5: "Poteaux 9-10", 6: "Poutres 1-3", 7: "Poutres 4-6", 8: "Poutres 7-9",
            9: "Poutre toiture"}
PEZESHK = ["W14x233", "W14x176", "W14x159", "W14x99", "W12x79",
           "W33x118", "W30x90", "W27x84", "W24x55"]
HAUTEUR_MM = {"W33": 840, "W30": 760, "W27": 690, "W24": 610, "W21": 530, "W18": 460,
              "W14": 360, "W12": 310}
LBFT_KGM = 1.48816

CAS = {1: "Litt", 2: "Damier", 3: "Vent triangulaire", 4: "Vent seul", 5: "Ponctuelles"}


def famille_poteau(etage: int) -> int:
    return (etage + 1) // 2


def famille_poutre(etage: int) -> int:
    return 9 if etage == N_ETAGES else 6 + (etage - 1) // 3


def catalogue_w() -> list[dict]:
    with open(W_CSV, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def convertir(imperial: str, catalogue: list[dict]) -> dict:
    """W33x118 -> section metrique W840x... de masse la plus proche."""
    serie, lbft = imperial.split("x")
    h = HAUTEUR_MM[serie]
    cible = float(lbft) * LBFT_KGM
    candidats = [s for s in catalogue if re.match(rf"W{h}x", s["nom"])]
    return min(candidats, key=lambda s: abs(float(s["masse_kg_m"]) - cible))


# ------------------------------------------------------------------ geometrie
def numerotation() -> dict:
    """Noeuds et elements, numerotes dans l'ordre de creation."""
    noeuds, elements = {}, {}
    noeuds["pied_g"], noeuds["pied_d"] = 1, 2
    k = 2
    for i in range(1, N_ETAGES + 1):
        for cle in ("g", "q1", "mi", "q3", "d"):
            k += 1
            noeuds[(i, cle)] = k
    e = 0
    for i in range(1, N_ETAGES + 1):
        bas_g = noeuds["pied_g"] if i == 1 else noeuds[(i - 1, "g")]
        bas_d = noeuds["pied_d"] if i == 1 else noeuds[(i - 1, "d")]
        e += 1
        elements[e] = ("poteau", i, bas_g, noeuds[(i, "g")])
        e += 1
        elements[e] = ("poteau", i, bas_d, noeuds[(i, "d")])
        chaine = [noeuds[(i, c)] for c in ("g", "q1", "mi", "q3", "d")]
        for a, b in zip(chaine, chaine[1:]):
            e += 1
            elements[e] = ("poutre", i, a, b)
    return {"noeuds": noeuds, "elements": elements}


def noms_els(num: dict) -> dict[int, str]:
    n = num["noeuds"]
    noms = {}
    for i in range(1, N_ETAGES + 1):
        for c in ("g", "mi", "d"):
            noms[n[(i, c)]] = f"ELS_3pts_{i}"
        cote = "q1" if i % 2 else "q3"
        haut = n[(i, cote)]
        bas = n["pied_g"] if i == 1 else n[(i - 1, cote)]
        noms[haut] = noms[bas] = f"ELS_drift_{i}"
    noms[n[(N_ETAGES, "q1")]] = "ELS_glob_1"
    return noms


def position(num: dict, nid: int) -> tuple[float, float]:
    inv = {v: k for k, v in num["noeuds"].items()}
    cle = inv[nid]
    if cle == "pied_g":
        return 0.0, 0.0
    if cle == "pied_d":
        return PORTEE, 0.0
    i, c = cle
    x = {"g": 0.0, "q1": 0.25, "mi": 0.5, "q3": 0.75, "d": 1.0}[c] * PORTEE
    return x, Z[i]


# ------------------------------------------------------------------ charges
def charges(echelles: dict[int, float]) -> dict[int, dict]:
    """Par cas : 'q' {etage: N/m} sur la poutre, 'H' {etage: N} au noeud
    gauche (+x), 'P' {etage: N} au noeud de mi-portee (vers le bas)."""
    q_litt = {i: (Q_TOITURE if i == N_ETAGES else Q_PLANCHER) for i in range(1, N_ETAGES + 1)}
    h_litt = {i: (H_TOITURE if i == N_ETAGES else H_PLANCHER) for i in range(1, N_ETAGES + 1)}
    v_base = sum(h_litt.values())
    h_tri = {i: v_base * Z[i] / sum(Z[1:]) for i in range(1, N_ETAGES + 1)}
    brut = {
        1: {"q": q_litt, "H": h_litt, "P": {}},
        2: {"q": {i: Q_PLANCHER for i in range(1, N_ETAGES + 1, 2)}, "H": {}, "P": {}},
        3: {"q": q_litt, "H": h_tri, "P": {}},
        4: {"q": {}, "H": h_litt, "P": {}},
        5: {"q": {}, "H": {}, "P": {i: q * PORTEE / 2 for i, q in q_litt.items()}},
    }
    return {c: {t: {i: v * echelles[c] for i, v in d.items()} for t, d in brut[c].items()}
            for c in brut}


# ------------------------------------------------------------------ modele
def construire(profils: dict[int, str], echelles: dict[int, float]) -> None:
    num = numerotation()
    noms = noms_els(num)
    # ordre (code beton, code acier) : sans codes, CreateSteelMaterial echoue
    model = GsaAPI.Model("EC2 (FR)", "EN 1993-1-1:2005")
    mat = model.CreateSteelMaterial("S235")
    am = mat.AnalysisMaterial
    am.ElasticModulus = 200e9                 # E du benchmark
    mat.AnalysisMaterial = am
    mat_id = model.AddSteelMaterial(mat)
    for f, nom in FAMILLES.items():
        s = GsaAPI.Section()
        s.Name = nom
        s.Profile = profils[f]
        s.MaterialType = GsaAPI.MaterialType.STEEL
        s.MaterialGradeProperty = mat_id
        if model.AddSection(s) != f:
            raise RuntimeError("numerotation des sections inattendue")

    for nid in sorted(num["noeuds"].values()):
        n = GsaAPI.Node()
        p = n.Position
        p.X, p.Z = position(num, nid)
        p.Y = 0.0
        n.Position = p
        r = n.Restraint
        r.Y = r.XX = r.ZZ = True
        if nid in (num["noeuds"]["pied_g"], num["noeuds"]["pied_d"]):
            r.X = r.Z = r.YY = True
        n.Restraint = r
        n.Name = noms.get(nid, "")
        if model.AddNode(n) != nid:
            raise RuntimeError("numerotation des noeuds inattendue")

    for eid, (genre, etage, a, b) in num["elements"].items():
        e = GsaAPI.Element()
        e.Type = GsaAPI.ElementType.BEAM
        topo = List[int]()
        topo.Add(a)
        topo.Add(b)
        e.Topology = ReadOnlyCollection[int](topo)
        e.Property = famille_poteau(etage) if genre == "poteau" else famille_poutre(etage)
        e.Group = 1 if genre == "poteau" else 2
        e.Name = f"instab_bar_{etage}" if genre == "poutre" else ""
        if model.AddElement(e) != eid:
            raise RuntimeError("numerotation des elements inattendue")

    d = Dictionary[int, GsaAPI.LoadCase]()
    for c, nom in CAS.items():
        lc = GsaAPI.LoadCase()
        lc.Name = nom
        lc.CaseType = GsaAPI.LoadCaseType.Wind if c == 4 else GsaAPI.LoadCaseType.Live
        d[c] = lc
    model.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](d))

    poutres = {}
    for eid, (genre, etage, _a, _b) in num["elements"].items():
        if genre == "poutre":
            poutres.setdefault(etage, []).append(eid)
    n = num["noeuds"]
    for c, ch in charges(echelles).items():
        for etage, q in ch["q"].items():
            bl = GsaAPI.BeamLoad()
            bl.Case = c
            bl.EntityType = GsaAPI.EntityType.Element
            bl.EntityList = " ".join(map(str, poutres[etage]))
            bl.Type = GsaAPI.BeamLoadType.UNIFORM
            bl.Direction = GsaAPI.Direction.Z
            bl.AxisProperty = 0
            bl.IsProjected = False
            bl.SetValue(0, -q)
            bl.Name = f"q etage {etage}"
            model.AddBeamLoad(bl)
        for etage, h in ch["H"].items():
            nl = GsaAPI.NodeLoad()
            nl.Case = c
            nl.Nodes = str(n[(etage, "g")])
            nl.Direction = GsaAPI.Direction.X
            nl.Value = h
            nl.Name = f"H etage {etage}"
            model.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)
        for etage, p in ch["P"].items():
            nl = GsaAPI.NodeLoad()
            nl.Case = c
            nl.Nodes = str(n[(etage, "mi")])
            nl.Direction = GsaAPI.Direction.Z
            nl.Value = -p
            nl.Name = f"P etage {etage}"
            model.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)

    tid = model.AddAnalysisTask(
        GsaAPI.AnalysisTaskFactory.CreateStaticAnalysisTask("Statique lineaire"))
    for c, nom in CAS.items():
        model.AddAnalysisCaseToTask(tid, nom, f"L{c}")
    for c, nom in CAS.items():
        model.AddCombinationCase(nom, f"A{c}")
    model.AddCombinationCase("ELU", f"C1 to C{len(CAS)}")
    model.AddCombinationCase("ELS", f"C1 to C{len(CAS)}")

    model.SaveAs(str(CIBLE))
    model.Close()
    if not CIBLE.exists():
        raise RuntimeError(f"echec de l'enregistrement : {CIBLE}")


# ------------------------------------------------------------------ calibrage
def taux_par_cas(cas_bench: cs.Cas, design: tuple[int, ...]) -> dict[str, dict]:
    """Pires taux du design sur chaque combinaison C1..C5 : 'calage' (§6.2 +
    drift h/300, ce qui sert au calibrage) et, pour information, la tete
    H/500, la fleche L/250 et la stabilite §6.3 (hypotheses de l'etude
    benchmarks : poutres sans maintien)."""
    from evaluation import Evaluateur
    out = {}
    with Evaluateur(cas_bench, "calibrage") as ev:
        ev.evaluer(design)                        # pose les sections + analyse
        for c in CAS:
            cas_bench.combinaison = f"C{c}"
            mes = cs.mesurer(cas_bench, ev, design)
            elu = max(t for _f, crit, t in mes.ruine if crit == "ELU")
            par_type = {}
            for nom, t in mes.els:
                genre = nom.split()[0]
                par_type[genre] = max(par_type.get(genre, 0.0), t)
            stab = max([t for _f, crit, t in mes.ruine if crit == "stabilite"]
                       + [t for _f, _c, t in mes.stab_glob])
            drift = par_type["drift"]
            out[f"C{c}"] = {"calage": max(elu, drift),
                            "gouvernant": "ELU §6.2" if elu >= drift else "drift h/300",
                            "elu": elu, "drift": drift, "tete_H500": par_type["tête"],
                            "fleche_L250": par_type["flèche"], "stabilite": stab}
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    catalogue = catalogue_w()
    sections = [convertir(p, catalogue) for p in PEZESHK]
    profils = {f: s["profil_gsa"] for f, s in zip(FAMILLES, sections)}
    cas_bench = cs.charger("portique")
    cas_bench.fichier = CIBLE
    cas_bench.longueurs_m.clear()
    noms_cat = [s["nom"] for s in cas_bench.catalogue]
    design = tuple(noms_cat.index(s["nom"]) for s in sections)

    echelles = {c: 1.0 for c in CAS}
    for passe in (1, 2):
        construire(profils, echelles)
        taux = taux_par_cas(cas_bench, design)
        cible = taux["C1"]["calage"]
        print(f"passe {passe} : " + ", ".join(
            f"{k} {v['calage']:.3f} ({v['gouvernant']})" for k, v in taux.items()), flush=True)
        if passe == 1:
            for c in CAS:
                if c != 1:
                    echelles[c] *= cible / taux[f"C{c}"]["calage"]
    ecart = max(abs(taux[f"C{c}"]["calage"] / cible - 1) for c in CAS)
    if ecart > 0.01:
        raise RuntimeError(f"calibrage non converge (ecart {ecart:.3%})")

    ch = charges(echelles)
    BILAN.write_text(json.dumps({
        "modele": str(CIBLE.relative_to(ROOT)),
        "sections_depart": {FAMILLES[f]: s["nom"] for f, s in zip(FAMILLES, sections)},
        "echelles": {CAS[c]: round(e, 4) for c, e in echelles.items()},
        "charges_kN": {CAS[c]: {t: {str(i): round(v / 1e3, 3) for i, v in d.items()}
                                for t, d in ch[c].items() if d} for c in CAS},
        "taux_depart": taux,
        "limites_els_mm": {
            **{f"ELS_drift_{i}": round(1000 * h / 300, 2) for i, h in enumerate(HAUTEURS, 1)},
            **{f"ELS_3pts_{i}": round(1000 * PORTEE / 250, 2) for i in range(1, N_ETAGES + 1)},
            "ELS_glob_1": round(1000 * Z[-1] / 500, 2)},
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("echelles : " + ", ".join(f"{CAS[c]} x{e:.3f}" for c, e in echelles.items()))
    print(f"ecrit : {CIBLE}\nbilan : {BILAN}")


if __name__ == "__main__":
    main()
