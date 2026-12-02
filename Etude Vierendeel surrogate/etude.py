# -*- coding: utf-8 -*-
"""
Point d'entree de l'etude Vierendeel : lance le code de l'etude Pratt sur le
modele Vierendeel (cf. `modele.py`, « CODE PARTAGE »).

    python etude.py essai                      # quelques designs, controle + chrono
    python etude.py comparer --graines 3 --graines-courbe 0
    python etude.py comparer --rapide          # verification de bout en bout

`comparer` est `Etude Pratt surrogate/comparer.py` tel quel : memes methodes,
memes reglages, memes sorties — ecrites dans `resultats/` de CE dossier.
"""
from __future__ import annotations

import sys
import time

import modele as mo          # en premier : installe les chemins (cf. modele.py)


def essai() -> None:
    from evaluation import Evaluateur
    indice = {s["nom"]: s["indice"] for s in mo.CATALOGUE_ETUDE}
    designs = {
        "le plus lourd (IPE750x220 partout)": (mo.INDICE_ORIGINE,) * mo.N_FAMILLES,
        "IPEO600 partout": (indice["IPEO600"],) * mo.N_FAMILLES,
        "IPE500 partout": (indice["IPE500"],) * mo.N_FAMILLES,
        "IPE400 partout": (indice["IPE400"],) * mo.N_FAMILLES,
        "IPE300 partout": (indice["IPE300"],) * mo.N_FAMILLES,
    }
    with Evaluateur("essai") as ev:
        ev.evaluer(designs["IPE500 partout"])                          # chauffe
        for titre, d in designs.items():
            t = time.perf_counter()
            r = ev.evaluer(d) if d not in ev.memo else ev.memo[d]
            print(f"\n{titre} : {r['masse_kg']:.0f} kg, cout {r['cout_kg']:.0f} kg, "
                  f"{'ADMISSIBLE' if r['ok'] else 'non admissible'}, gouvernant "
                  f"{r['critere_gouvernant']}, fleche {r['els_1_mm']:.1f} mm "
                  f"({time.perf_counter() - t:.2f} s)")
            print("  " + ", ".join(f"{s} {r[s]:.3f}" for s in mo.SORTIES))
        t = time.perf_counter()
        for k in range(10):
            ev.evaluer((40 - k, 40, 38, 36, 30, 20))
        print(f"\n10 analyses : {(time.perf_counter() - t) / 10:.3f} s par analyse")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) < 2 or sys.argv[1] not in ("essai", "comparer"):
        raise SystemExit(__doc__)
    commande = sys.argv.pop(1)
    if commande == "essai":
        essai()
    else:
        import comparer                      # celui de l'etude Pratt
        comparer.main()


if __name__ == "__main__":
    main()
