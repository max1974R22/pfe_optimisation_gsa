# -*- coding: utf-8 -*-
"""
Modèles de substitution sur les cas d'étude (nuit du 01/12/2026), protocole
du gymnase (Etude gymnase nuit/renfort_substitution.py), réseau simplifié :
ReLU et Adam fixés, la recherche aléatoire ne règle que couches, neurones,
pas et taille des lots.

  modèles  pratt, vierendeel, final10 (départ uniforme), f24_20, f24_60
  plans    « serre »     Sobol brouillé dans ±2 crans autour du départ
                         uniforme, analysé ici dans GSA ;
           « catalogue » Sobol brouillé sur tout le catalogue, DÉJÀ analysé
                         en novembre (Etude FINAL surrogate / final24,
                         sobol_r0, mêmes évaluateurs) : relu, pas refait.
           N = 2 048 points (4 096 pour les 24 étages), 64 / 16 / 20 %.
  entrées  A, Iy, Iz de chaque famille, sans log ; Z-score.
  sorties  taux maximaux de la structure : résistance (elu), stabilité
           (stab, membre), flèche (els) ; bornés à 20.
  étapes   reglage  30 réseaux tirés au hasard, retenu = meilleure MSE de validation
           courbe   MSE de test selon la taille de l'apprentissage
           verif    précision sur les designs des campagnes (descentes,
                    génétiques) qui tombent dans le domaine du plan
           optim    3 graines × 15 tours : génétique sur le réseau (pop. 200,
                    borné au domaine du plan) depuis le meilleur connu
                    (départ au premier tour), 20 meilleurs jamais analysés
                    vérifiés dans GSA, réentraînement à chaud.

    python substitution.py nuit --capacite 16
    python substitution.py job <etape> <modele> <plan> [arg]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
TEST = os.environ.get("SUBST_TEST") == "1"
RES = Path(os.environ.get("SUBST_RESULTATS", ICI / ("resultats_test" if TEST else "resultats")))
F24 = Path.home() / "PFE_calculs" / "final24"
os.environ.setdefault("GSA_WORK_DIR", str(Path.home() / "PFE_calculs" / "subst_gsa"))

MODELES = ("pratt", "vierendeel", "final10", "f24_20", "f24_60")
PLANS = ("serre", "catalogue")
CRANS = 2
PARTS = (0.64, 0.16, 0.20)
GRAINE_DECOUPAGE = 7
SORTIES = ("résistance", "stabilité", "flèche")
PLAFOND = 20.0
N_ESSAIS = 2 if TEST else 30
EPOQUES_MAX, PATIENCE, PATIENCE_PAS = (5 if TEST else 1000), 50, 25
REPETITIONS_COURBE = 3
TOURS, K_VERIF, GRAINES_OPTIM = (2, 3, 1) if TEST else (15, 20, 3)
EPOQUES_REPRISE, FACTEUR_PAS_REPRISE = 200, 0.3
GA = {"population": 200, "generations": 200, "stagnation": 30, "croisement": 0.9,
      "tournoi": 3, "elites": 2, "part_fluage": 0.7}
THREADS = int(os.environ.get("TORCH_THREADS", "2"))
N_VERIF_MAX = 5000


def n_plan(modele: str) -> int:
    if TEST:
        return 32
    return 4096 if modele.startswith("f24") else 2048


def dossier_novembre(modele: str) -> Path:
    if modele.startswith("f24"):
        return F24 / "surrogate" / "donnees" / modele
    return ROOT / "Etude FINAL surrogate" / "resultats" / "donnees" / modele


def journaux_campagnes(modele: str) -> list[str]:
    base = {"pratt": ROOT / "Etude FINAL treillis" / "resultats" / "pratt",
            "vierendeel": ROOT / "Etude FINAL treillis" / "resultats" / "vierendeel",
            "final10": ROOT / "Etude FINAL 10 etages" / "resultats" / "uniforme",
            "f24_20": F24 / "algos" / "f24_20", "f24_60": F24 / "algos" / "f24_60"}[modele]
    return sorted(p for p in glob.glob(str(base / "*" / "evaluations.jsonl"))
                  if "genetiqueB" not in p)


def dossier(modele: str, plan: str) -> Path:
    return RES / modele / plan


def meta(modele: str) -> dict:
    return json.loads((dossier_novembre(modele) / "meta.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ données
class Grandeurs:
    def __init__(self, mt: dict):
        cat = mt["catalogue"]
        self.A = np.array([s["aire_m2"] for s in cat])
        self.Iy = np.array([s["Iyy_m4"] for s in cat])
        self.Iz = np.array([s["Izz_m4"] for s in cat])
        self.mu = np.array([s["masse_kg_m"] for s in cat])
        self.L = np.array(mt["longueurs_m"])
        self.ns = len(cat)

    def entrees(self, d) -> np.ndarray:
        d = np.asarray(d, int)
        return np.concatenate([self.A[d], self.Iy[d], self.Iz[d]], axis=1)

    def masses(self, d) -> np.ndarray:
        d = np.asarray(d, int)
        return (self.mu[d] * self.L).sum(axis=1)


def _t(x) -> float:
    return PLAFOND if x is None else min(float(x), PLAFOND)


def sorties_ligne(r: dict) -> np.ndarray:
    fam = r.get("familles") or {}
    elu = max((_t(v.get("elu")) for v in fam.values() if "elu" in v), default=0.0)
    stab = max((_t(v.get(c)) for v in fam.values() for c in ("stab", "membre") if c in v), default=0.0)
    els = max((_t(v) for v in (r.get("els_max") or {}).values()), default=0.0)
    return np.array([elu, stab, els])


def lire(chemins) -> dict:
    """{design: (sorties, ok, masse)} ; analyses GSA en échec ignorées."""
    out = {}
    for c in chemins:
        if not Path(c).exists():
            continue
        with open(c, encoding="utf-8") as f:
            for l in f:
                try:
                    r = json.loads(l)
                except json.JSONDecodeError:
                    continue
                if "echec" in (r.get("par_cas") or {}):
                    continue
                out[tuple(r["design"])] = (sorties_ligne(r), bool(r["ok"]), float(r["masse_kg"]))
    return out


def domaine(modele: str, plan: str, mt: dict) -> tuple[np.ndarray, np.ndarray]:
    n_g, ns = len(mt["familles"]), len(mt["catalogue"])
    if plan == "catalogue":
        return np.zeros(n_g, int), np.full(n_g, ns - 1)
    dep = np.array(mt["depart"])
    return np.maximum(dep - CRANS, 0), np.minimum(dep + CRANS, ns - 1)


def designs_plan(modele: str, plan: str, mt: dict) -> np.ndarray:
    n = n_plan(modele)
    if plan == "catalogue":
        with np.load(dossier_novembre(modele) / "sobol_r0" / "plan.npz") as z:
            plus_grand = max(z.files, key=lambda k: int(k[1:]))
            return z[plus_grand][:n]            # Sobol emboîté : les n premiers points
    from scipy.stats import qmc
    bas, haut = domaine(modele, plan, mt)
    u = qmc.Sobol(d=len(bas), scramble=True, seed=21).random_base2(int(math.log2(n)))
    return bas + np.minimum((u * (haut - bas + 1)).astype(int), haut - bas)


def journaux_plan(modele: str, plan: str) -> list:
    if plan == "catalogue":
        return [dossier_novembre(modele) / "sobol_r0" / "evaluations.jsonl"]
    return sorted((dossier(modele, plan) / "plan").glob("evaluations_*.jsonl"))


def jeu(modele: str, plan: str):
    mt = meta(modele)
    g = Grandeurs(mt)
    d = designs_plan(modele, plan, mt)
    _u, i = np.unique(d, axis=0, return_index=True)
    d = d[np.sort(i)]                      # sans doublons (Vierendeel : boîte de 729 designs)
    lu = lire(journaux_plan(modele, plan))
    garde = np.array([tuple(int(i) for i in x) in lu for x in d])
    d = d[garde]
    y = np.stack([lu[tuple(int(i) for i in x)][0] for x in d])
    ok = np.array([lu[tuple(int(i) for i in x)][1] for x in d])
    return mt, g, d, g.entrees(d), y, ok, int((~garde).sum())


def decoupage(n: int, graine: int = GRAINE_DECOUPAGE):
    o = np.random.default_rng(graine).permutation(n)
    a, b = int(round(PARTS[0] * n)), int(round((PARTS[0] + PARTS[1]) * n))
    return o[:a], o[a:b], o[b:]


# ------------------------------------------------------------------ réseau
class ZScore:
    def __init__(self, x):
        self.m = x.mean(0)
        s = x.std(0)
        self.s = np.where(s > 0, s, 1.0)

    def d(self, x):
        return (x - self.m) / self.s

    def i(self, z):
        return z * self.s + self.m


def tirer_config(rng) -> dict:
    return {"couches": int(rng.integers(2, 7)),
            "neurones": int(rng.choice([32, 64, 128, 256, 512])),
            "pas": float(10 ** rng.uniform(-4, -2)),
            "lot": int(rng.choice([8, 16, 32, 64]))}


class Modele:
    """MLP ReLU, sortie linéaire, Adam, Glorot ; arrêt sur la meilleure validation."""

    def __init__(self, cfg, x_tr, y_tr, x_va, y_va, graine=0, epoques=EPOQUES_MAX):
        import torch
        from torch import nn
        self.cfg = cfg
        self.nx, self.ny = ZScore(x_tr), ZScore(y_tr)
        torch.manual_seed(graine)
        blocs, n = [], x_tr.shape[1]
        for _ in range(cfg["couches"]):
            blocs += [nn.Linear(n, cfg["neurones"]), nn.ReLU()]
            n = cfg["neurones"]
        blocs.append(nn.Linear(n, y_tr.shape[1]))
        self.net = nn.Sequential(*blocs)
        for m in self.net:
            if isinstance(m, nn.Linear):
                nn.init.xavier_uniform_(m.weight)
                nn.init.zeros_(m.bias)
        self.historique, self.t_entrainement_s = [], 0.0
        self.entrainer(x_tr, y_tr, x_va, y_va, cfg["pas"], epoques, graine)

    @staticmethod
    def _t(a):
        import torch
        return torch.as_tensor(np.asarray(a), dtype=torch.float32)

    def entrainer(self, x_tr, y_tr, x_va, y_va, pas, epoques, graine):
        import torch
        torch.manual_seed(graine)
        xt, yt = self._t(self.nx.d(x_tr)), self._t(self.ny.d(y_tr))
        xv, yv = self._t(self.nx.d(x_va)), self._t(self.ny.d(y_va))
        opt = torch.optim.Adam(self.net.parameters(), lr=pas)
        sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.1, patience=PATIENCE_PAS)
        lot, n = self.cfg["lot"], len(xt)
        meilleur, etat, attente = math.inf, None, 0
        t0 = time.perf_counter()
        for ep in range(1, epoques + 1):
            self.net.train()
            ordre = torch.randperm(n)
            for i in range(0, n, lot):
                j = ordre[i:i + lot]
                opt.zero_grad(set_to_none=True)
                ((self.net(xt[j]) - yt[j]) ** 2).mean().backward()
                opt.step()
            self.net.eval()
            with torch.no_grad():
                mse_tr = float(((self.net(xt) - yt) ** 2).mean())
                mse_va = float(((self.net(xv) - yv) ** 2).mean())
            self.historique.append((ep, mse_tr, mse_va))
            sched.step(mse_va)
            if mse_va < meilleur - 1e-7:
                meilleur, attente = mse_va, 0
                etat = {k: v.clone() for k, v in self.net.state_dict().items()}
            else:
                attente += 1
                if attente >= PATIENCE:
                    break
        if etat is not None:
            self.net.load_state_dict(etat)
        self.net.eval()
        self.mse_validation = meilleur
        self.epoque_retenue = int(np.argmin([h[2] for h in self.historique]) + 1)
        self.t_entrainement_s += time.perf_counter() - t0

    def predire(self, x):
        import torch
        with torch.no_grad():
            return self.ny.i(self.net(self._t(self.nx.d(x))).numpy())

    @property
    def n_parametres(self) -> int:
        return sum(p.numel() for p in self.net.parameters())


def mesures(y, p, ny: ZScore | None = None) -> dict:
    out = {}
    tmax = y.max(1)
    proche = (tmax > 0.8) & (tmax < 1.25)
    for k, nom in enumerate(SORTIES):
        e = p[:, k] - y[:, k]
        var = ((y[:, k] - y[:, k].mean()) ** 2).sum()
        yk = np.where(np.abs(y[:, k]) > 1e-9, y[:, k], np.nan)
        out[nom] = {"mse": float((e ** 2).mean()),
                    "mse_norm": float(((e / ny.s[k]) ** 2).mean()) if ny else None,
                    "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())),
                    "mape_pct": float(np.nanmean(np.abs(e / yk)) * 100),
                    "mape_proche_seuil_pct": float(np.nanmean(np.abs(e[proche] / yk[proche])) * 100)
                    if proche.any() else None,
                    "r2": float(1 - (e ** 2).sum() / var) if var > 0 else None}
    ok, pok = tmax <= 1, p.max(1) <= 1
    tp, fp, fn = int((ok & pok).sum()), int((~ok & pok).sum()), int((ok & ~pok).sum())
    out["admissibilite"] = {"n": int(len(y)), "n_admissibles": int(ok.sum()),
                            "n_proche_seuil": int(proche.sum()),
                            "exactitude": float((ok == pok).mean()),
                            "precision": tp / (tp + fp) if tp + fp else None,
                            "rappel": tp / (tp + fn) if tp + fn else None,
                            "biais_taux_max_proche_pct": float(np.mean((p.max(1)[proche] - tmax[proche])
                                                                       / tmax[proche]) * 100)
                            if proche.any() else None}
    return out


def _ecrire(chemin: Path, obj) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(chemin.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    os.replace(tmp, chemin)


# ------------------------------------------------------------------ GSA
def ouvrir(modele: str):
    if modele.startswith("f24"):
        p = str(ROOT / "Etude FINAL 24 etages")
        if p not in sys.path:
            sys.path.insert(0, p)
        import campagne_24 as c24
        return c24.ouvrir(modele)
    for p in (ROOT / "Etude FINAL treillis", ROOT / "Etude FINAL 10 etages"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import cas_treillis as ct
    import cas_final as cf
    if modele == "final10":
        return cf.charger(), cf.EvaluateurFinal, cf
    return ct.charger(modele), ct.EvaluateurTreillis, cf


def job_plan(modele: str, plan: str, k: int, n_morceaux: int) -> None:
    mt = meta(modele)
    d = designs_plan(modele, plan, mt)
    uniques = sorted({tuple(int(i) for i in x) for x in d})[k::n_morceaux]
    journal = dossier(modele, plan) / "plan" / f"evaluations_{k}.jsonl"
    faits = set(lire([journal]))
    reste = [x for x in uniques if x not in faits]
    cas, Eval, _cf = ouvrir(modele)
    t0 = time.perf_counter()
    with Eval(cas, f"{plan}_{k}", journal) as ev:
        for i, x in enumerate(reste):
            ev.phase = f"point {i + 1}/{len(reste)}"
            ev.evaluer(x)
        n_gsa, n_echecs = ev.n_gsa, ev.n_echecs
    _ecrire(dossier(modele, plan) / "plan" / f"bilan_{k}.json",
            {"n_points": len(uniques), "deja": len(faits), "n_gsa": n_gsa, "n_echecs": n_echecs,
             "duree_s": time.perf_counter() - t0})
    if n_echecs > 0.01 * max(1, len(reste)):
        raise RuntimeError(f"{n_echecs} analyses en échec")


def job_reglage(modele: str, plan: str) -> None:
    import torch
    torch.set_num_threads(THREADS)
    mt, g, d, x, y, ok, manque = jeu(modele, plan)
    tr, va, te = decoupage(len(x))
    rng = np.random.default_rng(3)
    sortie = dossier(modele, plan) / "reglage.jsonl"
    deja = [json.loads(l) for l in sortie.read_text(encoding="utf-8").splitlines()] if sortie.exists() else []
    essais = []
    for k in range(N_ESSAIS):
        cfg = tirer_config(rng)
        if k < len(deja):
            essais.append(deja[k])
            continue
        m = Modele(cfg, x[tr], y[tr], x[va], y[va], graine=k)
        r = {"essai": k, **cfg, "mse_validation_norm": m.mse_validation, "epoque": m.epoque_retenue,
             "n_parametres": m.n_parametres, "t_s": m.t_entrainement_s}
        essais.append(r)
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(json.dumps(r) + "\n")
        print(f"essai {k}: {cfg} -> MSE val {m.mse_validation:.4f} ({m.t_entrainement_s:.0f} s)", flush=True)
    best = min(essais, key=lambda r: r["mse_validation_norm"])
    cfg = {k: best[k] for k in ("couches", "neurones", "pas", "lot")}
    m = Modele(cfg, x[tr], y[tr], x[va], y[va], graine=best["essai"])
    p = m.predire(x[te])
    t0 = time.perf_counter()
    for _ in range(200):
        m.predire(x[te][:1])
    t_un = (time.perf_counter() - t0) / 200
    _ecrire(dossier(modele, plan) / "modele.json", {
        "modele": modele, "plan": plan, "config": cfg, "graine": best["essai"],
        "n_parametres": m.n_parametres, "n_entrees": int(x.shape[1]),
        "n": {"apprentissage": len(tr), "validation": len(va), "test": len(te)},
        "plan_admissibles": int(ok.sum()), "plan_manquants": manque,
        "plan_taux_medians": np.median(y, 0).tolist(),
        "plan_proches_seuil": int(((y.max(1) > 0.8) & (y.max(1) < 1.25)).sum()),
        "plan_masses_kg": [float(g.masses(d).min()), float(g.masses(d).max())],
        "epoque_retenue": m.epoque_retenue, "t_entrainement_s": m.t_entrainement_s,
        "t_recherche_s": float(sum(r["t_s"] for r in essais)), "t_prediction_ms": t_un * 1000,
        "historique": m.historique, "test": mesures(y[te], p, m.ny),
        "validation": mesures(y[va], m.predire(x[va]), m.ny),
        "apprentissage": mesures(y[tr], m.predire(x[tr]), m.ny),
        "parite": {"y": y[te].tolist(), "p": p.tolist()}})


def _modele_retenu(modele, plan, x, y, tr, va):
    md = json.loads((dossier(modele, plan) / "modele.json").read_text(encoding="utf-8"))
    return md, Modele(md["config"], x[tr], y[tr], x[va], y[va], graine=md["graine"])


def job_courbe(modele: str, plan: str) -> None:
    import torch
    torch.set_num_threads(THREADS)
    mt, g, d, x, y, ok, _ = jeu(modele, plan)
    tr, va, te = decoupage(len(x))
    md = json.loads((dossier(modele, plan) / "modele.json").read_text(encoding="utf-8"))
    tailles = [n for n in (25, 50, 100, 200, 400, 800, 1600) if n < len(tr)] + [None]
    s = y[tr].std(0)
    s = np.where(s > 0, s, 1.0)
    lignes = []
    for n in tailles:
        for rep in range(REPETITIONS_COURBE if n else 1):
            sous = tr if n is None else np.random.default_rng(100 + rep).choice(tr, n, replace=False)
            m = Modele(md["config"], x[sous], y[sous], x[va], y[va], graine=rep)
            p = m.predire(x[te])
            e = (p - y[te]) / s
            lignes.append({"n": len(sous), "rep": rep, "mse_norm_test": float((e ** 2).mean()),
                           "mse_norm_test_par_sortie": (e ** 2).mean(0).tolist(),
                           "mesures": mesures(y[te], p, m.ny), "epoque": m.epoque_retenue,
                           "t_s": m.t_entrainement_s})
            print(n, rep, lignes[-1]["mse_norm_test"], flush=True)
    _ecrire(dossier(modele, plan) / "courbe.json", lignes)


def job_verif(modele: str, plan: str) -> None:
    """Précision sur les designs visités par les descentes et les génétiques
    de novembre, dans le domaine du plan, hors plan : designs utiles, souvent
    proches du seuil."""
    import torch
    torch.set_num_threads(THREADS)
    mt, g, d, x, y, ok, _ = jeu(modele, plan)
    tr, va, te = decoupage(len(x))
    md, m = _modele_retenu(modele, plan, x, y, tr, va)
    bas, haut = domaine(modele, plan, mt)
    vus = {tuple(int(i) for i in r) for r in d}
    lu = lire(journaux_campagnes(modele))
    cles = [k for k in lu if k not in vus and np.all(np.array(k) >= bas) and np.all(np.array(k) <= haut)]
    rng = np.random.default_rng(5)
    if len(cles) > N_VERIF_MAX:
        cles = [cles[i] for i in rng.choice(len(cles), N_VERIF_MAX, replace=False)]
    out = {"n_journaux": len(lu), "n_dans_domaine": len(cles)}
    if cles:
        dv = np.array(cles)
        yv = np.stack([lu[k][0] for k in cles])
        pv = m.predire(g.entrees(dv))
        out.update({"mesures": mesures(yv, pv, m.ny), "y": yv.tolist(), "p": pv.tolist()})
    _ecrire(dossier(modele, plan) / "verification_campagnes.json", out)


def genetique_reseau(cout, bas, haut, depart, graine):
    rng = np.random.default_rng(graine)
    n_g = len(bas)
    pop = np.stack([np.asarray(depart)] + [rng.integers(bas, haut + 1) for _ in range(GA["population"] - 1)])
    archive, meilleur, stag = {}, math.inf, 0
    for _g in range(GA["generations"]):
        c = cout(pop)
        for ind, v in zip(pop, c):
            archive[tuple(int(i) for i in ind)] = float(v)
        o = np.argsort(c)
        if c[o[0]] < meilleur - 1e-9:
            meilleur, stag = c[o[0]], 0
        else:
            stag += 1
            if stag >= GA["stagnation"]:
                break

        def tournoi():
            i = rng.choice(len(pop), GA["tournoi"], replace=False)
            return pop[i[np.argmin(c[i])]]
        nouv = [pop[i].copy() for i in o[:GA["elites"]]]
        while len(nouv) < GA["population"]:
            a, b = tournoi(), tournoi()
            e = np.where(rng.random(n_g) < 0.5, a, b) if rng.random() < GA["croisement"] else a.copy()
            for k in range(n_g):
                if rng.random() < 1 / n_g:
                    if rng.random() < GA["part_fluage"]:
                        e[k] = min(max(e[k] + rng.choice((-1, 1)), bas[k]), haut[k])
                    else:
                        e[k] = rng.integers(bas[k], haut[k] + 1)
            nouv.append(e)
        pop = np.stack(nouv)
    return archive


def job_optim(modele: str, plan: str, graine_opt: int) -> None:
    cas, Eval, cf = ouvrir(modele)
    import torch
    torch.set_num_threads(THREADS)
    mt, g, d, x, y, ok, _ = jeu(modele, plan)
    tr, va, te = decoupage(len(x))
    md, m = _modele_retenu(modele, plan, x, y, tr, va)
    x_tr, y_tr = x[tr], y[tr]

    def cout(pop):
        p = m.predire(g.entrees(pop))
        k = np.maximum(p[:, 0] - 1, 0) + np.maximum(p[:, 1] - 1, 0)
        k_els = np.maximum(p[:, 2] - 1, 0)
        return g.masses(pop) * (1 + 10 * k) * (1 + 10 * k_els)

    vus = {tuple(int(i) for i in r) for r in d}
    bas, haut = domaine(modele, plan, mt)
    meilleur = (float(mt["masse_depart_kg"]), list(mt["depart"]), "départ")
    if ok.any():                           # le plan est analysé dans GSA : son meilleur admissible compte
        i = int(np.where(ok)[0][np.argmin(g.masses(d[ok]))])
        if g.masses(d[i:i + 1])[0] < meilleur[0]:
            meilleur = (float(g.masses(d[i:i + 1])[0]), [int(v) for v in d[i]], "plan")
    rep = dossier(modele, plan) / "optim" / f"g{graine_opt}"
    journal = rep / "evaluations.jsonl"
    if journal.exists():
        journal.unlink()
    tours = []
    with Eval(cas, f"optim_g{graine_opt}", journal) as ev:
        for tour in range(1, TOURS + 1):
            t0 = time.perf_counter()
            archive = genetique_reseau(cout, bas, haut, meilleur[1], 1000 * graine_opt + tour)
            t_ga = time.perf_counter() - t0
            classes = sorted(archive.items(), key=lambda kv: kv[1])
            choisis = [dd for dd, _c in classes if dd not in vus][:K_VERIF]
            if not choisis:                # domaine épuisé : tout a été analysé
                break
            pred = m.predire(g.entrees(np.array(choisis)))
            vus.update(choisis)
            t0 = time.perf_counter()
            nx, ny_, n_ok, verifies = [], [], 0, []
            for dd, pp in zip(choisis, pred):
                ev.phase = f"tour {tour}"
                res = ev.evaluer(dd)
                ligne = json.loads(json.dumps(cf._synthese(cas, res, ev._dernier_par_cas), default=float))
                if "echec" in (ligne.get("par_cas") or {}):
                    continue
                yy = sorties_ligne(ligne)
                nx.append(dd)
                ny_.append(yy)
                verifies.append({"design": list(dd), "masse_kg": res["masse_kg"], "ok": bool(res["ok"]),
                                 "taux": yy.tolist(), "predits": pp.tolist()})
                if res["ok"]:
                    n_ok += 1
                    if res["masse_kg"] < meilleur[0]:
                        meilleur = (float(res["masse_kg"]), list(dd), f"tour {tour}")
            t_gsa = time.perf_counter() - t0
            yn = np.stack(ny_)
            pn = np.array([v["predits"] for v in verifies])
            err = float(np.mean(np.abs(pn - yn) / np.maximum(yn, 1e-9)) * 100)
            biais = float(np.mean((pn.max(1) - yn.max(1)) / yn.max(1)) * 100)
            x_tr, y_tr = np.vstack([x_tr, g.entrees(np.array(nx))]), np.vstack([y_tr, yn])
            t0 = time.perf_counter()
            m.entrainer(x_tr, y_tr, x[va], y[va], md["config"]["pas"] * FACTEUR_PAS_REPRISE,
                        EPOQUES_REPRISE, tour)
            t_rep = time.perf_counter() - t0
            tours.append({"tour": tour, "n_verifies": len(verifies), "n_admissibles": n_ok,
                          "meilleure_masse_kg": meilleur[0], "cout_predit_meilleur": classes[0][1],
                          "mape_verifies_pct": err, "biais_taux_max_pct": biais,
                          "t_ga_s": t_ga, "t_gsa_s": t_gsa, "t_reentrainement_s": t_rep,
                          "verifies": verifies})
            print(f"tour {tour} : {n_ok}/{len(verifies)} admissibles, meilleure {meilleur[0]:.0f} kg, "
                  f"MAPE {err:.1f} %, biais {biais:+.1f} %", flush=True)
        n_gsa, n_echecs = ev.n_gsa, ev.n_echecs
    _ecrire(rep / "resultat.json", {
        "modele": modele, "plan": plan, "graine": graine_opt, "masse_depart_kg": mt["masse_depart_kg"],
        "meilleure_masse_kg": meilleur[0], "meilleur_design": meilleur[1],
        "meilleur_noms": [mt["catalogue"][i]["nom"] for i in meilleur[1]], "origine": meilleur[2],
        "n_gsa_plan": int(len(d)), "n_gsa_optim": n_gsa, "n_echecs": n_echecs, "tours": tours})


# ------------------------------------------------------------------ orchestration
GYM = ROOT / "Etude gymnase nuit"
PY = sys.executable


def taches() -> list[dict]:
    """Tâches, avec poids (processeurs) et dépendances ; une tâche faite a son fichier."""
    out = []
    for mo in MODELES:
        for pl in PLANS:
            base = dossier(mo, pl)
            plans = []
            if pl == "serre":
                k = 5 if mo.startswith("f24") else 2
                for i in range(k):
                    nom = f"plan_{mo}_{pl}_{i}"
                    plans.append(nom)
                    out.append({"nom": nom, "args": ["job", "plan", mo, pl, str(i), str(k)], "poids": 1,
                                "fait": base / "plan" / f"bilan_{i}.json", "deps": []})
            out.append({"nom": f"reglage_{mo}_{pl}", "args": ["job", "reglage", mo, pl], "poids": THREADS,
                        "fait": base / "modele.json", "deps": plans})
            out.append({"nom": f"courbe_{mo}_{pl}", "args": ["job", "courbe", mo, pl], "poids": THREADS,
                        "fait": base / "courbe.json", "deps": [f"reglage_{mo}_{pl}"]})
            out.append({"nom": f"verif_{mo}_{pl}", "args": ["job", "verif", mo, pl], "poids": THREADS,
                        "fait": base / "verification_campagnes.json", "deps": [f"reglage_{mo}_{pl}"]})
            for gr in range(GRAINES_OPTIM):
                out.append({"nom": f"optim_{mo}_{pl}_g{gr}", "args": ["job", "optim", mo, pl, str(gr)],
                            "poids": THREADS + 1, "fait": base / "optim" / f"g{gr}" / "resultat.json",
                            "deps": [f"reglage_{mo}_{pl}"]})
    # gymnase : même réseau ReLU + Adam, plans déjà analysés
    for dom in ("serre", "large"):
        env = {"SUBST_DOMAINE": dom, "SUBST_VARIANTE": "relu_adam", "SUBST_TOURS": "15",
               "GYM_RESULTATS": "renfort/campagne2", "TORCH_THREADS": "4",
               "GSA_WORK_DIR": str(GYM / "renfort" / "gsa_travail")}
        res = GYM / "renfort" / (("substitution" if dom == "large" else "substitution_serre") + "_relu_adam")
        out.append({"nom": f"gym_reglage_{dom}", "gym": ["reglage"], "env": env, "poids": 4,
                    "fait": res / "modele.json", "deps": []})
        out.append({"nom": f"gym_courbe_{dom}", "gym": ["courbe"], "env": env, "poids": 4,
                    "fait": res / "courbe.json", "deps": [f"gym_reglage_{dom}"]})
        out.append({"nom": f"gym_verif_{dom}", "gym": ["verif"], "env": env, "poids": 4,
                    "fait": res / "verification_descentes.json", "deps": [f"gym_reglage_{dom}"]})
        out.append({"nom": f"gym_optim_{dom}", "gym": ["optim", "--workers", "4"], "env": env, "poids": 6,
                    "fait": res / "optim" / "resultat.json",
                    "deps": [f"gym_reglage_{dom}"] + (["gym_optim_serre"] if dom == "large" else [])})
    return out


def nuit(capacite: int) -> None:
    (RES / "logs").mkdir(parents=True, exist_ok=True)
    tout = taches()
    etat = {t["nom"]: ("fait" if Path(t["fait"]).exists() else "attente") for t in tout}
    en_cours, t0 = [], time.time()
    print(f"=== {len(tout)} tâches, {sum(v == 'fait' for v in etat.values())} déjà faites, "
          f"capacité {capacite}", flush=True)
    while True:
        if (RES / "STOP").exists() and not en_cours:
            break
        charge = sum(t["poids"] for _p, t, _l in en_cours)
        for t in tout:
            if (RES / "STOP").exists():
                break
            if etat[t["nom"]] != "attente":
                continue
            if any(etat[dp] != "fait" for dp in t["deps"]):
                continue
            if charge + t["poids"] > capacite and en_cours:
                continue
            log = open(RES / "logs" / f"{t['nom']}.log", "w", encoding="utf-8")
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", **t.get("env", {})}
            if "gym" in t:
                cmd, cwd = [PY, str(GYM / "renfort_substitution.py"), *t["gym"]], str(GYM)
            else:
                cmd, cwd = [PY, str(Path(__file__)), *t["args"]], str(ICI)
            p = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, env=env)
            en_cours.append((p, t, log))
            etat[t["nom"]] = "en cours"
            charge += t["poids"]
            print(f"[{time.time() - t0:7.0f} s] lance {t['nom']}", flush=True)
        time.sleep(5)
        for it in list(en_cours):
            p, t, log = it
            if p.poll() is not None:
                log.close()
                en_cours.remove(it)
                okk = p.returncode == 0 and Path(t["fait"]).exists()
                etat[t["nom"]] = "fait" if okk else "ECHEC"
                print(f"[{time.time() - t0:7.0f} s] {t['nom']} : {etat[t['nom']]} ({p.returncode})", flush=True)
        if not en_cours and not any(v == "attente" and all(etat[dp] == "fait" for dp in t["deps"])
                                    for t in tout for v in [etat[t["nom"]]]):
            break
    print("=== fin :", {k: v for k, v in etat.items() if v != "fait"} or "tout fait", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("quoi", choices=["nuit", "job", "taches"])
    ap.add_argument("reste", nargs="*")
    ap.add_argument("--capacite", type=int, default=16)
    a = ap.parse_args()
    if a.quoi == "nuit":
        nuit(a.capacite)
    elif a.quoi == "taches":
        for t in taches():
            print(t["nom"], "fait" if Path(t["fait"]).exists() else "", t["deps"])
    else:
        etape, modele, plan, *r = a.reste
        dossier(modele, plan).mkdir(parents=True, exist_ok=True)
        {"plan": lambda: job_plan(modele, plan, int(r[0]), int(r[1])),
         "reglage": lambda: job_reglage(modele, plan),
         "courbe": lambda: job_courbe(modele, plan),
         "verif": lambda: job_verif(modele, plan),
         "optim": lambda: job_optim(modele, plan, int(r[0]))}[etape]()


if __name__ == "__main__":
    main()
