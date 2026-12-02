# -*- coding: utf-8 -*-
"""
Plan complet des configurations (F1 x F2) : chaque point = une analyse GSA
(cf. evaluation.py), colore par la fonction cout (commun/opti/cout.py, avec
le terme de stabilite globale ajoute le 12/10/2026).

    python "Etude poutre 3 appuis\\carte.py"             # serie IPE pure (18 x 18)
    python "Etude poutre 3 appuis\\carte.py" --complet   # tout IPE.csv (68 x 68)
    python "Etude poutre 3 appuis\\carte.py" --ldev1=2   # variante : maintien lateral
                                                         # de la travee principale tous les 2 m

Produit dans resultats/ :
  carte_cout_<serie>.png        le plan, couleur = cout (echelle log), points
                                admissibles cercles de noir, minima locaux et
                                optimum marques, composantes connexes etiquetees
  carte_criteres_<serie>.png    meme plan, couleur = critere qui gouverne
  bilan_<serie>.txt             composantes, minima locaux, chiffres cles
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LogNorm, ListedColormap  # noqa: E402

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

from evaluation import Evaluateur  # noqa: E402
import modele as mo  # noqa: E402


def composantes(admis: set[tuple[int, int]]) -> dict[tuple[int, int], int]:
    """Composantes connexes de l'admissible, voisinage « un cran » (une seule
    famille change d'une section dans le catalogue range par masse)."""
    comp, nc = {}, 0
    for p in sorted(admis):
        if p in comp:
            continue
        pile = [p]
        comp[p] = nc
        while pile:
            a, b = pile.pop()
            for q in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if q in admis and q not in comp:
                    comp[q] = nc
                    pile.append(q)
        nc += 1
    return comp


def minima_locaux(res: dict, admis: set) -> list[tuple[int, int]]:
    """Admissibles sans voisin admissible plus leger dans la boite +-1 cran
    (les deux familles peuvent bouger d'un cran en meme temps, 8 voisins)."""
    out = []
    for (a, b) in admis:
        m = res[(a, b)]["masse_kg"]
        if not any((a + da, b + db) in admis and res[(a + da, b + db)]["masse_kg"] < m - 1e-9
                   for da in (-1, 0, 1) for db in (-1, 0, 1) if (da, db) != (0, 0)):
            out.append((a, b))
    return sorted(out, key=lambda p: res[p]["masse_kg"])


def escalier(admis: set, origine: tuple[int, int], ordre: tuple[int, int],
             profondeur: int = 10) -> tuple[int, int]:
    """L'algorithme « escalier » de l'appli (`_algo_escalier`) rejoue sur le
    plan : famille par famille dans `ordre`, on essaie les sections plus
    LEGERES que l'origine de la plus lourde a la plus legere, on garde la
    derniere qui passe, on abandonne apres `profondeur` echecs consecutifs ;
    la section retenue reste pour la famille suivante."""
    s = list(origine)
    for fam in ordre:
        retenue, echecs = origine[fam], 0
        for k in range(origine[fam] - 1, -1, -1):
            essai = list(s)
            essai[fam] = k
            if tuple(essai) in admis:
                retenue, echecs = k, 0
            else:
                echecs += 1
                if echecs >= profondeur:
                    break
        s[fam] = retenue
    return tuple(s)


def descente_un_cran(res: dict, admis: set, origine: tuple[int, int]) -> tuple[int, int]:
    """Descente gloutonne dans la boite -1 cran (une ou deux familles a la
    fois) : on va au voisin admissible le plus leger tant qu'il en existe."""
    s = origine
    while True:
        voisins = [(s[0] + a, s[1] + b) for a in (-1, 0) for b in (-1, 0) if (a, b) != (0, 0)]
        voisins = [v for v in voisins if v in admis]
        if not voisins:
            return s
        s = min(voisins, key=lambda v: res[v]["masse_kg"])


def critere_gouvernant(r: dict) -> str:
    if r["ok"]:
        return "admissible"
    d = {"ELU (resistance)": max(r["elu_F1"], r["elu_F2"]),
         "deversement / stabilite": max(r["stab_1"], r["stab_2"]),
         "ELS (fleche L/200)": max(r["taux_els_1"], r["taux_els_2"])}
    return max(d, key=d.get)


