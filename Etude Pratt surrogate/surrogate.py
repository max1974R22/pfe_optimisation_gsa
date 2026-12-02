# -*- coding: utf-8 -*-
"""
Methode 3 — SURROGATE : un petit reseau de neurones (PyTorch) appris sur des
evaluations GSA reparties par LHS, optimise a la place de GSA, puis VERIFIE
dans GSA.

PIPELINE (une execution = une graine)
-------------------------------------
1. Echantillonnage LHS (`scipy.stats.qmc.LatinHypercube`, optimisation de
   discrepance « random-cd ») de N points de [0,1)^10, une coordonnee par
   famille ; indice catalogue = floor(u x 56) dans le catalogue trie par
   masse. N multiple de 56 -> chaque section apparait exactement N/56 fois
   par famille. Les N designs sont evalues dans GSA (evaluateur commun).
2. Donnees : X = (log A, log Iy, log Iz) de la section de chaque famille
   -> 30 entrees ; Y = log des 17 taux (10 ELU, 4 flambements de montants,
   2 stabilites de membrures, 1 ELS) -> le seuil de faisabilite vaut 0 et
   l'erreur est relative. La masse n'est PAS apprise : elle est exacte.
   Decoupage 70/15/15 (entrainement / validation / test) des points LHS ; le
   test n'est JAMAIS utilise pour regler ou arreter quoi que ce soit.
   Centrage-reduction de X et Y sur le seul jeu d'entrainement.
3. Reseau : MLP 30 -> 64 -> 64 -> 17, activation SiLU (lisse, derivable :
   necessaire a la variante gradient). Ensemble de 5 reseaux (graines
   differentes) : moyenne mu et ecart-type sigma des predictions (en log).
4. Entrainement : Adam (lr 1e-3), lots de 64, MSE ponderee
   w = 1 + 4 exp(-(log r)^2 / (2 x 0,35^2)) — plus de poids pres du seuil
   r = 1, la ou se decide l'admissibilite —, ReduceLROnPlateau sur la
   validation, arret precoce (meilleur etat de validation restaure).
5. Optimisation SUR LE RESEAU, avec des taux PRUDENTS r = exp(mu + 2 sigma) et
   la MEME fonction cout (cout.py, parametres = 1) :
     - « ga »       : l'algorithme genetique de l'appli (memes operateurs),
                      vectorise, population 200 — le reseau evalue des
                      milliers d'individus par seconde ;
     - « gradient » : vraie descente de gradient (Adam) sur une relaxation
                      continue — variable = log A de chaque famille, Iy et Iz
                      suivant la loi puissance ajustee sur le catalogue —,
                      64 departs, puis ARRONDI combinatoire : pour chaque
                      famille les 2 sections du catalogue qui encadrent A,
                      soit 2^10 = 1024 combinaisons notees par le reseau.
   Les K = 20 meilleurs designs (jamais encore evalues dans GSA) sont
   VERIFIES dans GSA.
6. Enrichissement : ces K points verifies rejoignent l'entrainement, on
   reentraine A CHAUD (poids et normalisation du tour precedent, pas 3e-4,
   600 epoques au plus) et on recommence (5 tours au total, 100
   verifications). La validation et le test restent les points LHS mis de
   cote au depart.
   Le resultat est le meilleur design ADMISSIBLE au sens de GSA parmi tous
   ceux evalues dans GSA pendant l'execution — jamais une prediction.
"""
from __future__ import annotations

import math
import time

import numpy as np
import torch
from scipy.stats import qmc
from torch import nn

import modele as mo
from evaluation import Evaluateur

N_SORTIES = len(mo.SORTIES)
IDX_RUINE = [k for k, s in enumerate(mo.SORTIES) if s != "els_1"]     # dans K
IDX_ELS = [mo.SORTIES.index("els_1")]                                  # dans K_ELS

