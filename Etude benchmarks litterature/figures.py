# -*- coding: utf-8 -*-
"""
Figures du PPT v7 (PNG, resultats/figures/) :

  carte_<etude>.png     paysage du cout GSA sur le plan F1 x F2 (Pratt et
                        Vierendeel : grilles deja calculees par leurs etudes),
                        frontiere admissible et chemins de la descente et du
                        genetique (graine 0) — donnees de
                        resultats/paysage_2d/ de chaque etude, aucune
                        nouvelle analyse ;
  convergence_<cas>.png meilleure masse admissible en fonction du nombre
                        d'analyses GSA distinctes (descente ; genetique :
                        mediane et etendue sur les graines) ;
  temps.png             temps de calcul et nombre d'analyses par methode et
                        par cas.

    python figures.py [cartes|convergence|temps|tout]
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
SORTIE = ICI / "resultats" / "figures"
LB = 0.45359237

ENCRE, ENCRE2, TRAIT, FOND = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
C_DESC, C_GEN = "#2a78d6", "#eb6834"          # descente / genetique, partout
CMAP = LinearSegmentedColormap.from_list("gris", ["#f7f6f2", "#bebdb6", "#3d3c39"])

plt.rcParams.update({"font.family": "Calibri", "font.size": 11, "axes.edgecolor": TRAIT,
                     "axes.labelcolor": ENCRE2, "xtick.color": ENCRE2, "ytick.color": ENCRE2,
                     "axes.titlecolor": ENCRE, "axes.titlesize": 13, "axes.titleweight": "bold",
                     "figure.facecolor": FOND, "axes.facecolor": FOND,
                     "axes.spines.top": False, "axes.spines.right": False})


def _sauver(fig, nom: str) -> Path:
    SORTIE.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE / nom
    for _ in range(3):                      # OneDrive : ecriture parfois refusee
        try:
            fig.savefig(chemin, dpi=200, bbox_inches="tight")
            break
        except OSError:
            pass
    plt.close(fig)
    print("ecrit :", chemin)
    return chemin


# ----------------------------------------------------------------- cartes
ETUDES_2D = {
    "pratt": (ROOT / "Etude Pratt surrogate" / "resultats" / "paysage_2d", "Treillis Pratt",
              "Pratt_30_bar_truss · F3–F10 figées sur le meilleur design (8 804,8 kg)"),
    "vierendeel": (ROOT / "Etude Vierendeel surrogate" / "resultats" / "paysage_2d",
                   "Poutre Vierendeel",
                   "Vierendeel_48m_encastre · F3–F6 figées sur le meilleur design (19 992 kg)"),
}


def _grille(dossier: Path):
    with open(dossier / "grille.csv", encoding="utf-8") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    n = int(round(math.sqrt(len(lignes))))
    cout = np.full((n, n), np.nan)
    ok = np.zeros((n, n), bool)
    masse = np.full((n, n), np.nan)
    for r in lignes:
        i, j = int(r["i1"]), int(r["i2"])
        cout[j, i] = float(r["cout_kg"])          # lignes = F2 (y), colonnes = F1 (x)
        masse[j, i] = float(r["masse_kg"])
        ok[j, i] = r["ok"] == "True"
    noms = {}
    for r in lignes:
        noms[int(r["i1"])] = r["F1"]
    return cout, ok, masse, [noms[k] for k in range(n)]


ZOOM = {"pratt": 30, "vierendeel": 38}         # rang de depart du zoom (2e panneau)


def carte(etude: str) -> Path:
    dossier, titre, sous = ETUDES_2D[etude]
    cout, ok, masse, noms = _grille(dossier)
    n = len(noms)
    algos = json.loads((dossier / "algos.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.7),
                             gridspec_kw={"width_ratios": [1, 1], "wspace": 0.28})
    for k, ax in enumerate(axes):
        im = _panneau(ax, cout, ok, masse, noms, algos, ZOOM[etude] if k else 0)
    axes[0].set_title("plan complet", loc="left", fontsize=11, color=ENCRE2)
    axes[1].set_title("zoom sur la zone admissible", loc="left", fontsize=11, color=ENCRE2)
    fig.suptitle(f"{titre} — {sous}", x=0.06, y=0.99, ha="left", fontsize=13,
                 fontweight="bold", color=ENCRE)
    cb = fig.colorbar(im, ax=axes, fraction=0.025, pad=0.02)
    cb.set_label("log10 coût (kg)", color=ENCRE2)
    cb.outline.set_edgecolor(TRAIT)
    poignees, libelles = axes[0].get_legend_handles_labels()
    poignees += [plt.Line2D([], [], color=ENCRE, lw=1.6),
                 plt.Line2D([], [], ls="", marker="o", mfc="none", mec=C_DESC),
                 plt.Line2D([], [], ls="", marker="o", color=C_GEN, alpha=0.55, ms=4)]
    libelles += ["frontière admissible (GSA)", "essai refusé par la descente",
                 "design vu par le génétique"]
    fig.legend(poignees, libelles, loc="lower center", ncol=3, fontsize=9.5, frameon=False,
               bbox_to_anchor=(0.47, -0.08))
    return _sauver(fig, f"carte_{etude}.png")


def _panneau(ax, cout, ok, masse, noms, algos, debut: int):
    n = len(noms)
    im = ax.imshow(np.log10(cout), origin="lower", cmap=CMAP, interpolation="nearest",
                   extent=(-0.5, n - 0.5, -0.5, n - 0.5))
    ax.contour(np.arange(n), np.arange(n), ok.astype(float), levels=[0.5],
               colors=[ENCRE], linewidths=1.6)
    adm = np.where(ok, masse, np.nan)
    jo, io = np.unravel_index(np.nanargmin(adm), adm.shape)
    # descente : chemin des etats acceptes + essais refuses
    desc = next(r for r in algos if r["nom"] == "descente")
    etats = [(p[0], p[1]) for p in desc["itineraire"] if p[2] in ("départ", "classement")]
    chemin = [etats[0]] + [e for a, e in zip(etats, etats[1:]) if e != a]
    essais = {(p[0], p[1]) for p in desc["itineraire"] if p[2].startswith("essai")}
    refus = [e for e in essais if not ok[e[1], e[0]]]
    if refus:
        ax.scatter(*zip(*refus), s=22, facecolors="none", edgecolors=C_DESC, linewidths=1.0,
                   zorder=4)
    ax.plot(*zip(*chemin), color=C_DESC, lw=2.2, marker="o", ms=4.5, zorder=5,
            label=f"descente « plus sollicité » ({desc['n_gsa']} analyses)")
    # genetique graine 0 : points visites + chemin du meilleur admissible
    gen = next(r for r in algos if r["nom"] == "genetique" and r["graine"] == 0)
    vus = list(dict.fromkeys((p[0], p[1]) for p in gen["itineraire"]))
    ax.scatter(*zip(*vus), s=10, color=C_GEN, alpha=0.55, linewidths=0, zorder=4)
    best, chem_g = math.inf, []
    for p in gen["itineraire"]:
        i, j = p[0], p[1]
        if ok[j, i] and masse[j, i] < best:
            best = masse[j, i]
            chem_g.append((i, j))
    if chem_g:
        ax.plot(*zip(*chem_g), color=C_GEN, lw=2.2, marker="o", ms=4.5, zorder=6,
                label=f"génétique, graine 0 ({gen['n_gsa']} analyses)")
    ax.scatter([io], [jo], marker="*", s=260, color=FOND, edgecolors=ENCRE, linewidths=1.3,
               zorder=7, label=f"optimum du plan ({masse[jo, io]:,.0f} kg)".replace(",", " "))
    pas = 7 if debut == 0 else 3
    ticks = list(range(debut, n, pas))
    ax.set_xticks(ticks, [noms[t] for t in ticks], rotation=45, ha="right", fontsize=9)
    ax.set_yticks(ticks, [noms[t] for t in ticks], fontsize=9)
    ax.set_xlim(debut - 0.5, n - 0.5)
    ax.set_ylim(debut - 0.5, n - 0.5)
    ax.set_xlabel("F1 membrure supérieure (rang par masse linéique)")
    ax.set_ylabel("F2 membrure inférieure (rang par masse linéique)")
    return im


# --------------------------------------------------------- cartes en 3D
# meme style que les surfaces de la slide 16 (fonction cout) : surface rose
# -> magenta selon le cout, points admissibles en noir, depart = cercle
# magenta, optimum = etoile magenta ; chemins descente / genetique par-dessus
MAGENTA = "#e6007e"
ROSE = LinearSegmentedColormap.from_list(
    "rose", ["#e4e2e0", "#f3c6df", "#ee6fb2", MAGENTA, "#8c0050"])


def _graduer_z(ax, zmin: float, zmax: float) -> None:
    """Axe z en log10 : puissances de 10 si l'etendue depasse 2 decades,
    sinon graduations 1-2-5 en clair."""
    if zmax - zmin > 2:
        ticks = list(range(math.ceil(zmin), math.floor(zmax) + 1))
        ax.set_zticks(ticks, [f"$10^{{{t}}}$" for t in ticks])
        return
    ticks = [math.log10(m * 10 ** k) for k in range(2, 11) for m in (1, 2, 5)
             if zmin <= math.log10(m * 10 ** k) <= zmax]
    ax.set_zticks(ticks, [f"{10 ** t:,.0f}".replace(",", " ") for t in ticks])


def _surface3d(ax, cout, ok, masse, debut: int, zlim=None):
    """Surface du cout (log) a partir du rang `debut`, designs admissibles en
    noir, depart (section la plus lourde partout) et optimum du plan.
    `zlim` = (zmin, zmax) en log10, commun a plusieurs panneaux a comparer.
    Renvoie z(i, j, eps) : la cote juste au-dessus de la surface."""
    n = len(cout)
    sl = slice(debut, n)
    rangs = np.arange(debut, n)
    X, Y = np.meshgrid(rangs, rangs)                 # lignes = F2 (y), colonnes = F1 (x)
    Z = np.log10(cout[sl, sl])
    zmin, zmax = zlim if zlim else (Z.min(), Z.max())
    zf = (Z[:-1, :-1] + Z[1:, :-1] + Z[:-1, 1:] + Z[1:, 1:]) / 4
    norme = matplotlib.colors.Normalize(zmin, zmax)
    ax.plot_surface(X, Y, Z, facecolors=ROSE(norme(zf)), rstride=1, cstride=1, shade=False,
                    linewidth=0.2, edgecolor=(1, 1, 1, 0.45), antialiased=True, zorder=1)

    def z(i, j, eps=0.012):
        # posee juste au-dessus de la surface, pour rester visible
        return math.log10(cout[j, i]) + eps * (zmax - zmin)

    adm = [(i, j) for j in rangs for i in rangs if ok[j, i]]
    ax.scatter([a[0] for a in adm], [a[1] for a in adm], [z(*a) for a in adm],
               s=7 if debut == 0 else 4, color=ENCRE, alpha=0.8, linewidths=0,
               depthshade=False, zorder=3)
    ax.scatter([n - 1], [n - 1], [z(n - 1, n - 1, 0.03)], s=90, facecolors="none",
               edgecolors=MAGENTA, linewidths=2, depthshade=False, zorder=8)
    m_adm = np.where(ok, masse, np.nan)
    if np.isfinite(m_adm).any():
        jo, io = np.unravel_index(np.nanargmin(m_adm), m_adm.shape)
        ax.scatter([io], [jo], [z(io, jo, 0.04)], marker="*", s=230, color=MAGENTA,
                   edgecolors="white", linewidths=0.8, depthshade=False, zorder=9)

    pas = 10 if debut == 0 else 5
    ticks = list(range(debut - debut % pas, n, pas))
    ticks = [t for t in ticks if t >= debut]
    ax.set_xticks(ticks)
    ax.set_yticks(ticks)
    ax.set_xlim(debut, n - 1)
    ax.set_ylim(debut, n - 1)
    if zlim:
        ax.set_zlim(zmin, zmax)
    _graduer_z(ax, zmin, zmax)
    ax.set_xlabel("F1 membrure sup. (rang)", labelpad=6)
    ax.set_ylabel("F2 membrure inf. (rang)", labelpad=6)
    ax.set_zlabel("coût Φ (kg-éq.)", labelpad=10)
    ax.tick_params(labelsize=8.5, pad=1)
    for a in (ax.xaxis, ax.yaxis, ax.zaxis):
        a.set_pane_color((1, 1, 1, 0))
        a._axinfo["grid"].update(color=TRAIT, linewidth=0.6)
    # coin lourd (admissible) devant, mur des sections legeres derriere ; le
    # zoom est vu de plus haut pour deplier le fond
    ax.view_init(elev=27 if debut == 0 else 42, azim=45)
    return z


def _panneau3d(ax, cout, ok, masse, algos, debut: int) -> None:
    """La surface, plus les chemins de la descente et du genetique (graine 0)."""
    z = _surface3d(ax, cout, ok, masse, debut)
    dans = lambda i, j: i >= debut and j >= debut      # noqa: E731
    # genetique graine 0 : designs vus + chemin du meilleur admissible
    gen = next(r for r in algos if r["nom"] == "genetique" and r["graine"] == 0)
    vus = [p for p in dict.fromkeys((p[0], p[1]) for p in gen["itineraire"]) if dans(*p)]
    ax.scatter([p[0] for p in vus], [p[1] for p in vus], [z(*p) for p in vus], s=9,
               color=C_GEN, alpha=0.6, linewidths=0, depthshade=False, zorder=4)
    best, chem_g = math.inf, []
    for p in gen["itineraire"]:
        i, j = p[0], p[1]
        if ok[j, i] and masse[j, i] < best:
            best = masse[j, i]
            chem_g.append((i, j))
    chem_g = [p for p in chem_g if dans(*p)]
    # descente : etats acceptes + essais refuses
    desc = next(r for r in algos if r["nom"] == "descente")
    etats = [(p[0], p[1]) for p in desc["itineraire"] if p[2] in ("départ", "classement")]
    chemin = [etats[0]] + [e for a, e in zip(etats, etats[1:]) if e != a]
    refus = [(p[0], p[1]) for p in desc["itineraire"]
             if p[2].startswith("essai") and not ok[p[1], p[0]] and dans(p[0], p[1])]
    if refus:
        ax.scatter([p[0] for p in refus], [p[1] for p in refus], [z(*p) for p in refus], s=26,
                   facecolors="none", edgecolors=C_DESC, linewidths=1.0, depthshade=False,
                   zorder=5)
    ax.plot([p[0] for p in chemin], [p[1] for p in chemin], [z(*p, 0.02) for p in chemin],
            color=C_DESC, lw=2.2, marker="o", ms=3.5, zorder=6)
    if chem_g:
        ax.plot([p[0] for p in chem_g], [p[1] for p in chem_g], [z(*p, 0.02) for p in chem_g],
                color=C_GEN, lw=2.2, marker="o", ms=3.5, zorder=7)


def carte3d(etude: str) -> Path:
    dossier, titre, sous = ETUDES_2D[etude]
    cout, ok, masse, _noms = _grille(dossier)
    algos = json.loads((dossier / "algos.json").read_text(encoding="utf-8"))
    fig = plt.figure(figsize=(13.5, 6.0))
    for k, debut in enumerate((0, ZOOM[etude])):
        ax = fig.add_subplot(1, 2, k + 1, projection="3d", computed_zorder=False)
        _panneau3d(ax, cout, ok, masse, algos, debut)
        ax.set_title(("plan complet" if k == 0 else
                      f"zoom sur la zone admissible (rangs ≥ {debut})"),
                     loc="left", fontsize=11, color=ENCRE2, fontweight="normal")
    fig.subplots_adjust(left=0.0, right=0.97, wspace=0.02, top=0.9, bottom=0.08)
    fig.suptitle(f"{titre} — {sous}", x=0.03, y=0.985, ha="left", fontsize=13,
                 fontweight="bold", color=ENCRE)
    desc = next(r for r in algos if r["nom"] == "descente")
    gen = next(r for r in algos if r["nom"] == "genetique" and r["graine"] == 0)
    m_adm = np.where(ok, masse, np.nan)
    L = plt.Line2D
    poignees = [L([], [], color=C_DESC, lw=2.2, marker="o", ms=4),
                L([], [], ls="", marker="o", mfc="none", mec=C_DESC),
                L([], [], color=C_GEN, lw=2.2, marker="o", ms=4),
                L([], [], ls="", marker="o", color=C_GEN, alpha=0.6, ms=4),
                L([], [], ls="", marker="o", color=ENCRE, ms=3.5),
                L([], [], ls="", marker="o", mfc="none", mec=MAGENTA, mew=2, ms=8),
                L([], [], ls="", marker="*", color=MAGENTA, ms=13)]
    libelles = [f"descente « plus sollicité » ({desc['n_gsa']} analyses)",
                "essai refusé par la descente",
                f"génétique graine 0 : meilleur admissible ({gen['n_gsa']} analyses)",
                "design vu par le génétique", "design admissible (GSA)",
                "départ : section la plus lourde partout",
                f"optimum du plan ({np.nanmin(m_adm):,.0f} kg)".replace(",", " ")]
    fig.legend(poignees, libelles, loc="lower center", ncol=4, fontsize=9.5, frameon=False,
               bbox_to_anchor=(0.5, -0.04))
    return _sauver(fig, f"carte3d_{etude}.png")


# ------------------------------------- variantes du plan Vierendeel
# « Etude Vierendeel surrogate/variantes.py » : le meme plan F1 x F2 sous
# 5 cas de charge, et sous la seule resistance de section. Surfaces seules,
# sans algorithme ; meme zoom que la slide des chemins (rangs >= 38), qui
# contient tous les designs admissibles des trois grilles.
DOSSIER_VIER = ROOT / "Etude Vierendeel surrogate" / "resultats"
VARIANTES = {
    "5cas": ("paysage_2d_5cas", "5 cas de charge, tous les critères"),
    "resistance": ("paysage_2d_resistance", "1 cas, résistance de section seule (EC3 §6.2)"),
}
ZOOM_VARIANTES = 38


def _grille_ij(chemin: Path):
    with open(chemin, encoding="utf-8") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    n = int(round(math.sqrt(len(lignes))))
    if n * n != len(lignes):
        raise RuntimeError(f"{chemin} : {len(lignes)} points, grille incomplete")
    cout = np.full((n, n), np.nan)
    ok = np.zeros((n, n), bool)
    masse = np.full((n, n), np.nan)
    for r in lignes:
        i, j = int(r["i1"]), int(r["i2"])
        cout[j, i] = float(r["cout_kg"])
        masse[j, i] = float(r["masse_kg"])
        ok[j, i] = r["ok"] == "True"
    return cout, ok, masse


def _bilan(ok, masse, noms) -> dict:
    m_adm = np.where(ok, masse, np.nan)
    if not ok.any():
        return {"n_admissibles": 0, "optimum_kg": None}
    jo, io = np.unravel_index(np.nanargmin(m_adm), m_adm.shape)
    return {"n_admissibles": int(ok.sum()), "optimum_kg": float(m_adm[jo, io]),
            "optimum_rangs": [int(io), int(jo)], "optimum_sections": [noms[io], noms[jo]]}


def surfaces_variante(variante: str) -> Path:
    cout0, ok0, masse0, noms = _grille(DOSSIER_VIER / "paysage_2d")
    dossier, titre_var = VARIANTES[variante]
    grilles = [((cout0, ok0, masse0), "1 cas de charge (q = 20 kN/m), tous les critères"),
               (_grille_ij(DOSSIER_VIER / dossier / "grille.csv"), titre_var)]
    d = ZOOM_VARIANTES
    zs = [np.log10(g[0][d:, d:]) for g, _t in grilles]
    zlim = (min(z.min() for z in zs), max(z.max() for z in zs))     # echelle commune
    fig = plt.figure(figsize=(13.5, 6.2))
    bilans = []
    for k, ((cout, ok, masse), titre) in enumerate(grilles):
        ax = fig.add_subplot(1, 2, k + 1, projection="3d", computed_zorder=False)
        _surface3d(ax, cout, ok, masse, d, zlim)
        b = _bilan(ok, masse, noms)
        bilans.append(b)
        detail = (f"{b['n_admissibles']} configurations admissibles, optimum "
                  f"{_fr(b['optimum_kg'])} kg" if b["optimum_kg"]
                  else "aucune configuration admissible")
        ax.set_title(f"{titre}\n{detail}", loc="left", fontsize=11, color=ENCRE2,
                     fontweight="normal")
    fig.subplots_adjust(left=0.0, right=0.97, wspace=0.02, top=0.88, bottom=0.08)
    L = plt.Line2D
    fig.legend([L([], [], ls="", marker="o", color=ENCRE, ms=3.5),
                L([], [], ls="", marker="o", mfc="none", mec=MAGENTA, mew=2, ms=8),
                L([], [], ls="", marker="*", color=MAGENTA, ms=13)],
               ["design admissible (GSA)", "départ : section la plus lourde partout",
                "optimum du plan"],
               loc="lower center", ncol=3, fontsize=9.5, frameon=False,
               bbox_to_anchor=(0.5, -0.03))
    resume = SORTIE / "surfaces_vierendeel.json"
    tout = json.loads(resume.read_text(encoding="utf-8")) if resume.exists() else {}
    if variante == "5cas":
        # quel cas gouverne, a l'optimum et sur tout le plan
        with open(DOSSIER_VIER / dossier / "grille.csv", encoding="utf-8") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        from collections import Counter
        bilans[1]["repartition_cas"] = dict(Counter(r["cas_gouvernant"] for r in lignes))
        bilans[1]["repartition_cas_admissibles"] = dict(
            Counter(r["cas_gouvernant"] for r in lignes if r["ok"] == "True"))
        if bilans[1]["optimum_kg"]:
            io, jo = bilans[1]["optimum_rangs"]
            r = next(r for r in lignes if (int(r["i1"]), int(r["i2"])) == (io, jo))
            bilans[1]["optimum_gouvernant"] = [r["cas_gouvernant"], r["critere_gouvernant"]]
    tout["reference"], tout[variante] = bilans
    SORTIE.mkdir(parents=True, exist_ok=True)
    resume.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding="utf-8")
    return _sauver(fig, f"surfaces_vierendeel_{variante}.png")


def _fr(v: float, dec: int = 0) -> str:
    return f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def schema_cas() -> Path:
    """Les 5 cas de charge de la Vierendeel, cote a cote."""
    geo = _geometrie("vierendeel")
    vals = json.loads((DOSSIER_VIER / "cinq_cas.json").read_text(encoding="utf-8"))
    v = vals["valeurs_N_ou_N_par_m"]
    pts = list(geo["noeuds"].values())
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    z0, z1 = min(p[1] for p in pts), max(p[1] for p in pts)
    # (fleches (queue, tete), etendue d'une charge repartie (x debut, x fin))
    rep = lambda xa, xb: [((x, z1 + 4.0), (x, z1 + 0.3))          # noqa: E731
                          for x in np.linspace(xa, xb, int(round((xb - xa) / 4)) + 1)]
    cas = [
        ("C1", "q = 20 kN/m (cas d'origine)", rep(x0, x1), (x0, x1)),
        ("C2", f"P = {_fr(v['Ponctuelle mi-portee'] / 1e3)} kN à mi-portée",
         [((24, z1 + 7.0), (24, z1 + 0.3))], None),
        ("C3", f"q = {_fr(v['Demi-travee'] / 1e3, 1)} kN/m sur la demi-travée",
         rep(x0, 24), (x0, 24)),
        ("C4", f"2 × {_fr(v['Suspendues'] / 1e3)} kN suspendues",
         [((x, z0 - 0.3), (x, z0 - 6.0)) for x in (12, 36)], None),
        ("C5", f"{_fr(v['Oblique quart'] / 1e3)} kN ↓ + {_fr(v['Oblique quart'] / 2e3)} kN → "
               "au quart", [((12 - 3.4, z1 + 6.8), (12 - 0.15, z1 + 0.3))], None),
    ]
    # en colonne, a gauche des surfaces sur la slide
    fig, axes = plt.subplots(5, 1, figsize=(3.1, 6.4))
    for ax, (code, lib, fleches, etendue) in zip(axes, cas):
        for a, b, _p in geo["barres"]:
            (xa, za), (xb, zb) = geo["noeuds"][str(a)], geo["noeuds"][str(b)]
            ax.plot([xa, xb], [za, zb], color=GRIS_BARRE, lw=1.4, solid_capstyle="round")
        for x, sens in ((x0, -1), (x1, 1)):
            ax.plot([x, x], [z0 - 0.9, z1 + 0.9], color=ENCRE2, lw=1.0)
            for zz in np.linspace(z0 - 0.9, z1 + 0.1, 5):
                ax.plot([x, x + sens * 1.2], [zz, zz + 1.0], color=ENCRE2, lw=0.7)
        if etendue:
            ax.plot(etendue, [z1 + 4.0] * 2, color=MAGENTA, lw=1.4)
        for queue, tete in fleches:
            ax.annotate("", tete, queue, arrowprops={
                "arrowstyle": "-|>", "color": MAGENTA, "mutation_scale": 11,
                "lw": 1.4 if etendue else 2.4})
        ax.set_title(f"{code}  ", loc="left", fontsize=11, fontweight="bold", color=ENCRE,
                     pad=2)
        ax.text(0.0, -0.02, lib, transform=ax.transAxes, fontsize=9.5, color=ENCRE2, va="top")
        ax.set_xlim(x0 - 2, x1 + 2)
        ax.set_ylim(z0 - 6.5, z1 + 7.5)
        ax.set_aspect("equal")
        ax.axis("off")
    fig.subplots_adjust(hspace=0.55)
    return _sauver(fig, "schema_vierendeel_5cas.png")


# ------------------------------------------- schemas Pratt / Vierendeel
# petit schema de la structure en haut a droite des slides de cartes :
# F1 (membrure sup.) en magenta, F2 (membrure inf.) en noir, le reste en gris
MODELES_2D = {"pratt": "Pratt_30_bar_truss", "vierendeel": "Vierendeel_48m_encastre"}
GRIS_BARRE = "#a9a7a1"


def _geometrie(etude: str) -> dict:
    """Noeuds (x, z) et barres (n1, n2, propriete) lus une fois dans le .gwb
    puis gardes en cache (json) : figures.py ne charge GSA que la 1re fois."""
    cache = SORTIE / f"geom_{etude}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    sys.path.insert(0, str(ROOT))
    from commun.gsa_bridge.bridge import GsaModel
    m = GsaModel(ROOT / "GSA_model" / f"{MODELES_2D[etude]}.gwb")
    try:
        geo = {"noeuds": {str(n["node"]): [n["x"], n["z"]] for n in m.nodes()},
               "barres": [e["topologie"][:2] + [e["propriete"]] for e in m.elements()]}
    finally:
        m.close()
    SORTIE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(geo), encoding="utf-8")
    return geo


def schema(etude: str) -> Path:
    geo = _geometrie(etude)
    pts = list(geo["noeuds"].values())
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    z0, z1 = min(p[1] for p in pts), max(p[1] for p in pts)
    fig, ax = plt.subplots(figsize=(5.4, 1.05))
    for a, b, prop in geo["barres"]:
        (xa, za), (xb, zb) = geo["noeuds"][str(a)], geo["noeuds"][str(b)]
        coul, lw, zo = {1: (MAGENTA, 3.4, 3), 2: (ENCRE, 3.4, 3)}.get(prop, (GRIS_BARRE, 1.5, 2))
        ax.plot([xa, xb], [za, zb], color=coul, lw=lw, solid_capstyle="round", zorder=zo)
    # encastrements aux deux extremites (les 4 noeuds d'angle sont bloques)
    for x, sens in ((x0, -1), (x1, 1)):
        ax.plot([x, x], [z0 - 0.9, z1 + 0.9], color=ENCRE2, lw=1.3, zorder=1)
        for zz in np.linspace(z0 - 0.9, z1 + 0.1, 7):
            ax.plot([x, x + sens * 0.9], [zz, zz + 0.8], color=ENCRE2, lw=0.8, zorder=1)
    # charge repartie sur la membrure superieure
    for x in np.arange(x0 + 3, x1, 6):
        ax.annotate("", (x, z1 + 0.25), (x, z1 + 2.0), zorder=1,
                    arrowprops={"arrowstyle": "-|>", "color": ENCRE2, "lw": 0.8,
                                "mutation_scale": 6})
    ax.text(x1 + 2.6, z1, "F1", color=MAGENTA, va="center", fontsize=12, fontweight="bold")
    ax.text(x1 + 2.6, z0, "F2", color=ENCRE, va="center", fontsize=12, fontweight="bold")
    ax.set_xlim(x0 - 1.5, x1 + 6)
    ax.set_ylim(z0 - 1.2, z1 + 2.2)
    ax.set_aspect("equal")
    ax.axis("off")
    return _sauver(fig, f"schema_{etude}.png")


# ----------------------------------------------------------- convergence
TITRES = {"litt10": "Treillis 10 barres — version publiée",
          "ec3_10": "Treillis 10 barres — acier S355, EC3",
          "portique": "Portique 1 travée × 10 étages — EC3"}
# toutes les masses en kg (le 10 barres publie est en lb dans la litterature)
REFERENCE = {"litt10": (5490.74 * LB, "meilleure masse publiée : 2 490,6 kg")}


def _executions(cas: str) -> list[dict]:
    f = ICI / "resultats" / cas / "executions.jsonl"
    if not f.exists():
        return []
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l]


def _courbe(trace, unite) -> tuple[np.ndarray, np.ndarray]:
    """(n_gsa, meilleure masse admissible jusque-la) a chaque analyse."""
    best, xs, ys = math.inf, [], []
    for _t, n, masse, _c, ok in trace:
        if ok and masse < best:
            best = masse
        xs.append(n)
        ys.append(best / LB if unite == "lb" else best)
    return np.array(xs), np.array(ys)


def convergence(cas: str) -> Path | None:
    execs = _executions(cas)
    if not execs:
        return None
    unite = "kg"
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    gens = [e for e in execs if e["methode"] == "genetique"]
    n_max = max(e["n_gsa"] for e in execs)
    grille = np.arange(1, n_max + 1)
    if gens:
        mat = np.full((len(gens), len(grille)), np.nan)
        for k, e in enumerate(gens):
            x, y = _courbe(e["trace"], unite)
            y = np.where(np.isfinite(y), y, np.nan)
            idx = np.searchsorted(x, grille, side="right") - 1
            v = np.where(idx >= 0, y[np.clip(idx, 0, len(y) - 1)], np.nan)
            v[grille > x[-1]] = y[-1]
            mat[k] = v
        with np.errstate(all="ignore"):
            med = np.nanmedian(mat, axis=0)
            lo, hi = np.nanmin(mat, axis=0), np.nanmax(mat, axis=0)
        ax.plot(grille, med, color=C_GEN, lw=2,
                label=f"génétique : médiane sur {len(gens)} graines")
    desc = [e for e in execs if e["methode"] == "descente"]
    if desc:
        x, y = _courbe(desc[0]["trace"], unite)
        ax.step(x, y, where="post", color=C_DESC, lw=2,
                label=f"descente « plus sollicité » ({desc[0]['n_gsa']} analyses)")
    if cas in REFERENCE:
        v, lib = REFERENCE[cas]
        ax.axhline(v, color=ENCRE2, lw=1, ls="--")
        # sous le trait : au-dessus, l'etiquette chevauche la fin du genetique
        ax.text(n_max, v * 0.995, lib, ha="right", va="top", fontsize=9, color=ENCRE2)
    finis = [v for v in ([np.nanmin(mat)] if gens else []) if np.isfinite(v)]
    if finis:
        bas = min(finis + [REFERENCE[cas][0]] if cas in REFERENCE else finis) * (
            0.95 if cas in REFERENCE else 0.97)
        haut = np.nanpercentile(mat[:, min(200, mat.shape[1] - 1)], 90) if gens else None
        if haut and np.isfinite(haut):
            ax.set_ylim(bas, max(haut, (desc and _courbe(desc[0]["trace"], unite)[1][-1]) or 0) * 1.05)
            # ecart > x8 entre le haut et le bas (10 barres EC3 : descente a 79 t,
            # genetique a 3 t) : en lineaire la fin du genetique est ecrasee
            if ax.get_ylim()[1] / bas > 8:
                ax.set_yscale("log")
                # en log, monter jusqu'au depart de la descente ne coute
                # presque rien en hauteur et montre toute sa courbe
                if desc:
                    depart = _courbe(desc[0]["trace"], unite)[1][0]
                    ax.set_ylim(bas, max(ax.get_ylim()[1], depart * 1.05))
                b, h = ax.get_ylim()
                ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator(
                    [t for t in (1e3, 2e3, 3e3, 5e3, 1e4, 2e4, 3e4, 5e4, 8e4, 1e5, 2e5)
                     if b <= t <= h]))
                ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
                    lambda v, _: f"{v:,.0f}".replace(",", " ")))
                ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    if ax.get_yscale() == "linear":
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
            lambda v, _: f"{v:,.0f}".replace(",", " ")))
    ax.set_xlabel("analyses GSA distinctes")
    ax.set_ylabel(f"meilleure masse admissible ({unite})")
    ax.set_title(TITRES[cas], loc="left")
    ax.grid(axis="y", color=TRAIT, lw=0.8)
    leg = ax.legend(loc="upper right", fontsize=9, frameon=False)
    return _sauver(fig, f"convergence_{cas}.png")


# ----------------------------------------------------------------- temps
def _anciennes(etude_dir: Path) -> dict:
    """Etudes Pratt / Vierendeel : descente et genetique de l'appli
    (reglages d'avant le calibrage) — executions.json."""
    e = json.loads((etude_dir / "resultats" / "executions.json").read_text(encoding="utf-8"))
    out = {}
    for m, cle in (("descente", "descente"), ("genetique", "genetique")):
        rs = [x for x in e if x["methode"] == cle]
        out[m] = {"t": [x["duree_s"] for x in rs], "n": [x["n_gsa"] for x in rs]}
    return out


def temps() -> Path:
    lignes = []
    for cas in ("ec3_10", "portique"):          # le 10 barres publie n'est plus montre
        execs = _executions(cas)
        if execs:
            d = {m: {"t": [e["duree_s"] for e in execs if e["methode"] == m],
                     "n": [e["n_gsa"] for e in execs if e["methode"] == m]}
                 for m in ("descente", "genetique")}
            lignes.append((TITRES[cas].replace(" — ", "\n"), d))
    for nom, dossier in (("Treillis Pratt\n(réglages d'avant)", ROOT / "Etude Pratt surrogate"),
                         ("Vierendeel\n(réglages d'avant)", ROOT / "Etude Vierendeel surrogate")):
        lignes.append((nom, _anciennes(dossier)))
    # style des graphiques d'origine du deck (slides 18 et 21) : descente en
    # gris fonce, genetique en magenta, Segoe UI, pas de titre dans l'image
    # (la slide porte le titre et la legende de figure)
    desc_c, gen_c = "#3d3c39", MAGENTA
    n_bench = len(lignes) - 2           # puis les etudes Pratt / Vierendeel
    pos, k = [], 0.0
    for i in range(len(lignes)):
        if i == n_bench:                # ecart avant les etudes Pratt / Vierendeel
            k += 0.45
        pos.append(-k)
        k += 1
    y = np.array(pos)
    separation = (pos[n_bench - 1] + pos[n_bench]) / 2
    h, ecart = 0.3, 0.17
    with plt.rc_context({"font.family": "Segoe UI", "font.size": 10.5}):
        fig, axes = plt.subplots(1, 2, figsize=(12.4, 3.9), sharey=True,
                                 gridspec_kw={"wspace": 0.06})
        for ax, cle, xlabel in ((axes[0], "t", "temps de calcul (s, médiane)"),
                                (axes[1], "n", "analyses GSA distinctes (médiane)")):
            for m, coul, dy in (("descente", desc_c, ecart), ("genetique", gen_c, -ecart)):
                vals = [float(np.median(d[m][cle])) if d[m][cle] else 0.0 for _n, d in lignes]
                ax.barh(y + dy, vals, height=h, color=coul, linewidth=0,
                        label="descente « plus sollicité »" if m == "descente" else "génétique")
                for yy, v in zip(y + dy, vals):
                    ax.text(v, yy, "   " + f"{v:,.0f}".replace(",", " "), va="center",
                            fontsize=9.5, color=ENCRE2)
            ax.axhline(separation, color=TRAIT, lw=0.9, ls=(0, (4, 3)))
            ax.set_xlabel(xlabel, color=ENCRE2)
            ax.grid(axis="x", color=TRAIT, lw=0.7)
            ax.set_axisbelow(True)
            ax.set_xlim(0, ax.get_xlim()[1] * 1.12)
            ax.tick_params(axis="y", length=0)
            ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
                lambda v, _: f"{v:,.0f}".replace(",", " ")))
        axes[0].set_yticks(y, [n for n, _d in lignes], fontsize=10, color=ENCRE)
        poignees, libelles = axes[0].get_legend_handles_labels()
        fig.legend(poignees, libelles, loc="upper left", ncol=2, frameon=False, fontsize=10,
                   bbox_to_anchor=(0.12, 1.04), handlelength=1.4)
        return _sauver(fig, "temps.png")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    quoi = sys.argv[1] if len(sys.argv) > 1 else "tout"
    if quoi in ("cartes", "tout"):
        for e in ETUDES_2D:
            carte(e)
            carte3d(e)
            schema(e)
    if quoi in ("convergence", "tout"):
        for c in TITRES:
            convergence(c)
    if quoi in ("temps", "tout"):
        temps()


if __name__ == "__main__":
    main()
