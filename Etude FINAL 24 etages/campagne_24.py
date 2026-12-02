# -*- coding: utf-8 -*-
"""
Comparaison descente / genetique / reseau de neurones sur le portique 24
etages (168 barres), decoupe en 20 puis 60 familles.

PROTOCOLE, FIGE AVANT LANCEMENT
  Regle commune   toutes les methodes connaissent le meme depart C0 (la plus
                  legere section uniforme admissible, 252 analyses, a ajouter
                  a toutes). Resultat = meilleur design admissible au sens de
                  GSA, C0 compris : aucune methode ne « echoue », elle peut
                  seulement ne pas ameliorer C0.
  Indicateur      masse a budget d'analyses GSA egal (N + 100 du reseau :
                  356, 1 124, 4 196 ; puis 10 000 et plus) ; le temps vient en
                  second, les mesures etant faites a charge variable.
  Descente        la meilleure pente sur toutes les familles, p = 1, 3 et 10,
                  toutes presentees (aucun choix a posteriori). Elle coute de
                  l'ordre de 2 x familles^2 x crans a parcourir analyses quelle
                  que soit p : arret au budget de 20 000 analyses ou 14 h, avec
                  le meilleur design vu.
  Genetique       (a) reglages des campagnes FINAL (population 50, 200
                  generations au plus, 5 graines) ; (b) dimensionne pour
                  chaque budget B : population round(sqrt(B)), arret a B
                  analyses, 5 graines. Une population de 50 tronquee a 356
                  analyses ne ferait que 7 generations.
  Duree           environ 2 s par analyse avec 12 processus : la grille
                  (budgets, graines, plans) est dimensionnee pour ~17 h.
  Reseau          architecture 3x128 fixee a l'avance (la profondeur n'a pas
                  d'effet net dans l'etude precedente), reglages de Mai et al.
                  (2021) sans dropout, 1 000 epoques. Plans Sobol (tout le
                  catalogue) et local (+-10 % du catalogue autour de C0), 10
                  plans independants par methode pour N = 256 et 1 024, 3 pour
                  N = 4 096. Deux variantes de boucle : sans marge, et marge de
                  5 % sur les taux predits (les candidats retenus par le
                  reseau sont par construction les plus optimistes).
  Test zone utile designs visites par la descente et les genetiques, dans une
                  bande de masse autour du meilleur design connu : defini sans
                  le taux vrai et par plusieurs sources.

Les fonctions reseau sont celles de l'etude « Etude FINAL surrogate ».

RESULTATS hors OneDrive (journaux de plusieurs Go, ecrits en continu) ;
`python campagne_24.py exporter` copie syntheses et journaux compresses dans
`resultats/`.

REPRISE : relancer reprend. Une execution interrompue rejoue ses analyses
depuis son journal, sans refaire GSA. Un fichier STOP dans le dossier de
resultats arrete de lancer de nouvelles taches.

    python campagne_24.py tout --workers 12
    python campagne_24.py synthese
    python campagne_24.py exporter
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
TEST = os.environ.get("F24_TEST") == "1"
RES = Path(os.environ.get("F24_RESULTATS", Path.home() / "PFE_calculs" / "final24"))
os.environ["FS_RESULTATS"] = str(RES / "surrogate")
os.environ.setdefault("F24_MODELES", str(RES / "modeles"))
if TEST:
    os.environ["FS_TEST"] = "1"
    os.environ.setdefault("FINAL_GEN_MAX", "2")
os.environ.setdefault("FINAL_ITER_MAX", "1000000")
for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(v, "1")

sys.path.insert(0, str(ROOT / "Etude FINAL surrogate"))
import etude as e  # noqa: E402
import lancer as ls  # noqa: E402  (celui de l'etude surrogate)

MODELES = ("f24_20", "f24_60")
PROFONDEURS = (1, 3, 10)
GRAINES = 2 if TEST else 5
BUDGET_DESCENTE = 30 if TEST else 20000     # analyses
BUDGET_S_DESCENTE = 300 if TEST else 14 * 3600
ARCHITECTURE = "3x128"
PROFIL = "sans_dropout"
MARGES = (0.0, 0.05)
METHODES = ("sobol", "local")
REPS = 2 if TEST else 10
REPS_GRANDS = 1 if TEST else 3              # plans a 4 096 points
BANDE_MASSE = (0.95, 1.30)                  # test zone utile, autour du meilleur connu
ESSAIS_MAX = 3

e.MODELES = MODELES
e.METHODES_GSA = METHODES
e.METHODES = METHODES
e.EMBOITEES = METHODES
e.TAILLES = (32, 64) if TEST else (256, 1024, 4096)
e.REPLICATS = REPS
e.N_TEST_UNIFORME = 64 if TEST else 1000
e.N_TEST_JOURNAUX = 64 if TEST else 1000
e.DEPARTS = {m: RES / "algos" / m / "depart_uniforme.json" for m in MODELES}
e.JOURNAUX = {m: [RES / "algos" / m] for m in MODELES}
BUDGETS_RESEAU = tuple(n + (ls.TOURS * ls.K_VERIF) for n in e.TAILLES)
BUDGETS_COMPARES = BUDGETS_RESEAU + (10000, 20000, 30000)


def tailles_du_plan(rep: int) -> tuple[int, ...]:
    return e.TAILLES if rep < REPS_GRANDS else e.TAILLES[:-1]


def _c24():
    if str(ICI) not in sys.path:
        sys.path.insert(0, str(ICI))
    import cas_24 as c24
    return c24


def ouvrir(modele: str):
    c24 = _c24()
    import cas_final as cf
    return c24.charger(modele), c24.Evaluateur24, cf


ls.ouvrir = ouvrir


def _etiquette(methode: str, param: int) -> str:
    return f"gradient_p{param}" if methode == "gradient" else f"{methode}_g{param}"


def _ecrire_json(chemin: Path, obj) -> None:
    tmp = chemin.with_suffix(chemin.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, default=float), encoding="utf-8")
    tmp.replace(chemin)


# ------------------------------------------------------------------ preparation
def job_prep(modele: str) -> None:
    c24 = _c24()
    import cas_final as cf
    dossier = RES / "algos" / modele
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / "depart_uniforme.json"
    cas = c24.charger(modele)
    if not cible.exists():
        with c24.Evaluateur24(cas, "scan_uniforme", dossier / "scan_uniforme.jsonl", reprendre=True) as ev:
            lignes = []
            for i in range(cas.n_sections):
                ev.phase = f"uniforme {cas.catalogue[i]['nom']}"
                lignes.append((i, ev.evaluer((i,) * cas.n_familles)))
        admissibles = [(r["masse_kg"], i) for i, r in lignes if r["ok"]]
        if not admissibles:
            raise RuntimeError(f"{modele} : aucune section uniforme admissible, le protocole suppose C0 admissible")
        _m, i = min(admissibles)
        r = dict(lignes)[i]
        _ecrire_json(cible, {"design": [i] * cas.n_familles, "section": cas.catalogue[i]["nom"],
                             "masse_kg": r["masse_kg"], "ok": r["ok"],
                             "motif": "plus legere section uniforme admissible",
                             "n_admissibles": len(admissibles), "n_analyses_balayage": cas.n_sections,
                             "gouvernant": r["critere_gouvernant"], "taux_max": r["taux_max"]})
    dm = e.dossier_modele(modele)
    dm.mkdir(parents=True, exist_ok=True)
    if not (dm / "meta.json").exists():
        dep = tuple(json.loads(cible.read_text(encoding="utf-8"))["design"])
        with c24.Evaluateur24(cas, "meta") as ev:
            res = ev.evaluer(dep)
            ligne = cf._synthese(cas, res, ev._dernier_par_cas)
        sorties = [{"genre": "famille", "famille": f, "critere": c}
                   for c in ("elu", "stab", "membre") for f in cas.familles
                   if c in ligne["familles"][f]]
        sorties += [{"genre": "els", "critere": c} for c in ligne["els_max"]]
        _ecrire_json(dm / "meta.json", {
            "modele": modele, "familles": list(cas.familles), "noms_familles": list(cas.familles.values()),
            "catalogue": [{k: s[k] for k in ("nom", "masse_kg_m", "aire_m2", "Iyy_m4", "Izz_m4")}
                          for s in cas.catalogue],
            "longueurs_m": [cas.longueurs_m[f] for f in cas.familles],
            "depart": list(dep), "masse_depart_kg": res["masse_kg"], "sorties": sorties})


# ------------------------------------------------------------------ descente, genetiques
def reglages_genetique(methode: str) -> tuple[dict | None, int | None]:
    """(reglages, budget d'analyses) : `genetique` = campagnes FINAL ;
    `genetiqueB<budget>` = dimensionne pour ce budget, arret au budget."""
    if methode == "genetique":
        return None, None
    b = int(methode.removeprefix("genetiqueB"))
    return {"population": max(10, round(math.sqrt(b))), "generations": 10 ** 7, "stagnation": 10 ** 7}, b


def job_algo(modele: str, methode: str, param: int) -> None:
    c24 = _c24()
    from algos_final import descente_gradient, genetique
    etiq = _etiquette(methode, param)
    dossier = RES / "algos" / modele / etiq
    dossier.mkdir(parents=True, exist_ok=True)
    cas = c24.charger(modele)
    d0 = tuple(json.loads(e.DEPARTS[modele].read_text(encoding="utf-8"))["design"])
    with c24.Evaluateur24(cas, "chauffe") as ev:      # ouvre .NET / GsaAPI, non chronometre
        ev.evaluer(d0)
    reglages, budget = None, (None, None)
    if methode == "gradient":
        budget = (BUDGET_DESCENTE, BUDGET_S_DESCENTE)
    else:
        reglages, b = reglages_genetique(methode)
        budget = (b, None)
    with c24.Evaluateur24(cas, etiq, dossier / "evaluations.jsonl", budget_gsa=budget[0],
                          budget_s=budget[1], reprendre=True) as ev:
        arret, r = "convergence", {}
        try:
            r = descente_gradient(ev, d0, param) if methode == "gradient" else genetique(ev, param, d0, reglages)
        except c24.BudgetEpuise as ex:
            arret = f"budget ({ex})"
        sortie = {"modele": modele, "cas": cas.nom, "etiquette": etiq, "methode": methode, "parametre": param,
                  "reglages": reglages, "design_depart": list(d0), "arret": arret,
                  "duree_s": ev.trace[-1][0] if ev.trace else 0.0, "n_gsa": ev.n_gsa,
                  "n_demandes": ev.n_demandes, "n_rejoues": ev.n_rejoues, "t_gsa_s": ev.t_gsa,
                  "n_echecs": ev.n_echecs, "n_reprises": ev.n_reprises,
                  "meilleur_admissible": c24.resume(cas, ev.meilleur_admissible),
                  "final": c24.resume(cas, r.get("final"))}
        for cle in ("generations", "iterations", "historique"):
            if cle in r:
                sortie[cle] = r[cle]
    _ecrire_json(dossier / "resultat.json", sortie)
    ma = sortie["meilleur_admissible"]
    print(f"--- {modele}/{etiq} : {sortie['duree_s']:.0f} s, {sortie['n_gsa']} analyses, {arret}, "
          + (f"meilleur admissible {ma['masse_kg']:,.0f} kg" if ma else "aucun admissible"), flush=True)


# ------------------------------------------------------------------ donnees
def job_donnees(modele: str, methode: str, rep: int) -> None:
    mt = e.charger_meta(modele)
    t0 = time.perf_counter()
    if methode == "test":
        ps = {e.N_TEST_UNIFORME: e.plan_test(modele, mt)}
    else:
        ps = {n: p for n, p in e.plans(modele, methode, rep, mt).items() if n in tailles_du_plan(rep)}
    t_plan = time.perf_counter() - t0
    dossier = e.dossier_modele(modele) / f"{methode}_r{rep}"
    dossier.mkdir(parents=True, exist_ok=True)
    designs = sorted({tuple(int(i) for i in d) for p in ps.values() for d in p})
    cas, Eval, _cf = ouvrir(modele)
    with Eval(cas, f"{methode}_r{rep}", dossier / "evaluations.jsonl", reprendre=True) as ev:
        for k, d in enumerate(designs):
            ev.phase = f"point {k + 1}/{len(designs)}"
            ev.evaluer(d)
        nouveaux = ev.n_gsa - ev.n_rejoues
        bilan = {"modele": modele, "methode": methode, "replicat": rep, "n_points": len(designs),
                 "n_gsa": ev.n_gsa, "n_echecs": ev.n_echecs, "n_reprises": ev.n_reprises,
                 "duree_s": ev.trace[-1][0] if ev.trace else 0.0, "t_gsa_s": ev.t_gsa,
                 "t_moyen_s": ev.t_gsa / max(1, nouveaux), "t_plan_s": t_plan}
    if bilan["n_echecs"] > 0.01 * len(designs):
        raise RuntimeError(f"{modele}/{methode}_r{rep} : {bilan['n_echecs']} analyses en echec")
    np.savez(dossier / "plan.npz", **{f"N{n}": p for n, p in ps.items()})
    _ecrire_json(dossier / "bilan.json", bilan)


def _lire_tolerant(journal: Path, mt: dict) -> dict:
    """Comme `etude.lire_journal`, en acceptant une ligne en cours d'ecriture."""
    out = {}
    with open(journal, encoding="utf-8") as f:
        for l in f:
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if "echec" in (r.get("par_cas") or {}):
                continue
            out[tuple(r["design"])] = (e.sorties_ligne(r, mt), bool(r["ok"]), float(r["masse_kg"]),
                                       float(r["taux_max"]))
    return out


def construire_pool(modele: str) -> None:
    """Jeu de test « zone utile » : designs visites par les genetiques et les
    descentes, dans une bande de masse autour du meilleur admissible connu.
    Definition sans le taux vrai ; aucun de ces designs n'est appris ici."""
    mt = e.charger_meta(modele)
    tous = {}
    for f in sorted((RES / "algos" / modele).glob("*/evaluations.jsonl")):
        tous.update(_lire_tolerant(f, mt))
    connus = [v[2] for v in tous.values() if v[1]]
    reference = min(connus + [mt["masse_depart_kg"]])
    zone = sorted(d for d, v in tous.items()
                  if BANDE_MASSE[0] * reference <= v[2] <= BANDE_MASSE[1] * reference)
    rng = np.random.default_rng(e.graine(modele, "pool", 0))
    choix = sorted(rng.permutation(len(zone))[:e.N_TEST_JOURNAUX].tolist())
    ds = [zone[i] for i in choix]
    n_f, n_s = len(mt["familles"]), len(mt["sorties"])
    np.savez(e.dossier_modele(modele) / "pool_journaux.npz",
             test_designs=np.array(ds, dtype=int).reshape(-1, n_f),
             test_y=np.stack([tous[d][0] for d in ds]) if ds else np.zeros((0, n_s)),
             test_ok=np.array([tous[d][1] for d in ds], dtype=bool),
             test_masse=np.array([tous[d][2] for d in ds], dtype=float),
             train_designs=np.zeros((0, n_f), dtype=int), train_y=np.zeros((0, n_s)),
             train_ok=np.zeros(0, dtype=bool), train_masse=np.zeros(0))
    print(f"{modele} : {len(ds)} designs de test zone utile sur {len(zone)} dans la bande "
          f"(reference {reference:,.0f} kg)", flush=True)


# ------------------------------------------------------------------ reseau
def _une_optim(modele, methode, rep, n, marge, net0, d, mt, g, cas, Eval, cf, t_gen, t_plan):
    """La boucle de `lancer._une_optim` de l'etude surrogate, avec la regle
    commune (C0 connu, inclus dans le resultat) et une marge sur les taux."""
    from reseau import genetique_reseau
    graine = 1000 * rep + n
    n_g, n_s = len(mt["familles"]), len(mt["catalogue"])
    idx_els = [k for k, s in enumerate(mt["sorties"]) if s["genre"] == "els"]
    idx_ruine = [k for k, s in enumerate(mt["sorties"]) if s["genre"] != "els"]
    net = copy.deepcopy(net0)
    x0, y0 = g.entrees(d["designs"]), d["y"]
    x_tr, y_tr = x0[net.indices_tr], y0[net.indices_tr]

    def cout(pop: np.ndarray) -> np.ndarray:
        r = np.exp(net.predire(g.entrees(pop))) * (1.0 + marge)
        k = np.maximum(r[:, idx_ruine] - 1.0, 0.0).sum(axis=1)
        k_els = np.maximum(r[:, idx_els] - 1.0, 0.0).sum(axis=1)
        return g.masses(pop) * (1.0 + 10.0 * k) * (1.0 + 10.0 * k_els)

    vus = {tuple(int(i) for i in c) for c in d["designs"]}
    vus.add(tuple(int(i) for i in mt["depart"]))
    meilleur = (float(mt["masse_depart_kg"]), [int(v) for v in mt["depart"]], "depart")
    n_ok_plan = int(d["ok"].sum())
    if d["ok"].any():
        i = int(np.where(d["ok"])[0][np.argmin(d["masse"][d["ok"]])])
        if float(d["masse"][i]) < meilleur[0]:
            meilleur = (float(d["masse"][i]), [int(v) for v in d["designs"][i]], "plan")
    tours = []
    dossier = e.RES / "optim" / modele / f"{methode}_r{rep}"
    dossier.mkdir(parents=True, exist_ok=True)
    journal = dossier / f"N{n}_{ARCHITECTURE}_m{marge}.jsonl"
    if journal.exists():
        journal.unlink()
    with Eval(cas, f"N{n}_{ARCHITECTURE}_m{marge}", journal) as ev:
        for tour in range(1, ls.TOURS + 1):
            t0 = time.perf_counter()
            archive = genetique_reseau(cout, n_g, n_s, meilleur[1], graine + tour)
            t_ga = time.perf_counter() - t0
            classes = sorted(archive.items(), key=lambda kv: kv[1])
            choisis = []
            for cle, c in classes:
                des = tuple(int(i) for i in np.frombuffer(cle, dtype=np.int16))
                if des not in vus:
                    choisis.append((des, c))
                if len(choisis) == ls.K_VERIF:
                    break
            ev.phase = f"tour {tour}"
            t0 = time.perf_counter()
            nx, ny, n_ok = [], [], 0
            for des, _c in choisis:
                vus.add(des)
                res = ev.evaluer(des)
                ligne = json.loads(json.dumps(cf._synthese(cas, res, ev._dernier_par_cas), default=float))
                nx.append(des)
                ny.append(e.sorties_ligne(ligne, mt))
                if res["ok"]:
                    n_ok += 1
                    if res["masse_kg"] < meilleur[0]:
                        meilleur = (float(res["masse_kg"]), list(des), f"tour {tour}")
            t_gsa = time.perf_counter() - t0
            des_arr, y_new = np.array(nx, dtype=int), np.stack(ny)
            x_new = g.entrees(des_arr)
            err = float(np.abs(net.predire(x_new) - y_new).mean())
            x_tr, y_tr = np.vstack([x_tr, x_new]), np.vstack([y_tr, y_new])
            t0 = time.perf_counter()
            net.reprendre(x_tr, y_tr, 20 if e.TEST else ls.EPOQUES_REPRISE, ls.LR_REPRISE, graine + tour)
            t_rep = time.perf_counter() - t0
            tours.append({"tour": tour, "n_verifies": len(choisis), "n_admissibles": n_ok,
                          "meilleure_masse_kg": meilleur[0], "cout_reseau_meilleur": classes[0][1],
                          "n_archive": len(archive), "mae_log_verifies": err, "t_ga_s": t_ga,
                          "t_verif_gsa_s": t_gsa, "t_reentrainement_s": t_rep})
        n_echecs, n_reprises = ev.n_echecs, ev.n_reprises
    return {"modele": modele, "methode": methode, "replicat": rep, "N": n, "architecture": ARCHITECTURE,
            "profil": PROFIL, "marge": marge, "n_gsa_total": n + sum(t["n_verifies"] for t in tours),
            "meilleure_masse_kg": meilleur[0], "meilleur_design": meilleur[1],
            "meilleur_noms": [mt["catalogue"][i]["nom"] for i in meilleur[1]],
            "origine_meilleur": meilleur[2], "ameliore_depart": meilleur[2] != "depart",
            "n_admissibles_plan": n_ok_plan,
            "n_admissibles_verifies": sum(t["n_admissibles"] for t in tours),
            "t_generation_s": t_gen, "t_plan_s": t_plan,
            "t_entrainement_initial_s": net0.infos["duree_s"],
            "t_ga_total_s": sum(t["t_ga_s"] for t in tours),
            "t_verif_gsa_total_s": sum(t["t_verif_gsa_s"] for t in tours),
            "t_reentrainement_total_s": sum(t["t_reentrainement_s"] for t in tours),
            "n_echecs_gsa": n_echecs, "n_reprises_gsa": n_reprises, "tours": tours}


def job_optim(modele: str, methode: str, rep: int) -> None:
    import torch
    from reseau import ARCHITECTURES, PROFILS, Reseau, mesures
    torch.set_num_threads(1)
    mt = e.charger_meta(modele)
    g = e.Grandeurs(mt)
    tests, bilan_t = ls._bilan_test(modele, mt)
    x_tests = {k: g.entrees(v["designs"]) for k, v in tests.items()}
    data, t_gen, _reutilise, t_plan = ls._donnees(modele, methode, rep, mt, bilan_t["t_moyen_s"])
    cas, Eval, cf = ouvrir(modele)
    (e.RES / "optim").mkdir(parents=True, exist_ok=True)
    sortie = e.RES / "optim" / f"{modele}_{methode}_r{rep}.jsonl"
    faits = ls._deja(sortie)
    for n in tailles_du_plan(rep):
        restantes = [m for m in MARGES if f"N{n}|{ARCHITECTURE}|m{m}" not in faits]
        if not restantes:
            continue
        d = data[n]
        net0 = Reseau(g.entrees(d["designs"]), d["y"], ARCHITECTURES[ARCHITECTURE], PROFILS[PROFIL],
                      1000 * rep + n, 20 if e.TEST else None)
        precision = {}
        for nom, t in tests.items():
            if len(t["y"]):
                p = mesures(t["y"], net0.predire(x_tests[nom]), t["ok"])
                precision.update({f"{nom}_{k}": v for k, v in p.items() if not k.endswith("par_sortie")})
        courbe_val = net0.infos["courbe"]
        for marge in restantes:
            t0 = time.perf_counter()
            r = _une_optim(modele, methode, rep, n, marge, net0, d, mt, g, cas, Eval, cf, t_gen[n], t_plan)
            r["cle"] = f"N{n}|{ARCHITECTURE}|m{marge}"
            r["t_total_hors_generation_s"] = time.perf_counter() - t0
            r["mse_val_final"], r["mse_train_final"] = courbe_val[-1][2], courbe_val[-1][1]
            r.update(precision)
            with open(sortie, "a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False, default=float) + "\n")
    (e.RES / "optim" / f"{modele}_{methode}_r{rep}.done").write_text("ok")


# ------------------------------------------------------------------ orchestration
def fait(job: tuple) -> bool:
    k = job[0]
    if k == "prep":
        return (e.dossier_modele(job[1]) / "meta.json").exists()
    if k == "algo":
        return (RES / "algos" / job[1] / _etiquette(job[2], int(job[3])) / "resultat.json").exists()
    if k == "donnees":
        return (e.dossier_modele(job[1]) / f"{job[2]}_r{job[3]}" / "bilan.json").exists()
    return (e.RES / k / f"{job[1]}_{job[2]}_r{job[3]}.done").exists()


def plan_b() -> tuple[list, list]:
    descentes = [("algo", m, "gradient", p) for p in sorted(PROFONDEURS, reverse=True) for m in MODELES]
    autres = [("donnees", m, "test", 0) for m in MODELES]
    variantes = [f"genetiqueB{b}" for b in BUDGETS_RESEAU] + ["genetique"]
    for g in range(GRAINES):
        for v in variantes:
            autres += [("algo", m, v, g) for m in MODELES]
    for rep in range(REPS):
        for meth in METHODES:
            autres += [("donnees", m, meth, rep) for m in MODELES]
    return descentes, autres


def plan_c() -> list:
    return [("optim", m, meth, rep) for rep in range(REPS) for meth in METHODES for m in MODELES]


def _lancer(job: tuple):
    (RES / "logs").mkdir(parents=True, exist_ok=True)
    log = open(RES / "logs" / ("_".join(map(str, job)) + ".log"), "a", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "job", *map(str, job)], cwd=str(ICI),
                         stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return p, job, log


def tourner(a_faire: list, workers: int, suite=None) -> None:
    """Execute les taches ; `suite()` peut en ajouter quand ses prerequis sont
    remplis. Une tache en echec est reessayee (ESSAIS_MAX en tout)."""
    a_faire = [j for j in a_faire if not fait(j)]
    en_cours: list = []
    essais: dict = {}
    t0 = time.time()
    print(f"{len(a_faire)} taches, {workers} en parallele", flush=True)
    while True:
        if suite is not None:
            nouvelles = suite(essais)
            if nouvelles is not None:
                a_faire += [j for j in nouvelles if not fait(j)]
                print(f"[{time.time() - t0:7.0f} s] etape suivante : {len(nouvelles)} taches", flush=True)
                suite = None
        stop = (RES / "STOP").exists()
        while a_faire and len(en_cours) < workers and not stop:
            j = a_faire.pop(0)
            en_cours.append(_lancer(j))
            print(f"[{time.time() - t0:7.0f} s] lance {' '.join(map(str, j))}", flush=True)
        if not en_cours and (stop or (not a_faire and suite is None)):
            break
        time.sleep(5)
        for it in list(en_cours):
            p, j, log = it
            if p.poll() is None:
                continue
            log.close()
            en_cours.remove(it)
            ok = p.returncode == 0 and fait(j)
            print(f"[{time.time() - t0:7.0f} s] fini {' '.join(map(str, j))} : "
                  f"{'ok' if ok else f'ECHEC ({p.returncode})'}", flush=True)
            if not ok:
                essais[j] = essais.get(j, 0) + 1
                if essais[j] < ESSAIS_MAX:
                    a_faire.append(j)


def copier_modeles() -> None:
    cible = Path(os.environ["F24_MODELES"])
    cible.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "GSA_model").glob("FINAL_24_story_frame_*f.gwb"):
        shutil.copy2(f, cible / f.name)


def ecrire_reglages() -> None:
    from reseau import ARCHITECTURES, GA, PROFILS, REGLAGES
    _ecrire_json(RES / "reglages.json", {
        "modeles": MODELES, "profondeurs_descente": PROFONDEURS, "graines_genetique": GRAINES,
        "budget_descente_analyses": BUDGET_DESCENTE, "budget_descente_s": BUDGET_S_DESCENTE,
        "budgets_reseau": BUDGETS_RESEAU, "budgets_compares": BUDGETS_COMPARES,
        "tailles": e.TAILLES, "plans_independants": REPS, "plans_grands": REPS_GRANDS, "methodes": METHODES,
        "marges": MARGES, "n_test_uniforme": e.N_TEST_UNIFORME, "n_test_zone_utile": e.N_TEST_JOURNAUX,
        "bande_masse_zone_utile": BANDE_MASSE, "bornes_taux": [e.PLANCHER, e.PLAFOND],
        "demi_largeur_locale": e.PART_LOCAL, "architecture": ARCHITECTURE,
        "couches": ARCHITECTURES[ARCHITECTURE], "profil": PROFIL, "dropout": PROFILS[PROFIL],
        "entrainement": REGLAGES, "genetique_reseau": GA, "tours": ls.TOURS,
        "verifications_par_tour": ls.K_VERIF, "epoques_reprise": ls.EPOQUES_REPRISE,
        "lr_reprise": ls.LR_REPRISE})


def tout(workers: int) -> None:
    RES.mkdir(parents=True, exist_ok=True)
    copier_modeles()
    ecrire_reglages()
    tourner([("prep", m) for m in MODELES], len(MODELES))
    descentes, autres = plan_b()
    prerequis = list(autres)

    def suite(essais):
        if any(not fait(j) and essais.get(j, 0) < ESSAIS_MAX for j in prerequis):
            return None
        for m in MODELES:
            construire_pool(m)
        return plan_c()

    tourner(descentes + autres, workers, suite)
    if not (RES / "STOP").exists():
        synthese()
        print("=== campagne terminee", flush=True)


# ------------------------------------------------------------------ synthese
def courbe(journal: Path) -> dict:
    """Meilleure masse admissible aux analyses ou elle s'ameliore."""
    n, t, m, total, t_fin, meilleur = [], [], [], 0, 0.0, float("inf")
    if journal.exists():
        for l in open(journal, encoding="utf-8"):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            total, t_fin = r["n"], r["t_s"]
            if r["ok"] and r["masse_kg"] < meilleur:
                meilleur = r["masse_kg"]
                n.append(r["n"]), t.append(r["t_s"]), m.append(round(r["masse_kg"], 1))
    return {"n": n, "t_s": t, "masse_kg": m, "n_total": total, "t_total_s": t_fin}


def au_budget(c: dict, budget: int, c0: float):
    """Meilleure masse a `budget` analyses, C0 compris."""
    v = [m for n, m in zip(c["n"], c["masse_kg"]) if n <= budget]
    return min(v[-1], c0) if v else c0


def synthese() -> None:
    lignes, courbes = [], {}
    c0 = {m: json.loads(e.DEPARTS[m].read_text(encoding="utf-8"))["masse_kg"]
          for m in MODELES if e.DEPARTS[m].exists()}
    for f in sorted((RES / "algos").glob("*/*/resultat.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        c = courbe(f.parent / "evaluations.jsonl")
        courbes.setdefault(r["modele"], {})[r["etiquette"]] = c
        ma = r["meilleur_admissible"]
        ligne = {k: r[k] for k in ("modele", "methode", "parametre", "n_gsa", "arret", "n_echecs", "n_reprises")}
        ligne["duree_s"] = round(r["duree_s"])
        ligne["iterations_ou_generations"] = r.get("generations", r.get("iterations"))
        ligne["masse_depart_kg"] = c0[r["modele"]]
        ligne["meilleur_admissible_kg"] = round(ma["masse_kg"], 1) if ma else ""
        ligne["gouvernant"] = ma["critere_gouvernant"] if ma else ""
        ligne["design"] = " ".join(ma["noms"]) if ma else ""
        for b in BUDGETS_COMPARES:
            ligne[f"masse_a_{b}"] = au_budget(c, b, c0[r["modele"]])
        lignes.append(ligne)
    if lignes:
        champs = list(dict.fromkeys(k for l in lignes for k in l))
        with open(RES / "synthese_algos.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=champs, delimiter=";")
            w.writeheader()
            w.writerows(lignes)
        print(f"synthese_algos.csv : {len(lignes)} lignes", flush=True)
    _ecrire_json(RES / "courbes_algos.json", courbes)
    for sous in ("precision", "optim", "donnees"):
        (e.RES / sous).mkdir(parents=True, exist_ok=True)
    ls.synthese()


def exporter() -> None:
    """Syntheses et journaux compresses dans le dossier de l'etude."""
    cible = ICI / "resultats"
    cible.mkdir(exist_ok=True)
    for nom in ("synthese_algos.csv", "courbes_algos.json", "reglages.json", "campagne.log"):
        if (RES / nom).exists():
            shutil.copy2(RES / nom, cible / nom)
    for f in e.RES.glob("synthese_*.csv"):
        shutil.copy2(f, cible / f.name)
    for m in MODELES:
        d = e.DEPARTS[m]
        if d.exists():
            shutil.copy2(d, cible / f"depart_uniforme_{m}.json")
    with zipfile.ZipFile(cible / "journaux_bruts.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in RES.rglob("*"):
            if f.is_file() and f.suffix in (".jsonl", ".json") and "modeles" not in f.parts:
                z.write(f, f.relative_to(RES))
    print(f"exporte dans {cible}", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("tout")
    a.add_argument("--workers", type=int, default=12)
    sp.add_parser("synthese")
    sp.add_parser("exporter")
    j = sp.add_parser("job")
    j.add_argument("arguments", nargs="+")
    args = ap.parse_args()
    if args.cmd == "tout":
        tout(args.workers)
    elif args.cmd == "synthese":
        synthese()
    elif args.cmd == "exporter":
        exporter()
    else:
        k, *reste = args.arguments
        if k == "prep":
            job_prep(reste[0])
        elif k == "algo":
            job_algo(reste[0], reste[1], int(reste[2]))
        elif k == "donnees":
            job_donnees(reste[0], reste[1], int(reste[2]))
        elif k == "optim":
            job_optim(reste[0], reste[1], int(reste[2]))
        else:
            raise KeyError(k)


if __name__ == "__main__":
    main()
