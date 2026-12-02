# -*- coding: utf-8 -*-
"""
Controles avant les optimisations :

  1. litt10 : le meilleur design publie (5 490,74 lb, A = 33,5 / 1,62 / 22,9 /
     14,2 / 1,62 / 1,62 / 7,97 / 22,9 / 22,0 / 1,62 in2) doit peser
     5 490,74 lb et etre ADMISSIBLE avec des taux proches de 1 — c'est ce qui
     valide a la fois la geometrie, la numerotation des barres, le materiau
     et la charge du modele GSA ;
  2. les trois cas : le design le plus lourd partout, la duree d'une
     evaluation, et le releve de geometrie du portique.

    python verifier_modeles.py
"""
from __future__ import annotations

import sys
import time

import cas as cs
from evaluation import Evaluateur


def _afficher(cas, r, titre) -> None:
    m = r["masse_kg"] / cs.LB if cas.unite_masse == "lb" else r["masse_kg"]
    print(f"\n--- {titre} : {m:,.2f} {cas.unite_masse}, cout {r['cout_kg']:.1f} kg, "
          f"{'ADMISSIBLE' if r['ok'] else 'NON admissible'}, taux max {r['taux_max']:.4f} "
          f"({r['critere_gouvernant']})")
    for cle in ("ruine", "stab_glob", "els"):
        lignes = r["taux"][cle]
        if lignes:
            print(f"  {cle} : " + ", ".join(
                f"{l[0]}{' ' + l[1] if len(l) == 3 else ''}={l[-1]:.3f}" for l in lignes))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cas = cs.charger("litt10")
    idx = {a: i for i, a in enumerate(cs.AIRES_AISC_IN2)}
    with Evaluateur(cas) as ev:
        _afficher(cas, ev.evaluer(tuple(idx[a] for a in cs.MEILLEUR_PUBLIE_IN2)),
                  "litt10, meilleur design publie")
        _afficher(cas, ev.evaluer((cas.n_sections - 1,) * 10), "litt10, 33,5 in2 partout")
    for nom in cs.CAS:
        cas = cs.charger(nom)
        with Evaluateur(cas) as ev:
            r = ev.evaluer((cas.n_sections - 1,) * cas.n_familles)
            _afficher(cas, r, f"{nom}, la plus lourde partout ({cas.catalogue[-1]['nom']})")
            t = time.perf_counter()
            for k in range(5):
                ev.evaluer(tuple(cas.n_sections - 2 - k for _ in cas.familles))
            print(f"  {(time.perf_counter() - t) / 5:.3f} s par evaluation, "
                  f"{cas.n_sections} sections au catalogue")
            if nom == "portique":
                g = ev.geo
                print("  chaines :", g["chaines"])
                print("  etages :", g["etages"][:3], "... ;", len(g["etages"]), "au total")
                print("  tete :", g["noeuds_tete"], "H =", g["hauteur_m"], "portee", g["portee_m"])
                print("  poutres :", {k: v for k, v in list(g["poutres"].items())[:3]})
                print("  longueurs par famille :", cas.longueurs_m)


if __name__ == "__main__":
    main()
