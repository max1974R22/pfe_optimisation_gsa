# -*- coding: utf-8 -*-
"""
Animations des deux algorithmes d'optimisation sur la poutre a 10 sections,
et evolution de la fonction cout au fil des essais.

    venv\\Scripts\\python.exe "Etude poutre 10 sections\\algorithmes.py"

Les deux algorithmes reproduisent a l'identique ceux de l'appli (onglet
Opt. globale, `appv2/server.py`) et partent de l'ORIGINE (IPE200 partout) ;
chaque famille n'essaie que des sections plus legeres que sa section
d'origine — soit exactement l'espace des 23 + 1 sections des projections.
Chaque essai passe par `evaluation.Evaluateur` : meme GSA, meme cout, meme
cache que les projections.

DESCENTE (« escalier », `_algo_escalier`) — ordre F1 -> F5 (F1 = extremites) :
  une seule passe ; pour chaque famille, les candidats sont essayes du plus
  lourd au plus leger, les autres familles restant sur leur section deja
  retenue ; un essai est retenu si la poutre ENTIERE verifie ELU + ELS ; on
  garde la DERNIERE section qui passe et on abandonne la famille apres
  PROFONDEUR = 10 echecs consecutifs (ou fin de catalogue). La section retenue
  est remise en place (essai « decision ») avant de passer a la famille
  suivante.

GENETIQUE (`_algo_genetique`), reglages par defaut de l'appli :
  population 24, 60 generations max, arret apres 10 generations sans
  amelioration, mutation 15 % par gene (70 % « fluage » +-1 cran, 30 % tirage
  complet), croisement uniforme 90 %, selection par tournoi de 3, elitisme 1.
  Gene d'une famille : -1 = section d'origine (IPE200), k = k-ieme candidat
  plus leger (donc indice de section k + 1). Population initiale = l'origine +
  23 individus tires au hasard. Fitness = fonction cout (masse penalisee).
  GRAINE fixe -> rejouable a l'identique.

Sorties dans `animations/` :
  descente_F1_F5.gif, genetique.gif          les films (1 image par essai
                                             pour la descente, 1 par
                                             generation pour le genetique)
  cout_descente_F1_F5.png, cout_genetique.png, cout_comparaison.png
  essais_descente_F1_F5.csv, essais_genetique.csv   tous les essais
"""
from __future__ import annotations

import csv
import json
import math
import random
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LogNorm  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import modele as mo  # noqa: E402
from evaluation import Evaluateur  # noqa: E402

DOSSIER = mo.RESULTATS / "animations"
N = mo.N_SECTIONS
FAMILLES = list(range(1, mo.N_FAMILLES + 1))

# ------------------------------------------------------------------ reglages
ORDRE_DESCENTE = [1, 2, 3, 4, 5]
PROFONDEUR = 10
GENETIQUE = {"population": 24, "generations": 60, "stagnation": 10,
             "mutation_pct": 15.0, "croisement_pct": 90.0}
GRAINE = 2026
MS_DESCENTE = 350
MS_GENETIQUE = 600
CMAP = "plasma"
BLEU, ROUGE = "#3b78c2", "#d62728"


def _norme(ev: Evaluateur) -> LogNorm:
    """Echelle de couleur des points hors critere : la MEME que les
    projections (min/max du cout de tous les points KO des 10 plans)."""
    ko = [r["cout_kg"] for r in ev.cache.values()
          if not r["ok"] and sum(1 for i in r["config"] if i != 0) <= 2]
    return LogNorm(vmin=min(ko), vmax=max(ko))


def _optimum() -> dict | None:
    f = mo.RESULTATS / "optimum.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


