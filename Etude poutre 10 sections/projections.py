# -*- coding: utf-8 -*-
"""
Projections 2D de l'espace des 5 familles : convexite / connexite du domaine
admissible.

Pour chaque couple de familles (Fi, Fj), les deux familles parcourent les 24
sections (IPE200 -> IPEAA80) et les 3 AUTRES restent a l'ORIGINE (IPE200) :
24 x 24 = 576 configurations par plan, toutes evaluees dans GSA par
`evaluation.Evaluateur` (meme fonction que les algorithmes).

    venv\\Scripts\\python.exe "Etude poutre 10 sections\\projections.py"

20 graphiques = les 5 x 4 couples ORDONNES (Fi en abscisse, Fj en ordonnee).
Avec une origine commune, (Fj, Fi) est le meme plan que (Fi, Fj), axes
echanges : 10 plans distincts, 20 figures. Les 20 sont aussi reunis dans une
matrice 5 x 5 (diagonale : profil 1D du cout de la famille seule).

Lecture d'une figure :
  - origine (coin bas-gauche) = IPE200 partout ; les axes vont vers les
    sections plus LEGERES (masse lineique decroissante, en kg/m) ;
  - point NOIR = la poutre entiere verifie ELU (VM <= 235 MPa) et ELS
    (|Uz centre| <= L/300) ;
  - point colore = au moins un critere depasse ; couleur = fonction cout
    (commun/opti/cout.py), echelle LOG, MEME echelle pour les 20 figures ;
  - etoile = configuration admissible la plus legere du plan.

Indicateurs par plan (dans `projections/indicateurs_plans.csv` et le titre) :
  - composantes connexes du domaine admissible (voisinage 4 sur la grille des
    sections, c.-a-d. en changeant UNE famille d'UN cran de catalogue) ;
  - « trous de convexite » : points NON admissibles situes dans l'enveloppe
    convexe (en kg/m) des points admissibles — 0 = domaine discretement convexe
    dans ce plan ;
  - « monotone » : toute configuration plus lourde (famille par famille,
    au sens des masses) qu'une configuration admissible est-elle admissible ?
"""
from __future__ import annotations

import csv
import itertools
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LogNorm  # noqa: E402
from matplotlib.ticker import NullFormatter  # noqa: E402
from matplotlib.path import Path as MplPath  # noqa: E402

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import modele as mo  # noqa: E402
from evaluation import Evaluateur  # noqa: E402

DOSSIER = mo.RESULTATS / "projections"
N = mo.N_SECTIONS
MASSES = np.array([s["masse_kg_m"] for s in mo.SECTIONS])
FAMILLES = range(1, mo.N_FAMILLES + 1)
LIBELLE = {1: "F1 (extrémités, él. 1-10)", 2: "F2 (él. 2-9)", 3: "F3 (él. 3-8)",
           4: "F4 (él. 4-7)", 5: "F5 (centre, él. 5-6)"}
CMAP = "plasma"


def config_plan(fi: int, fj: int, a: int, b: int) -> tuple:
    c = list(mo.ORIGINE)
    c[fi - 1], c[fj - 1] = a, b
    return tuple(c)


def calculer(ev: Evaluateur) -> dict[tuple[int, int], dict]:
    """{(fi, fj): {"cout": N x N, "ok": N x N, "cfg": ...}} pour fi < fj,
    tableaux indexes [a (Fi), b (Fj)]."""
    plans = {}
    t0 = time.perf_counter()
    for fi, fj in itertools.combinations(FAMILLES, 2):
        cout = np.empty((N, N))
        ok = np.zeros((N, N), dtype=bool)
        for a in range(N):
            for b in range(N):
                r = ev.evaluer(config_plan(fi, fj, a, b))
                cout[a, b], ok[a, b] = r["cout_kg"], r["ok"]
        plans[(fi, fj)] = {"cout": cout, "ok": ok}
        print(f"  plan F{fi}-F{fj} : {ok.sum():3d}/{N * N} admissibles "
              f"({ev.n_gsa} analyses GSA, {time.perf_counter() - t0:.0f} s)", flush=True)
    return plans


# ------------------------------------------------------------- indicateurs
def composantes(ok: np.ndarray) -> int:
    vu = np.zeros_like(ok)
    n = 0
    for a, b in zip(*np.nonzero(ok)):
        if vu[a, b]:
            continue
        n += 1
        pile = [(a, b)]
        vu[a, b] = True
        while pile:
            x, y = pile.pop()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                u, v = x + dx, y + dy
                if 0 <= u < N and 0 <= v < N and ok[u, v] and not vu[u, v]:
                    vu[u, v] = True
                    pile.append((u, v))
    return n


