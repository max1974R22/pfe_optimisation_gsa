# -*- coding: utf-8 -*-
"""
Campagne de nuit sur les deux poutres de 48 m FINAL (Pratt, Vierendeel), avec
les memes cinq cas, les memes criteres (`cas_treillis.py`), les memes
algorithmes et les memes reglages que la campagne du portique 10 etages
(`Etude FINAL 10 etages/algos_final.py`).

POINT DE DEPART (un par modele) : une meme IPE pour toutes les familles, la
plus LEGERE qui soit admissible, trouvee par un balayage des 56 sections
(journalise : resultats/<modele>/scan_uniforme.jsonl).

POUR CHAQUE MODELE
  descente de gradient, profondeurs 1, 2, 3, 5, 10 (deterministe : 1 execution) ;
  genetique, N graines (0..N-1).

SORTIES (resultats/)
  <modele>/scan_uniforme.jsonl, <modele>/depart_uniforme.json
  <modele>/<etiquette>/evaluations.jsonl   TOUTES les analyses GSA
  <modele>/<etiquette>/resultat.json       bilan (marqueur « fait »)
  logs/<modele>_<etiquette>.log
  synthese.csv                             une ligne par execution terminee

Une execution = un processus, un evaluateur neuf, une evaluation de chauffe
non chronometree. Relancer reprend la ou on en etait.

    python lancer.py tout --workers 10 --graines 30
    python lancer.py synthese
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
# FINAL_RESULTATS : autre dossier de sortie (essais a budget reduit, cf.
# FINAL_ITER_MAX / FINAL_GEN_MAX dans algos_final.py)
RES = Path(os.environ.get("FINAL_RESULTATS", ICI / "resultats"))
MODELES = ("pratt", "vierendeel")
PROFONDEURS = (1, 2, 3, 5, 10)


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=float)


def _etiquette(methode: str, param: int) -> str:
    return f"{methode}_p{param}" if methode == "gradient" else f"{methode}_g{param}"


# ------------------------------------------------------------------ depart
def preparer(modele: str) -> dict:
    """Balaye les 56 IPE uniformes, choisit la plus legere admissible."""
    import cas_treillis as ct
    dossier = RES / modele
    cible = dossier / "depart_uniforme.json"
    if cible.exists():
        return json.loads(cible.read_text(encoding="utf-8"))
    dossier.mkdir(parents=True, exist_ok=True)
    cas = ct.charger(modele)
    journal = dossier / "scan_uniforme.jsonl"
    if journal.exists():
        journal.unlink()
    lignes = []
    with ct.EvaluateurTreillis(cas, "scan_uniforme", journal) as ev:
        for i in range(cas.n_sections):
            ev.phase = f"uniforme {cas.catalogue[i]['nom']}"
            lignes.append((i, ev.evaluer((i,) * cas.n_familles)))
    admissibles = [(r["masse_kg"], i) for i, r in lignes if r["ok"]]
    if not admissibles:
        raise RuntimeError(f"{modele} : aucune section uniforme admissible")
    _m, i = min(admissibles)
    r = dict(lignes)[i]
    out = {"design": [i] * cas.n_familles, "section": cas.catalogue[i]["nom"],
           "masse_kg": r["masse_kg"], "ok": r["ok"],
           "motif": "plus legere section uniforme admissible",
           "n_admissibles": len(admissibles), "gouvernant": r["critere_gouvernant"],
           "taux_max": r["taux_max"]}
    cible.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{modele} : depart uniforme {out['section']} ({out['masse_kg']:,.0f} kg, "
          f"{len(admissibles)} sections uniformes admissibles sur {cas.n_sections})",
          flush=True)
    return out


# ------------------------------------------------------------------ une execution
def executer(modele: str, methode: str, param: int) -> None:
    import cas_treillis as ct
    from algos_final import descente_gradient, genetique
    from evaluation import resume
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    etiquette = _etiquette(methode, param)
    dossier = RES / modele / etiquette
    dossier.mkdir(parents=True, exist_ok=True)
    journal = dossier / "evaluations.jsonl"
    if journal.exists():
        journal.unlink()                       # execution interrompue : on refait tout
    cas = ct.charger(modele)
    d0 = tuple(json.loads((RES / modele / "depart_uniforme.json")
                          .read_text(encoding="utf-8"))["design"])
    with ct.EvaluateurTreillis(cas, "chauffe") as ev:   # ouvre .NET / GsaAPI, non chronometre
        ev.evaluer(d0)
    t0 = time.perf_counter()
    with ct.EvaluateurTreillis(cas, etiquette, journal) as ev:
        if methode == "gradient":
            r = descente_gradient(ev, d0, param)
        else:
            r = genetique(ev, param, d0)
        duree = time.perf_counter() - t0
        sortie = {"cas": cas.nom, "modele": modele, "depart": "uniforme",
                  "design_depart": list(d0), "noms_depart": cas.noms(d0),
                  "etiquette": etiquette, "methode": methode, "parametre": param,
                  "duree_s": duree, "n_gsa": ev.n_gsa, "n_demandes": ev.n_demandes,
                  "t_gsa_s": ev.t_gsa, "n_echecs": ev.n_echecs,
                  "final": resume(cas, r["final"]),
                  "meilleur_admissible": resume(cas, r["meilleur_admissible"]),
                  "trace": [list(x) for x in ev.trace],
                  "itineraire": [[list(d), ph, n] for d, ph, n in ev.itineraire]}
        for cle in ("generations", "iterations", "historique"):
            if cle in r:
                sortie[cle] = r[cle]
    tmp = dossier / "resultat.json.tmp"
    tmp.write_text(_json(sortie), encoding="utf-8")
    tmp.replace(dossier / "resultat.json")
    ma = sortie["meilleur_admissible"]
    print(f"--- {modele}/{etiquette} : {duree:.0f} s, {ev.n_gsa} analyses, "
          + (f"meilleur admissible {ma['masse_kg']:,.0f} kg" if ma else "aucun admissible"),
          flush=True)


# ------------------------------------------------------------------ campagne
def taches(graines: int, profondeurs=PROFONDEURS) -> list[tuple[str, str, int]]:
    out = []
    for mo in MODELES:
        out += [(mo, "gradient", p) for p in sorted(profondeurs, reverse=True)]
    for g in range(graines):
        for mo in MODELES:
            out.append((mo, "genetique", g))
    return out


def fait(modele: str, methode: str, param: int) -> bool:
    return (RES / modele / _etiquette(methode, param) / "resultat.json").exists()


def tout(workers: int, graines: int, profondeurs=PROFONDEURS) -> None:
    for mo in MODELES:
        preparer(mo)
    a_faire = [t for t in taches(graines, profondeurs) if not fait(*t)]
    print(f"{len(a_faire)} executions a faire, {workers} en parallele", flush=True)
    (RES / "logs").mkdir(parents=True, exist_ok=True)
    en_cours: list[tuple[subprocess.Popen, tuple, object]] = []
    t0 = time.time()
    while a_faire or en_cours:
        while a_faire and len(en_cours) < workers:
            mo, methode, param = a_faire.pop(0)
            etiq = _etiquette(methode, param)
            log = open(RES / "logs" / f"{mo}_{etiq}.log", "w", encoding="utf-8")
            p = subprocess.Popen([sys.executable, str(Path(__file__)), "job", mo, methode,
                                  str(param)], cwd=str(ICI), stdout=log,
                                 stderr=subprocess.STDOUT,
                                 env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            en_cours.append((p, (mo, methode, param), log))
            print(f"[{time.time() - t0:7.0f} s] lance {mo}/{etiq}", flush=True)
        time.sleep(5)
        for item in list(en_cours):
            p, t, log = item
            if p.poll() is not None:
                log.close()
                en_cours.remove(item)
                etat = "ok" if p.returncode == 0 and fait(*t) else f"ECHEC ({p.returncode})"
                print(f"[{time.time() - t0:7.0f} s] fini {t[0]}/{_etiquette(t[1], t[2])} : "
                      f"{etat}", flush=True)
    synthese()


def synthese() -> None:
    lignes = []
    for f in sorted(RES.glob("*/*/resultat.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        ma = r["meilleur_admissible"]
        lignes.append({
            "modele": r["modele"], "methode": r["methode"], "parametre": r["parametre"],
            "n_gsa": r["n_gsa"], "n_demandes": r["n_demandes"], "duree_s": round(r["duree_s"]),
            "n_echecs": r.get("n_echecs", 0),
            "generations_ou_iterations": r.get("generations", r.get("iterations")),
            "depart": " ".join(r["noms_depart"][:1]) + " partout",
            "meilleur_admissible_kg": round(ma["masse_kg"], 1) if ma else "",
            "gouvernant": ma["critere_gouvernant"] if ma else "",
            "taux_max": round(ma["taux_max"], 4) if ma else "",
            "design": " ".join(ma["noms"]) if ma else "",
            "final_kg": round(r["final"]["masse_kg"], 1), "final_ok": r["final"]["ok"],
            "final_cout_kg": (round(r["final"]["cout_kg"], 1)
                              if math.isfinite(r["final"]["cout_kg"]) else "inf")})
    if not lignes:
        print("aucune execution terminee")
        return
    with open(RES / "synthese.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]), delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    print(f"synthese : {len(lignes)} executions -> {RES / 'synthese.csv'}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("tout")
    a.add_argument("--workers", type=int, default=10)
    a.add_argument("--graines", type=int, default=30)
    a.add_argument("--profondeurs", type=int, nargs="+", default=list(PROFONDEURS))
    p = sp.add_parser("preparer")
    p.add_argument("modele", choices=MODELES)
    sp.add_parser("synthese")
    j = sp.add_parser("job")
    j.add_argument("modele", choices=MODELES)
    j.add_argument("methode", choices=("gradient", "genetique"))
    j.add_argument("param", type=int)
    args = ap.parse_args()
    if args.cmd == "tout":
        tout(args.workers, args.graines, tuple(args.profondeurs))
    elif args.cmd == "preparer":
        preparer(args.modele)
    elif args.cmd == "synthese":
        synthese()
    else:
        executer(args.modele, args.methode, args.param)


if __name__ == "__main__":
    main()
