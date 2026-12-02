# -*- coding: utf-8 -*-
"""
Deux variantes du paysage F1 x F2 de la poutre Vierendeel (`paysage_2d.py`),
memes montants F3..F6 figes sur base.json, memes 56 IPE, meme cout.py :

  A. CINQ CAS DE CHARGE. Le cas d'origine (q = 20 kN/m sur la membrure
     superieure) plus quatre cas « exotiques », chacun dans sa combinaison
     (coefficient 1,0, comme C1) :

       C2  ponctuelle a mi-portee      P vers le bas, noeud sup. x = 24 m
       C3  demi-travee                 q sur la membrure sup., x de 0 a 24 m
       C4  charges suspendues          2 P vers le bas, noeuds inf. x = 12 et 36 m
       C5  oblique au quart de portee  V vers le bas + H = V/2 vers +x,
                                       noeud sup. x = 12 m

     CALIBRAGE : chaque cas est mis a l'echelle pour que, au point de depart
     (F1 = F2 = IPE750x220, la plus lourde), son pire taux soit egal a celui du
     cas d'origine (0,756) : quatre cas aussi severes que C1 a cet endroit, qui
     sollicitent la poutre autrement. Un design est admissible s'il passe LES
     CINQ cas : chaque taux est le max sur les cinq combinaisons.

     Le modele est une COPIE : GSA_model/Vierendeel_48m_encastre_5cas.gwb.

  B. RESISTANCE SEULE. La grille d'origine, en ne gardant que les 6 taux ELU
     de section (EC3 §6.2) : ni stabilite §6.3, ni fleche. Aucune nouvelle
     analyse, les taux sont deja dans resultats/paysage_2d/grille.csv.

    python variantes.py creer       # modele 5 cas (avec calibrage)
    python variantes.py grille      # 3 136 points, reprise possible
    python variantes.py resistance  # grille « resistance seule »
"""
from __future__ import annotations

import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

import modele as mo                      # en premier : chemins (cf. modele.py)
import server as app                     # appv2/server.py
from commun.gsa_bridge.bridge import GsaModel
from commun.gsa_bridge.permutations import efforts_par_permutation
from commun.opti.cout import cout_configuration
from evaluation import Evaluateur, completer

MODELE_1CAS = mo.FICHIER_MODELE           # avant que _ouvrir_5cas ne le change
MODELE_5CAS = mo.ROOT / "GSA_model" / "Vierendeel_48m_encastre_5cas.gwb"
DOSSIER_2D = mo.RESULTATS / "paysage_2d"
SORTIE_5CAS = mo.RESULTATS / "paysage_2d_5cas"
SORTIE_RES = mo.RESULTATS / "paysage_2d_resistance"
COMBINAISONS = ("C1", "C2", "C3", "C4", "C5")
N = mo.N_SECTIONS

# valeurs de depart (N, N/m), mises a l'echelle par `creer`
CAS = {
    2: ("Ponctuelle mi-portee", 300e3),
    3: ("Demi-travee", 40e3),
    4: ("Suspendues", 250e3),
    5: ("Oblique quart", 400e3),
}


def base() -> tuple[int, ...]:
    return tuple(json.loads((DOSSIER_2D / "base.json").read_text(encoding="utf-8"))["design"])


def design_2d(i1: int, i2: int) -> tuple[int, ...]:
    return (i1, i2) + base()[2:]


# ------------------------------------------------------------ A. modele
def _noeud(noeuds: list[dict], x: float, z: float) -> int:
    n = [r["node"] for r in noeuds if abs(r["x"] - x) < 1e-6 and abs(r["z"] - z) < 1e-6]
    if len(n) != 1:
        raise RuntimeError(f"noeud ({x}, {z}) : {n}")
    return n[0]


