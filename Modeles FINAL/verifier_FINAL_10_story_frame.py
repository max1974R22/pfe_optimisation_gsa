# -*- coding: utf-8 -*-
"""
Controles de GSA_model/FINAL_10_story_frame.gwb (sur une copie, le fichier
n'est pas modifie) :
  - masse du design de depart (Pezeshk 2000 converti : ~29 560 kg attendus,
    cf. designs_publies.py) ;
  - equilibre : somme des reactions = charges appliquees, cas par cas ;
  - criteres ELS et chaines instab_bar_X tels que l'outil les decouvre ;
  - combinaisons ELU / ELS presentes, avec leurs 5 permutations ;
  - flexion des poteaux dans le plan du portique (My >> Mz).

    python verifier_FINAL_10_story_frame.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
for p in (str(ICI), str(ROOT), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)

import creer_FINAL_10_story_frame as cf  # noqa: E402
from commun import els_noeuds, stabilite_globale  # noqa: E402
from commun.gsa_bridge.bridge import GsaModel  # noqa: E402
from commun.gsa_bridge.permutations import efforts_par_permutation  # noqa: E402


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bilan = json.loads(cf.BILAN.read_text(encoding="utf-8"))
    m = GsaModel(cf.CIBLE)
    try:
        assert all(t["ok"] for t in m.analyse()), "analyse en echec"
        secs = {s["section"]: s for s in m.sections()}
        masse = 0.0
        for e in m.elements():
            aire = secs[e["propriete"]]["aire_m2"] if "aire_m2" in secs[e["propriete"]] else None
            masse += (aire or 0.0) * e["longueur_m"] * 7850.0
        print(f"elements {len(m.elements())}, noeuds {len(m.nodes())}, "
              f"masse de depart {masse:,.0f} kg")

        # equilibre, cas par cas
        for c, nom in cf.CAS.items():
            ch = bilan["charges_kN"][nom]
            fx = sum(ch.get("H", {}).values())
            fz = -sum(ch.get("P", {}).values()) - sum(
                q * cf.PORTEE for q in ch.get("q", {}).values())
            reac = m.node_reactions(f"C{c}")
            rx = sum(r["Fx"] for r in reac) / 1e3
            rz = sum(r["Fz"] for r in reac) / 1e3
            print(f"C{c} {nom:18s} charges Fx {fx:9.2f} Fz {fz:9.2f} kN | "
                  f"reactions {rx:9.2f} {rz:9.2f} kN")
            assert abs(rx + fx) < 1e-3 * max(1.0, abs(fx)) and abs(rz + fz) < 1e-3 * abs(fz or 1)

        # criteres ELS tels que l'outil les lit
        crits = els_noeuds.criteres_du_modele(m)
        par_type = {}
        for c in crits:
            par_type.setdefault(c["type"], []).append(c)
            assert c["probleme"] is None, c
        print("ELS : " + ", ".join(f"{t} x{len(v)}" for t, v in par_type.items()))
        for c in crits:
            print(f"  {c['nom']:13s} noeuds {[n[0] if isinstance(n, (list, tuple)) else n for n in c['noeuds']]}")

        # chaines de stabilite
        chaines = stabilite_globale.criteres_du_modele(m)
        lg = {e["element"]: e["longueur_m"] for e in m.elements()}
        for c in chaines:
            assert c["probleme"] is None, c
        print("instab_bar : " + ", ".join(
            f"{c['nom']} ({len(c['elements'])} el., {sum(lg[e] for e in c['elements']):.3f} m)"
            for c in chaines))

        # combinaisons
        combis = {c["nom"]: c for c in m.combination_cases()}
        print("combinaisons : " + " | ".join(f"C{c['combinaison']} {c['nom']} = {c['definition']}"
                                              for c in m.combination_cases()))
        tous = " ".join(str(e) for e in sorted(lg))
        for nom in ("ELU", "ELS"):
            ref = f"C{combis[nom]['combinaison']}"
            eff = efforts_par_permutation(m._result(ref), tous, 5)
            n_perm = next(iter(eff.values())).shape[0]
            print(f"{nom} ({ref}) : {n_perm} permutations")
            assert n_perm == len(cf.CAS)

        # poteaux : flexion dans le plan (My) et pas hors plan (Mz)
        eff = efforts_par_permutation(m._result("C1"), tous, 5)
        poteaux = [eid for eid, (g, *_r) in cf.numerotation()["elements"].items() if g == "poteau"]
        my = max(float(np.abs(eff[e][:, :, 4]).max()) for e in poteaux)
        mz = max(float(np.abs(eff[e][:, :, 5]).max()) for e in poteaux)
        print(f"poteaux sous C1 : |My| max {my / 1e3:.1f} kN.m, |Mz| max {mz / 1e3:.3f} kN.m")
        assert mz < 1e-3 * my

        dep = {d["node"]: d for d in m.node_displacements("C1")}
        tete = cf.numerotation()["noeuds"][(cf.N_ETAGES, "q1")]
        print(f"deplacement en tete sous C1 (ELS_glob_1, noeud {tete}) : "
              f"{1000 * dep[tete]['Ux']:.1f} mm")
    finally:
        m.close()
    print("controles OK")


if __name__ == "__main__":
    main()
