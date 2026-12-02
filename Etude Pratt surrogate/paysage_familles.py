# -*- coding: utf-8 -*-
"""
Projections du paysage sur DEUX familles au choix, pour l'etude COMPLETE (les
10 familles bougent) — generalisation de paysage_2d.py.

Pas de grille GSA ici : 45 paires x 3 136 points couteraient ~140 000
analyses. La page montre a la place :

  - les SURFACES des reseaux, evaluees dans le navigateur (poids embarques
    dans la page, inference refaite en JavaScript) : pour la paire de
    familles choisie, les 8 autres figees sur un design de base (meilleur
    design connu, resultat de l'algorithme, ou design courant de
    l'algorithme a l'etape affichee) :
      * reseau global (log A, log Iy, log Iz) et reseau global (rangs) —
        memes reseaux que paysage_2d.py (memes donnees, memes graines :
        reentraines a l'identique, et cette fois SAUVES) ;
      * reseau final de chaque execution surrogate de l'etude ;
  - la surface GSA REELLE quand elle existe : paire F1 x F2 avec la base
    « meilleur design connu » (grille de paysage_2d.py) ;
  - les TRAJETS des executions de l'etude principale (comparer.py, N = 560),
    projetes sur la paire choisie. Ils sont REJOUES depuis le journal des
    analyses (resultats/journal_evaluations.csv) : memes designs, meme
    ordre, memes resultats que l'execution GSA d'origine (verifie a chaque
    rejeu), avec en plus la phase de chaque demande.

    python paysage_familles.py --etape reseaux # ~10 min (processus a part : le
                                               # surrogate fixe 1 thread torch)
    python paysage_familles.py --etape rejeux  # ~10 min
    python paysage_familles.py --etape page    # la page seule
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

import modele as mo
import surrogate as sg
from descente import descente
from genetique import REGLAGES_LONG, genetique
from paysage_2d import (BASE, ENCODAGES, NOMS_BASE, REGLAGES_GLOBAL, EvaluateurGrille,
                        _lire_journal, charger_grille, designs_plan)

SORTIE = mo.RESULTATS / "paysage_familles"
N = mo.N_SECTIONS


def _b64(tableau) -> str:
    return base64.b64encode(np.asarray(tableau, dtype=np.float32).tobytes()).decode("ascii")


def exporter_reseau(ens: sg.Ensemble, encodage: str) -> dict:
    """Poids + normalisation d'un ensemble, pour l'inference dans la page :
    W[l] de forme (E, entree, sortie), b[l] de forme (E, 1, sortie), en
    float32 base64."""
    W = [p.detach().numpy() for p in ens.module.W]
    b = [p.detach().numpy() for p in ens.module.b]
    return {"encodage": encodage, "E": int(W[0].shape[0]),
            "dims": [int(W[0].shape[1])] + [int(w.shape[2]) for w in W],
            "W": [_b64(w) for w in W], "b": [_b64(x) for x in b],
            "x_moy": ens.x_moy.tolist(), "x_ecart": ens.x_ecart.tolist(),
            "y_moy": ens.y_moy.tolist(), "y_ecart": ens.y_ecart.tolist()}


# ---------------------------------------------------------- 1. reseaux globaux
def etape_reseaux(refaire: bool) -> None:
    """Memes donnees, meme decoupage, memes graines que paysage_2d.etape_reseaux
    -> memes reseaux (entrainement deterministe) ; controle : la surface F1 x F2
    recalculee doit egaler celle de resultats/paysage_2d/reseaux.json."""
    chemin = SORTIE / "reseaux_globaux.json"
    if chemin.exists() and not refaire:
        print("reseaux globaux : deja faits", flush=True)
        return
    grille = charger_grille()
    par_design: dict[tuple, dict] = {}
    for r in _lire_journal(mo.RESULTATS / "journal_evaluations.csv"):
        par_design.setdefault(r["design"], r)
    donnees = [r for d, r in par_design.items() if d not in grille]
    designs = np.array([r["design"] for r in donnees])
    y = sg.cibles(donnees)
    perm = np.random.default_rng(0).permutation(len(donnees))
    n_va = int(0.15 * len(perm))
    i_va, i_tr = perm[:n_va], perm[n_va:]
    ancien = json.loads((mo.RESULTATS / "paysage_2d" / "reseaux.json").read_text(encoding="utf-8"))
    plan = designs_plan()
    sortie = {}
    for nom, encoder in ENCODAGES.items():
        t = time.perf_counter()
        x = encoder(designs)
        ens, info = sg.entrainer(x[i_tr], y[i_tr], x[i_va], y[i_va], 7,
                                 {**sg.REGLAGES, **REGLAGES_GLOBAL})
        mu, _ = ens.predire_log(encoder(plan))
        cout = sg.cout_vectorise(sg.masses(plan), np.exp(mu))
        ecart = float(np.max(np.abs(cout / np.array(ancien["reseaux"][nom]["cout"]) - 1)))
        print(f"  {nom} : {time.perf_counter() - t:.0f} s, ecart a paysage_2d {ecart:.2e}", flush=True)
        sortie[nom] = {**exporter_reseau(ens, nom),
                       "MAE_log_validation": ancien["reseaux"][nom]["MAE_log_validation"],
                       "MAE_log_plan_F1F2": ancien["reseaux"][nom]["MAE_log_plan"],
                       "ecart_reentrainement": ecart}
    chemin.write_text(json.dumps({"n_designs": len(donnees), "reseaux": sortie}), encoding="utf-8")


# -------------------------------------------------------------- 2. rejeux
def _rejouer(e: dict, mesures: dict) -> dict:
    ev = EvaluateurGrille(mesures, e["etiquette"])
    m, g = e["methode"], e["graine"]
    if m == "descente":
        r = descente(ev)
    elif m == "genetique":
        r = genetique(ev, g)
    elif m == "genetique_long":
        r = genetique(ev, g, REGLAGES_LONG)
    else:
        reg = {"n_lhs": e["n_lhs"]}
        if m.endswith("_1x64"):
            reg["couches"] = (64,)
        r = sg.surrogate(ev, g, m.split("_")[1], reg)
    ma, ref = r["meilleur_admissible"], e["meilleur_admissible"]
    if ev.n_gsa != e["n_gsa"] or list(ma["design"]) != ref["design"]:
        raise RuntimeError(f"rejeu different de l'original pour {e['etiquette']} : "
                           f"{ev.n_gsa} / {e['n_gsa']} analyses")
    # designs distincts dans l'ordre de premiere demande + itineraire indexe
    index: dict[tuple, int] = {}
    phases: list[str] = []
    it = []
    for d, ph, nouveau in ev.itineraire:
        if d not in index:
            index[d] = len(index)
        if not phases or phases[-1] != ph:
            phases.append(ph)
        it.append([index[d], len(phases) - 1, int(nouveau)])
    distincts = list(index)
    res = [ev.memo[d] for d in distincts]
    sortie = {"nom": m, "graine": g, "etiquette": e["etiquette"], "n_gsa": ev.n_gsa,
              "n_demandes": ev.n_demandes, "duree_s": e["duree_s"],
              "designs": [list(d) for d in distincts],
              "cout": [x["cout_kg"] for x in res], "masse": [x["masse_kg"] for x in res],
              "ok": [x["ok"] for x in res], "gouv": [x["critere_gouvernant"] for x in res],
              "phases": phases, "itineraire": it,
              "final": index[tuple(r["final"]["design"])],
              "meilleur": index[tuple(ma["design"])]}
    if "ensemble" in r:
        sortie["reseau"] = exporter_reseau(r["ensemble"], "physique")
    return sortie


def etape_rejeux(refaire: bool) -> None:
    chemin = SORTIE / "executions.json"
    if chemin.exists() and not refaire:
        print("rejeux : deja faits", flush=True)
        return
    execs = json.loads((mo.RESULTATS / "executions.json").read_text(encoding="utf-8"))
    lignes = defaultdict(dict)
    for r in _lire_journal(mo.RESULTATS / "journal_evaluations.csv"):
        lignes[r["etiquette"]][r["design"]] = r
    runs = []
    for e in execs:
        if e["n_lhs"] not in (None, 560) or (e["methode"] == "descente" and e["repetition"]):
            continue                    # courbe d'apprentissage ; descente repetee = identique
        t = time.perf_counter()
        runs.append(_rejouer(e, lignes[e["etiquette"]]))
        print(f"  {e['etiquette']} : rejeu identique ({runs[-1]['n_gsa']} analyses, "
              f"{time.perf_counter() - t:.0f} s)", flush=True)
    chemin.write_text(json.dumps(runs), encoding="utf-8")


# ------------------------------------------------------------------ 3. page
def etape_page() -> None:
    import plotly
    grille = charger_grille()
    plan = [tuple(d) for d in designs_plan()]
    cat = mo.CATALOGUE_ETUDE
    globaux = json.loads((SORTIE / "reseaux_globaux.json").read_text(encoding="utf-8"))
    donnees = {
        "sections": [s["nom"] for s in cat],
        "masse_kg_m": [s["masse_kg_m"] for s in cat],
        "logA": sg.LOG_A.tolist(), "logIy": sg.LOG_IY.tolist(), "logIz": sg.LOG_IZ.tolist(),
        "longueurs": sg.LONGUEURS.tolist(),
        "familles": [f"F{f} {nom}" for f, nom in mo.FAMILLES.items()],
        "sorties": mo.SORTIES, "idx_els": sg.IDX_ELS,
        "base": {"design": list(BASE), "noms": NOMS_BASE, "masse": mo.masse_kg(BASE)},
        "gsa_plan": {"fx": 0, "fy": 1,
                     "cout": [grille[d]["cout_kg"] for d in plan],
                     "masse": [grille[d]["masse_kg"] for d in plan],
                     "ok": [grille[d]["ok"] for d in plan],
                     "gouv": [grille[d]["critere_gouvernant"] for d in plan]},
        "reseaux": globaux["reseaux"], "n_designs_globaux": globaux["n_designs"],
        "runs": json.loads((SORTIE / "executions.json").read_text(encoding="utf-8")),
    }
    gabarit = (mo.ICI / "gabarit_paysage_familles.html").read_text(encoding="utf-8")
    page = gabarit.replace("@@DONNEES@@", json.dumps(donnees, ensure_ascii=False))
    if "@@" in page.replace("@@PLOTLY@@", ""):
        raise RuntimeError("jeton @@...@@ non remplace dans le gabarit")
    js = (Path(plotly.__file__).parent / "package_data" / "plotly.min.js").read_text(encoding="utf-8")
    page = page.replace("@@PLOTLY@@", js.replace("</script>", "<\\/script>"))
    chemin = SORTIE / "paysage_projections.html"
    chemin.write_text(page, encoding="utf-8")
    print(f"page : {chemin} ({len(page) / 1e6:.1f} Mo)", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--etape", choices=("reseaux", "rejeux", "page", "tout"), default="tout")
    ap.add_argument("--refaire", action="store_true")
    a = ap.parse_args()
    SORTIE.mkdir(parents=True, exist_ok=True)
    if a.etape in ("rejeux", "tout"):
        etape_rejeux(a.refaire)
    if a.etape in ("reseaux", "tout"):
        etape_reseaux(a.refaire)
    if a.etape in ("page", "tout"):
        etape_page()


if __name__ == "__main__":
    main()