REGLAGES = {
    "n_lhs": 560, "couches": (64, 64), "n_reseaux": 5,
    "lr": 1e-3, "lot": 64, "epoques_max": 3000, "patience": 250,
    "kappa": 2.0, "k_verif": 20, "tours": 5,
    # tours d'enrichissement : demarrage a chaud depuis l'ensemble precedent
    "chaud": {"lr": 3e-4, "epoques_max": 600, "patience": 100},
    "ga": {"population": 200, "generations": 300, "stagnation": 30,
           "mutation_pct": 15.0, "croisement_pct": 90.0},
    "gradient": {"departs": 64, "pas": 800, "lr": 0.03, "retenus": 8},
}

_CAT = mo.CATALOGUE_ETUDE
LOG_A = np.log([s["aire_m2"] for s in _CAT])
LOG_IY = np.log([s["Iyy_m4"] for s in _CAT])
LOG_IZ = np.log([s["Izz_m4"] for s in _CAT])
MASSE_KG_M = np.array([s["masse_kg_m"] for s in _CAT])
LONGUEURS = np.array([mo.LONGUEURS_M[f] for f in mo.FAMILLES])


# ------------------------------------------------------------- donnees
def lhs(n: int, graine: int, d: int = mo.N_FAMILLES) -> np.ndarray:
    """n designs (n, 10) d'indices catalogue, repartis par LHS. n multiple de
    56 : chaque section apparait alors exactement n/56 fois par famille."""
    if n % mo.N_SECTIONS:
        raise ValueError(f"n = {n} n'est pas un multiple de {mo.N_SECTIONS}")
    u = qmc.LatinHypercube(d=d, optimization="random-cd",
                           seed=graine).random(n)
    return np.minimum((u * mo.N_SECTIONS).astype(int), mo.N_SECTIONS - 1)


def caracteristiques(designs: np.ndarray) -> np.ndarray:
    """(n, 10) indices -> (n, 30) : log A, log Iy, log Iz par famille."""
    d = np.asarray(designs, dtype=int)
    return np.stack([LOG_A[d], LOG_IY[d], LOG_IZ[d]], axis=2).reshape(len(d), -1)


def cibles(resultats: list[dict]) -> np.ndarray:
    """log des 17 taux (plancher 1e-6 : un taux exactement nul n'a pas de log).
    Un taux infini (critere « combine » rejete, impossible avec le catalogue
    de l'etude) arreterait tout plutot que d'empoisonner l'entrainement."""
    t = np.array([[r[s] for s in mo.SORTIES] for r in resultats], dtype=float)
    if not np.isfinite(t).all():
        raise ValueError("taux infini ou NaN dans les donnees d'entrainement")
    return np.log(np.maximum(t, 1e-6))


def masses(designs: np.ndarray, colonnes=None) -> np.ndarray:
    m = MASSE_KG_M[np.asarray(designs, dtype=int)] * LONGUEURS
    return (m if colonnes is None else m[:, colonnes]).sum(axis=1)


class SousProbleme:
    """Les familles LIBRES d'un sous-probleme (par defaut toutes) et le design
    de BASE qui donne la section des autres — p. ex. les deux membrures
    seules, le reste fige (paysage_2d.py). Avec toutes les familles libres,
    tout se comporte exactement comme avant (memes tirages aleatoires)."""

    def __init__(self, familles=None, base=None):
        libres = tuple(familles or mo.FAMILLES)
        self.idx = [k for k, f in enumerate(mo.FAMILLES) if f in libres]
        self.d = len(self.idx)
        self.base = np.array(base if base is not None
                             else (mo.INDICE_ORIGINE,) * mo.N_FAMILLES, dtype=int)

    def completer(self, libres: np.ndarray) -> np.ndarray:
        """(n, d) indices des familles libres -> (n, 10) designs complets."""
        libres = np.asarray(libres, dtype=int)
        if self.d == mo.N_FAMILLES:
            return libres
        out = np.repeat(self.base[None, :], len(libres), axis=0)
        out[:, self.idx] = libres
        return out


def cout_vectorise(masse: np.ndarray, taux: np.ndarray) -> np.ndarray:
    """cout.py avec ses 12 parametres = 1, sur des lots : masse (n,), taux
    (n, 17) -> cout (n,) = masse (1 + K)(1 + K_ELS)."""
    k = np.maximum(taux[:, IDX_RUINE] - 1.0, 0.0).sum(axis=1)
    k_els = np.maximum(taux[:, IDX_ELS] - 1.0, 0.0).sum(axis=1)
    return masse * (1.0 + k) * (1.0 + k_els)


