# -*- coding: utf-8 -*-
"""
Figures et tableau de synthese a partir de resultats/executions.json (ecrit
par comparer.py) — aucun calcul GSA ici.

    python figures.py            # etude complete
    python figures.py --rapide   # sorties de comparer.py --rapide
"""
from __future__ import annotations

import argparse
import io
import json
import statistics as st
import sys
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import numpy as np  # noqa: E402

import modele as mo  # noqa: E402

# palette categorielle de reference (ordre fixe) + encre / surface
COULEURS = {"descente": "#2a78d6", "genetique": "#eb6834",
            "surrogate_ga": "#1baf7a", "surrogate_gradient": "#eda100",
            "genetique_long": "#e87ba4", "surrogate_ga_1x64": "#008300"}
MARQUEURS = {"descente": "s", "genetique": "o", "surrogate_ga": "^",
             "surrogate_gradient": "D", "genetique_long": "v", "surrogate_ga_1x64": "P"}
LIBELLES = {"descente": "Descente (plus sollicité)", "genetique": "Génétique (appli)",
            "surrogate_ga": "Surrogate + génétique", "surrogate_gradient": "Surrogate + gradient",
            "genetique_long": "Génétique, budget long",
            "surrogate_ga_1x64": "Surrogate 1×64 + génétique"}
ENCRE, ENCRE_2, GRILLE, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
SEGMENTS = [("echantillonnage", "Tirage LHS", "#6250d6"),
            ("gsa_lhs", "GSA — points LHS", "#2a78d6"),
            ("entrainement", "Entraînement du réseau", "#eb6834"),
            ("optimisation", "Optimisation sur le réseau", "#1baf7a"),
            ("gsa_verif", "GSA — vérifications", "#eda100")]
BUDGETS = (331, 660, 1280, 2500)   # budgets des methodes : descente, surrogate, genetique, genetique long

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRILLE, "axes.labelcolor": ENCRE_2, "xtick.color": ENCRE_2,
    "ytick.color": ENCRE_2, "text.color": ENCRE, "axes.grid": True,
    "grid.color": GRILLE, "grid.linewidth": 0.8, "axes.spines.top": False,
    "axes.spines.right": False, "font.size": 10, "axes.titlesize": 11,
    "axes.titleweight": "normal", "legend.frameon": False,
})


def _enregistrer(fig, chemin) -> None:
    """PNG ecrit avec nouvelles tentatives : sous OneDrive, un fichier en
    cours de synchronisation refuse parfois l'ouverture (OSError 22)."""
    tampon = io.BytesIO()
    fig.savefig(tampon, dpi=160, format="png")
    for essai in range(10):
        try:
            chemin.write_bytes(tampon.getvalue())
            return
        except OSError:
            if essai == 9:
                raise
            time.sleep(1.0)


def _principales(execs, n_principal):
    """Comparaison principale : toutes les methodes sans N (descente,
    genetiques) + les surrogates a N principal (pas la courbe)."""
    return [e for e in execs if e["n_lhs"] is None or e["n_lhs"] == n_principal]


def _masse(e):
    return e["meilleur_admissible"]["masse_kg"] if e["meilleur_admissible"] else np.nan


def _courbe_meilleur(trace, axe):
    """(x, meilleure masse admissible vue jusque-la), x = temps (axe=0) ou
    nombre d'analyses GSA (axe=1)."""
    xs, ys, best = [], [], np.inf
    for t, n, masse, _c, ok in trace:
        if ok and masse < best:
            best = masse
            xs.append(t if axe == 0 else n)
            ys.append(best)
    if xs:
        dernier = trace[-1][0] if axe == 0 else trace[-1][1]
        xs.append(dernier)
        ys.append(best)
    return xs, ys


def fig_comparaison(execs, sortie):
    methodes = list(COULEURS)
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, cle, titre in ((axes[0], "masse", "Masse admissible obtenue (kg)"),
                           (axes[1], "duree_s", "Temps de calcul (s)")):
        for k, m in enumerate(methodes):
            vals = [(_masse(e) if cle == "masse" else e["duree_s"])
                    for e in execs if e["methode"] == m]
            vals = [v for v in vals if np.isfinite(v)]
            if not vals:
                continue
            y = np.full(len(vals), k) + np.linspace(-0.12, 0.12, len(vals))
            ax.scatter(vals, y, s=46, color=COULEURS[m], marker=MARQUEURS[m],
                       edgecolor=SURFACE, linewidth=1.2, zorder=3)
            med = st.median(vals)
            ax.plot([med, med], [k - 0.28, k + 0.28], color=ENCRE, lw=2, zorder=4)
            ax.annotate(f"{med:,.0f}".replace(",", " "), (max(vals), k),
                        xytext=(10, 0), textcoords="offset points",
                        ha="left", va="center", fontsize=9, color=ENCRE_2)
        ax.margins(x=0.12)
        ax.set_yticks(range(len(methodes)), [LIBELLES[m] for m in methodes])
        ax.set_ylim(-0.6, len(methodes) - 0.3)
        ax.invert_yaxis()
        ax.set_title(titre, loc="left")
        ax.grid(axis="y", visible=False)
    axes[1].set_yticklabels([])
    fig.text(0.01, 0.01, "Un point par exécution (graine) ; trait noir = médiane.",
             color=ENCRE_2, fontsize=8.5)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _enregistrer(fig, sortie / "fig_comparaison.png")
    plt.close(fig)


