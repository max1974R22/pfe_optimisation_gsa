# -*- coding: utf-8 -*-
"""
Paysage du cout de la poutre Vierendeel sur les DEUX MEMBRURES (F1
superieure x F2 inferieure), les 4 familles de montants figees sur le
meilleur design admissible de la comparaison (`etude.py comparer`) — et le
deplacement de chaque algorithme dans ce plan. Meme page, memes etapes et
memes reglages que `Etude Pratt surrogate/paysage_2d.py`.

ESPACE : chaque axe = le RANG de la section dans le catalogue trie par MASSE
LINEIQUE croissante (0 = IPEAA80, 55 = IPE750x220).

ETAPES (resultats/paysage_2d/ ; une etape deja faite est sautee, `--refaire`
pour forcer) :

  0. base     : le meilleur design ADMISSIBLE (au sens de GSA) de toutes les
                executions de resultats/executions.json -> base.json ; c'est
                lui qui fixe les montants F3..F6 de tout le plan ;
  1. grille   : le cout VRAI (GSA, evaluateur commun) des 56 x 56 = 3 136
                points du plan ;
  2. reseaux  : deux reseaux « globaux » (ensemble de 5 MLP 2 x 64, pipeline
                du surrogate) entraines sur TOUS les designs 6 familles
                analyses pendant la comparaison (journal_evaluations.csv),
                SANS les points du plan (test independant) ; entrees =
                (log A, log Iy, log Iz) par famille, ou rang par famille ;
  3. algos    : descente, genetique, surrogate + genetique, surrogate +
                gradient, restreints aux 2 membrures (graines 0..2), mesures
                LUES dans la grille (aucune nouvelle analyse) ;
  4. page     : resultats/paysage_2d/paysage_F1_F2.html, autonome.

    python paysage_2d.py              # tout (ce qui manque)
    python paysage_2d.py --etape page # seulement la page
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

import modele as mo                      # en premier : chemins (cf. modele.py)
import surrogate as sg                   # ceux de l'etude Pratt, inchanges
from descente import descente
from evaluation import Evaluateur
from genetique import genetique

SORTIE = mo.RESULTATS / "paysage_2d"
FAMILLES_2D = (1, 2)
N = mo.N_SECTIONS
GRAINES = (0, 1, 2)
REGLAGES_SURROGATE_2D = {"n_lhs": 56, "k_verif": 5, "tours": 5}
CHAMPS_NUM = set(mo.SORTIES) | {"masse_kg", "els_1_mm", "cout_kg", "K", "K_ELS",
                                "N_min_diagonales_kN", "N_max_montants_kN", "t_s"}


# ------------------------------------------------------------------- 0. base
def etape_base(refaire: bool) -> None:
    chemin = SORTIE / "base.json"
    if chemin.exists() and not refaire:
        print("base : deja faite", flush=True)
        return
    execs = json.loads((mo.RESULTATS / "executions.json").read_text(encoding="utf-8"))
    adm = [e["meilleur_admissible"] for e in execs if e.get("meilleur_admissible")]
    meilleur = min(adm, key=lambda r: r["masse_kg"])
    trouve_par = sorted(e["etiquette"] for e in execs if e.get("meilleur_admissible")
                        and tuple(e["meilleur_admissible"]["design"]) == tuple(meilleur["design"]))
    base = {"design": meilleur["design"], "noms": meilleur["noms"],
            "masse_kg": meilleur["masse_kg"], "critere_gouvernant": meilleur["critere_gouvernant"],
            "taux": meilleur["taux"], "els_1_mm": meilleur["els_1_mm"], "trouve_par": trouve_par}
    chemin.write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"base : {meilleur['noms']} — {meilleur['masse_kg']:.1f} kg "
          f"(trouve par {', '.join(trouve_par)})", flush=True)


def charger_base() -> dict:
    return json.loads((SORTIE / "base.json").read_text(encoding="utf-8"))


BASE: tuple[int, ...] = ()               # lu dans base.json par main()


def design_2d(i1: int, i2: int) -> tuple[int, ...]:
    d = list(BASE)
    d[0], d[1] = int(i1), int(i2)
    return tuple(d)


def designs_plan() -> np.ndarray:
    """Les 3 136 designs du plan, F1 en indice LENT : ligne k = (k // N, k % N)."""
    return np.array([design_2d(i, j) for i in range(N) for j in range(N)])


def _lire_journal(chemin: Path) -> list[dict]:
    with open(chemin, encoding="utf-8") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    for r in lignes:
        for k in CHAMPS_NUM:
            if k in r and r[k] not in ("", None):
                r[k] = float(r[k])
        r["design"] = tuple(int(r[f"i{f}"]) for f in mo.FAMILLES)
        r["ok"] = r["ok"] == "True"
    return lignes


# ----------------------------------------------------------------- 1. grille
def etape_grille(refaire: bool) -> None:
    chemin = SORTIE / "grille.csv"
    if refaire and chemin.exists():
        chemin.unlink()
    faits = {r["design"] for r in _lire_journal(chemin)} if chemin.exists() else set()
    a_faire = [design_2d(i, j) for i in range(N) for j in range(N)
               if design_2d(i, j) not in faits]
    print(f"grille : {len(faits)} points deja faits, {len(a_faire)} a calculer", flush=True)
    if not a_faire:
        return
    t0 = time.perf_counter()
    with Evaluateur("grille", chemin) as ev:
        for k, d in enumerate(a_faire, 1):
            ev.evaluer(d)
            if k % 200 == 0:
                ev._f.flush()
                print(f"  {k}/{len(a_faire)} ({time.perf_counter() - t0:.0f} s)", flush=True)
    print(f"grille terminee en {time.perf_counter() - t0:.0f} s", flush=True)


def charger_grille() -> dict[tuple, dict]:
    grille = {r["design"]: r for r in _lire_journal(SORTIE / "grille.csv")}
    if len(grille) != N * N:
        raise RuntimeError(f"grille incomplete : {len(grille)}/{N * N}")
    return grille


# ---------------------------------------------------------------- 2. reseaux
def caracteristiques_rangs(designs: np.ndarray) -> np.ndarray:
    """6 entrees : le RANG de chaque famille, ramene a [0, 1]."""
    return np.asarray(designs, dtype=float) / (N - 1)


ENCODAGES = {"physique": sg.caracteristiques, "rangs": caracteristiques_rangs}
REGLAGES_GLOBAL = {"lot": 256, "epoques_max": 1500, "patience": 100}


def etape_reseaux(refaire: bool) -> None:
    chemin = SORTIE / "reseaux.json"
    if chemin.exists() and not refaire:
        print("reseaux : deja faits", flush=True)
        return
    grille = charger_grille()
    par_design: dict[tuple, dict] = {}
    for r in _lire_journal(mo.RESULTATS / "journal_evaluations.csv"):
        par_design.setdefault(r["design"], r)
    donnees = [r for d, r in par_design.items() if d not in grille]
    print(f"reseaux : {len(donnees)} designs distincts de la comparaison, "
          f"{len(par_design) - len(donnees)} exclus car situes dans le plan", flush=True)
    designs = np.array([r["design"] for r in donnees])
    y = sg.cibles(donnees)
    perm = np.random.default_rng(0).permutation(len(donnees))
    n_va = int(0.15 * len(perm))
    i_va, i_tr = perm[:n_va], perm[n_va:]
    plan = designs_plan()
    y_plan = sg.cibles([grille[tuple(d)] for d in plan])
    ok_plan = y_plan.max(axis=1) <= 0.0
    sortie = {"n_designs": len(donnees), "n_entrainement": len(i_tr), "n_validation": len(i_va),
              "exclus_du_plan": len(par_design) - len(donnees),
              "n_admissibles_entrainement": int(sum(r["ok"] for r in donnees)), "reseaux": {}}
    for nom, encoder in ENCODAGES.items():
        x = encoder(designs)
        t = time.perf_counter()
        ens, info = sg.entrainer(x[i_tr], y[i_tr], x[i_va], y[i_va], 7,
                                 {**sg.REGLAGES, **REGLAGES_GLOBAL})
        duree = time.perf_counter() - t
        mu_va, _ = ens.predire_log(x[i_va])
        mu, _sig = ens.predire_log(encoder(plan))
        cout = sg.cout_vectorise(sg.masses(plan), np.exp(mu))
        ok_pred = mu.max(axis=1) <= 0.0
        sortie["reseaux"][nom] = {
            "cout": cout.tolist(), "ok": ok_pred.tolist(),
            "MAE_log_validation": float(np.abs(mu_va - y[i_va]).mean()),
            "MAE_log_plan": float(np.abs(mu - y_plan).mean()),
            "admissibilite_plan": {
                "VP": int((ok_plan & ok_pred).sum()), "FP": int((~ok_plan & ok_pred).sum()),
                "FN": int((ok_plan & ~ok_pred).sum()), "VN": int((~ok_plan & ~ok_pred).sum())},
            "epoques": info["epoques"], "duree_s": duree}
        print(f"  {nom} : {duree:.0f} s, {info['epoques']} epoques, MAE log validation "
              f"{sortie['reseaux'][nom]['MAE_log_validation']:.4f}, plan "
              f"{sortie['reseaux'][nom]['MAE_log_plan']:.4f}", flush=True)
    chemin.write_text(json.dumps(sortie), encoding="utf-8")


# ------------------------------------------------------------------ 3. algos
class EvaluateurGrille(Evaluateur):
    """Evaluateur commun dont les mesures viennent de la grille de l'etape 1
    (GSA reel, deja calcule) : memes nombres que GSA, aucune analyse."""
    CLES = list(mo.SORTIES) + ["els_1_mm", "N_min_diagonales_kN",
                               "N_max_montants_kN", "combine_rejete"]

    def __init__(self, grille: dict, etiquette: str):
        super().__init__(etiquette)
        self.grille = grille

    def _mesurer(self, design):
        if design not in self.grille:
            raise RuntimeError(f"design hors du plan F1 x F2 : {design}")
        return {k: self.grille[design][k] for k in self.CLES}


def _point(r: dict | None) -> dict | None:
    if r is None:
        return None
    return {"i1": r["design"][0], "i2": r["design"][1], "masse": r["masse_kg"],
            "cout": r["cout_kg"], "ok": r["ok"]}


def _lancer(nom: str, graine: int, grille: dict) -> dict:
    base = BASE
    ev = EvaluateurGrille(grille, f"{nom}_g{graine}")
    t = time.perf_counter()
    if nom == "descente":
        r = descente(ev, design_2d(mo.INDICE_ORIGINE, mo.INDICE_ORIGINE), familles=FAMILLES_2D)
    elif nom == "genetique":
        r = genetique(ev, graine, familles=FAMILLES_2D, base=base)
    else:
        r = sg.surrogate(ev, graine, nom.split("_")[1], REGLAGES_SURROGATE_2D,
                         familles=FAMILLES_2D, base=base)
    duree = time.perf_counter() - t
    for d, _ph, _n in ev.itineraire:
        if tuple(d[2:]) != tuple(base[2:]):
            raise RuntimeError(f"{nom} a modifie une famille figee : {d}")
    sortie = {"nom": nom, "graine": graine, "n_gsa": ev.n_gsa, "n_demandes": ev.n_demandes,
              "duree_hors_gsa_s": duree,
              "itineraire": [[d[0], d[1], ph, nouveau] for d, ph, nouveau in ev.itineraire],
              "final": _point(r["final"]), "meilleur_admissible": _point(r["meilleur_admissible"])}
    if "ensemble" in r:
        plan = designs_plan()
        mu, _ = r["ensemble"].predire_log(sg.caracteristiques(plan))
        sortie["cout_reseau"] = sg.cout_vectorise(sg.masses(plan), np.exp(mu)).tolist()
        sortie["tours"] = [{k: t[k] for k in ("tour", "n_verifies", "n_verifies_admissibles",
                                               "meilleure_masse_admissible")}
                           for t in r["tours"]]
    return sortie


ALGOS = ("descente", "genetique", "surrogate_ga", "surrogate_gradient")


def etape_algos(refaire: bool) -> None:
    chemin = SORTIE / "algos.json"
    if chemin.exists() and not refaire:
        print("algos : deja faits", flush=True)
        return
    grille = charger_grille()
    runs = []
    for nom in ALGOS:
        for g in (GRAINES[:1] if nom == "descente" else GRAINES):
            r = _lancer(nom, g, grille)
            ma = r["meilleur_admissible"]
            print(f"  {nom} g{g} : {r['n_gsa']} analyses, meilleur admissible "
                  f"{ma['masse'] if ma else None}", flush=True)
            runs.append(r)
    chemin.write_text(json.dumps(runs), encoding="utf-8")


# ------------------------------------------------------------------- 4. page
def etape_page() -> None:
    """Page autonome : gabarit_paysage_2d.html + donnees + plotly.js embarque
    (jetons @@NOM@@ ; plotly.js injecte EN DERNIER, il contient « @@iterator »)."""
    import plotly
    grille = charger_grille()
    base = charger_base()
    plan = [tuple(d) for d in designs_plan()]
    gsa = {"cout": [grille[d]["cout_kg"] for d in plan],
           "masse": [grille[d]["masse_kg"] for d in plan],
           "ok": [grille[d]["ok"] for d in plan],
           "gouv": [grille[d]["critere_gouvernant"] for d in plan]}
    adm = [k for k, ok in enumerate(gsa["ok"]) if ok]
    k_opt = min(adm, key=lambda k: gsa["masse"][k])
    reseaux = json.loads((SORTIE / "reseaux.json").read_text(encoding="utf-8"))
    donnees = {
        "modele": mo.NOM_MODELE,
        "familles": {str(f): lib for f, lib in mo.FAMILLES.items()},
        "sections": [s["nom"] for s in mo.CATALOGUE_ETUDE],
        "base": {"noms": base["noms"], "masse": base["masse_kg"], "trouve_par": base["trouve_par"]},
        "gsa": gsa,
        "optimum": {"i1": k_opt // N, "i2": k_opt % N, "masse": gsa["masse"][k_opt]},
        "reseaux": reseaux["reseaux"],
        "meta_reseaux": {k: v for k, v in reseaux.items() if k != "reseaux"},
        "algos": json.loads((SORTIE / "algos.json").read_text(encoding="utf-8")),
    }
    gabarit = (mo.ICI / "gabarit_paysage_2d.html").read_text(encoding="utf-8")
    page = gabarit.replace("@@DONNEES@@", json.dumps(donnees, ensure_ascii=False))
    if "@@" in page.replace("@@PLOTLY@@", ""):
        raise RuntimeError("jeton @@...@@ non remplace dans le gabarit")
    js = (Path(plotly.__file__).parent / "package_data" / "plotly.min.js").read_text(encoding="utf-8")
    page = page.replace("@@PLOTLY@@", js.replace("</script>", "<\\/script>"))
    chemin = SORTIE / "paysage_F1_F2.html"
    chemin.write_text(page, encoding="utf-8")
    print(f"page : {chemin} ({len(page) / 1e6:.1f} Mo)", flush=True)


def main() -> None:
    global BASE
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--etape", choices=("base", "grille", "reseaux", "algos", "page", "tout"),
                    default="tout")
    ap.add_argument("--refaire", action="store_true")
    a = ap.parse_args()
    SORTIE.mkdir(parents=True, exist_ok=True)
    if a.etape in ("base", "tout"):
        etape_base(a.refaire)
    BASE = tuple(charger_base()["design"])
    if a.etape in ("grille", "tout"):
        etape_grille(a.refaire)
    if a.etape in ("reseaux", "tout"):
        etape_reseaux(a.refaire)
    if a.etape in ("algos", "tout"):
        etape_algos(a.refaire)
    if a.etape in ("page", "tout"):
        etape_page()


if __name__ == "__main__":
    main()
