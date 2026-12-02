# -*- coding: utf-8 -*-
"""
Campagne « reseaux de neurones » sur les trois modeles FINAL.

  meta       une fois : catalogue, longueurs, sorties, reserves de journaux
  donnees    evaluations GSA : jeu de test uniforme + un plan par (modele,
             methode d'echantillonnage, replicat)
  precision  entrainement de tous les reseaux (taille N x architecture x
             profil), mesures sur les deux jeux de test, temps
  optim      optimisation sur le reseau + verification GSA + enrichissement
             (5 tours de 20 verifications), pour les 3 profondeurs
  synthese   synthese_precision.csv, synthese_optim.csv, synthese_donnees.csv

Une tache = un processus (1 fil pour PyTorch). Relancer reprend : un plan a
son bilan.json, une tache precision / optim terminee son .done, et a
l'interieur d'une tache les combinaisons deja ecrites sont sautees.

    python lancer.py nuit
    python lancer.py synthese
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

import etude as e

ICI = Path(__file__).resolve().parent
# grille reduite le 10/11/2026 (arret de la campagne a 19 % de la precision) : le dropout
# 0,2 et les architectures 4x335 / 5x71 restent mesures sur le replicat 0 deja calcule
TAILLES_OPTIM = (32,) if e.TEST else (256, 1024)
PROFONDEURS_OPTIM = ("3x128", "4x128", "5x128")
ARCH_PRECISION = PROFONDEURS_OPTIM
PROFILS_REDUITS = ("sans_dropout",)
TOURS, K_VERIF = (2, 4) if e.TEST else (5, 20)
EPOQUES_REPRISE, LR_REPRISE = 200, 3e-4
WORKERS = {"donnees": 10, "precision": 12, "optim": 12}


def _gsa():
    """Evaluateurs des etudes FINAL (charge .NET et GsaAPI)."""
    for p in (e.ROOT / "Etude FINAL treillis", e.ROOT / "Etude FINAL 10 etages"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import cas_treillis as ct
    import cas_final as cf
    return ct, cf


def ouvrir(modele: str):
    ct, cf = _gsa()
    if modele == "final10":
        return cf.charger(), cf.EvaluateurFinal, cf
    return ct.charger(modele), ct.EvaluateurTreillis, cf


# ------------------------------------------------------------------ meta
def meta() -> None:
    for m in e.MODELES:
        dossier = e.dossier_modele(m)
        cible = dossier / "meta.json"
        if not cible.exists():
            dossier.mkdir(parents=True, exist_ok=True)
            cas, Eval, cf = ouvrir(m)
            dep = tuple(json.loads(e.DEPARTS[m].read_text(encoding="utf-8"))["design"])
            with Eval(cas, "meta") as ev:
                res = ev.evaluer(dep)
                ligne = cf._synthese(cas, res, ev._dernier_par_cas)
            sorties = [{"genre": "famille", "famille": f, "critere": c}
                       for c in ("elu", "stab", "membre") for f in cas.familles
                       if c in ligne["familles"][f]]
            sorties += [{"genre": "els", "critere": c} for c in ligne["els_max"]]
            cible.write_text(json.dumps({
                "modele": m, "familles": list(cas.familles),
                "noms_familles": list(cas.familles.values()),
                "catalogue": [{k: s[k] for k in ("nom", "masse_kg_m", "aire_m2", "Iyy_m4", "Izz_m4")}
                              for s in cas.catalogue],
                "longueurs_m": [cas.longueurs_m[f] for f in cas.familles],
                "depart": list(dep), "masse_depart_kg": res["masse_kg"], "sorties": sorties,
            }, ensure_ascii=False, indent=1), encoding="utf-8")
        mt = e.charger_meta(m)
        g = e.Grandeurs(mt)
        ecart = abs(g.masses(np.array([mt["depart"]]))[0] - mt["masse_depart_kg"])
        if ecart > 1e-6 * mt["masse_depart_kg"]:
            raise RuntimeError(f"{m} : masse recalculee differente ({ecart} kg)")
        if not (dossier / "pool_journaux.npz").exists():
            e.construire_pool(m, mt)
        t, tr = e.charger_pool(m)
        print(f"{m} : {len(mt['familles'])} familles, {len(mt['catalogue'])} sections, "
              f"{len(mt['sorties'])} sorties, reserve journaux {len(tr['y'])} designs, "
              f"test journaux {len(t['y'])}", flush=True)
    from reseau import ARCHITECTURES, GA, PROFILS, REGLAGES
    (e.RES / "reglages.json").write_text(json.dumps({
        "tailles": e.TAILLES, "replicats": e.REPLICATS, "methodes": e.METHODES,
        "n_test_uniforme": e.N_TEST_UNIFORME, "n_test_journaux": e.N_TEST_JOURNAUX,
        "bornes_taux": [e.PLANCHER, e.PLAFOND], "demi_largeur_locale": e.PART_LOCAL,
        "architectures": ARCHITECTURES, "profils_dropout": PROFILS, "entrainement": REGLAGES,
        "genetique_reseau": GA, "tailles_optim": TAILLES_OPTIM,
        "architectures_optim": PROFONDEURS_OPTIM, "architectures_precision": ARCH_PRECISION,
        "profils_grille_reduite": PROFILS_REDUITS, "tours": TOURS, "verifications_par_tour": K_VERIF,
        "epoques_reprise": EPOQUES_REPRISE, "lr_reprise": LR_REPRISE,
    }, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ donnees
def job_donnees(modele: str, methode: str, rep: int) -> None:
    mt = e.charger_meta(modele)
    t0 = time.perf_counter()
    if methode == "test":
        ps = {e.N_TEST_UNIFORME: e.plan_test(modele, mt)}
    else:
        ps = e.plans(modele, methode, rep, mt)
    t_plan = time.perf_counter() - t0
    dossier = e.dossier_modele(modele) / f"{methode}_r{rep}"
    dossier.mkdir(parents=True, exist_ok=True)
    journal = dossier / "evaluations.jsonl"
    if journal.exists():
        journal.unlink()
    designs = sorted({tuple(int(i) for i in d) for p in ps.values() for d in p})
    cas, Eval, _cf = ouvrir(modele)
    t0 = time.perf_counter()
    with Eval(cas, f"{methode}_r{rep}", journal) as ev:
        for k, d in enumerate(designs):
            ev.phase = f"point {k + 1}/{len(designs)}"
            ev.evaluer(d)
        n_gsa, t_gsa, n_echecs, n_reprises = ev.n_gsa, ev.t_gsa, ev.n_echecs, ev.n_reprises
    duree = time.perf_counter() - t0
    # un plan contamine n'est jamais marque « fait » : pas de bilan.json, la
    # tache sort en ECHEC et sera refaite a la relance
    if n_echecs > 0.01 * len(designs):
        raise RuntimeError(f"{modele}/{methode}_r{rep} : {n_echecs} analyses en echec "
                           f"sur {len(designs)}")
    np.savez(dossier / "plan.npz", **{f"N{n}": p for n, p in ps.items()})
    (dossier / "bilan.json").write_text(json.dumps({
        "modele": modele, "methode": methode, "replicat": rep, "n_points": len(designs),
        "n_gsa": n_gsa, "n_echecs": n_echecs, "n_reprises": n_reprises, "duree_s": duree,
        "t_gsa_s": t_gsa,
        "t_moyen_s": t_gsa / max(1, n_gsa), "t_plan_s": t_plan}, indent=1), encoding="utf-8")
    print(f"--- {modele}/{methode}_r{rep} : {n_gsa} analyses, {duree:.0f} s", flush=True)


def _bilan_test(modele: str, mt: dict) -> tuple[dict, dict]:
    tests, bilan = e.donnees_gsa(modele, "test", 0, mt)
    t_jour, _tr = e.charger_pool(modele)
    return {"uniforme": tests[e.N_TEST_UNIFORME], "journaux": t_jour}, bilan


def _donnees(modele: str, methode: str, rep: int, mt: dict, t_moyen_test: float):
    """({N: tableaux}, {N: secondes de generation}, cout deja paye ?, temps du plan)."""
    if methode == "journaux":
        d = e.donnees_journaux(modele, rep)
        return d, {n: n * t_moyen_test for n in d}, True, 0.0
    d, bilan = e.donnees_gsa(modele, methode, rep, mt)
    return d, {n: n * bilan["t_moyen_s"] for n in d}, False, bilan["t_plan_s"]


def _deja(chemin: Path) -> set:
    if not chemin.exists():
        return set()
    return {json.loads(l)["cle"] for l in chemin.read_text(encoding="utf-8").splitlines() if l}


# ------------------------------------------------------------------ precision
def job_precision(modele: str, methode: str, rep: int) -> None:
    import torch
    from reseau import ARCHITECTURES, PROFILS, Reseau, mesures
    torch.set_num_threads(1)
    mt = e.charger_meta(modele)
    g = e.Grandeurs(mt)
    tests, bilan_t = _bilan_test(modele, mt)
    x_tests = {k: g.entrees(v["designs"]) for k, v in tests.items()}
    data, t_gen, reutilise, t_plan = _donnees(modele, methode, rep, mt, bilan_t["t_moyen_s"])
    (e.RES / "precision").mkdir(parents=True, exist_ok=True)
    sortie = e.RES / "precision" / f"{modele}_{methode}_r{rep}.jsonl"
    faits = _deja(sortie)
    for n in e.TAILLES:
        x, y = g.entrees(data[n]["designs"]), data[n]["y"]
        for arch in ARCH_PRECISION:
            couches = ARCHITECTURES[arch]
            for profil in PROFILS_REDUITS:
                dropout = PROFILS[profil]
                cle = f"N{n}|{arch}|{profil}"
                if cle in faits:
                    continue
                epoques = 20 if e.TEST else None
                graine = 1000 * rep + n
                net = Reseau(x, y, couches, dropout, graine, epoques)
                t0 = time.perf_counter()
                net.predire(np.repeat(x[:1], 1000, axis=0))
                t_inf = time.perf_counter() - t0
                res = {nom: mesures(tests[nom]["y"], net.predire(x_tests[nom]), tests[nom]["ok"])
                       for nom in tests}
                ligne = {"cle": cle, "modele": modele, "methode": methode, "replicat": rep, "N": n,
                         "architecture": arch, "profil": profil, "dropout": dropout,
                         "n_entrees": x.shape[1], "n_sorties": y.shape[1],
                         "n_parametres": net.n_parametres, "n_apprentissage": net.n_tr,
                         "n_validation": net.n_va, "part_admissibles_plan": float(data[n]["ok"].mean()),
                         "t_entrainement_s": net.infos["duree_s"], "t_generation_s": t_gen[n],
                         "t_plan_s": t_plan, "cout_reutilise": reutilise,
                         "t_inference_1000_s": t_inf, "courbe": net.infos["courbe"], "tests": res}
                with open(sortie, "a", encoding="utf-8") as f:
                    f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    (e.RES / "precision" / f"{modele}_{methode}_r{rep}.done").write_text("ok")


# ------------------------------------------------------------------ optimisation
def _une_optim(modele, methode, rep, n, arch, profil, mt, g, d, t_gen, t_plan, reutilise, cas, Eval, cf):
    from reseau import ARCHITECTURES, PROFILS, Reseau, genetique_reseau
    graine = 1000 * rep + n
    n_g, n_s = len(mt["familles"]), len(mt["catalogue"])
    idx_els = [k for k, s in enumerate(mt["sorties"]) if s["genre"] == "els"]
    idx_ruine = [k for k, s in enumerate(mt["sorties"]) if s["genre"] != "els"]
    x0, y0 = g.entrees(d["designs"]), d["y"]
    epoques = 20 if e.TEST else None
    net = Reseau(x0, y0, ARCHITECTURES[arch], PROFILS[profil], graine, epoques)
    x_tr, y_tr = x0[net.indices_tr], y0[net.indices_tr]

    def cout(pop: np.ndarray) -> np.ndarray:
        r = np.exp(net.predire(g.entrees(pop)))
        k = np.maximum(r[:, idx_ruine] - 1.0, 0.0).sum(axis=1)
        k_els = np.maximum(r[:, idx_els] - 1.0, 0.0).sum(axis=1)
        return g.masses(pop) * (1.0 + 10.0 * k) * (1.0 + 10.0 * k_els)

    vus = {tuple(int(i) for i in c) for c in d["designs"]}
    meilleur = None
    if d["ok"].any():
        i = int(np.where(d["ok"])[0][np.argmin(d["masse"][d["ok"]])])
        meilleur = (float(d["masse"][i]), [int(v) for v in d["designs"][i]], "plan")
    tours = []
    dossier = e.RES / "optim" / modele / f"{methode}_r{rep}"
    dossier.mkdir(parents=True, exist_ok=True)
    journal = dossier / f"N{n}_{arch}_{profil}.jsonl"
    if journal.exists():
        journal.unlink()
    with Eval(cas, f"N{n}_{arch}_{profil}", journal) as ev:
        for tour in range(1, TOURS + 1):
            t0 = time.perf_counter()
            depart = meilleur[1] if meilleur else mt["depart"]
            archive = genetique_reseau(cout, n_g, n_s, depart, graine + tour)
            t_ga = time.perf_counter() - t0
            classes = sorted(archive.items(), key=lambda kv: kv[1])
            choisis = []
            for cle, c in classes:
                des = tuple(int(i) for i in np.frombuffer(cle, dtype=np.int16))
                if des not in vus:
                    choisis.append((des, c))
                if len(choisis) == K_VERIF:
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
                    if meilleur is None or res["masse_kg"] < meilleur[0]:
                        meilleur = (float(res["masse_kg"]), list(des), f"tour {tour}")
            t_gsa = time.perf_counter() - t0
            des_arr, y_new = np.array(nx, dtype=int), np.stack(ny)
            x_new = g.entrees(des_arr)
            err = float(np.abs(net.predire(x_new) - y_new).mean())
            x_tr, y_tr = np.vstack([x_tr, x_new]), np.vstack([y_tr, y_new])
            t0 = time.perf_counter()
            net.reprendre(x_tr, y_tr, 20 if e.TEST else EPOQUES_REPRISE, LR_REPRISE, graine + tour)
            t_rep = time.perf_counter() - t0
            tours.append({"tour": tour, "n_verifies": len(choisis), "n_admissibles": n_ok,
                          "meilleure_masse_kg": meilleur[0] if meilleur else None,
                          "cout_reseau_meilleur": classes[0][1], "n_archive": len(archive),
                          "mae_log_verifies": err, "t_ga_s": t_ga, "t_verif_gsa_s": t_gsa,
                          "t_reentrainement_s": t_rep})
        n_echecs, n_reprises = ev.n_echecs, ev.n_reprises
    return {"modele": modele, "methode": methode, "replicat": rep, "N": n, "architecture": arch,
            "profil": profil, "n_gsa_total": n + sum(t["n_verifies"] for t in tours),
            "meilleure_masse_kg": meilleur[0] if meilleur else None,
            "meilleur_design": meilleur[1] if meilleur else None,
            "meilleur_noms": ([mt["catalogue"][i]["nom"] for i in meilleur[1]] if meilleur else None),
            "origine_meilleur": meilleur[2] if meilleur else None,
            "t_generation_s": t_gen, "t_plan_s": t_plan, "cout_reutilise": reutilise,
            "t_entrainement_initial_s": net.infos["duree_s"],
            "t_ga_total_s": sum(t["t_ga_s"] for t in tours),
            "t_verif_gsa_total_s": sum(t["t_verif_gsa_s"] for t in tours),
            "t_reentrainement_total_s": sum(t["t_reentrainement_s"] for t in tours),
            "n_echecs_gsa": n_echecs, "n_reprises_gsa": n_reprises, "tours": tours}


def job_optim(modele: str, methode: str, rep: int) -> None:
    import torch
    torch.set_num_threads(1)
    mt = e.charger_meta(modele)
    g = e.Grandeurs(mt)
    _tests, bilan_t = _bilan_test(modele, mt)
    data, t_gen, reutilise, t_plan = _donnees(modele, methode, rep, mt, bilan_t["t_moyen_s"])
    cas, Eval, cf = ouvrir(modele)
    (e.RES / "optim").mkdir(parents=True, exist_ok=True)
    sortie = e.RES / "optim" / f"{modele}_{methode}_r{rep}.jsonl"
    faits = _deja(sortie)
    for n in TAILLES_OPTIM:
        for arch in PROFONDEURS_OPTIM:
            for profil in PROFILS_REDUITS:
                cle = f"N{n}|{arch}|{profil}"
                if cle in faits:
                    continue
                t0 = time.perf_counter()
                r = _une_optim(modele, methode, rep, n, arch, profil, mt, g, data[n], t_gen[n],
                               t_plan, reutilise, cas, Eval, cf)
                r["cle"], r["t_total_hors_generation_s"] = cle, time.perf_counter() - t0
                with open(sortie, "a", encoding="utf-8") as f:
                    f.write(json.dumps(r, ensure_ascii=False, default=float) + "\n")
    (e.RES / "optim" / f"{modele}_{methode}_r{rep}.done").write_text("ok")


# ------------------------------------------------------------------ orchestration
def pool(phase: str, jobs: list[tuple], workers: int) -> None:
    (e.RES / "logs").mkdir(parents=True, exist_ok=True)
    print(f"=== {phase} : {len(jobs)} taches, {workers} en parallele", flush=True)
    en_cours, t0 = [], time.time()
    a_faire = list(jobs)
    while a_faire or en_cours:
        while a_faire and len(en_cours) < workers:
            j = a_faire.pop(0)
            log = open(e.RES / "logs" / f"{phase}_{'_'.join(map(str, j))}.log", "w", encoding="utf-8")
            p = subprocess.Popen([sys.executable, str(Path(__file__)), "job", phase, *map(str, j)],
                                 cwd=str(ICI), stdout=log, stderr=subprocess.STDOUT,
                                 env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            en_cours.append((p, j, log))
        time.sleep(3)
        for it in list(en_cours):
            p, j, log = it
            if p.poll() is not None:
                log.close()
                en_cours.remove(it)
                etat = "ok" if p.returncode == 0 else f"ECHEC ({p.returncode})"
                print(f"[{time.time() - t0:7.0f} s] {phase} {j} : {etat}", flush=True)


def taches(phase: str) -> list[tuple]:
    out = []
    if phase == "donnees":
        for m in e.MODELES:
            if not (e.dossier_modele(m) / "test_r0" / "bilan.json").exists():
                out.append((m, "test", 0))
    methodes = e.METHODES_GSA if phase == "donnees" else e.METHODES
    for rep in range(e.REPLICATS):
        for meth in methodes:
            for m in e.MODELES:
                if phase == "donnees":
                    fait = (e.dossier_modele(m) / f"{meth}_r{rep}" / "bilan.json").exists()
                else:
                    fait = (e.RES / phase / f"{m}_{meth}_r{rep}.done").exists()
                if not fait:
                    out.append((m, meth, rep))
    return out


def nuit() -> None:
    e.RES.mkdir(parents=True, exist_ok=True)
    meta()
    for phase in ("donnees", "precision", "optim"):
        pool(phase, taches(phase), WORKERS[phase])
    synthese()
    print("=== campagne terminee", flush=True)


# ------------------------------------------------------------------ synthese
def _ecrire(nom: str, lignes: list[dict]) -> None:
    if not lignes:
        return
    champs = list(dict.fromkeys(k for l in lignes for k in l))
    with open(e.RES / nom, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=champs, delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    print(f"{nom} : {len(lignes)} lignes", flush=True)


def synthese() -> None:
    prec = []
    for f in sorted((e.RES / "precision").glob("*.jsonl")):
        for l in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(l)
            ligne = {k: v for k, v in r.items() if k not in ("courbe", "tests", "cle")}
            ligne["mse_val_final"] = r["courbe"][-1][2]
            ligne["mse_train_final"] = r["courbe"][-1][1]
            for nom, t in r["tests"].items():
                for k, v in t.items():
                    if not k.endswith("par_sortie"):
                        ligne[f"{nom}_{k}"] = v
            prec.append(ligne)
    _ecrire("synthese_precision.csv", prec)
    opt = []
    for f in sorted((e.RES / "optim").glob("*.jsonl")):
        for l in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(l)
            ligne = {k: v for k, v in r.items() if k not in ("tours", "cle", "meilleur_design")}
            if ligne.get("meilleur_noms"):
                ligne["meilleur_noms"] = " ".join(ligne["meilleur_noms"])
            for t in r["tours"]:
                ligne[f"masse_tour{t['tour']}"] = t["meilleure_masse_kg"]
                ligne[f"mae_log_tour{t['tour']}"] = t["mae_log_verifies"]
            opt.append(ligne)
    _ecrire("synthese_optim.csv", opt)
    don = [json.loads(f.read_text(encoding="utf-8"))
           for f in sorted((e.RES / "donnees").glob("*/*/bilan.json"))]
    _ecrire("synthese_donnees.csv", don)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("nuit")
    sp.add_parser("meta")
    sp.add_parser("synthese")
    j = sp.add_parser("job")
    j.add_argument("phase", choices=("donnees", "precision", "optim"))
    j.add_argument("modele", choices=e.MODELES)
    j.add_argument("methode")
    j.add_argument("rep", type=int)
    a = ap.parse_args()
    if a.cmd == "nuit":
        nuit()
    elif a.cmd == "meta":
        meta()
    elif a.cmd == "synthese":
        synthese()
    else:
        {"donnees": job_donnees, "precision": job_precision, "optim": job_optim}[a.phase](
            a.modele, a.methode, a.rep)


if __name__ == "__main__":
    main()