def fig_convergence(execs, sortie, axe, nom, xlabel):
    fig, ax = plt.subplots(figsize=(8, 4.2))
    vus = set()
    toutes, finales = [], []
    for e in execs:
        xs, ys = _courbe_meilleur(e["trace"], axe)
        if not xs:
            continue
        toutes += ys
        finales.append(ys[-1])
        m = e["methode"]
        ax.step(xs, ys, where="post", color=COULEURS[m], lw=1.6, alpha=0.85,
                label=LIBELLES[m] if m not in vus else None)
        ax.plot(xs[-1], ys[-1], marker=MARQUEURS[m], color=COULEURS[m], ms=7,
                mec=SURFACE, mew=1.2)
        vus.add(m)
    if toutes:
        # toutes les valeurs FINALES visibles (la descente finit bien plus haut)
        bas = min(toutes)
        ax.set_ylim(bas * 0.97, max(max(finales) * 1.15, bas * 1.6))
    ax.set_xlim(left=0)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Meilleure masse admissible (kg)")
    ax.set_title("Convergence — meilleur design admissible (vérifié GSA) trouvé jusque-là",
                 loc="left")
    ax.legend(loc="upper right")
    fig.tight_layout()
    _enregistrer(fig, sortie / nom)
    plt.close(fig)


def fig_temps_surrogate(execs, sortie):
    lignes = [e for e in execs if e["methode"].startswith("surrogate") and "temps" in e]
    if not lignes:
        return
    fig, ax = plt.subplots(figsize=(9, 0.35 * len(lignes) + 1.4))
    for k, e in enumerate(lignes):
        g = 0.0
        for cle, lib, coul in SEGMENTS:
            v = e["temps"].get(cle, 0.0)
            ax.barh(k, v, left=g, color=coul, edgecolor=SURFACE, linewidth=2,
                    height=0.7, label=lib if k == 0 else None)
            g += v
        ax.text(g + 2, k, f"{e['duree_s']:.0f} s", va="center", fontsize=8.5, color=ENCRE_2)
    ax.set_yticks(range(len(lignes)), [e["etiquette"].replace("surrogate_", "")
                                       for e in lignes], fontsize=8.5)
    ax.invert_yaxis()
    ax.set_xlabel("Temps (s)")
    ax.set_title("Surrogate — décomposition du temps de calcul", loc="left", pad=40)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=3, fontsize=8.5,
              borderaxespad=0.2)
    fig.tight_layout()
    _enregistrer(fig, sortie / "fig_temps_surrogate.png")
    plt.close(fig)


def fig_parite(execs, sortie):
    e = next((e for e in execs if e.get("parite") and e["methode"] == "surrogate_ga"), None)
    if e is None:
        return
    p = e["parite"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4))
    jeux = ((axes[0], np.exp(p["y_test"]), np.exp(p["mu_test_0"]),
             f"Jeu de test LHS ({len(p['y_test'])} designs × 17 taux)"),
            (axes[1], np.exp(p["verifies"]["y"]), np.exp(p["verifies"]["mu"]),
             f"Candidats vérifiés dans GSA ({len(p['verifies']['y'])} designs × 17 taux)"))
    for ax, vrai, pred, titre in jeux:
        vrai, pred = np.asarray(vrai).ravel(), np.asarray(pred).ravel()
        lo = max(min(vrai.min(), pred.min()), 1e-3)
        hi = max(vrai.max(), pred.max())
        ax.plot([lo, hi], [lo, hi], color=ENCRE_2, lw=1)
        ax.axvline(1, color=GRILLE, lw=1.2)
        ax.axhline(1, color=GRILLE, lw=1.2)
        ax.scatter(vrai, pred, s=9, color=COULEURS["surrogate_ga"], alpha=0.55,
                   edgecolor="none")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        ax.set_xlabel("Taux calculé par GSA")
        ax.set_ylabel("Taux prédit (moyenne de l'ensemble)")
        err = np.median(np.abs(np.log(pred / vrai)))
        ax.set_title(titre, loc="left", fontsize=10)
        ax.text(0.03, 0.95, f"erreur médiane {100 * (np.exp(err) - 1):.1f} %",
                transform=ax.transAxes, va="top", color=ENCRE_2, fontsize=9)
    fig.suptitle(f"Précision du réseau — {e['etiquette']}", x=0.01, ha="left",
                 fontsize=11)
    fig.tight_layout()
    _enregistrer(fig, sortie / "fig_parite.png")
    plt.close(fig)


