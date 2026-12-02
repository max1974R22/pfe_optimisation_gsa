# -*- coding: utf-8 -*-
"""
Controles du modele Vierendeel construit par `creer_modele.py`, avant toute
etude :

  1. memes noeuds et memes appuis que le Pratt (comparaison noeud par noeud) ;
  2. equilibre : somme des reactions Fz = q L = 20 x 48 = 960 kN ;
  3. orientation des montants : le moment DANS LE PLAN doit etre d'axe FORT
     (Myy), sinon les IPE travailleraient en flexion faible ;
  4. symetrie : memes efforts dans les elements symetriques ;
  5. ordre de grandeur des efforts face a une poutre bi-encastree equivalente
     (moment d'encastrement global q L^2 / 12 = 3 840 kNm, soit environ
     640 kN dans chaque membrure pour h = 6 m) ;
  6. fleche du noeud 5 (ELS_glob_1) avec toutes les sections en IPE600 (le
     profil du fichier) puis en IPE750x220 (la plus lourde du catalogue).

    python verifier_modele.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge.bridge import GsaModel  # noqa: E402

PRATT = ROOT / "GSA_model" / "Pratt_30_bar_truss.gwb"
VIERENDEEL = ROOT / "GSA_model" / "Vierendeel_48m_encastre.gwb"
CAS = "C1"


def _cles_noeuds(m: GsaModel) -> dict:
    return {n["node"]: (n["x"], n["y"], n["z"], n["res_x"], n["res_y"], n["res_z"],
                        n["res_xx"], n["res_yy"], n["res_zz"], n["nom"]) for n in m.nodes()}


def _bilan(m: GsaModel, titre: str) -> None:
    if not all(t["ok"] for t in m.analyse()):
        raise RuntimeError("analyse en echec")
    reac = m.node_reactions(CAS)
    fz = sum(r["Fz"] for r in reac) / 1e3
    print(f"\n=== {titre}")
    print(f"somme des reactions Fz = {fz:.3f} kN (attendu 960)")
    efforts = m.beam_forces(CAS, positions=3)
    elements = {e["element"]: e for e in m.elements()}
    par_el: dict[int, list[dict]] = {}
    for r in efforts:
        par_el.setdefault(r["element"], []).append(r)
    print(f"{'el':>3} {'sec':>3} {'noeuds':>8} {'N max|kN|':>10} {'Myy max|kNm|':>13} "
          f"{'Mzz max|kNm|':>13} {'Vz max|kN|':>10}")
    for eid in sorted(par_el):
        rs = par_el[eid]
        e = elements[eid]
        print(f"{eid:>3} {e['propriete']:>3} {str(e['topologie']):>8} "
              f"{max(abs(r['Fx']) for r in rs) / 1e3:>10.1f} "
              f"{max(abs(r['Myy']) for r in rs) / 1e3:>13.1f} "
              f"{max(abs(r['Mzz']) for r in rs) / 1e3:>13.3f} "
              f"{max(abs(r['Fz']) for r in rs) / 1e3:>10.1f}")
    mzz = max(abs(r["Mzz"]) for r in efforts) / 1e3
    myy = max(abs(r["Myy"]) for r in efforts) / 1e3
    print(f"max |Myy| = {myy:.1f} kNm, max |Mzz| = {mzz:.4f} kNm "
          f"({'axe fort : OK' if mzz < 1e-3 * myy else 'MOMENT D AXE FAIBLE : orientation a revoir'})")
    dep = {d["node"]: d for d in m.node_displacements(CAS)}
    print(f"fleche noeud 5 (ELS_glob_1) : Uz = {dep[5]['Uz'] * 1e3:.1f} mm "
          f"(limite L/300 = 160 mm)")


def main() -> None:
    with GsaModel(PRATT) as p, GsaModel(VIERENDEEL) as v:
        n_p, n_v = _cles_noeuds(p), _cles_noeuds(v)
        if n_p != n_v:
            raise RuntimeError("noeuds ou appuis differents du Pratt")
        print(f"noeuds et appuis identiques au Pratt ({len(n_v)} noeuds)")
        for nom in ("load_cases", "beam_loads", "analysis_tasks", "analysis_cases",
                    "combination_cases"):
            a, b = getattr(p, nom)(), getattr(v, nom)()
            if a != b:
                raise RuntimeError(f"{nom} differents : {a} / {b}")
        print("cas de charge, charge repartie, taches, cas d'analyse, combinaisons identiques")
        print("synchronisation membres/elements :",
              str(v.model.MemberElementSynchronisationReport())[:300] or "(vide)")
        _bilan(v, "toutes les sections en IPE600 (profil du fichier)")
        for s in range(1, 7):
            v.set_section_profile(s, "CAT IPE-AM IPE750x220 20170912")
        _bilan(v, "toutes les sections en IPE750x220 (la plus lourde)")


if __name__ == "__main__":
    np.set_printoptions(suppress=True)
    main()
