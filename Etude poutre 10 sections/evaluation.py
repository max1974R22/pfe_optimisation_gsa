# -*- coding: utf-8 -*-
"""
UNE SEULE fonction d'evaluation d'une configuration (5 sections, F1 -> F5),
partagee par TOUS les livrables de l'etude (projections, descente, genetique,
courbes de cout) : c'est ce qui garantit qu'une meme combinaison des 5
sections donne le meme cout partout.

    ev = Evaluateur()
    r = ev.evaluer((0, 4, 4, 7, 10))     # indices dans modele.SECTIONS
    ev.fermer()

Pour chaque configuration jamais vue :
  1. pose des 5 sections dans le modele GSA (une propriete par famille) ;
  2. analyse statique lineaire GSA ;
  3. lecture du von Mises GSA (`Element1dDerivedStress`, 5 positions par
     element) -> sigma_VM,max de chacun des 10 elements ;
     lecture de Uz au noeud central (noeud 6) ;
  4. cout = commun/opti/cout.py::cout_configuration avec
        taux_elu = [sigma_VM,max(e) / 235 MPa  pour e = 1..10]   (10 termes)
        taux_els = [|Uz centre| / (L/300)]                      (1 terme)
        taux_stab = []   (stabilite ecartee de l'etude)
     et les parametres PAR DEFAUT de ParametresCout (a = 1, b = 2, coef = 1,
     exposant = 1, idem ELS) :
        cout = masse * (1 + K)^2 * (1 + K_ELS)^2
        K     = somme_e max(0, taux_elu(e) - 1)
        K_ELS = max(0, taux_els - 1)

Le resultat est memorise dans `cache_evaluations.csv` (une ligne par
configuration) : relire le cache rend exactement les memes nombres qu'au
calcul, et une configuration deja evaluee par un script n'est jamais
recalculee par un autre.
"""
from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI.parent))
sys.path.insert(0, str(ICI.parent / "commun" / "opti"))

import modele as mo  # noqa: E402  (initialise aussi le runtime .NET / GsaAPI)
from commun.gsa_bridge.permutations import (  # noqa: E402
    contraintes_derivees_par_permutation, permutations_collection)
from cout import ParametresCout, cout_configuration  # noqa: E402

PARAMS = ParametresCout()          # parametres par defaut de cout.py
POSITIONS = 5                      # positions de lecture par element
FICHIER_CACHE = mo.RESULTATS / "cache_evaluations.csv"

CHAMPS = (["F1", "F2", "F3", "F4", "F5", "sections", "masse_kg"]
          + [f"vm_E{e}_MPa" for e in range(1, mo.N_ELEMENTS + 1)]
          + ["vm_max_MPa", "uz_centre_mm", "taux_elu_max", "taux_els",
             "K", "K_ELS", "cout_kg", "ok_elu", "ok_els", "ok"])


def cout_depuis_mesures(config, vm_mpa: list[float], uz_mm: float) -> dict:
    """Taux + cout a partir des mesures GSA d'une configuration (pure)."""
    masse = mo.masse_kg(config)
    taux_elu = [v / mo.FY for v in vm_mpa]
    taux_els = abs(uz_mm) / mo.FLECHE_LIM_MM
    c = cout_configuration(masse, taux_elu, [], [taux_els], PARAMS)
    ok_elu = max(taux_elu) <= 1.0
    ok_els = taux_els <= 1.0
    return {"masse_kg": masse, "vm_MPa": list(vm_mpa), "vm_max_MPa": max(vm_mpa),
            "uz_centre_mm": uz_mm, "taux_elu_max": max(taux_elu),
            "taux_els": taux_els, "K": c["K"], "K_ELS": c["K_ELS"],
            "cout_kg": c["cout_kg"], "ok_elu": ok_elu, "ok_els": ok_els,
            "ok": ok_elu and ok_els}


class Evaluateur:
    def __init__(self, cache: Path = FICHIER_CACHE, gsa: bool = True):
        self.cache_path = cache
        self.cache: dict[tuple, dict] = {}
        self.n_gsa = 0
        self.t_gsa = 0.0
        if cache.exists():
            with open(cache, encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter=";"):
                    cfg = tuple(int(r[f"F{k}"]) for k in range(1, 6))
                    vm = [float(r[f"vm_E{e}_MPa"]) for e in range(1, mo.N_ELEMENTS + 1)]
                    self.cache[cfg] = {"config": cfg, **cout_depuis_mesures(
                        cfg, vm, float(r["uz_centre_mm"]))}
        cache.parent.mkdir(exist_ok=True)
        nouveau = not cache.exists()
        self._f = open(cache, "a", newline="", encoding="utf-8")
        self._w = csv.writer(self._f, delimiter=";")
        if nouveau:
            self._w.writerow(CHAMPS)
        self.model = None
        if gsa:
            self.model = mo.construire(mo.ORIGINE)

    # ------------------------------------------------------------- GSA
    def _mesurer(self, config) -> tuple[list[float], float]:
        mo.poser(self.model, config)
        mo.analyser(self.model)
        res = self.model.CombinationCaseResults()[1]
        vm = contraintes_derivees_par_permutation(res, "all", POSITIONS)
        vm_mpa = [float(np.nanmax(vm[e][:, :, 3])) / 1e6
                  for e in range(1, mo.N_ELEMENTS + 1)]
        dep = res.NodeDisplacement(str(mo.NOEUD_CENTRE), None)
        uz = permutations_collection(dep[mo.NOEUD_CENTRE])[0][0].Z
        return vm_mpa, uz * 1e3

    def evaluer(self, config) -> dict:
        config = tuple(int(i) for i in config)
        if config in self.cache:
            return self.cache[config]
        if self.model is None:
            raise KeyError(f"{config} absent du cache et GSA desactive")
        t0 = time.perf_counter()
        vm, uz = self._mesurer(config)
        self.t_gsa += time.perf_counter() - t0
        self.n_gsa += 1
        r = {"config": config, **cout_depuis_mesures(config, vm, uz)}
        self.cache[config] = r
        # on ecrit les MESURES a pleine precision (repr) : le cout relu depuis
        # le cache est recalcule par la meme fonction, donc bit a bit identique
        self._w.writerow(list(config) + [mo.noms(config), repr(r["masse_kg"])]
                         + [repr(v) for v in vm]
                         + [repr(r["vm_max_MPa"]), repr(uz), repr(r["taux_elu_max"]),
                            repr(r["taux_els"]), repr(r["K"]), repr(r["K_ELS"]),
                            repr(r["cout_kg"]), int(r["ok_elu"]), int(r["ok_els"]),
                            int(r["ok"])])
        if self.n_gsa % 200 == 0:
            self._f.flush()
        return r

    def fermer(self) -> None:
        self._f.flush()
        self._f.close()
        if self.model is not None:
            self.model.Close()
            self.model = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()


if __name__ == "__main__":
    with Evaluateur() as ev:
        for cfg in [mo.ORIGINE, (15,) * 5, (14,) * 5, (16,) * 5, (23,) * 5]:
            r = ev.evaluer(cfg)
            print(f"{mo.noms(cfg):<55} masse {r['masse_kg']:6.1f} kg  VMmax "
                  f"{r['vm_max_MPa']:6.1f} MPa  Uz {r['uz_centre_mm']:7.2f} mm  "
                  f"cout {r['cout_kg']:10.1f}  {'OK' if r['ok'] else 'KO'}")
        print(f"{ev.n_gsa} analyses GSA, {ev.t_gsa / max(ev.n_gsa, 1):.3f} s/analyse")
