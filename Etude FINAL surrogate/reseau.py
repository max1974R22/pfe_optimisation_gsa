# -*- coding: utf-8 -*-
"""
Reseaux denses PyTorch : construction, entrainement, mesures de precision,
algorithme genetique sur le reseau.

REGLAGES (Mai, Kang & Lee 2021, Finite Elem. Anal. Des. 196, surrogate dense
d'un treillis ; ecarts signales) :
  couches cachees   3, 4 ou 5 (leurs trois exemples : 3 x 126, 4 x 335, 5 x 71) ;
                    architectures testees : 3x128, 4x128, 5x128 (profondeur
                    seule) + 4x335 et 5x71 (les leurs)
  activation        ReLU, sortie lineaire (leur meilleure, « best or second
                    best » ; 5x71 etait en sigmoide chez eux, ReLU ici)
  optimiseur        Adam, lr 1e-3, betas (0,9 ; 0,999), eps 1e-8
  lots, epoques     32, 1000 (nombre fixe, pas d'arret precoce)
  perte             MSE
  regularisation    dropout 0,2 (profil « mai2021 ») ; profil « sans_dropout »
                    a 0 pour isoler son effet sur une regression
  normalisation     min-max vers [0,1 ; 0,9], calee sur l'apprentissage
  initialisation    Glorot uniforme, biais nuls (defaut de Keras, leur outil)
  validation        ECART : 90/10 une seule fois au lieu de 10 plis, car la
                    precision est mesuree sur des jeux de test independants
                    des plans compares
"""
from __future__ import annotations

import time

import numpy as np
import torch
from torch import nn

ARCHITECTURES = {"3x128": (128,) * 3, "4x128": (128,) * 4, "5x128": (128,) * 5,
                 "4x335": (335,) * 4, "5x71": (71,) * 5}
PROFILS = {"mai2021": 0.2, "sans_dropout": 0.0}
REGLAGES = {"lr": 1e-3, "betas": (0.9, 0.999), "eps": 1e-8, "lot": 32, "epoques": 1000,
            "part_validation": 0.10, "plage_normalisation": (0.1, 0.9), "pas_courbe": 20}
BAS, HAUT = REGLAGES["plage_normalisation"]


class MinMax:
    """Min-max colonne par colonne vers [0,1 ; 0,9], cale sur `x`."""

    def __init__(self, x: np.ndarray):
        self.min = x.min(axis=0)
        e = x.max(axis=0) - self.min
        self.etendue = np.where(e > 0, e, 1.0)

    def directe(self, x: np.ndarray) -> np.ndarray:
        return BAS + (x - self.min) * (HAUT - BAS) / self.etendue

    def inverse(self, y: np.ndarray) -> np.ndarray:
        return self.min + (y - BAS) * self.etendue / (HAUT - BAS)


def construire(n_e: int, n_s: int, couches: tuple[int, ...], dropout: float) -> nn.Sequential:
    blocs: list[nn.Module] = []
    n = n_e
    for c in couches:
        blocs += [nn.Linear(n, c), nn.ReLU()]
        if dropout > 0:
            blocs.append(nn.Dropout(dropout))
        n = c
    blocs.append(nn.Linear(n, n_s))
    net = nn.Sequential(*blocs)
    for m in net:
        if isinstance(m, nn.Linear):
            nn.init.xavier_uniform_(m.weight)
            nn.init.zeros_(m.bias)
    return net


def _mse(net, x, y) -> float:
    net.eval()
    with torch.no_grad():
        return float(((net(x) - y) ** 2).mean())


def boucle(net, x_tr, y_tr, x_va, y_va, epoques: int, lr: float, graine: int) -> dict:
    """Entraine `net` (deja initialise) ; renvoie courbes et duree."""
    torch.manual_seed(graine)
    opt = torch.optim.Adam(net.parameters(), lr=lr, betas=REGLAGES["betas"], eps=REGLAGES["eps"])
    lot, n = REGLAGES["lot"], x_tr.shape[0]
    courbe = []
    t0 = time.perf_counter()
    net.train()
    for ep in range(1, epoques + 1):
        ordre = torch.randperm(n)
        for i in range(0, n, lot):
            j = ordre[i:i + lot]
            opt.zero_grad(set_to_none=True)
            ((net(x_tr[j]) - y_tr[j]) ** 2).mean().backward()
            opt.step()
        if ep % REGLAGES["pas_courbe"] == 0 or ep == epoques:
            duree = time.perf_counter() - t0
            courbe.append([ep, _mse(net, x_tr, y_tr), _mse(net, x_va, y_va), duree])
            net.train()
    net.eval()
    return {"courbe": courbe, "duree_s": time.perf_counter() - t0}


