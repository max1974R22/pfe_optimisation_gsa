# -*- coding: utf-8 -*-
"""
Controles de GSA_model/FINAL_24_story_frame_20f.gwb et _60f.gwb (GsaModel
travaille sur une copie, les fichiers ne sont pas modifies) :
  - 168 barres : 96 poteaux + 72 poutres coupees en 4 (384 elements) ;
  - toutes les barres d'une meme file / travee sont dans la bonne famille ;
  - equilibre : somme des reactions = charges appliquees, cas par cas ;
  - criteres ELS et chaines instab_bar_X tels que l'outil les decouvre ;
  - combinaisons ELU / ELS avec 5 permutations ;
  - flexion des poteaux dans le plan (My >> Mz) ;
  - les deux decoupages donnent la meme reponse pour les memes sections.

    python verifier_FINAL_24_story_frame.py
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

import portique_24 as p24  # noqa: E402
from commun import els_noeuds, stabilite_globale  # noqa: E402
from commun.gsa_bridge.bridge import GsaModel  # noqa: E402
from commun.gsa_bridge.permutations import efforts_par_permutation  # noqa: E402

BILAN = ICI / "FINAL_24_story_frame.json"
PROFIL_COMMUN = "CAT W-AM W610x325x174 20170912"


def controler(decoupage: int, bilan: dict) -> dict:
    chemin = ROOT / "GSA_model" / f"FINAL_24_story_frame_{decoupage}f.gwb"
    inv = {v: k for k, v in bilan["cas_nom"].items()}
    echelles = {inv[n]: e for n, e in bilan["echelles"].items()}
    num = p24.numerotation()
    m = GsaModel(chemin)
    try:
        assert all(t["ok"] for t in m.analyse()), "analyse en echec"
        el = m.elements()
        assert len(el) == 384, len(el)
        assert len(m.nodes()) == 316, len(m.nodes())
        n_pot = sum(1 for v in num["elements"].values() if v[0] == "poteau")
        n_pou = sum(1 for v in num["elements"].values() if v[0] == "poutre") // 4
        print(f"[{decoupage}f] {n_pot} poteaux + {n_pou} poutres = {n_pot + n_pou} barres, "
              f"{len(el)} elements, {len(m.nodes())} noeuds")
        assert n_pot + n_pou == 168

        familles = p24.familles(decoupage)
        assert sorted({e["propriete"] for e in el}) == sorted(familles), "familles inutilisees"
        for e in el:
            genre, etage, idx, _a, _b = num["elements"][e["element"]]
            f = (p24.famille_poteau if genre == "poteau" else p24.famille_poutre)(decoupage, etage, idx)
            assert e["propriete"] == f, (e, f)
        lg = {e["element"]: e["longueur_m"] for e in el}
        total = sum(lg.values())
        attendu = 96 * p24.HAUTEUR + 24 * sum(p24.TRAVEES)
        assert abs(total - attendu) < 1e-6, (total, attendu)
        print(f"[{decoupage}f] longueur totale {total:.3f} m, attendu {attendu:.3f} m")

        ch = p24.charges(echelles)
        for c, nom in p24.CAS.items():
            fx = sum(ch[c]["H"].values()) / 1e3
            fz = -(sum(ch[c]["P"].values()) + sum(q * p24.TRAVEES[b] for (_i, b), q in ch[c]["q"].items())) / 1e3
            reac = m.node_reactions(f"C{c}")
            rx = sum(r["Fx"] for r in reac) / 1e3
            rz = sum(r["Fz"] for r in reac) / 1e3
            print(f"[{decoupage}f] C{c} {nom:18s} charges Fx {fx:9.2f} Fz {fz:9.2f} kN | "
                  f"reactions {rx:9.2f} {rz:9.2f} kN")
            assert abs(rx + fx) < 1e-3 * max(1.0, abs(fx)) and abs(rz + fz) < 1e-3 * max(1.0, abs(fz))

        crits = els_noeuds.criteres_du_modele(m)
        par_type: dict = {}
        for c in crits:
            par_type.setdefault(c["type"], []).append(c)
            assert c["probleme"] is None, c
        print(f"[{decoupage}f] ELS : " + ", ".join(f"{t} x{len(v)}" for t, v in par_type.items()))
        chaines = stabilite_globale.criteres_du_modele(m)
        for c in chaines:
            assert c["probleme"] is None, c
        assert len(chaines) == 72, len(chaines)
        longueurs = sorted({round(sum(lg[e] for e in c["elements"]), 3) for c in chaines})
        print(f"[{decoupage}f] instab_bar : {len(chaines)} chaines, longueurs {longueurs} m")

        combis = {c["nom"]: c for c in m.combination_cases()}
        tous = " ".join(str(e) for e in sorted(lg))
        for nom in ("ELU", "ELS"):
            ref = f"C{combis[nom]['combinaison']}"
            eff = efforts_par_permutation(m._result(ref), tous, 5)
            assert next(iter(eff.values())).shape[0] == len(p24.CAS), nom

        eff = efforts_par_permutation(m._result("C1"), tous, 5)
        poteaux = [eid for eid, v in num["elements"].items() if v[0] == "poteau"]
        my = max(float(np.abs(eff[e][:, :, 4]).max()) for e in poteaux)
        mz = max(float(np.abs(eff[e][:, :, 5]).max()) for e in poteaux)
        print(f"[{decoupage}f] poteaux sous C1 : |My| max {my / 1e3:.1f} kN.m, |Mz| max {mz / 1e3:.4f} kN.m")
        assert mz < 1e-3 * my

        # meme section partout : les deux decoupages doivent repondre pareil
        for f in familles:
            m.set_section_profile(f, PROFIL_COMMUN)
        assert all(t["ok"] for t in m.analyse()), "analyse en echec"
        dep = {d["node"]: d for d in m.node_displacements("C1")}
        tete = num["noeuds"][(p24.N_ETAGES, "c", 0)]
        return {"tete_C1_mm": 1000 * dep[tete]["Ux"]}
    finally:
        m.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bilan = json.loads(BILAN.read_text(encoding="utf-8"))
    bilan["cas_nom"] = dict(p24.CAS)
    a = controler(20, bilan)
    b = controler(60, bilan)
    print(f"deplacement en tete sous C1 : 20f {a['tete_C1_mm']:.3f} mm, 60f {b['tete_C1_mm']:.3f} mm")
    assert abs(a["tete_C1_mm"] - b["tete_C1_mm"]) < 1e-3 * max(1.0, abs(a["tete_C1_mm"])), "decoupages differents"
    print("controles OK")


if __name__ == "__main__":
    main()
