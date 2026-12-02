# -*- coding: utf-8 -*-
"""
Plan complet (montant x diagonales) du tipi : chaque point = une analyse GSA
jugee par l'appv2 (cf. evaluation.py), colore par la fonction cout.

    python "Etude tipi 3 barres\\carte.py"

Produit dans resultats/ :
  carte_cout.png        le plan, couleur = cout (log), admissibles cercles,
                        minima locaux, optimum, zones du sous-niveau
  carte_criteres.png    critere qui gouverne (le plus depasse)
  profils_cout.png      le cout le long de quelques colonnes (diagonales
                        fixees) : la crete qui separe les deux zones
  bilan.txt             composantes, minima locaux, sous-niveaux, chiffres cles
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LogNorm  # noqa: E402

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

from evaluation import Evaluateur  # noqa: E402
import modele as mo  # noqa: E402


def composantes(points: set[tuple[int, int]]) -> dict[tuple[int, int], int]:
    """Composantes connexes, voisinage « un cran » (une seule famille change
    d'une section ; pour le montant, « absent » est le cran sous IPE80)."""
    comp, nc = {}, 0
    for p in sorted(points):
        if p in comp:
            continue
        pile, comp[p] = [p], nc
        while pile:
            a, b = pile.pop()
            for q in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if q in points and q not in comp:
                    comp[q] = nc
                    pile.append(q)
        nc += 1
    return comp


def minima_locaux(res: dict, admis: set) -> list[tuple[int, int]]:
    """Admissibles sans voisin admissible plus leger dans la boite +-1 cran."""
    out = []
    for (a, b) in admis:
        m = res[(a, b)]["masse_kg"]
        if not any((a + da, b + db) in admis and res[(a + da, b + db)]["masse_kg"] < m - 1e-9
                   for da in (-1, 0, 1) for db in (-1, 0, 1) if (da, db) != (0, 0)):
            out.append((a, b))
    return sorted(out, key=lambda p: res[p]["masse_kg"])


def minima_cout(res: dict) -> list[tuple[int, int]]:
    """Minima locaux du COUT sur toute la grille (admissible ou non), boite
    +-1 cran : ce que verrait un algorithme qui descend la fonction cout."""
    out = []
    for (a, b), r in res.items():
        if not any((a + da, b + db) in res and res[(a + da, b + db)]["cout_kg"] < r["cout_kg"] - 1e-9
                   for da in (-1, 0, 1) for db in (-1, 0, 1) if (da, db) != (0, 0)):
            out.append((a, b))
    return sorted(out, key=lambda p: res[p]["cout_kg"])


def critere_gouvernant(r: dict) -> str:
    if r["ok"]:
        return "admissible"
    d = {"flambement du montant": r["stab_montant"] or 0.0,
         "flambement des diagonales": r["stab_diag"],
         "résistance de section (§6.2)": max(r["elu_montant"] or 0.0, r["elu_diag"])}
    return max(d, key=d.get)


def main() -> None:
    with Evaluateur() as ev:
        nv, nd = len(ev.noms_montant), len(ev.noms_diag)
        for iv in range(nv):                    # 0 = absent : modele sans montant d'abord
            for id_ in range(nd):
                ev.evaluer(iv, id_)
            print(f"  montant {ev.noms_montant[iv]:7s} fait ({ev.n_gsa} analyses GSA)", flush=True)
        res = dict(ev.cache)
        nm, ndg = ev.noms_montant, ev.noms_diag
        t_moy = ev.t_gsa / max(ev.n_gsa, 1)

    admis = {p for p, r in res.items() if r["ok"]}
    comp = composantes(admis)
    nc = len(set(comp.values()))
    minima = minima_locaux(res, admis)
    opt = minima[0]
    mc = minima_cout(res)
    nom = lambda p: f"{nm[p[0]]} / {ndg[p[1]]}"    # noqa: E731

    lignes = [f"Tipi 3 barres rotule, P = {mo.CHARGE / 1e3:.0f} kN vertical au sommet, S235, "
              f"serie IPE80-IPE500 (classes 4 exclues)",
              f"Montant : absent + {nv - 1} sections ; diagonales : {nd} sections ; "
              f"{len(res)} configurations ({t_moy:.2f} s/analyse GSA)",
              f"Admissibles : {len(admis)} / {len(res)}",
              f"Composantes connexes du plan entier (voisinage un cran) : {nc}",
              f"Minima locaux de la MASSE sur l'admissible (boite +-1 cran) : {len(minima)}"]
    for p in minima:
        r = res[p]
        lignes.append(f"  {r['masse_kg']:6.1f} kg  {nom(p):17s} N montant {r['N_montant_kN']:7.1f} kN"
                      f"  N diag {r['N_diag_kN']:7.1f} kN  flamb. montant "
                      f"{'  -  ' if r['stab_montant'] is None else format(r['stab_montant'], '.2f')}"
                      f"  diag {r['stab_diag']:.2f}")
    lignes.append(f"Minima locaux du COUT sur toute la grille (boite +-1 cran) : {len(mc)}")
    for p in mc:
        lignes.append(f"  cout {res[p]['cout_kg']:6.1f}  {nom(p):17s} "
                      f"{'admissible' if res[p]['ok'] else 'NON admissible'}")
    # sous-niveaux : a chaque niveau de masse, combien de morceaux ?
    lignes.append("Sous-niveaux {admissible, masse <= c} en plusieurs morceaux :")
    vus = set()
    for c in sorted({res[p]["masse_kg"] for p in admis}):
        cs = composantes({p for p in admis if res[p]["masse_kg"] <= c})
        k = len(set(cs.values()))
        if k > 1 and k not in vus:
            vus.add(k)
            lignes.append(f"  c = {c:6.1f} kg : {k} morceaux")
    if not vus:
        lignes.append("  aucun")
    # la crete : colonne par colonne, le motif admissible le long du montant
    lignes.append("Colonnes (diagonales fixees), montant absent -> IPE500 (# admissible, . refuse) :")
    for b in range(nd):
        motif = "".join("#" if (a, b) in admis else "." for a in range(nv))
        lignes.append(f"  diag {ndg[b]:7s} {motif}")
    gouv = {}
    for r in res.values():
        g = critere_gouvernant(r)
        gouv[g] = gouv.get(g, 0) + 1
    lignes.append("Critere gouvernant : " + ", ".join(f"{k} {v}" for k, v in gouv.items()))
    (mo.RESULTATS / "bilan.txt").write_text("\n".join(lignes), encoding="utf-8")
    print("\n".join(lignes))

    # ------------------------------------------------------- carte du cout
    pts = list(res)
    couts = [res[p]["cout_kg"] for p in pts]
    fig, ax = plt.subplots(figsize=(11.5, 10.5))
    sc = ax.scatter([p[0] for p in pts], [p[1] for p in pts], c=couts, cmap="viridis_r",
                    norm=LogNorm(min(couts), max(couts)), s=330, marker="s", edgecolors="none",
                    zorder=2)
    ax.scatter([p[0] for p in admis], [p[1] for p in admis], s=180, facecolors="none",
               edgecolors="black", linewidths=1.8, zorder=3, label="admissible (coût = masse)")
    ax.scatter([p[0] for p in minima], [p[1] for p in minima], marker="*", s=420, c="white",
               edgecolors="black", linewidths=1.0, zorder=4, label="minimum local (boîte ±1 cran)")
    ax.scatter([opt[0]], [opt[1]], marker="*", s=650, c="red", edgecolors="black", zorder=5,
               label=f"optimum : {nom(opt)} — {res[opt]['masse_kg']:.1f} kg")
    for p in minima:
        ax.annotate(f"{res[p]['masse_kg']:.1f} kg", p, xytext=(9, 9), textcoords="offset points",
                    fontsize=9, fontweight="bold", zorder=6)
    ax.axvline(0.5, color="crimson", ls="--", lw=1.2, zorder=1)
    ax.set_xticks(range(nv))
    ax.set_xticklabels(nm, rotation=90, fontsize=9)
    ax.set_yticks(range(nd))
    ax.set_yticklabels(ndg, fontsize=9)
    ax.set_xlim(-0.6, nv - 0.4)
    ax.set_ylim(-0.6, nd - 0.4)
    ax.set_xlabel("F1 — montant 1 m (« absent » = pas de montant, puis sections rangées par masse)")
    ax.set_ylabel("F2 — diagonales 1,41 m (les deux), sections rangées par masse")
    ax.set_title(f"Tipi 3 barres rotulé, P = {mo.CHARGE / 1e3:.0f} kN — {len(admis)} admissibles "
                 f"sur {len(res)}, {len(minima)} minima locaux\n"
                 "§6.2 + flambement §6.3.1 (Lcr = longueur) — couleur = fonction coût",
                 fontsize=11)
    ax.grid(True, color="0.85", linewidth=0.5, zorder=0)
    cb = fig.colorbar(sc, ax=ax, shrink=0.85)
    cb.set_label("coût = masse × (1 + K)² (kg-éq., échelle log)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, fontsize=9, framealpha=0.95)
    fig.tight_layout()
    fig.savefig(mo.RESULTATS / "carte_cout.png", dpi=150)
    plt.close(fig)

    # --------------------------------------------- carte du critere gouvernant
    cats = ["admissible", "flambement du montant", "flambement des diagonales",
            "résistance de section (§6.2)"]
    couleurs = ["#1a1a1a", "#d62728", "#ff7f0e", "#1f77b4"]
    fig, ax = plt.subplots(figsize=(10.5, 9.5))
    for cat, col in zip(cats, couleurs):
        q = [p for p, r in res.items() if critere_gouvernant(r) == cat]
        if q:
            ax.scatter([p[0] for p in q], [p[1] for p in q], s=330, marker="s", c=col,
                       label=f"{cat} ({len(q)})", zorder=2)
    ax.set_xticks(range(nv))
    ax.set_xticklabels(nm, rotation=90, fontsize=9)
    ax.set_yticks(range(nd))
    ax.set_yticklabels(ndg, fontsize=9)
    ax.set_xlabel("F1 — montant")
    ax.set_ylabel("F2 — diagonales")
    ax.set_title("Critère qui gouverne (le plus dépassé) — noir = admissible", fontsize=11)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, fontsize=9)
    ax.grid(True, color="0.85", linewidth=0.5, zorder=0)
    fig.tight_layout()
    fig.savefig(mo.RESULTATS / "carte_criteres.png", dpi=150)
    plt.close(fig)

    # ------------------------------------------------ profils : la crete
    cols = [b for b in range(nd) if (0, b) in admis][:4]
    fig, ax = plt.subplots(figsize=(11, 6))
    for b in cols:
        xs = list(range(nv))
        ys = [res[(a, b)]["cout_kg"] for a in xs]
        ax.plot(xs, ys, "-", lw=1.4, label=f"diagonales {ndg[b]}")
        ok = [a for a in xs if (a, b) in admis]
        ax.scatter(ok, [res[(a, b)]["cout_kg"] for a in ok], s=40, c="black", zorder=3)
        ko = [a for a in xs if (a, b) not in admis]
        ax.scatter(ko, [res[(a, b)]["cout_kg"] for a in ko], s=40, facecolors="white",
                   edgecolors="crimson", zorder=3)
    ax.set_yscale("log")
    ax.set_xticks(range(nv))
    ax.set_xticklabels(nm, rotation=90, fontsize=9)
    ax.set_xlabel("montant (diagonales fixées)")
    ax.set_ylabel("coût (kg-éq., log)")
    ax.set_title("Coût le long du montant, diagonales fixées — points noirs admissibles, "
                 "blancs refusés", fontsize=11)
    ax.grid(True, color="0.85", linewidth=0.5)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(mo.RESULTATS / "profils_cout.png", dpi=150)
    plt.close(fig)
    print(f"figures : {mo.RESULTATS}")


if __name__ == "__main__":
    main()