def _ecrire_modele(valeurs: dict[int, float]) -> None:
    """Copie du modele Vierendeel + les cas 2..5 a `valeurs` (N ou N/m)."""
    m = GsaModel(MODELE_1CAS)
    try:
        import GsaAPI
        from System.Collections.Generic import Dictionary
        from System.Collections.ObjectModel import ReadOnlyDictionary
        api = m.model
        for t in api.AnalysisTasks().Keys:       # cf. creer_modele.py : sinon .gwb illisible
            api.DeleteResults(t)
        noeuds = m.nodes()
        haut, bas = 6.0, 0.0
        n_mi = _noeud(noeuds, 24.0, haut)
        n_quart = _noeud(noeuds, 12.0, haut)
        n_susp = [_noeud(noeuds, 12.0, bas), _noeud(noeuds, 36.0, bas)]
        pos = {r["node"]: r["x"] for r in noeuds}
        sup_gauche = [e["element"] for e in m.elements() if e["propriete"] == 1
                      and max(pos[n] for n in e["topologie"][:2]) <= 24.0 + 1e-6]
        if len(sup_gauche) != 4:
            raise RuntimeError(f"membrure sup. gauche : {sup_gauche}")

        cas = Dictionary[int, GsaAPI.LoadCase]()
        existants = api.LoadCases()
        for k in existants.Keys:
            cas[k] = existants[k]
        for k, (nom, _v) in CAS.items():
            lc = GsaAPI.LoadCase()
            lc.Name = nom
            lc.CaseType = GsaAPI.LoadCaseType.Live
            cas[k] = lc
        api.SetLoadCases(ReadOnlyDictionary[int, GsaAPI.LoadCase](cas))

        def ponctuelle(c: int, noeuds_: list[int], direction, valeur: float, nom: str):
            nl = GsaAPI.NodeLoad()
            nl.Case = c
            nl.Nodes = " ".join(map(str, noeuds_))
            nl.Direction = direction
            nl.Value = valeur
            nl.Name = nom
            api.AddNodeLoad(GsaAPI.NodeLoadType.NODE_LOAD, nl)

        Z, X = GsaAPI.Direction.Z, GsaAPI.Direction.X
        ponctuelle(2, [n_mi], Z, -valeurs[2], "P mi-portee")
        b = GsaAPI.BeamLoad()
        b.Case = 3
        b.EntityType = GsaAPI.EntityType.Element
        b.EntityList = " ".join(map(str, sup_gauche))
        b.Type = GsaAPI.BeamLoadType.UNIFORM
        b.Direction = Z
        b.AxisProperty = 0
        b.IsProjected = False
        b.SetValue(0, -valeurs[3])
        b.Name = "q demi-travee"
        api.AddBeamLoad(b)
        ponctuelle(4, n_susp, Z, -valeurs[4], "P suspendues")
        ponctuelle(5, [n_quart], Z, -valeurs[5], "V oblique")
        ponctuelle(5, [n_quart], X, 0.5 * valeurs[5], "H oblique")

        taches = list(api.AnalysisTasks().Keys)
        if len(taches) != 1:
            raise RuntimeError(f"taches d'analyse : {taches}")
        for k, (nom, _v) in CAS.items():
            api.AddAnalysisCaseToTask(taches[0], nom, f"L{k}")
            api.AddCombinationCase(f"ELU {nom}", f"A{k}")
        m.save_to(MODELE_5CAS)
    finally:
        m.close()


class EvaluateurCas(Evaluateur):
    """L'evaluateur commun (etude Pratt), mesure sur CHAQUE combinaison
    C1..C5 : chaque taux est le max sur les cinq. Garde aussi le pire taux de
    chaque cas (`par_cas`) et le cas gouvernant."""

    def _mesurer_combinaison(self, comb: str, secs: dict) -> dict:
        m = self.m
        eff_tous = efforts_par_permutation(m._result(comb), self.tous, app.POSITIONS)
        r: dict = {}
        for f in mo.FAMILLES:
            taux = []
            for eid in self.elements[f]:
                blocs = app.criteres_dimensionnants(eff_tous[eid], None, secs[f])
                retenu = app._critere_retenu(blocs, app.CRITERES_OPTIM)
                taux.append(math.inf if blocs.get("combine") is None or retenu is None
                            else float(retenu[1]["taux"]))
            r[f"elu_F{f}"] = max(taux)
            if f in mo.FAMILLES_STABILITE:
                r[f"stab_F{f}"] = max(self._stabilite_element(eid, eff_tous[eid], secs[f])
                                      for eid in self.elements[f])
        els = app._bilan_els(m, comb, self.criteres_els, None, 1.0)
        ligne = next(l for l in els["criteres"] if l["nom"] == "ELS_glob_1")
        r["els_1"] = float(ligne["taux"])
        r["els_1_mm"] = float(ligne["valeur_mm"])
        return r

    def _mesurer(self, design: tuple[int, ...]) -> dict:
        if self.m is None:
            self._ouvrir()
        m = self.m
        for f, i in zip(mo.FAMILLES, design):
            profil = mo.CATALOGUE_ETUDE[i]["profil_gsa"]
            if self.profils[f] != profil:
                m.set_section_profile(f, profil)
                self.profils[f] = profil
        if not all(t["ok"] for t in m.analyse()):
            raise RuntimeError(f"analyse GSA en echec pour {design}")
        secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
        par_cas = {c: self._mesurer_combinaison(c, secs) for c in COMBINAISONS}
        r = {k: max(par_cas[c][k] for c in COMBINAISONS) for k in mo.SORTIES + ["els_1_mm"]}
        pire = {c: max(par_cas[c][s] for s in mo.SORTIES) for c in COMBINAISONS}
        r["par_cas"] = pire
        r["cas_gouvernant"] = max(pire, key=pire.get)
        r["N_min_diagonales_kN"] = math.nan
        r["N_max_montants_kN"] = math.nan
        r["combine_rejete"] = ""
        return r