def main() -> None:
    complet = "--complet" in sys.argv
    ldev1 = next((float(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--ldev1=")), None)
    hyp_dev = (f"déversement travée principale avec maintien latéral tous les {ldev1:g} m"
               if ldev1 is not None else "déversement sur la portée entière (8 m, sans maintien)")
    with Evaluateur(serie_pure=not complet, ldev1_m=ldev1) as ev:
        n = len(ev.sections)
        for i1 in range(n):
            for i2 in range(n):
                ev.evaluer(i1, i2)
            print(f"  F1 = {ev.sections[i1]['nom']:8s} fait ({ev.n_gsa} analyses GSA)", flush=True)
        res = dict(ev.cache)
        noms = [s["nom"] for s in ev.sections]
        serie = ev.serie
        t_moy = ev.t_gsa / max(ev.n_gsa, 1)

    admis = {p for p, r in res.items() if r["ok"]}
    comp = composantes(admis)
    nc = len(set(comp.values()))
    tailles = sorted((sum(1 for v in comp.values() if v == k) for k in range(nc)), reverse=True)
    minima = minima_locaux(res, admis)
    opt = minima[0] if minima else None

    # ---------------------------------------------------------------- bilan
    lignes = [f"Serie : {serie} ({n} sections, {n * n} configurations, "
              f"{t_moy:.2f} s/analyse GSA)",
              f"Admissibles : {len(admis)} / {n * n}",
              f"Composantes connexes (voisinage un cran) : {nc}, tailles {tailles}",
              f"Minima locaux (boite +-1 cran sur les 2 familles) : {len(minima)}"]
    for p in minima:
        r = res[p]
        lignes.append(f"  {r['masse_kg']:7.1f} kg  F1={r['F1']:8s} F2={r['F2']:8s} "
                      f"composante {comp[p]}  ELU {max(r['elu_F1'], r['elu_F2']):.2f}  "
                      f"stab {r['stab_1']:.2f}/{r['stab_2']:.2f}  "
                      f"ELS {r['els_1_mm']:.1f}/{r['els_2_mm']:.1f} mm  M_B {r['M_B_kNm']:.0f} kNm")
    gouv = {}
    for r in res.values():
        g = critere_gouvernant(r)
        gouv[g] = gouv.get(g, 0) + 1
    lignes.append("Critere gouvernant : " + ", ".join(f"{k} {v}" for k, v in gouv.items()))

    # --- point de depart « design d'ingenieur » : l'espace que l'appli explore
    #     vraiment (sections plus legeres que l'origine seulement)
    arg_o = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--origine=")), None)
    origine, boite_comp = None, {}
    suffixe = ""
    if arg_o:
        o1, o2 = arg_o.split("/")
        origine = (noms.index(o1), noms.index(o2))
        suffixe = f"_depart_{o1}-{o2}"
        boite = {p for p in admis if p[0] <= origine[0] and p[1] <= origine[1]}
        boite_comp = composantes(boite)
        nb = len(set(boite_comp.values()))
        w0 = res[origine]["masse_kg"]
        sous_niveau = composantes({p for p in admis if res[p]["masse_kg"] <= w0})
        lignes += ["", f"Depart {o1} / {o2} ({w0:.1f} kg, "
                       f"{'admissible' if origine in admis else 'NON admissible'})",
                   f"  espace explore par l'appli (vers le bas) : {len(boite)} admissibles, "
                   f"{nb} composante(s) connexe(s)",
                   f"  sous-niveau {{admissible, masse <= {w0:.0f} kg}} : "
                   f"{len(set(sous_niveau.values()))} composante(s)"]
        for nom_algo, s in (
                ("escalier F1 puis F2 (profondeur 10)", escalier(admis, origine, (0, 1))),
                ("escalier F2 puis F1 (profondeur 10)", escalier(admis, origine, (1, 0))),
                ("descente un cran (2 familles a la fois)", descente_un_cran(res, admis, origine))):
            lignes.append(f"  {nom_algo:42s} -> {noms[s[0]]} / {noms[s[1]]}  "
                          f"{res[s]['masse_kg']:.1f} kg")
    (mo.RESULTATS / f"bilan_{serie}{suffixe}.txt").write_text("\n".join(lignes), encoding="utf-8")
    print("\n".join(lignes))

    # ------------------------------------------------------- carte du cout
    xs = [p[0] for p in res]
    ys = [p[1] for p in res]
    couts = [res[p]["cout_kg"] for p in res]
    taille_pt = 260 if n <= 20 else 22
    fig, ax = plt.subplots(figsize=(11, 10.5) if n <= 20 else (15, 14.5))
    sc = ax.scatter(xs, ys, c=couts, cmap="viridis_r", norm=LogNorm(min(couts), max(couts)),
                    s=taille_pt, marker="s", edgecolors="none", zorder=2)
    ax.scatter([p[0] for p in admis], [p[1] for p in admis], s=taille_pt * 0.55,
               facecolors="none", edgecolors="black", linewidths=1.8 if n <= 20 else 0.8,
               zorder=3, label="admissible (coût = masse)")
    if minima:
        ax.scatter([p[0] for p in minima], [p[1] for p in minima], marker="*",
                   s=taille_pt * 1.4 if n <= 20 else 120, c="white", edgecolors="black",
                   linewidths=1.0, zorder=4, label="minimum local (boîte ±1 cran)")
    if opt:
        ax.scatter([opt[0]], [opt[1]], marker="*", s=taille_pt * 2.2 if n <= 20 else 260,
                   c="red", edgecolors="black", linewidths=1.0, zorder=5,
                   label=f"optimum : {res[opt]['F1']} / {res[opt]['F2']} — "
                         f"{res[opt]['masse_kg']:.0f} kg")
    if n <= 20:
        for p in minima:
            ax.annotate(f"{res[p]['masse_kg']:.0f} kg", p, xytext=(8, 8),
                        textcoords="offset points", fontsize=9, fontweight="bold", zorder=6)
        # etiquettes d'ilots : ceux de l'espace explore depuis le depart s'il
        # y en a un, sinon ceux du plan entier — seulement s'il y en a plusieurs
        etiquettes = boite_comp if origine is not None else comp
        n_ilots = len(set(etiquettes.values()))
        if n_ilots > 1:
            for k in range(n_ilots):
                pts = [p for p, v in etiquettes.items() if v == k]
                bas = min(pts, key=lambda p: (p[1], p[0]))
                ax.annotate(f"îlot {chr(65 + k)} ({len(pts)} pt)", bas, xytext=(-14, -4),
                            textcoords="offset points", ha="right", va="center",
                            fontsize=10, color="crimson", fontweight="bold",
                            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="crimson",
                                      alpha=0.9), zorder=7)
    if origine is not None:
        ax.add_patch(plt.Rectangle((-0.5, -0.5), origine[0] + 1, origine[1] + 1, fill=False,
                                   ls="--", lw=1.6, ec="crimson", zorder=4))
        ax.scatter([origine[0]], [origine[1]], marker="D", s=taille_pt * 0.6, c="crimson",
                   edgecolors="black", zorder=6,
                   label=f"départ {noms[origine[0]]} / {noms[origine[1]]} — espace exploré "
                         f"par l'appli (tirets) : {len(set(boite_comp.values()))} composante(s)")
    pas = 1 if n <= 20 else 3
    ax.set_xticks(range(0, n, pas))
    ax.set_xticklabels(noms[::pas], rotation=90, fontsize=9 if n <= 20 else 7)
    ax.set_yticks(range(0, n, pas))
    ax.set_yticklabels(noms[::pas], fontsize=9 if n <= 20 else 7)
    ax.set_xlim(-0.6, n - 0.4)
    ax.set_ylim(-0.6, n - 0.4)
    ax.set_xlabel("F1 — travée principale 8 m (chargée), sections rangées par masse")
    ax.set_ylabel("F2 — travée d'ancrage 2 m (non chargée), sections rangées par masse")
    ax.set_title(f"Poutre sur 3 appuis, q = 30 kN/m — {len(admis)} configurations admissibles "
                 f"sur {n * n}, {nc} îlot(s), {len(minima)} minimum(s) local(aux)\n"
                 f"ELU + {hyp_dev} + ELS L/200 — couleur = fonction coût",
                 fontsize=11)
    ax.grid(True, color="0.85", linewidth=0.5, zorder=0)
    cb = fig.colorbar(sc, ax=ax, shrink=0.85)
    cb.set_label("coût = masse × pénalités (kg-éq., échelle log)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=2, fontsize=9,
              framealpha=0.95)
    fig.tight_layout()
    fig.savefig(mo.RESULTATS / f"carte_cout_{serie}{suffixe}.png", dpi=150)
    plt.close(fig)

    # --------------------------------------------- carte du critere gouvernant
    cats = ["admissible", "ELU (resistance)", "deversement / stabilite", "ELS (fleche L/200)"]
    couleurs = ["#1a1a1a", "#d62728", "#ff7f0e", "#1f77b4"]
    fig, ax = plt.subplots(figsize=(10, 9) if n <= 20 else (14, 13))
    for cat, col in zip(cats, couleurs):
        pts = [p for p, r in res.items() if critere_gouvernant(r) == cat]
        if pts:
            ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=taille_pt, marker="s",
                       c=col, label=f"{cat} ({len(pts)})", zorder=2)
    ax.set_xticks(range(0, n, pas))
    ax.set_xticklabels(noms[::pas], rotation=90, fontsize=9 if n <= 20 else 7)
    ax.set_yticks(range(0, n, pas))
    ax.set_yticklabels(noms[::pas], fontsize=9 if n <= 20 else 7)
    ax.set_xlabel("F1 — travée principale 8 m")
    ax.set_ylabel("F2 — travée d'ancrage 2 m")
    ax.set_title("Critère qui gouverne (le plus dépassé) — noir = admissible", fontsize=11)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=4, fontsize=9,
              framealpha=0.95)
    ax.grid(True, color="0.85", linewidth=0.5, zorder=0)
    fig.tight_layout()
    fig.savefig(mo.RESULTATS / f"carte_criteres_{serie}.png", dpi=150)
    plt.close(fig)
    print(f"figures : {mo.RESULTATS}")


if __name__ == "__main__":
    main()