def _enveloppe(points: np.ndarray) -> np.ndarray:
    """Enveloppe convexe (chaine monotone d'Andrew), sommets dans l'ordre."""
    pts = sorted(set(map(tuple, points)))
    if len(pts) <= 2:
        return np.array(pts)

    def croix(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    bas, haut = [], []
    for p in pts:
        while len(bas) >= 2 and croix(bas[-2], bas[-1], p) <= 0:
            bas.pop()
        bas.append(p)
    for p in reversed(pts):
        while len(haut) >= 2 and croix(haut[-2], haut[-1], p) <= 0:
            haut.pop()
        haut.append(p)
    return np.array(bas[:-1] + haut[:-1])


def trous_convexite(ok: np.ndarray) -> list[tuple[int, int]]:
    """Points NON admissibles strictement dans l'enveloppe convexe (en kg/m)
    des points admissibles."""
    ia, ib = np.nonzero(ok)
    if len(ia) < 3:
        return []
    env = _enveloppe(np.c_[MASSES[ia], MASSES[ib]])
    if len(env) < 3:
        return []
    chemin = MplPath(env)
    trous = []
    for a, b in zip(*np.nonzero(~ok)):
        if chemin.contains_point((MASSES[a], MASSES[b]), radius=-1e-9) and \
                chemin.contains_point((MASSES[a], MASSES[b]), radius=1e-9):
            trous.append((a, b))
    return trous


def monotone(ok: np.ndarray) -> int:
    """Nombre de configurations NON admissibles qui dominent (plus lourdes ou
    egales sur les deux familles, en kg/m) une configuration admissible."""
    viol = 0
    for a, b in zip(*np.nonzero(~ok)):
        plus_legeres = (MASSES[:, None] <= MASSES[a]) & (MASSES[None, :] <= MASSES[b])
        if (ok & plus_legeres).any():
            viol += 1
    return viol


# ---------------------------------------------------------------- figures
def tracer_plan(ax, fx: int, fy: int, plans, norm, taille=26, legende=True):
    """Plan (Fx en abscisse, Fy en ordonnee) sur `ax`."""
    cle = (min(fx, fy), max(fx, fy))
    p = plans[cle]
    cout, ok = (p["cout"], p["ok"]) if fx < fy else (p["cout"].T, p["ok"].T)
    X, Y = np.meshgrid(MASSES, MASSES, indexing="ij")
    ko = ~ok
    # ronds (pas de carres) : des sections de masses tres proches (IPEA80 5,0 /
    # IPEAA80 4,9 kg/m, IPEAA140 / IPE120 / IPEA140...) restent distinguables
    sc = ax.scatter(X[ko], Y[ko], c=cout[ko], cmap=CMAP, norm=norm, s=taille,
                    marker="o", linewidths=0, label="hors critère (couleur = coût)")
    ax.scatter(X[ok], Y[ok], c="black", s=taille, marker="o", linewidths=0,
               label="vérifie ELU + ELS")
    if ok.any():
        ia, ib = np.nonzero(ok)
        k = np.argmin(cout[ok])
        ax.scatter([MASSES[ia[k]]], [MASSES[ib[k]]], marker="*", s=taille * 9,
                   c="#00d0ff", edgecolors="white", linewidths=0.8, zorder=5,
                   label=f"plus léger admissible : {cout[ok][k]:.1f} kg")
    ax.scatter([MASSES[0]], [MASSES[0]], marker="o", s=taille * 4, facecolors="none",
               edgecolors="#00d0ff", linewidths=1.5, zorder=5, label="origine IPE200")
    ax.set_xlim(MASSES[0] + 0.8, MASSES[-1] - 0.8)     # axes decroissants
    ax.set_ylim(MASSES[0] + 0.8, MASSES[-1] - 0.8)
    ax.set_aspect("equal")
    return sc


def indicateurs(plans) -> list[dict]:
    lignes = []
    for (fi, fj), p in plans.items():
        ok, cout = p["ok"], p["cout"]
        ia, ib = np.nonzero(ok)
        k = np.argmin(cout[ok])            # l'origine est admissible : jamais vide
        best = config_plan(fi, fj, ia[k], ib[k])
        lignes.append({
            "plan": f"F{fi}-F{fj}", "admissibles": int(ok.sum()), "total": N * N,
            "composantes_connexes": composantes(ok),
            "trous_convexite": len(trous_convexite(ok)),
            "violations_monotonie": monotone(ok),
            "plus_leger_admissible": mo.noms(best),
            "masse_min_kg": round(float(cout[ok][k]), 2),
            "cout_min_plan_kg": round(float(cout.min()), 2),
            "config_cout_min_admissible": bool(ok.flat[np.argmin(cout)]),
        })
    return lignes


def figures(plans, ind) -> None:
    DOSSIER.mkdir(exist_ok=True)
    tous = np.concatenate([p["cout"][~p["ok"]] for p in plans.values()])
    norm = LogNorm(vmin=tous.min(), vmax=tous.max())
    par_plan = {l["plan"]: l for l in ind}

    # ---- 20 figures individuelles
    for fx, fy in itertools.permutations(FAMILLES, 2):
        l = par_plan[f"F{min(fx, fy)}-F{max(fx, fy)}"]
        fig, ax = plt.subplots(figsize=(8.2, 8.6), dpi=130)
        sc = tracer_plan(ax, fx, fy, plans, norm, taille=30)
        ax.set_xlabel(f"{LIBELLE[fx]} — masse linéique (kg/m)")
        ax.set_ylabel(f"{LIBELLE[fy]} — masse linéique (kg/m)")
        autres = ", ".join(f"F{k}" for k in FAMILLES if k not in (fx, fy))
        ax.set_title(f"Projection F{fx} × F{fy}  ({autres} = IPE200)\n"
                     f"{l['admissibles']}/{l['total']} admissibles · "
                     f"{l['composantes_connexes']} composante(s) connexe(s) · "
                     f"{l['trous_convexite']} trou(s) de convexité", fontsize=10)
        cb = fig.colorbar(sc, ax=ax, shrink=0.85)
        cb.set_label("fonction coût des points hors critère (kg-éq., échelle log)")
        # sous le graphique : en haut a droite, elle masquait le coin des
        # sections les plus legeres (le plus interessant)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=2, fontsize=8)
        ax.grid(alpha=0.25)
        fig.tight_layout()
        fig.savefig(DOSSIER / f"projection_F{fx}_F{fy}.png")
        plt.close(fig)

    # ---- matrice 5 x 5
    fig, axes = plt.subplots(5, 5, figsize=(20, 20), dpi=110)
    for fx in FAMILLES:            # colonne = famille en abscisse
        for fy in FAMILLES:        # ligne = famille en ordonnee
            ax = axes[fy - 1, fx - 1]
            if fx == fy:
                # profil 1D : Fx seule, les 4 autres a l'origine = la ligne
                # "autre famille a l'indice 0" de n'importe quel plan contenant Fx
                cle = (fx, 5) if fx < 5 else (1, 5)
                arr = plans[cle]["cout"][:, 0] if fx < 5 else plans[cle]["cout"][0, :]
                okk = plans[cle]["ok"][:, 0] if fx < 5 else plans[cle]["ok"][0, :]
                ax.semilogy(MASSES, arr, "-", color="#888", lw=1)
                ax.scatter(MASSES[okk], arr[okk], c="black", s=14, zorder=3)
                ax.scatter(MASSES[~okk], arr[~okk], c=arr[~okk], cmap=CMAP, norm=norm,
                           s=14, zorder=3)
                ax.set_xlim(MASSES[0] + 0.8, MASSES[-1] - 0.8)
                ax.set_title(f"F{fx} seule (profil du coût)", fontsize=9)
                ax.yaxis.set_minor_formatter(NullFormatter())
            else:
                tracer_plan(ax, fx, fy, plans, norm, taille=9)
                l = par_plan[f"F{min(fx, fy)}-F{max(fx, fy)}"]
                ax.set_title(f"F{fx} × F{fy} · {l['composantes_connexes']} comp. · "
                             f"{l['trous_convexite']} trou(s)", fontsize=9)
            ax.tick_params(labelsize=7)
            if fy == 5:
                ax.set_xlabel(f"F{fx} (kg/m)", fontsize=9)
            if fx == 1:
                ax.set_ylabel(f"F{fy} (kg/m)" if fx != fy else "coût (kg-éq.)", fontsize=9)
    fig.suptitle("Poutre bi-encastrée 5 m, 10 sous-sections symétriques — projections 2D "
                 "(3 autres familles = IPE200)\nnoir : ELU + ELS vérifiés · couleur : "
                 "fonction coût (log) · origine IPE200 en bas à gauche, axes vers les "
                 "sections plus légères", fontsize=14)
    sm = plt.cm.ScalarMappable(norm=norm, cmap=CMAP)
    fig.colorbar(sm, ax=axes, shrink=0.5, pad=0.01, label="fonction coût (kg-éq., log)")
    fig.savefig(DOSSIER / "matrice_projections.png")
    plt.close(fig)


def main() -> None:
    t0 = time.perf_counter()
    with Evaluateur() as ev:
        print(f"cache : {len(ev.cache)} configuration(s) deja evaluee(s)")
        plans = calculer(ev)
        print(f"{ev.n_gsa} nouvelles analyses GSA "
              f"({ev.t_gsa / max(ev.n_gsa, 1):.3f} s/analyse)")
    ind = indicateurs(plans)
    DOSSIER.mkdir(exist_ok=True)
    with open(DOSSIER / "indicateurs_plans.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(ind[0]), delimiter=";")
        w.writeheader()
        w.writerows(ind)
    for l in ind:
        print(l)
    figures(plans, ind)
    print(f"termine en {time.perf_counter() - t0:.0f} s -> {DOSSIER}")


if __name__ == "__main__":
    main()