def fig_courbe_apprentissage(execs, sortie):
    """Memes graines pour tous les N (N = 560 a plus de graines dans la
    comparaison principale : on ne garde que celles des autres N)."""
    lignes = [e for e in execs if e["methode"] == "surrogate_ga"]
    graines = None
    for n in {e["n_lhs"] for e in lignes}:
        g_n = {e["graine"] for e in lignes if e["n_lhs"] == n}
        graines = g_n if graines is None else graines & g_n
    lignes = [e for e in lignes if e["graine"] in (graines or set())]
    ns = sorted({e["n_lhs"] for e in lignes})
    if len(ns) < 2:
        return
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, cle, titre in ((axes[0], "masse", "Masse admissible obtenue (kg)"),
                           (axes[1], "duree_s", "Temps de calcul total (s)")):
        meds = []
        for n in ns:
            vals = [(_masse(e) if cle == "masse" else e["duree_s"])
                    for e in lignes if e["n_lhs"] == n]
            vals = [v for v in vals if np.isfinite(v)]
            ax.scatter([n] * len(vals), vals, s=36, color=COULEURS["surrogate_ga"],
                       marker="^", edgecolor=SURFACE, linewidth=1, zorder=3)
            meds.append(st.median(vals) if vals else np.nan)
        ax.plot(ns, meds, color=ENCRE, lw=1.6, zorder=2)
        ax.set_xscale("log")
        ax.set_xticks(ns, [str(n) for n in ns])
        ax.minorticks_off()
        ax.set_xlabel("Nombre de points LHS évalués dans GSA")
        ax.set_title(titre, loc="left")
    fig.text(0.01, 0.01, "Surrogate + génétique ; un point par graine, trait = médiane.",
             color=ENCRE_2, fontsize=8.5)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _enregistrer(fig, sortie / "fig_courbe_apprentissage.png")
    plt.close(fig)


def _meilleur_a_budget(trace, budget):
    adm = [m for _t, n, m, _c, ok in trace if ok and n <= budget]
    return min(adm) if adm else np.nan


def tableau_budget(execs) -> str:
    """Meilleure masse admissible (mediane des executions) apres B analyses
    GSA — la comparaison a budget EGAL ; « — » si la methode s'est arretee
    avant (valeur finale entre parentheses)."""
    entete = "| Méthode | " + " | ".join(f"≤ {b} analyses" for b in BUDGETS) + " |"
    lignes = [entete, "|---|" + "---|" * len(BUDGETS)]
    for m in COULEURS:
        es = [e for e in execs if e["methode"] == m]
        if not es:
            continue
        cases = []
        for b in BUDGETS:
            vals = [_meilleur_a_budget(e["trace"], b) for e in es]
            atteint = all(e["n_gsa"] >= b for e in es)
            vals = [v for v in vals if np.isfinite(v)]
            if not vals:
                cases.append("aucun admissible")
            else:
                txt = f"{st.median(vals):,.0f}".replace(",", " ")
                cases.append(txt if atteint else f"({txt}, arrêté avant)")
        lignes.append(f"| {LIBELLES[m]} | " + " | ".join(cases) + " |")
    return "\n".join(lignes)


def tableau(execs) -> str:
    lignes = ["| Méthode | Exécutions | Masse admissible (kg) méd. [min – max] "
              "| Temps (s) méd. [min – max] | Analyses GSA méd. |",
              "|---|---|---|---|---|"]
    for m in COULEURS:
        es = [e for e in execs if e["methode"] == m]
        if not es:
            continue
        ms = [_masse(e) for e in es if np.isfinite(_masse(e))]
        ds = [e["duree_s"] for e in es]
        ns = [e["n_gsa"] for e in es]
        chiffres = (f"{st.median(ms):,.0f} [{min(ms):,.0f} – {max(ms):,.0f}] "
                    f"| {st.median(ds):.0f} [{min(ds):.0f} – {max(ds):.0f}] "
                    f"| {st.median(ns):,.0f}").replace(",", " ")
        lignes.append(f"| {LIBELLES[m]} | {len(es)} | {chiffres} |")
    return "\n".join(lignes)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapide", action="store_true")
    a = ap.parse_args()
    nom = "rapide_" if a.rapide else ""
    with open(mo.RESULTATS / f"{nom}executions.json", encoding="utf-8") as f:
        execs = json.load(f)
    n_principal = 112 if a.rapide else 560
    princ = _principales(execs, n_principal)
    sortie = mo.RESULTATS / (nom + "figures")
    sortie.mkdir(exist_ok=True)
    fig_comparaison(princ, sortie)
    fig_convergence(princ, sortie, 0, "fig_convergence_temps.png", "Temps de calcul (s)")
    fig_convergence(princ, sortie, 1, "fig_convergence_gsa.png",
                    "Nombre d'analyses GSA")
    fig_temps_surrogate(princ, sortie)
    fig_parite(princ, sortie)
    fig_courbe_apprentissage(execs, sortie)
    t = tableau(princ) + "\n\n" + tableau_budget(princ)
    (sortie / "tableau_synthese.md").write_text(t + "\n", encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()