# ------------------------------------------------------------------ images
def image(chemin: Path, titre: str, sous_titre: str, r: dict, historique: list[dict],
          norm: LogNorm, ref: dict, n_courant: int, generations: list[int] | None = None):
    """Une image : poutre (elevation, sections a l'echelle), taux par element,
    cout de tous les essais jusqu'ici."""
    fig = plt.figure(figsize=(15, 8.4), dpi=100)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.55, 1], height_ratios=[1.25, 1],
                          left=0.05, right=0.97, top=0.86, bottom=0.08, wspace=0.18, hspace=0.32)
    ax_p, ax_t = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0])
    ax_c, ax_z = fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[1, 1])
    fig.text(0.05, 0.955, titre, fontsize=15, weight="bold")
    fig.text(0.05, 0.905, sous_titre, fontsize=10.5, color="#333")

    # -- poutre
    cfg = r["config"]
    taux = [v / mo.FY for v in r["vm_MPa"]]
    for e in range(1, mo.N_ELEMENTS + 1):
        s = mo.SECTIONS[cfg[mo.famille_de(e) - 1]]
        h, tf = s["h_m"] * 1e3, max(s["tf_m"] * 1e3, 3.0)
        x0 = (e - 1) * mo.LONGUEUR_ELEMENT
        coul = ROUGE if taux[e - 1] > 1 else BLEU
        ax_p.add_patch(Rectangle((x0, -h / 2), mo.LONGUEUR_ELEMENT, h, facecolor=coul,
                                 alpha=0.35, edgecolor=coul, lw=0.8))
        for y in (h / 2 - tf, -h / 2):
            ax_p.add_patch(Rectangle((x0, y), mo.LONGUEUR_ELEMENT, tf, facecolor=coul, lw=0))
        ax_p.text(x0 + mo.LONGUEUR_ELEMENT / 2, h / 2 + 6, s["nom"], ha="center", va="bottom",
                  fontsize=8.5, rotation=0)
        ax_p.text(x0 + mo.LONGUEUR_ELEMENT / 2, -125, f"F{mo.famille_de(e)}", ha="center",
                  fontsize=8, color="#666")
    for x in (0, mo.PORTEE):
        sgn = -1 if x == 0 else 1
        ax_p.add_patch(Rectangle((x, -115), sgn * 0.08, 230, facecolor="none",
                                 hatch="////", edgecolor="#444", lw=0.8))
    ax_p.text(mo.PORTEE / 2, -148,
              f"Uz centre = {abs(r['uz_centre_mm']):.1f} mm (limite L/300 = "
              f"{mo.FLECHE_LIM_MM:.1f} mm)", ha="center", fontsize=9,
              color=ROUGE if not r["ok_els"] else "#333",
              weight="bold" if not r["ok_els"] else "normal")
    ax_p.set_xlim(-0.15, mo.PORTEE + 0.15)
    ax_p.set_ylim(-158, 140)
    ax_p.set_xlabel("x (m)")
    ax_p.set_ylabel("hauteur de section (mm)")
    ax_p.set_title(f"Poutre bi-encastrée, q = {mo.CHARGE / 1e3:g} kN/m — sections à "
                   "l'échelle verticale (bleu : VM ≤ fy, rouge : VM > fy)", fontsize=9.5)

    # -- taux
    xs = np.arange(1, mo.N_ELEMENTS + 1)
    ax_t.bar(xs, taux, color=[ROUGE if t > 1 else BLEU for t in taux], width=0.7)
    ax_t.bar([mo.N_ELEMENTS + 1.5], [r["taux_els"]], width=0.9,
             color=ROUGE if r["taux_els"] > 1 else "#7f7f7f")
    ax_t.axhline(1, color="k", lw=1, ls="--")
    ax_t.set_xticks(list(xs) + [mo.N_ELEMENTS + 1.5],
                    [f"E{e}" for e in xs] + ["ELS\ncentre"], fontsize=8)
    ax_t.set_ylim(0, max(2.0, max(taux + [r["taux_els"]]) * 1.08))
    ax_t.set_ylabel("taux (VM / 235 ; |Uz| / (L/300))")
    ax_t.set_title("Taux par élément (ELU) et flèche au centre (ELS)", fontsize=9.5)

    # -- cout
    tracer_cout(ax_c, historique, norm, ref, generations, n_courant=n_courant)
    tracer_cout(ax_z, historique, norm, ref, generations, n_courant=n_courant, titre=False,
                zoom=True)
    ax_z.set_title("zoom entre l'optimum global et l'origine (linéaire)", fontsize=9.5)
    fig.savefig(chemin)
    plt.close(fig)


