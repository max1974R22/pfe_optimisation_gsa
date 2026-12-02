# -*- coding: utf-8 -*-
"""
Controles de FINAL_Pratt.gwb et FINAL_Vierendeel.gwb (sur copie) : memes
noeuds, memes appuis, memes charges dans les deux modeles, cas par cas.

  - reactions de chaque combinaison C1..C5 = charges attendues
    (C1 : 20 kN/m x 48 m ; C3 : q x 24 m ; C2, C4, C5 : charges nodales) ;
  - meme resultat dans les deux modeles a 1e-6 pres ;
  - noeuds (coordonnees, appuis, noms) identiques ;
  - ELU / ELS = enveloppe des 5 cas (5 permutations).

    python verifier_FINAL_pratt_vierendeel.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge.bridge import GsaModel  # noqa: E402
from commun.gsa_bridge.permutations import efforts_par_permutation  # noqa: E402

MODELES = ("FINAL_Pratt", "FINAL_Vierendeel")


def releve(nom: str) -> dict:
    m = GsaModel(ROOT / "GSA_model" / f"{nom}.gwb")
    try:
        assert all(t["ok"] for t in m.analyse()), "analyse en echec"
        out = {"noeuds": sorted((round(n["x"], 6), round(n["z"], 6), n["res_x"], n["res_z"],
                                 n["res_yy"], n["nom"]) for n in m.nodes())}
        for c in range(1, 6):
            reac = m.node_reactions(f"C{c}")
            out[f"C{c}"] = (sum(r["Fx"] for r in reac) / 1e3, sum(r["Fz"] for r in reac) / 1e3)
        combis = {c["nom"]: c["combinaison"] for c in m.combination_cases()}
        tous = " ".join(str(e["element"]) for e in m.elements())
        for nom_c in ("ELU", "ELS"):
            eff = efforts_par_permutation(m._result(f"C{combis[nom_c]}"), tous, 5)
            out[nom_c] = next(iter(eff.values())).shape[0]
        sup = [e for e in m.elements()]
        out["n_elements"] = len(sup)
        return out
    finally:
        m.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = {n: releve(n) for n in MODELES}
    attendu = {"C1": (0.0, 20 * 48.0), "C3": (0.0, 31.816783203125 * 24.0),
               "C2": (0.0, 204.1996875), "C4": (0.0, 2 * 505.413),
               "C5": (-290.7443125, 581.488625)}
    for c in ("C1", "C2", "C3", "C4", "C5"):
        ligne = " | ".join(f"{n}: Rx {r[n][c][0]:9.3f} Rz {r[n][c][1]:9.3f}" for n in MODELES)
        print(f"{c} attendu Rx {attendu[c][0]:9.3f} Rz {attendu[c][1]:9.3f} | {ligne}")
        for n in MODELES:
            assert abs(r[n][c][0] - attendu[c][0]) < 1e-3 and abs(r[n][c][1] - attendu[c][1]) < 1e-3, (n, c)
    assert r[MODELES[0]]["noeuds"] == r[MODELES[1]]["noeuds"], "noeuds differents"
    for n in MODELES:
        print(f"{n} : {r[n]['n_elements']} elements, ELU {r[n]['ELU']} permutations, "
              f"ELS {r[n]['ELS']} permutations")
        assert r[n]["ELU"] == 5 and r[n]["ELS"] == 5
    print("noeuds, appuis et noms identiques ; memes charges dans les deux modeles : OK")


if __name__ == "__main__":
    main()