def _ouvrir_5cas() -> EvaluateurCas:
    mo.FICHIER_MODELE = MODELE_5CAS            # l'evaluateur lit mo.FICHIER_MODELE
    return EvaluateurCas("5cas")


def creer() -> None:
    """Ecrit le modele, mesure chaque cas au depart, remet a l'echelle ; deux
    passes (la stabilite n'est pas exactement lineaire en la charge)."""
    depart = design_2d(N - 1, N - 1)
    valeurs = {k: v for k, (_n, v) in CAS.items()}
    for passe in (1, 2, 3):
        _ecrire_modele(valeurs)
        with _ouvrir_5cas() as ev:
            r = ev.evaluer(depart)
        cible = r["par_cas"]["C1"]
        print(f"passe {passe} : pire taux au depart par cas "
              + ", ".join(f"{c} {t:.3f}" for c, t in r["par_cas"].items()), flush=True)
        ecart = max(abs(r["par_cas"][f"C{k}"] / cible - 1) for k in CAS)
        if ecart < 0.01:
            break
        for k in CAS:
            valeurs[k] *= cible / r["par_cas"][f"C{k}"]
    (mo.RESULTATS / "cinq_cas.json").write_text(json.dumps({
        "valeurs_N_ou_N_par_m": {CAS[k][0]: v for k, v in valeurs.items()},
        "taux_depart": r["par_cas"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("valeurs retenues : " + ", ".join(
        f"{CAS[k][0]} {v / 1e3:.1f} kN{'/m' if k == 3 else ''}" for k, v in valeurs.items()))


# ------------------------------------------------------------ grilles
CHAMPS = (["i1", "i2", "masse_kg"] + mo.SORTIES + ["els_1_mm", "cout_kg", "ok",
          "critere_gouvernant", "cas_gouvernant"] + [f"pire_{c}" for c in COMBINAISONS])


def grille() -> None:
    SORTIE_5CAS.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE_5CAS / "grille.csv"
    faits = set()
    if chemin.exists():
        with open(chemin, encoding="utf-8") as f:
            faits = {(int(r["i1"]), int(r["i2"])) for r in csv.DictReader(f, delimiter=";")}
    a_faire = [(i1, i2) for i1 in range(N) for i2 in range(N) if (i1, i2) not in faits]
    print(f"grille 5 cas : {len(faits)} faits, {len(a_faire)} a calculer", flush=True)
    t0 = time.perf_counter()
    with open(chemin, "a", newline="", encoding="utf-8") as f, _ouvrir_5cas() as ev:
        w = csv.DictWriter(f, CHAMPS, delimiter=";", extrasaction="ignore")
        if not faits:
            w.writeheader()
        for k, (i1, i2) in enumerate(a_faire, 1):
            r = ev.evaluer(design_2d(i1, i2))
            w.writerow({"i1": i1, "i2": i2, **r,
                        **{f"pire_{c}": t for c, t in r["par_cas"].items()}})
            if k % 100 == 0:
                f.flush()
                print(f"  {k}/{len(a_faire)} ({time.perf_counter() - t0:.0f} s)", flush=True)
    print(f"grille 5 cas terminee en {time.perf_counter() - t0:.0f} s", flush=True)


def resistance() -> None:
    """Meme grille, cout et verdict sur les 6 taux ELU seulement."""
    SORTIE_RES.mkdir(parents=True, exist_ok=True)
    with open(DOSSIER_2D / "grille.csv", encoding="utf-8") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    with open(SORTIE_RES / "grille.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["i1", "i2", "masse_kg", "cout_kg", "ok", "critere_gouvernant"]
                           + [f"elu_F{k}" for k in mo.FAMILLES], delimiter=";")
        w.writeheader()
        for r in lignes:
            elu = [float(r[f"elu_F{k}"]) for k in mo.FAMILLES]
            masse = float(r["masse_kg"])
            c = cout_configuration(masse, elu, [], [], mo.PARAMS_COUT)
            w.writerow({"i1": r["i1"], "i2": r["i2"], "masse_kg": masse,
                        "cout_kg": c["cout_kg"] if all(map(math.isfinite, elu)) else math.inf,
                        "ok": all(t <= 1.0 for t in elu),
                        "critere_gouvernant": f"elu_F{int(np.argmax(elu)) + 1}",
                        **{f"elu_F{k}": t for k, t in zip(mo.FAMILLES, elu)}})
    print("ecrit :", SORTIE_RES / "grille.csv")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    {"creer": creer, "grille": grille, "resistance": resistance}[sys.argv[1]]()