def tracer_cout(ax, historique, norm, ref, generations=None, n_courant=None, titre=True,
                zoom=False):
    """Cout de chaque essai. zoom=True : echelle LINEAIRE resserree entre
    l'optimum et l'origine — la ou se jouent les decisions, ecrasee sur
    l'echelle log complete."""
    n = np.array([h["n"] for h in historique])
    c = np.array([h["cout_kg"] for h in historique])
    ok = np.array([h["ok"] for h in historique])
    if generations:
        for g in generations:
            ax.axvline(g + 0.5, color="#ddd", lw=0.6, zorder=0)
    ax.scatter(n[~ok], c[~ok], c=c[~ok], cmap=CMAP, norm=norm, s=16, zorder=3,
               label="essai hors critère (coût, log)")
    ax.scatter(n[ok], c[ok], c="black", s=16, zorder=3, label="essai admissible (coût = masse)")
    meilleur, best = [], math.inf
    for h in historique:
        if h["ok"]:
            best = min(best, h["cout_kg"])
        meilleur.append(best)
    ax.step(n, meilleur, where="post", color="#2ca02c", lw=1.6,
            label="plus légère admissible trouvée")
    ax.axhline(ref["origine"], color="#888", ls=":", lw=1, label=f"origine IPE200 ({ref['origine']:.0f} kg)")
    if ref.get("optimum"):
        ax.axhline(ref["optimum"], color="#00a0d0", ls="--", lw=1.2,
                   label=f"optimum global ({ref['optimum']:.1f} kg)")
    if n_courant is not None:
        h = historique[-1]
        ax.scatter([h["n"]], [h["cout_kg"]], s=140, facecolors="none", edgecolors="#00d0ff",
                   lw=2, zorder=4)
    ax.set_xlabel("essai n°")
    if zoom:
        bas = min(ref.get("optimum") or ref["origine"], min(c)) * 0.95
        ax.set_ylim(bas, ref["origine"] * 1.08)
        ax.set_ylabel("fonction coût (kg-éq., linéaire)")
    else:
        ax.set_yscale("log")
        ax.set_ylabel("fonction coût (kg-éq., log)")
        ax.set_ylim(ref["ymin"], ref["ymax"])
        ax.legend(fontsize=7.5, loc="upper right")
    if titre:
        ax.set_title("Fonction coût à chaque essai", fontsize=9.5)
    ax.grid(alpha=0.25, which="both")
    ax.set_xlim(0, max(10, n.max() + 1) if n_courant is None else max(10, ref["n_max"] + 1))


def assembler_gif(images: list[Path], sortie: Path, ms: int, pause_fin: int = 6) -> None:
    from PIL import Image
    frames = [Image.open(p).convert("P", palette=Image.ADAPTIVE) for p in images]
    frames += [frames[-1]] * pause_fin
    frames[0].save(sortie, save_all=True, append_images=frames[1:], duration=ms,
                   loop=0, optimize=True)


def _config_str(cfg) -> str:
    return " · ".join(f"F{k + 1} {mo.SECTIONS[i]['nom']}" for k, i in enumerate(cfg))


def _ligne(n, r, **extra) -> dict:
    return {"n": n, "config": r["config"], "sections": mo.noms(r["config"]),
            "masse_kg": r["masse_kg"], "cout_kg": r["cout_kg"], "vm_max_MPa": r["vm_max_MPa"],
            "uz_centre_mm": r["uz_centre_mm"], "ok": r["ok"], **extra}


def ecrire_csv(chemin: Path, historique: list[dict]) -> None:
    cles = [k for k in historique[0] if k != "config"]
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(cles)
        for h in historique:
            w.writerow([h[k] if not isinstance(h[k], float) else f"{h[k]:.4f}" for k in cles])