class Reseau:
    """Reseau entraine et ses normalisations ; predit le log des taux."""

    def __init__(self, x: np.ndarray, y: np.ndarray, couches, dropout: float, graine: int,
                 epoques: int | None = None):
        ordre = np.random.default_rng(graine).permutation(len(x))
        n_va = max(1, int(round(REGLAGES["part_validation"] * len(x))))
        va, tr = ordre[:n_va], ordre[n_va:]
        self.indices_tr = tr
        self.nx, self.ny = MinMax(x[tr]), MinMax(y[tr])
        torch.manual_seed(graine)
        self.net = construire(x.shape[1], y.shape[1], couches, dropout)
        self.x_va, self.y_va = self._t(self.nx.directe(x[va])), self._t(self.ny.directe(y[va]))
        self.graine = graine
        self.infos = boucle(self.net, self._t(self.nx.directe(x[tr])), self._t(self.ny.directe(y[tr])),
                            self.x_va, self.y_va, epoques or REGLAGES["epoques"], REGLAGES["lr"],
                            graine)
        self.n_tr, self.n_va = len(tr), len(va)

    @staticmethod
    def _t(a: np.ndarray) -> torch.Tensor:
        return torch.as_tensor(a, dtype=torch.float32)

    def reprendre(self, x: np.ndarray, y: np.ndarray, epoques: int, lr: float, graine: int) -> dict:
        """Reentrainement a chaud sur (x, y), normalisation inchangee."""
        return boucle(self.net, self._t(self.nx.directe(x)), self._t(self.ny.directe(y)),
                      self.x_va, self.y_va, epoques, lr, graine)

    def predire(self, x: np.ndarray) -> np.ndarray:
        self.net.eval()
        with torch.no_grad():
            s = self.net(self._t(self.nx.directe(x))).numpy()
        return self.ny.inverse(s)

    @property
    def n_parametres(self) -> int:
        return sum(p.numel() for p in self.net.parameters())


# ------------------------------------------------------------------ precision
def mesures(y: np.ndarray, p: np.ndarray, ok: np.ndarray) -> dict:
    """Precision sur un jeu de test : `y`, `p` en log des taux."""
    e = p - y
    var = ((y - y.mean(axis=0)) ** 2).sum(axis=0)
    r2 = np.where(var > 1e-12, 1.0 - (e ** 2).sum(axis=0) / np.where(var > 1e-12, var, 1.0), np.nan)
    proche = np.abs(y) < 0.5
    pred_ok = p.max(axis=1) <= 0.0
    tp, fp = int((pred_ok & ok).sum()), int((pred_ok & ~ok).sum())
    fn, tn = int((~pred_ok & ok).sum()), int((~pred_ok & ~ok).sum())
    prec = tp / (tp + fp) if tp + fp else None
    rapp = tp / (tp + fn) if tp + fn else None
    return {"n": int(len(y)), "part_admissibles": float(ok.mean()),
            "mae_log": float(np.abs(e).mean()), "rmse_log": float(np.sqrt((e ** 2).mean())),
            "r2_moyen": float(np.nanmean(r2)),
            "mae_log_proche_seuil": float(np.abs(e[proche]).mean()) if proche.any() else None,
            "mae_log_taux_max": float(np.abs(p.max(axis=1) - y.max(axis=1)).mean()),
            "vrais_pos": tp, "faux_pos": fp, "faux_neg": fn, "vrais_neg": tn,
            "exactitude": float((pred_ok == ok).mean()), "precision": prec, "rappel": rapp,
            "f1": (2 * prec * rapp / (prec + rapp)) if prec and rapp else None,
            "mae_log_par_sortie": [float(v) for v in np.abs(e).mean(axis=0)],
            "r2_par_sortie": [None if np.isnan(v) else float(v) for v in r2]}


# ------------------------------------------------------------------ genetique sur le reseau
GA = {"population": 200, "generations": 200, "stagnation": 30, "croisement": 0.9,
      "tournoi": 3, "elites": 2, "part_fluage": 0.7}


def genetique_reseau(cout, n_g: int, n_s: int, depart, graine: int) -> dict[bytes, float]:
    """Genetique vectorise (memes operateurs que celui de la campagne,
    population 200) ; `cout(designs) -> couts`. Renvoie l'archive
    {design.tobytes(): cout} de tous les individus vus."""
    rng = np.random.default_rng(graine)
    P = GA["population"]
    pop = rng.integers(0, n_s, (P, n_g))
    pop[0] = depart
    archive: dict[bytes, float] = {}
    meilleur, stagnation = np.inf, 0
    for _g in range(GA["generations"]):
        c = cout(pop)
        for ind, v in zip(pop, c):
            archive[ind.astype(np.int16).tobytes()] = float(v)
        rang = np.argsort(c)
        if c[rang[0]] < meilleur - 1e-9:
            meilleur, stagnation = c[rang[0]], 0
        else:
            stagnation += 1
        if stagnation >= GA["stagnation"]:
            break
        n = P - GA["elites"]

        def tournoi():
            t = rng.integers(0, P, (n, GA["tournoi"]))
            return pop[t[np.arange(n), c[t].argmin(axis=1)]]

        a, b = tournoi(), tournoi()
        croise = (rng.random(n) < GA["croisement"])[:, None] & (rng.random((n, n_g)) < 0.5)
        e = np.where(croise, b, a)
        mut = rng.random((n, n_g)) < 1.0 / n_g
        fluage = rng.random((n, n_g)) < GA["part_fluage"]
        pas = rng.choice([-1, 1], (n, n_g))
        e = np.where(mut & fluage, np.clip(e + pas, 0, n_s - 1), e)
        e = np.where(mut & ~fluage, rng.integers(0, n_s, (n, n_g)), e)
        pop = np.vstack([pop[rang[:GA["elites"]]], e])
    return archive
