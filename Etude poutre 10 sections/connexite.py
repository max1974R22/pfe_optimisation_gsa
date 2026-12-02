# -*- coding: utf-8 -*-
"""
Connexite du domaine admissible AUTOUR DE L'OPTIMUM, verifiee dans GSA.

Question : peut-on aller de l'origine (IPE200 partout) a l'optimum global en ne
changeant qu'UNE famille d'UN cran de catalogue a la fois, sans jamais quitter
le domaine admissible (ELU + ELS) ?

Le solveur Python d'`optimum.py` repond sur les 8 millions de points, mais
l'optimum est par nature SUR la frontiere (taux ~ 0,997) : a 1,7 % d'erreur
pres, son etiquette de composante n'est pas fiable. On repond donc dans GSA :

  parcours « meilleur d'abord » depuis l'optimum, oriente vers l'origine (on
  developpe d'abord la configuration la plus proche de l'origine en nombre de
  crans) ; pour chaque configuration admissible (GSA), ses 10 voisines (une
  famille +-1 cran) sont evaluees dans GSA et ajoutees si elles sont
  admissibles.

Si le parcours s'epuise sans atteindre l'origine, la composante de l'optimum
est ENTIEREMENT enumeree dans GSA (resultat exact, aucun solveur approche) et
l'optimum est isole de l'origine. Le parcours s'arrete s'il atteint l'origine
(chemin trouve, reconstruit et ecrit) ou depasse PLAFOND configurations.

    venv\\Scripts\\python.exe "Etude poutre 10 sections\\connexite.py"
"""
from __future__ import annotations

import json
import sys
import time
import heapq
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import modele as mo  # noqa: E402
from evaluation import Evaluateur  # noqa: E402

PLAFOND = 20_000
SORTIE = mo.RESULTATS / "connexite_optimum.json"


def voisines(cfg):
    for f in range(mo.N_FAMILLES):
        for d in (-1, 1):
            i = cfg[f] + d
            if 0 <= i < mo.N_SECTIONS:
                c = list(cfg)
                c[f] = i
                yield tuple(c)


def chemin_mouvements_libres(depart) -> tuple[list, int]:
    """Second voisinage, celui de la DESCENTE : une famille peut prendre
    N'IMPORTE QUELLE autre section en un mouvement (deplacement parallele a un
    axe, de longueur quelconque). Recherche « meilleur d'abord » dans GSA
    depuis l'optimum vers l'origine (heuristique : nombre de familles
    differentes de l'origine), en ne passant QUE par des configurations
    admissibles. Renvoie le chemin origine -> optimum [(config, masse)] (vide
    si non trouve sous le plafond) et le nombre de configurations evaluees."""
    import heapq
    with Evaluateur() as ev:
        def h(c):
            return sum(1 for i in c if i != 0)
        parent = {depart: None}
        tas = [(h(depart), 0, depart)]
        vus = 0
        while tas and len(parent) < PLAFOND:
            _, g, c = heapq.heappop(tas)
            if c == mo.ORIGINE:
                chemin = []
                while c is not None:
                    chemin.append((c, ev.evaluer(c)["masse_kg"]))
                    c = parent[c]
                return chemin, vus
            for f in range(mo.N_FAMILLES):
                for i in range(mo.N_SECTIONS):
                    if i == c[f]:
                        continue
                    v = list(c)
                    v[f] = i
                    v = tuple(v)
                    if v in parent:
                        continue
                    vus += 1
                    if ev.evaluer(v)["ok"]:
                        parent[v] = c
                        heapq.heappush(tas, (h(v) + g + 1, g + 1, v))
    return [], vus


def main() -> None:
    opt = json.loads((mo.RESULTATS / "optimum.json").read_text(encoding="utf-8"))
    depart = tuple(opt["optimum_config"])
    t0 = time.perf_counter()
    with Evaluateur() as ev:
        assert ev.evaluer(depart)["ok"]
        parent = {depart: None}
        tas = [(sum(depart), depart)]
        atteint = False
        while tas and len(parent) < PLAFOND:
            _, c = heapq.heappop(tas)
            if c == mo.ORIGINE:
                atteint = True
                break
            for v in voisines(c):
                if v not in parent and ev.evaluer(v)["ok"]:
                    parent[v] = c
                    heapq.heappush(tas, (sum(v), v))
        n_gsa = ev.n_gsa
        composante = list(parent)
        masses = sorted(ev.evaluer(c)["masse_kg"] for c in composante)
        plus_lourde = max(composante, key=lambda c: ev.evaluer(c)["masse_kg"])
    chemin = []
    if atteint:
        c = mo.ORIGINE
        while c is not None:
            chemin.append(c)
            c = parent[c]
    chemin_libre, n_libre = chemin_mouvements_libres(depart)
    res = {
        "optimum": mo.noms(depart),
        "origine_atteinte": atteint,
        "composante_enumeree_entierement": (not atteint) and len(parent) < PLAFOND,
        # taille de la composante si elle a ete enumeree entierement, sinon
        # nombre de configurations admissibles visitees avant d'atteindre l'origine
        "taille_composante": len(composante),
        "masse_min_kg": masses[0], "masse_max_kg": masses[-1],
        "configuration_la_plus_lourde": mo.noms(plus_lourde),
        "chemin_origine_optimum": [mo.noms(c) for c in chemin],
        "nouvelles_analyses_gsa": n_gsa,
        "voisinage_libre_chemin_origine_optimum": [
            {"sections": mo.noms(c), "masse_kg": m} for c, m in chemin_libre],
        "voisinage_libre_configurations_evaluees": n_libre,
    }
    SORTIE.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    print(f"termine en {time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