# --------------------------------------------------------------- descente
def descente(ev: Evaluateur, ordre=ORDRE_DESCENTE, log=print) -> list[dict]:
    courant = list(mo.ORIGINE)
    historique = [_ligne(0, ev.evaluer(tuple(courant)), famille="-", essai="origine",
                         decision=True)]
    for fam in ordre:
        candidats = [i for i in range(N)
                     if mo.SECTIONS[i]["masse_kg_m"] < mo.SECTIONS[mo.ORIGINE[fam - 1]]["masse_kg_m"]]
        retenue, ko = None, 0
        for i in candidats:
            cfg = list(courant)
            cfg[fam - 1] = i
            r = ev.evaluer(tuple(cfg))
            historique.append(_ligne(len(historique), r, famille=f"F{fam}",
                                     essai=mo.SECTIONS[i]["nom"], decision=False))
            if r["ok"]:
                retenue, ko = i, 0
            else:
                ko += 1
                if ko >= PROFONDEUR:
                    break
        courant[fam - 1] = retenue if retenue is not None else mo.ORIGINE[fam - 1]
        r = ev.evaluer(tuple(courant))
        historique.append(_ligne(len(historique), r, famille=f"F{fam}",
                                 essai=f"retenue {mo.SECTIONS[courant[fam - 1]]['nom']}",
                                 decision=True))
        log(f"  descente F{fam} -> {mo.SECTIONS[courant[fam - 1]]['nom']} "
              f"({len(historique) - 1} essais)", flush=True)
    return historique


# -------------------------------------------------------------- genetique
def genetique(ev: Evaluateur) -> tuple[list[dict], dict]:
    """Copie fidele de `appv2/server.py::_algo_genetique` (meme operateurs,
    meme ordre des tirages aleatoires), l'evaluation GSA etant remplacee par
    `ev.evaluer`."""
    rng = random.Random(GRAINE)
    n_cand = {f: N - 1 for f in FAMILLES}         # 23 sections plus legeres
    taille_population = GENETIQUE["population"]
    proba_mutation = GENETIQUE["mutation_pct"] / 100
    proba_croisement = GENETIQUE["croisement_pct"] / 100

    def cfg_de(ind):
        return tuple(ind[f] + 1 for f in FAMILLES)        # -1 -> 0 (origine)

    def gene_aleatoire(f):
        return rng.randint(-1, n_cand[f] - 1)

    def individu_aleatoire():
        return {f: gene_aleatoire(f) for f in FAMILLES}

    def tournoi(evalues):
        echantillon = rng.sample(evalues, min(3, len(evalues)))
        return min(echantillon, key=lambda t: t[0])[1]

    def croiser(a, b):
        if rng.random() > proba_croisement:
            return dict(a)
        return {f: (a[f] if rng.random() < 0.5 else b[f]) for f in a}

    def muter(ind):
        res = dict(ind)
        for f in FAMILLES:
            if rng.random() >= proba_mutation:
                continue
            n = n_cand[f]
            if rng.random() < 0.7:
                res[f] = max(-1, min(n - 1, res[f] + rng.choice((-1, 1))))
            else:
                res[f] = rng.randint(-1, n - 1)
        return res

    historique = []
    population = [{f: -1 for f in FAMILLES}]
    while len(population) < taille_population:
        population.append(individu_aleatoire())
    meilleur, meilleur_cout, stagnation = None, math.inf, 0
    for generation in range(1, GENETIQUE["generations"] + 1):
        evalues = []
        for i, ind in enumerate(population):
            r = ev.evaluer(cfg_de(ind))
            historique.append(_ligne(len(historique) + 1, r, generation=generation,
                                     individu=i + 1))
            evalues.append((r["cout_kg"], ind))
        evalues.sort(key=lambda t: t[0])
        if evalues[0][0] < meilleur_cout - 1e-9:
            meilleur_cout, meilleur = evalues[0]
            stagnation = 0
        else:
            stagnation += 1
        print(f"  generation {generation:2d} : meilleur cout {meilleur_cout:8.2f} "
              f"({mo.noms(cfg_de(meilleur))}), stagnation {stagnation}", flush=True)
        if stagnation >= GENETIQUE["stagnation"]:
            break
        nouvelle = [evalues[0][1]]
        while len(nouvelle) < len(population):
            nouvelle.append(muter(croiser(tournoi(evalues), tournoi(evalues))))
        population = nouvelle
    return historique, {"config": cfg_de(meilleur), "cout_kg": meilleur_cout,
                        "generations": generation}