# ------------------------------------------------------------- reseau
class EnsembleMLP(nn.Module):
    """`n_reseaux` MLP INDEPENDANTS (memes dimensions, poids distincts) evalues
    en une seule passe : poids (E, entree, sortie), produit matriciel par lot.
    Gradients et pas d'Adam identiques a E `nn.Sequential(Linear, SiLU, ...)`
    separes (Adam est elementaire, chaque reseau ne voit que son propre
    gradient — verifie a 1e-16 pres) ; seuls le ReduceLROnPlateau et la regle
    d'arret sont communs (effet mesure nul). E fois moins d'appels PyTorch. Initialisation de `nn.Linear`
    (uniforme +-1/sqrt(entree)), une graine par reseau."""

    def __init__(self, n_reseaux: int, n_in: int, couches: tuple[int, ...],
                 n_out: int, graine: int):
        super().__init__()
        dims = [n_in, *couches, n_out]
        self.W, self.b = nn.ParameterList(), nn.ParameterList()
        for a, b in zip(dims[:-1], dims[1:]):
            borne = 1.0 / math.sqrt(a)
            W, B = torch.empty(n_reseaux, a, b), torch.empty(n_reseaux, 1, b)
            for k in range(n_reseaux):
                g = torch.Generator().manual_seed(1000 * graine + 10 * k + len(self.W))
                W[k].uniform_(-borne, borne, generator=g)
                B[k].uniform_(-borne, borne, generator=g)
            self.W.append(nn.Parameter(W))
            self.b.append(nn.Parameter(B))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x (lot, entree) -> (E, lot, sortie)."""
        h = x.unsqueeze(0).expand(len(self.W[0]), -1, -1)
        for k, (W, B) in enumerate(zip(self.W, self.b)):
            h = torch.baddbmm(B, h, W)
            if k < len(self.W) - 1:
                h = nn.functional.silu(h)
        return h


class Ensemble:
    """L'ensemble entraine + la normalisation calee sur l'entrainement.
    `predire_log` renvoie (mu, sigma) des log-taux, en unites de log (non
    reduites) : moyenne et ecart-type ENTRE les reseaux."""

    def __init__(self, module, x_moy, x_ecart, y_moy, y_ecart):
        self.module = module
        self.x_moy = torch.tensor(x_moy, dtype=torch.float32)
        self.x_ecart = torch.tensor(x_ecart, dtype=torch.float32)
        self.y_moy = torch.tensor(y_moy, dtype=torch.float32)
        self.y_ecart = torch.tensor(y_ecart, dtype=torch.float32)

    def predire_log_t(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        z = (x - self.x_moy) / self.x_ecart
        p = self.module(z) * self.y_ecart + self.y_moy
        return p.mean(dim=0), p.std(dim=0, unbiased=False)

    def predire_log(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        with torch.no_grad():
            mu, sig = self.predire_log_t(torch.tensor(x, dtype=torch.float32))
        return mu.numpy().astype(float), sig.numpy().astype(float)

    def taux_prudents(self, designs: np.ndarray, kappa: float) -> np.ndarray:
        mu, sig = self.predire_log(caracteristiques(designs))
        return np.exp(mu + kappa * sig)


def _poids(y_log: torch.Tensor) -> torch.Tensor:
    return 1.0 + 4.0 * torch.exp(-y_log ** 2 / (2.0 * 0.35 ** 2))


def entrainer(x_tr, y_tr, x_va, y_va, graine: int, reg: dict,
              chaud: Ensemble | None = None) -> tuple[Ensemble, dict]:
    """Ensemble de `n_reseaux` MLP. Normalisation sur l'ENTRAINEMENT seul.
    Chaque reseau garde SON meilleur etat de validation ; l'entrainement
    s'arrete quand AUCUN ne s'ameliore plus depuis `patience` epoques.

    `chaud` : demarrage a chaud (tours d'enrichissement) — on repart des poids
    ET de la normalisation de l'ensemble precedent, avec le reglage
    `chaud` de REGLAGES (pas plus petit, moins d'epoques)."""
    if chaud is None:
        x_moy, x_ecart = x_tr.mean(0), x_tr.std(0) + 1e-9
        y_moy, y_ecart = y_tr.mean(0), y_tr.std(0) + 1e-9
    else:
        x_moy, x_ecart = chaud.x_moy.numpy(), chaud.x_ecart.numpy()
        y_moy, y_ecart = chaud.y_moy.numpy(), chaud.y_ecart.numpy()
        reg = {**reg, **reg["chaud"]}
    xt = torch.tensor((x_tr - x_moy) / x_ecart, dtype=torch.float32)
    yt = torch.tensor((y_tr - y_moy) / y_ecart, dtype=torch.float32)
    wt = _poids(torch.tensor(y_tr, dtype=torch.float32))
    xv = torch.tensor((x_va - x_moy) / x_ecart, dtype=torch.float32)
    yv = torch.tensor((y_va - y_moy) / y_ecart, dtype=torch.float32)
    wv = _poids(torch.tensor(y_va, dtype=torch.float32))
    e = reg["n_reseaux"]
    net = EnsembleMLP(e, xt.shape[1], tuple(reg["couches"]), yt.shape[1], graine)
    if chaud is not None:
        net.load_state_dict(chaud.module.state_dict())
    opt = torch.optim.Adam(net.parameters(), lr=reg["lr"])
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=80)
    g = torch.Generator().manual_seed(1000 * graine + 999)
    meilleur = torch.full((e,), math.inf)
    attente = torch.zeros(e, dtype=torch.long)
    etat = [p.detach().clone() for p in net.parameters()]
    epoque_meilleure = torch.zeros(e, dtype=torch.long)
    epoque = 0
    for epoque in range(1, reg["epoques_max"] + 1):
        perm = torch.randperm(len(xt), generator=g)
        for i in range(0, len(xt), reg["lot"]):
            b = perm[i:i + reg["lot"]]
            opt.zero_grad()
            perte = (wt[b] * (net(xt[b]) - yt[b]) ** 2).mean(dim=(1, 2)).sum()
            perte.backward()
            opt.step()
        with torch.no_grad():
            pv = (wv * (net(xv) - yv) ** 2).mean(dim=(1, 2))
            mieux = pv < meilleur - 1e-7
            if mieux.any():
                for sauve, p in zip(etat, net.parameters()):
                    sauve[mieux] = p[mieux]
                meilleur = torch.where(mieux, pv, meilleur)
                epoque_meilleure[mieux] = epoque
            attente = torch.where(mieux, torch.zeros_like(attente), attente + 1)
        sched.step(float(pv.sum()))
        if bool((attente >= reg["patience"]).all()):
            break
    with torch.no_grad():
        for sauve, p in zip(etat, net.parameters()):
            p.copy_(sauve)
    net.requires_grad_(False)
    infos = [{"epoque_meilleure": int(epoque_meilleure[k]), "perte_val": float(meilleur[k])}
             for k in range(e)]
    return Ensemble(net, x_moy, x_ecart, y_moy, y_ecart), {"reseaux": infos, "epoques": epoque}


def metriques(ens: Ensemble, x: np.ndarray, y_log: np.ndarray, kappa: float) -> dict:
    """Diagnostic (jamais utilise pour decider) : R2 et erreur absolue
    moyenne en log (~ erreur relative) par sortie ; calibration de sigma
    (part des erreurs |y - mu| <= 2 sigma, et le kappa qui couvrirait 95 %
    des erreurs) ; admissibilite (design admissible <=> max des log-taux <= 0).

    Le R2 est TROMPEUR ici : les log-taux suivent presque une loi puissance
    des log-caracteristiques, une simple regression lineaire atteint deja
    R2 ~ 0,99 — cf. `references_regression` pour la vraie comparaison."""
    mu, sig = ens.predire_log(x)
    err = np.abs(y_log - mu)
    res = {}
    for k, s in enumerate(mo.SORTIES):
        ss_res = float(((y_log[:, k] - mu[:, k]) ** 2).sum())
        ss_tot = float(((y_log[:, k] - y_log[:, k].mean()) ** 2).sum()) or 1e-12
        res[s] = {"R2": 1.0 - ss_res / ss_tot, "MAE_log": float(err[:, k].mean())}
    res["MAE_log_global"] = float(err.mean())
    res["couverture_2sigma"] = float((err <= 2.0 * sig).mean())
    res["kappa_95"] = float(np.quantile(err / np.maximum(sig, 1e-12), 0.95))
    vrai = y_log.max(axis=1) <= 0.0
    pred = mu.max(axis=1) <= 0.0
    prud = (mu + kappa * sig).max(axis=1) <= 0.0
    res["admissibilite"] = {
        "n": int(len(vrai)), "vrais_admissibles": int(vrai.sum()),
        "VP": int((vrai & pred).sum()), "FP": int((~vrai & pred).sum()),
        "FN": int((vrai & ~pred).sum()), "VN": int((~vrai & ~pred).sum()),
        "FP_prudent": int((~vrai & prud).sum()),
    }
    return res


def references_regression(x_tr, y_tr, x_va, y_va, x_te, y_te) -> dict:
    """Erreur (MAE en log, test) de deux references SANS reseau sur les memes
    entrees : regression ridge lineaire et quadratique (termes croises
    compris), coefficient de regularisation choisi sur la validation. Montre
    ce que le reseau apporte vraiment par rapport au R2."""
    moy, ecart = x_tr.mean(0), x_tr.std(0) + 1e-9

    def base(x, quad):
        z = (x - moy) / ecart
        if quad:
            i, j = np.triu_indices(z.shape[1])
            z = np.hstack([z, z[:, i] * z[:, j]])
        return np.hstack([np.ones((len(z), 1)), z])

    res = {}
    for nom, quad in (("ridge_lineaire", False), ("ridge_quadratique", True)):
        a_tr, a_va, a_te = base(x_tr, quad), base(x_va, quad), base(x_te, quad)
        meilleur = None
        for alpha in (1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0):
            reg = alpha * np.eye(a_tr.shape[1])
            reg[0, 0] = 0.0
            w = np.linalg.solve(a_tr.T @ a_tr + reg, a_tr.T @ y_tr)
            e_va = float(np.abs(a_va @ w - y_va).mean())
            if meilleur is None or e_va < meilleur[0]:
                meilleur = (e_va, w, alpha)
        res[nom] = {"MAE_log": float(np.abs(a_te @ meilleur[1] - y_te).mean()),
                    "alpha": meilleur[2]}
    return res


# ------------------------------------------------------------- optimiseurs
def optimiser_ga(ens: Ensemble, graine: int, reg: dict,
                 probleme: "SousProbleme | None" = None) -> dict[tuple, float]:
    """Genetique de l'appli (tournoi 3, croisement uniforme, fluage +-1 /
    tirage complet, elitisme 1), vectorise, sur le cout PREDIT prudent.
    Seule difference : le tournoi tire ses 3 individus AVEC remise (l'appli :
    sans remise) — 1,25 % des triplets ont un doublon, effet negligeable.
    Renvoie l'archive {design: cout predit} de tous les individus vus."""
    p = reg["ga"]
    rng = np.random.default_rng(graine)
    pb = probleme or SousProbleme()
    n_pop, d, n = p["population"], pb.d, mo.N_SECTIONS
    p_mut, p_crois = p["mutation_pct"] / 100.0, p["croisement_pct"] / 100.0
    pop = rng.integers(0, n, size=(n_pop, d))
    pop[0] = mo.INDICE_ORIGINE
    archive: dict[tuple, float] = {}
    meilleur, stagnation = math.inf, 0
    for _g in range(p["generations"]):
        complets = pb.completer(pop)
        cout = cout_vectorise(masses(complets), ens.taux_prudents(complets, reg["kappa"]))
        for ind, c in zip(map(tuple, complets), cout):
            archive[ind] = float(c)
        ordre = np.argsort(cout)
        if cout[ordre[0]] < meilleur - 1e-9:
            meilleur, stagnation = float(cout[ordre[0]]), 0
        else:
            stagnation += 1
            if stagnation >= p["stagnation"]:
                break
        tirages = rng.integers(0, n_pop, size=(2, n_pop, 3))
        gagnants = tirages[np.arange(2)[:, None], np.arange(n_pop)[None, :],
                           np.argmin(cout[tirages], axis=2)]
        a, b = pop[gagnants[0]], pop[gagnants[1]]
        masque = rng.random((n_pop, d)) < 0.5
        croise = rng.random(n_pop) <= p_crois
        enfants = np.where(croise[:, None], np.where(masque, a, b), a)
        mute = rng.random((n_pop, d)) < p_mut
        fluage = rng.random((n_pop, d)) < 0.7
        pas = rng.choice((-1, 1), size=(n_pop, d))
        complet = rng.integers(0, n, size=(n_pop, d))
        enfants = np.where(mute & fluage, np.clip(enfants + pas, 0, n - 1), enfants)
        enfants = np.where(mute & ~fluage, complet, enfants)
        enfants[0] = pop[ordre[0]]
        pop = enfants
    return archive


def _loi_puissance(log_y: np.ndarray) -> tuple[float, float]:
    b, a = np.polyfit(LOG_A, log_y, 1)
    return float(a), float(b)


def optimiser_gradient(ens: Ensemble, graine: int, reg: dict,
                       probleme: "SousProbleme | None" = None) -> dict[tuple, float]:
    """Descente de gradient (Adam) sur log A continu de chaque famille, Iy/Iz
    par loi puissance du catalogue, cout prudent du reseau ; puis arrondi
    combinatoire (2 sections encadrantes par famille, 1024 combinaisons) des
    `retenus` meilleurs optimums continus ; puis recherche locale DISCRETE sur
    le reseau a partir des meilleurs arrondis (une famille a la fois, les 56
    sections) — le catalogue trie par A n'est pas monotone en Iy/Iz (15 et 13
    inversions) et la loi puissance laisse jusqu'a x1,44 d'ecart sur Iz :
    l'arrondi seul perdait ~1,2 % de cout predit. Renvoie {design: cout
    predit}."""
    p = reg["gradient"]
    ay, by = _loi_puissance(LOG_IY)
    az, bz = _loi_puissance(LOG_IZ)
    lo, hi = float(LOG_A.min()), float(LOG_A.max())
    g = torch.Generator().manual_seed(graine)
    pb = probleme or SousProbleme()
    s = (lo + (hi - lo) * torch.rand(p["departs"], pb.d, generator=g)).requires_grad_(True)
    longueurs = torch.tensor(LONGUEURS[pb.idx], dtype=torch.float32)
    # familles figees : leurs caracteristiques et leur masse sont constantes
    x_fige = torch.tensor(caracteristiques(pb.base[None, :]).reshape(mo.N_FAMILLES, 3),
                          dtype=torch.float32)
    masse_figee = float(masses(pb.base[None, :])[0] - masses(pb.base[None, :], pb.idx)[0])
    idx_t = torch.tensor(pb.idx)
    opt = torch.optim.Adam([s], lr=p["lr"])
    # pas decroissant lineairement jusqu'a 10 % : limite l'oscillation finale
    # autour de la frontiere (penalite exacte non derivable en r = 1)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda k: 1.0 - 0.9 * k / p["pas"])
    idx_ruine, idx_els = torch.tensor(IDX_RUINE), torch.tensor(IDX_ELS)

    def cout_continu(s_):
        libres = torch.stack([s_, ay + by * s_, az + bz * s_], dim=2)
        x = x_fige.expand(len(s_), -1, -1).clone()
        x[:, idx_t, :] = libres
        x = x.reshape(len(s_), -1)
        mu, sig = ens.predire_log_t(x)
        taux = torch.exp(mu + reg["kappa"] * sig)
        k = torch.relu(taux[:, idx_ruine] - 1.0).sum(dim=1)
        k_els = torch.relu(taux[:, idx_els] - 1.0).sum(dim=1)
        masse = (mo.RHO_KG_M3 * torch.exp(s_) * longueurs).sum(dim=1) + masse_figee
        return masse * (1.0 + k) * (1.0 + k_els)

    for _ in range(p["pas"]):
        opt.zero_grad()
        cout_continu(s).sum().backward()
        opt.step()
        sched.step()
        with torch.no_grad():
            s.clamp_(lo, hi)
    with torch.no_grad():
        final = cout_continu(s).numpy()
    meilleurs = s.detach().numpy()[np.argsort(final)[:p["retenus"]]]

    ordre_a = np.argsort(LOG_A, kind="stable")
    archive: dict[tuple, float] = {}
    bits = ((np.arange(2 ** pb.d)[:, None] >> np.arange(pb.d)) & 1)
    for sol in meilleurs:
        bas, haut = [], []
        for v in sol:
            k = int(np.searchsorted(LOG_A[ordre_a], v))
            bas.append(ordre_a[max(k - 1, 0)])
            haut.append(ordre_a[min(k, mo.N_SECTIONS - 1)])
        combos = pb.completer(np.where(bits == 1, np.array(haut)[None, :],
                                       np.array(bas)[None, :]))
        cout = cout_vectorise(masses(combos), ens.taux_prudents(combos, reg["kappa"]))
        for ind, c in zip(map(tuple, combos), cout):
            archive[ind] = min(float(c), archive.get(ind, math.inf))

    # recherche locale discrete (coordonnee par coordonnee) sur le reseau
    departs = sorted(archive, key=archive.get)[:p["retenus"]]
    for courant in departs:
        courant, c_courant = np.array(courant), archive[tuple(courant)]
        ameliore = True
        while ameliore:
            ameliore = False
            for f in pb.idx:
                voisins = np.repeat(courant[None, :], mo.N_SECTIONS, axis=0)
                voisins[:, f] = np.arange(mo.N_SECTIONS)
                cout = cout_vectorise(masses(voisins),
                                      ens.taux_prudents(voisins, reg["kappa"]))
                for ind, c in zip(map(tuple, voisins), cout):
                    archive[ind] = float(c)
                k = int(np.argmin(cout))
                if cout[k] < c_courant - 1e-9:
                    courant, c_courant, ameliore = voisins[k].copy(), float(cout[k]), True
    return archive


OPTIMISEURS = {"ga": optimiser_ga, "gradient": optimiser_gradient}


# ------------------------------------------------------------- execution
def surrogate(ev: Evaluateur, graine: int, optimiseur: str = "ga",
              reglages: dict | None = None, familles: tuple[int, ...] | None = None,
              base: tuple[int, ...] | None = None) -> dict:
    """`familles`/`base` : sous-probleme (cf. `SousProbleme`) — LHS et
    optimisation ne portent que sur les familles libres, les autres gardent
    leur section de `base`. Par defaut, les 10 familles."""
    reg = {**REGLAGES, **(reglages or {})}
    pb = SousProbleme(familles, base)
    torch.set_num_threads(1)
    temps = {"echantillonnage": 0.0, "gsa_lhs": 0.0, "entrainement": 0.0,
             "optimisation": 0.0, "gsa_verif": 0.0}

    # 1. LHS (tirage « random-cd », 0,5 a 7 s selon N) puis GSA
    t = time.perf_counter()
    designs_lhs = list(dict.fromkeys(map(tuple, pb.completer(
        lhs(reg["n_lhs"], graine, pb.d)).tolist())))
    temps["echantillonnage"] = time.perf_counter() - t
    t = time.perf_counter()
    ev.phase = "LHS"
    res_lhs = [ev.evaluer(d) for d in designs_lhs]
    temps["gsa_lhs"] = time.perf_counter() - t

    # 2. decoupage fixe des points LHS
    rng = np.random.default_rng(graine)
    perm = rng.permutation(len(designs_lhs))
    n_tr, n_va = int(0.70 * len(perm)), int(0.15 * len(perm))
    i_tr, i_va, i_te = perm[:n_tr], perm[n_tr:n_tr + n_va], perm[n_tr + n_va:]
    X = caracteristiques(np.array(designs_lhs))
    Y = cibles(res_lhs)
    x_va, y_va, x_te, y_te = X[i_va], Y[i_va], X[i_te], Y[i_te]
    designs_tr = [designs_lhs[i] for i in i_tr]
    res_tr = [res_lhs[i] for i in i_tr]

    tours = []
    deja = set(ev.memo)
    ens = None
    parite_verif = {"y": [], "mu": [], "tour": []}
    for tour in range(reg["tours"]):
        t = time.perf_counter()
        ens, info = entrainer(caracteristiques(np.array(designs_tr)), cibles(res_tr),
                              x_va, y_va, graine * 100 + tour, reg, chaud=ens)
        temps["entrainement"] += time.perf_counter() - t
        # diagnostics (jamais utilises pour decider)
        metr_test = metriques(ens, x_te, y_te, reg["kappa"])
        if tour == 0:
            metr_test_0 = metr_test
            mu_test_0 = ens.predire_log(x_te)[0]
            references = references_regression(X[i_tr], Y[i_tr], x_va, y_va, x_te, y_te)

        t = time.perf_counter()
        archive = OPTIMISEURS[optimiseur](ens, graine * 100 + tour, reg, pb)
        nouveaux = sorted((c, d) for d, c in archive.items() if d not in deja)
        choisis = [d for _c, d in nouveaux[:reg["k_verif"]]]
        temps["optimisation"] += time.perf_counter() - t

        t = time.perf_counter()
        ev.phase = f"tour {tour + 1}"
        verif = [ev.evaluer(d) for d in choisis]
        temps["gsa_verif"] += time.perf_counter() - t
        deja.update(choisis)

        mu, _sig = ens.predire_log(caracteristiques(np.array(choisis))) if choisis else (None, None)
        err = biais_gouv = err_gouv = None
        if choisis:
            y_v = cibles(verif)
            err = float(np.abs(mu - y_v).mean())
            # sortie GOUVERNANTE (le taux GSA le plus haut) de chaque design :
            # c'est elle qui decide de l'admissibilite ; biais < 0 = reseau
            # optimiste (l'optimiseur va chercher ses erreurs favorables)
            g = y_v.argmax(axis=1)
            d_g = mu[np.arange(len(g)), g] - y_v[np.arange(len(g)), g]
            err_gouv, biais_gouv = float(np.abs(d_g).mean()), float(d_g.mean())
            parite_verif["y"] += cibles(verif).tolist()
            parite_verif["mu"] += mu.tolist()
            parite_verif["tour"] += [tour] * len(choisis)
        adm = [r for r in ev.memo.values() if r["ok"]]
        meilleur = min(adm, key=lambda r: r["masse_kg"]) if adm else None
        tours.append({"tour": tour, "n_entrainement": len(designs_tr),
                      "n_verifies": len(verif),
                      "n_verifies_admissibles": sum(r["ok"] for r in verif),
                      "MAE_log_verifies": err,
                      "MAE_log_gouvernante_verifies": err_gouv,
                      "biais_log_gouvernante_verifies": biais_gouv,
                      "cout_predit_min": nouveaux[0][0] if nouveaux else None,
                      "meilleure_masse_admissible": meilleur["masse_kg"] if meilleur else None,
                      "epoques": info["epoques"],
                      "R2_test_median": float(np.median([metr_test[s]["R2"] for s in mo.SORTIES])),
                      "MAE_log_test": metr_test["MAE_log_global"],
                      "couverture_2sigma_test": metr_test["couverture_2sigma"],
                      "kappa_95_test": metr_test["kappa_95"],
                      "admissibilite_test": metr_test["admissibilite"],
                      "t_s": time.perf_counter() - ev.t0})
        designs_tr += choisis
        res_tr += verif

    adm = [r for r in ev.memo.values() if r["ok"]]
    meilleur = min(adm, key=lambda r: r["masse_kg"]) if adm else None
    return {"methode": f"surrogate_{optimiseur}", "graine": graine,
            "design": meilleur["design"] if meilleur else None,
            "final": meilleur, "meilleur_admissible": meilleur,
            "n_lhs": len(designs_lhs), "metriques_test": metr_test_0,
            "metriques_test_final": metr_test, "references_regression": references,
            "parite": {"y_test": y_te.tolist(), "mu_test_0": mu_test_0.tolist(),
                       "mu_test_final": ens.predire_log(x_te)[0].tolist(),
                       "verifies": parite_verif},
            "tours": tours, "temps": temps, "ensemble": ens,
            "lhs_admissibles": sum(r["ok"] for r in res_lhs)}
