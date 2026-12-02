# -*- coding: utf-8 -*-
"""
Lance la descente et le genetique sur un cas, et ecrit resultats/<cas>/ :

  executions.jsonl          une ligne JSON par execution (ajoutee a la fin
                            de chacune : un calcul interrompu garde ce qui
                            est fini, et une execution deja faite est sautee)
  journal_evaluations.csv   toutes les analyses GSA reelles

    python lancer.py litt10 --graines 30
    python lancer.py ec3_10 --graines 30
    python lancer.py portique --graines 10

Une instance d'Evaluateur NEUVE par execution (aucune methode ne profite des
analyses d'une autre). Une evaluation de chauffe non chronometree ouvre
d'abord le runtime .NET / GsaAPI. La descente est deterministe : une seule
execution. Chrono = de la creation de l'evaluateur a la fin de la methode.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import cas as cs
from algos import descente, genetique
from evaluation import Evaluateur, resume


def executer(cas: cs.Cas, methode: str, graine: int | None, journal) -> dict:
    etiquette = methode if graine is None else f"{methode}_g{graine}"
    t0 = time.perf_counter()
    with Evaluateur(cas, etiquette, journal) as ev:
        r = descente(ev) if methode == "descente" else genetique(ev, graine)
        duree = time.perf_counter() - t0
        sortie = {"cas": cas.nom, "etiquette": etiquette, "methode": methode,
                  "graine": graine, "duree_s": duree, "n_gsa": ev.n_gsa,
                  "n_demandes": ev.n_demandes, "t_gsa_s": ev.t_gsa,
                  "final": resume(cas, r["final"]),
                  "meilleur_admissible": resume(cas, r["meilleur_admissible"]),
                  "trace": [list(x) for x in ev.trace],
                  "itineraire": [[list(d), ph, n] for d, ph, n in ev.itineraire]}
        for cle in ("generations", "historique", "n_essais"):
            if cle in r:
                sortie[cle] = r[cle]
    ma = sortie["meilleur_admissible"]
    unite = cas.unite_masse
    masse = (ma["masse_kg"] / cs.LB if unite == "lb" else ma["masse_kg"]) if ma else None
    print(f"--- {etiquette} : {duree:.1f} s, {ev.n_gsa} analyses, meilleur admissible "
          f"{masse:,.2f} {unite}" if ma else f"--- {etiquette} : aucun admissible", flush=True)
    return sortie


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("cas", choices=cs.CAS)
    ap.add_argument("--graines", type=int, default=10)
    a = ap.parse_args()
    cas = cs.charger(a.cas)
    sortie = cs.ICI / "resultats" / cas.nom
    sortie.mkdir(parents=True, exist_ok=True)
    fichier = sortie / "executions.jsonl"
    faits = set()
    if fichier.exists():
        faits = {json.loads(l)["etiquette"] for l in fichier.read_text(encoding="utf-8").splitlines() if l}
    journal = sortie / "journal_evaluations.csv"
    with Evaluateur(cas, "chauffe") as ev:
        ev.evaluer((cas.n_sections - 1,) * cas.n_familles)
    a_faire = [("descente", None)] + [("genetique", g) for g in range(a.graines)]
    for methode, graine in a_faire:
        etiquette = methode if graine is None else f"{methode}_g{graine}"
        if etiquette in faits:
            continue
        r = executer(cas, methode, graine, journal)
        with open(fichier, "a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False, default=float) + "\n")


if __name__ == "__main__":
    main()
