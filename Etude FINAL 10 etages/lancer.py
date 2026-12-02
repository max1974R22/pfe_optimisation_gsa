# -*- coding: utf-8 -*-
"""
Campagne de nuit sur le portique 10 etages FINAL (5 cas de charge).

DEUX POINTS DE DEPART
  pezeshk    le design publie de Pezeshk et al. (2000), celui du modele ;
  uniforme   une meme section W pour les 9 familles : la plus LEGERE qui soit
             admissible (la « meilleure section uniforme », un dimensionnement
             rationalise). Trouvee par un balayage des 252 sections, journalise
             en entier (resultats/scan_uniforme.jsonl).

POUR CHAQUE DEPART
  descente de gradient, profondeur 1, 2 et 3 (deterministe : 1 execution) ;
  genetique, N graines (0..N-1).

SORTIES (resultats/)
  scan_uniforme.jsonl, depart_uniforme.json
  <depart>/<etiquette>/evaluations.jsonl   TOUTES les analyses GSA de
                                           l'execution, une ligne chacune
  <depart>/<etiquette>/resultat.json       bilan de l'execution (ecrit a la
                                           fin : c'est le marqueur « fait »)
  logs/<depart>_<etiquette>.log            sortie console de l'execution
  synthese.csv                             une ligne par execution terminee

Chaque execution tourne dans son PROPRE processus, avec un evaluateur neuf
(aucune methode ne profite des analyses d'une autre) ; une evaluation de
chauffe non chronometree ouvre d'abord GsaAPI. Relancer la commande reprend
la ou on en etait : les executions terminees sont sautees, une execution
interrompue est refaite depuis le debut.

    python lancer.py tout --workers 8 --graines 30
    python lancer.py tout --workers 2 --graines 0 --profondeurs 5 10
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
PROFONDEURS = (1, 2, 3)
PEZESHK = ["W360x410x347", "W360x410x262", "W360x410x237", "W360x370x147", "W310x310x117",
           "W840x295x176", "W760x265x134", "W690x250x125", "W610x180x82"]


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=float)


# ------------------------------------------------------------------ departs
def preparer() -> dict:
    """Balaye les 252 sections uniformes, choisit la plus legere admissible."""
    import cas_final as cf
    cible = RES / "depart_uniforme.json"
    if cible.exists():
        return json.loads(cible.read_text(encoding="utf-8"))
    RES.mkdir(parents=True, exist_ok=True)
    cas = cf.charger()
    journal = RES / "scan_uniforme.jsonl"
    if journal.exists():
        journal.unlink()
    lignes = []
    with cf.EvaluateurFinal(cas, "scan_uniforme", journal) as ev:
        for i in range(cas.n_sections):
            ev.phase = f"uniforme {cas.catalogue[i]['nom']}"
            r = ev.evaluer((i,) * cas.n_familles)
            lignes.append((i, r))
    admissibles = [(r["masse_kg"], i) for i, r in lignes if r["ok"]]
    if admissibles:
        _m, i = min(admissibles)
        motif = "plus legere section uniforme admissible"
    else:
        _c, i = min((r["cout_kg"], i) for i, r in lignes)
        motif = "aucune section uniforme admissible : plus petit cout"
    r = dict(lignes)[i]
    out = {"design": [i] * cas.n_familles, "section": cas.catalogue[i]["nom"],
           "masse_kg": r["masse_kg"], "ok": r["ok"], "motif": motif,
           "n_admissibles": len(admissibles), "gouvernant": r["critere_gouvernant"],
           "taux_max": r["taux_max"]}
    cible.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"depart uniforme : {out['section']} ({out['masse_kg']:,.0f} kg, {motif}, "
          f"{len(admissibles)} sections uniformes admissibles)", flush=True)
    return out


def depart(nom: str, cas) -> tuple[int, ...]:
    import cas_final as cf
    if nom == "pezeshk":
        return tuple(cf.indice(cas, n) for n in PEZESHK)
    return tuple(json.loads((RES / "depart_uniforme.json").read_text(encoding="utf-8"))["design"])


# ------------------------------------------------------------------ une execution
def executer(nom_depart: str, methode: str, param: int) -> None:
    import cas_final as cf
    from algos_final import descente_gradient, genetique
    from evaluation import resume
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    etiquette = f"{methode}_p{param}" if methode == "gradient" else f"{methode}_g{param}"
    dossier = RES / nom_depart / etiquette
    dossier.mkdir(parents=True, exist_ok=True)
    journal = dossier / "evaluations.jsonl"
    if journal.exists():
        journal.unlink()                       # execution interrompue : on refait tout
    cas = cf.charger()
    d0 = depart(nom_depart, cas)
    with cf.EvaluateurFinal(cas, "chauffe") as ev:   # ouvre .NET / GsaAPI, non chronometre
        ev.evaluer(d0)
    t0 = time.perf_counter()
    with cf.EvaluateurFinal(cas, etiquette, journal) as ev:
        if methode == "gradient":
            r = descente_gradient(ev, d0, param)
        else:
            r = genetique(ev, param, d0)
        duree = time.perf_counter() - t0
        sortie = {"cas": cas.nom, "depart": nom_depart, "design_depart": list(d0),
                  "noms_depart": cas.noms(d0), "etiquette": etiquette, "methode": methode,
                  "parametre": param, "duree_s": duree, "n_gsa": ev.n_gsa,
                  "n_demandes": ev.n_demandes, "t_gsa_s": ev.t_gsa, "n_echecs": ev.n_echecs,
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
    print(f"--- {nom_depart}/{etiquette} : {duree:.0f} s, {ev.n_gsa} analyses, "
          + (f"meilleur admissible {ma['masse_kg']:,.0f} kg" if ma else "aucun admissible"),
          flush=True)


# ------------------------------------------------------------------ campagne
def taches(graines: int, profondeurs=PROFONDEURS) -> list[tuple[str, str, int]]:
    out = []
    for d in ("pezeshk", "uniforme"):
        out += [(d, "gradient", p) for p in sorted(profondeurs, reverse=True)]
    for g in range(graines):
        for d in ("pezeshk", "uniforme"):
            out.append((d, "genetique", g))
    return out


def fait(d: str, methode: str, param: int) -> bool:
    etiq = f"{methode}_p{param}" if methode == "gradient" else f"{methode}_g{param}"
    return (RES / d / etiq / "resultat.json").exists()


def tout(workers: int, graines: int, profondeurs=PROFONDEURS) -> None:
    preparer()
    a_faire = [t for t in taches(graines, profondeurs) if not fait(*t)]
    print(f"{len(a_faire)} executions a faire, {workers} en parallele", flush=True)
    (RES / "logs").mkdir(parents=True, exist_ok=True)
    en_cours: list[tuple[subprocess.Popen, tuple, object]] = []
    t0 = time.time()
    while a_faire or en_cours:
        while a_faire and len(en_cours) < workers:
            d, methode, param = a_faire.pop(0)
            etiq = f"{methode}_p{param}" if methode == "gradient" else f"{methode}_g{param}"
            log = open(RES / "logs" / f"{d}_{etiq}.log", "w", encoding="utf-8")
            p = subprocess.Popen([sys.executable, str(Path(__file__)), "job", d, methode,
                                  str(param)], cwd=str(ICI), stdout=log,
                                 stderr=subprocess.STDOUT,
                                 env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            en_cours.append((p, (d, methode, param), log))
            print(f"[{time.time() - t0:7.0f} s] lance {d}/{etiq}", flush=True)
        time.sleep(5)
        for item in list(en_cours):
            p, t, log = item
            if p.poll() is not None:
                log.close()
                en_cours.remove(item)
                etat = "ok" if p.returncode == 0 and fait(*t) else f"ECHEC ({p.returncode})"
                print(f"[{time.time() - t0:7.0f} s] fini {t[0]}/{t[1]} {t[2]} : {etat}",
                      flush=True)
    synthese()


def synthese() -> None:
    lignes = []
    for f in sorted(RES.glob("*/*/resultat.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        ma = r["meilleur_admissible"]
        lignes.append({
            "depart": r["depart"], "methode": r["methode"], "parametre": r["parametre"],
            "n_gsa": r["n_gsa"], "n_demandes": r["n_demandes"], "duree_s": round(r["duree_s"]),
            "n_echecs": r.get("n_echecs", 0),
            "generations_ou_iterations": r.get("generations", r.get("iterations")),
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
    a.add_argument("--workers", type=int, default=8)
    a.add_argument("--graines", type=int, default=30)
    a.add_argument("--profondeurs", type=int, nargs="+", default=list(PROFONDEURS),
                   help="profondeurs de la descente de gradient (defaut 1 2 3)")
    sp.add_parser("preparer")
    sp.add_parser("synthese")
    j = sp.add_parser("job")
    j.add_argument("depart", choices=("pezeshk", "uniforme"))
    j.add_argument("methode", choices=("gradient", "genetique"))
    j.add_argument("param", type=int)
    args = ap.parse_args()
    if args.cmd == "tout":
        tout(args.workers, args.graines, tuple(args.profondeurs))
    elif args.cmd == "preparer":
        preparer()
    elif args.cmd == "synthese":
        synthese()
    else:
        executer(args.depart, args.methode, args.param)


if __name__ == "__main__":
    main()