# ------------------------------------------------------------------ main
def main() -> None:
    t0 = time.perf_counter()
    DOSSIER.mkdir(exist_ok=True)
    opt = _optimum()
    with Evaluateur() as ev:
        norm = _norme(ev)
        print("--- descente F1 -> F5")
        h_desc = descente(ev)
        print("--- genetique")
        h_gen, best_gen = genetique(ev)
        print(f"{ev.n_gsa} nouvelles analyses GSA")

    def ref_de(hist):
        """Echelle du graphique de cout PROPRE a chaque algorithme (la
        descente ne monte jamais aussi haut que les tirages du genetique)."""
        tous = [h["cout_kg"] for h in hist]
        return {"origine": mo.masse_kg(mo.ORIGINE),
                "optimum": opt["optimum_masse_kg"] if opt else None,
                "ymin": min(tous + ([opt["optimum_masse_kg"]] if opt else [])) * 0.85,
                "ymax": max(tous) * 1.6, "n_max": hist[-1]["n"]}
    ref = ref_de(h_desc + h_gen)

    ecrire_csv(DOSSIER / "essais_descente_F1_F5.csv", h_desc)
    ecrire_csv(DOSSIER / "essais_genetique.csv", h_gen)

    # ---- film descente : une image par essai
    img_dir = DOSSIER / "images_descente"
    img_dir.mkdir(exist_ok=True)
    for p in img_dir.glob("*.png"):
        p.unlink()
    ref_d = ref_de(h_desc)
    images = []
    for k, h in enumerate(h_desc):
        r = ev.cache[tuple(h["config"])]
        titre = (f"Descente F1 → F5 — essai {h['n']} — "
                 + ("état d'origine" if h["n"] == 0 else f"{h['famille']} : {h['essai']}")
                 + f"   ({'OK' if h['ok'] else 'KO'})")
        sous = (f"masse {h['masse_kg']:.1f} kg · coût {h['cout_kg']:.1f} kg-éq. · "
                f"VM max {h['vm_max_MPa']:.0f} MPa · Uz {abs(h['uz_centre_mm']):.1f} mm\n"
                f"{_config_str(h['config'])}")
        chemin = img_dir / f"essai_{h['n']:04d}.png"
        image(chemin, titre, sous, r, h_desc[:k + 1], norm, ref_d, h["n"])
        images.append(chemin)
    assembler_gif(images, DOSSIER / "descente_F1_F5.gif", MS_DESCENTE)

    # ---- film genetique : une image par generation (meilleur individu)
    img_dir = DOSSIER / "images_genetique"
    img_dir.mkdir(exist_ok=True)
    for p in img_dir.glob("*.png"):
        p.unlink()
    ref_g = ref_de(h_gen)
    images = []
    n_gen = h_gen[-1]["generation"]
    fins = [max(h["n"] for h in h_gen if h["generation"] == g) for g in range(1, n_gen + 1)]
    best_cout, best_h = math.inf, None
    for g in range(1, n_gen + 1):
        gen = [h for h in h_gen if h["generation"] == g]
        champion = min(gen, key=lambda h: h["cout_kg"])
        if champion["cout_kg"] < best_cout - 1e-9:
            best_cout, best_h = champion["cout_kg"], champion
        adm = [h for h in h_gen if h["n"] <= fins[g - 1] and h["ok"]]
        best_adm = min(adm, key=lambda h: h["masse_kg"]) if adm else None
        r = ev.cache[tuple(best_h["config"])]
        titre = (f"Algorithme génétique — génération {g}/{n_gen} — meilleur coût "
                 f"{best_h['cout_kg']:.1f} kg-éq.   ({'OK' if best_h['ok'] else 'KO'})")
        sous = (f"meilleur individu : masse {best_h['masse_kg']:.1f} kg · VM max "
                f"{best_h['vm_max_MPa']:.0f} MPa · Uz {abs(best_h['uz_centre_mm']):.1f} mm · "
                + (f"plus légère admissible vue : {best_adm['masse_kg']:.1f} kg"
                   if best_adm else "aucune admissible")
                + f"\n{_config_str(best_h['config'])}   (pop. {GENETIQUE['population']}, "
                f"mut. {GENETIQUE['mutation_pct']:g} %, crois. {GENETIQUE['croisement_pct']:g} %, "
                f"graine {GRAINE})")
        chemin = img_dir / f"generation_{g:03d}.png"
        hist = [h for h in h_gen if h["n"] <= fins[g - 1]]
        image(chemin, titre, sous, r, hist, norm, ref_g, fins[g - 1], generations=fins[:g])
        images.append(chemin)
    assembler_gif(images, DOSSIER / "genetique.gif", MS_GENETIQUE)

    # ---- courbes de cout statiques
    for nom, h, gens in (("descente_F1_F5", h_desc, None), ("genetique", h_gen, fins)):
        fig, (ax, axz) = plt.subplots(2, 1, figsize=(11, 9.5), dpi=120,
                                      height_ratios=[1.3, 1], sharex=True)
        tracer_cout(ax, h, norm, ref_de(h), gens, titre=False)
        tracer_cout(axz, h, norm, ref_de(h), gens, titre=False, zoom=True)
        ax.set_xlabel("")
        ax.set_title(("Descente F1 → F5" if nom.startswith("desc") else
                      "Algorithme génétique (traits verticaux = fin de génération)")
                     + " — fonction coût à chaque essai", fontsize=11)
        axz.set_title("zoom entre l'optimum global et l'origine (échelle linéaire)",
                      fontsize=10)
        fig.tight_layout()
        fig.savefig(DOSSIER / f"cout_{nom}.png")
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 6.2), dpi=120)
    for h, coul, lab in ((h_desc, "#d62728", "descente F1 → F5"), (h_gen, "#1f77b4", "génétique")):
        best, courbe = math.inf, []
        for x in h:
            if x["ok"]:
                best = min(best, x["masse_kg"])
            courbe.append(best)
        ax.step([x["n"] for x in h], courbe, where="post", color=coul, lw=2,
                label=f"{lab} : {courbe[-1]:.1f} kg en {h[-1]['n']} essais")
    if opt:
        ax.axhline(opt["optimum_masse_kg"], color="#00a0d0", ls="--",
                   label=f"optimum global {opt['optimum_masse_kg']:.1f} kg")
    ax.axhline(ref["origine"], color="#888", ls=":", label="origine IPE200")
    ax.set_xscale("symlog", linthresh=10)
    ax.set_xlabel("essai n° (échelle log au-delà de 10)")
    ax.set_ylabel("masse de la plus légère poutre admissible trouvée (kg)")
    ax.set_title("Comparaison des algorithmes — meilleure solution admissible au fil des essais")
    ax.legend()
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(DOSSIER / "cout_comparaison.png")
    plt.close(fig)

    bilan = {
        "descente": {"sections": h_desc[-1]["sections"], "masse_kg": h_desc[-1]["masse_kg"],
                     "cout_kg": h_desc[-1]["cout_kg"], "ok": h_desc[-1]["ok"],
                     "essais": h_desc[-1]["n"]},
        "genetique": {"meilleur_cout_sections": mo.noms(best_gen["config"]),
                      "meilleur_cout_kg": best_gen["cout_kg"],
                      "meilleur_cout_admissible": ev.cache[best_gen["config"]]["ok"],
                      "plus_legere_admissible": min((h for h in h_gen if h["ok"]),
                                                    key=lambda h: h["masse_kg"])["sections"],
                      "plus_legere_admissible_kg": min(h["masse_kg"] for h in h_gen if h["ok"]),
                      "essais": len(h_gen), "generations": best_gen["generations"],
                      "configurations_distinctes": len({h["config"] for h in h_gen})},
    }
    (DOSSIER / "bilan_algorithmes.json").write_text(
        json.dumps(bilan, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(bilan, indent=2, ensure_ascii=False))
    print(f"termine en {time.perf_counter() - t0:.0f} s -> {DOSSIER}")


if __name__ == "__main__":
    main()
