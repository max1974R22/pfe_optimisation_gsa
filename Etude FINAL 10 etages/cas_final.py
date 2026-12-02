# -*- coding: utf-8 -*-
"""
Le cas « portique 10 etages FINAL » : GSA_model/FINAL_10_story_frame.gwb, ses
9 familles, le catalogue W du projet (252 sections triees par masse) et la
MESURE des taux d'un design, sur les CINQ combinaisons C1..C5 separement
(chaque taux retenu = le max sur les cinq ; cf. Vierendeel 5 cas).

Criteres (memes hypotheses que l'etude benchmarks, `cas._mesurer_portique`) :
  ruine      ELU §6.2 par element ;
             stabilite §6.3 : poteaux par element (Lcr = Ldev = hauteur
             d'etage) ; poutres sur leur CHAINE de 4 elements (instab_bar,
             Lcr = Ldev = portee 9,144 m, diagramme de moment reel de la
             travee entiere : aucun maintien lateral) ;
  stab_glob  poteaux en membres de 2 etages (Lcr = 2 etages, moment uniforme
             egal au pire |M|, C1 = Cm = 1) ;
  els        drift h/300 par etage et par file, tete H/500, fleche relative
             des poutres L/250 (corde entre les noeuds de poteau).
Les limites sont celles des noeuds ELS_* nommes dans le modele.

L'evaluateur herite de celui de l'etude benchmarks (memo par instance,
archive du meilleur admissible, fonction cout calibree a = 10, b = 1) et
ECRIT CHAQUE ANALYSE GSA dans un journal JSONL : design, masse, cout, K,
K_ELS, admissibilite, critere gouvernant, pires taux par famille et par type
de critere, criteres ELS, pire taux et critere gouvernant de chaque cas.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
BENCH = ROOT / "Etude benchmarks litterature"
for p in (str(BENCH), str(ROOT), str(ROOT / "appv2"), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)

import cas as cs  # noqa: E402
from evaluation import Evaluateur, completer  # noqa: E402

FICHIER = ROOT / "GSA_model" / "FINAL_10_story_frame.gwb"
COMBINAISONS = ("C1", "C2", "C3", "C4", "C5")
NOMS_CAS = {"C1": "Litt", "C2": "Damier", "C3": "Vent triangulaire", "C4": "Vent seul",
            "C5": "Ponctuelles"}
FAMILLES = {1: "Poteaux 1-2", 2: "Poteaux 3-4", 3: "Poteaux 5-6", 4: "Poteaux 7-8",
            5: "Poteaux 9-10", 6: "Poutres 1-3", 7: "Poutres 4-6", 8: "Poutres 7-9",
            9: "Poutre toiture"}
POTEAUX = (1, 2, 3, 4, 5)
ATTENTES_REPRISE_S = (2, 5, 15, 30)        # une analyse ratee est reessayee 3 fois


def charger() -> cs.Cas:
    return cs.Cas("final10", "Portique 1 travée × 10 étages — FINAL, 5 cas", FICHIER, "C6",
                  dict(FAMILLES), cs._catalogue_csv(ROOT / "catalogues" / "W.csv", None),
                  {}, nuance="S235")


def indice(cas: cs.Cas, nom: str) -> int:
    return [s["nom"] for s in cas.catalogue].index(nom)


# ------------------------------------------------------------------ mesure
def _chaine_poutre(eff: dict, elems: list[tuple[int, float, float]]) -> np.ndarray:
    """Efforts de la travee entiere, de gauche a droite, sans doubler les
    noeuds intermediaires : 5 + 4 + 4 + 4 = 17 positions, mi-portee au
    milieu (indice 8)."""
    morceaux = []
    for k, (eid, x0, x1) in enumerate(sorted(elems, key=lambda e: min(e[1], e[2]))):
        if x1 < x0:
            raise RuntimeError(f"element {eid} oriente de droite a gauche")
        morceaux.append(eff[eid] if k == 0 else eff[eid][:, 1:, :])
    return np.concatenate(morceaux, axis=1)


def mesurer(ctx, design) -> tuple[cs.Mesure, dict]:
    """Taux du design, max sur C1..C5, et pire taux de chaque cas."""
    from commun.gsa_bridge.permutations import efforts_par_permutation
    m, app = ctx.m, ctx.app
    secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
    g = ctx.geo
    ruine, glob, els = {}, {}, {}
    par_cas = {}
    for comb in COMBINAISONS:
        eff = efforts_par_permutation(m._result(comb), ctx.tous, app.POSITIONS)
        pire = (0.0, "")

        def garder(dico, cle, t, libelle):
            nonlocal pire
            dico[cle] = max(dico.get(cle, -math.inf), t)
            if t > pire[0]:
                pire = (t, libelle)

        for eid, f in g["famille_el"].items():
            garder(ruine, (f, "ELU", eid), cs._elu(ctx, eff[eid], secs[f]), f"F{f} ELU")
            if f in POTEAUX:
                l = ctx.longueur_el[eid]
                t = cs._stabilite(ctx, eid, eff[eid], secs[f].get("profil", ""), l,
                                  cs._reglages(l), ctx.cas.nuance)
                garder(ruine, (f, "stabilite", eid), t, f"F{f} stabilite")
        for niveau, (elems, _g, _d) in g["poutres"].items():
            f = g["famille_el"][elems[0][0]]
            chaine = _chaine_poutre(eff, elems)
            l = g["portee_m"]
            t = cs._stabilite(ctx, elems[0][0], chaine, secs[f].get("profil", ""), l,
                              cs._reglages(l), ctx.cas.nuance)
            garder(ruine, (f, "stabilite", f"poutre z={niveau:.2f}"), t, f"F{f} stabilite")
        for f, (bas, haut) in g["chaines"]:
            chaine = np.concatenate([eff[bas], eff[haut]], axis=1)
            l = ctx.longueur_el[bas] + ctx.longueur_el[haut]
            t = cs._stabilite(ctx, bas, chaine, secs[f].get("profil", ""), l, cs._reglages(l),
                              ctx.cas.nuance, moment_uniforme=True)
            garder(glob, (f, "stab. membre", bas), t, f"F{f} stab. membre")

        dep = {d["node"]: d for d in m.node_displacements(comb)}
        for (n_bas, n_haut, h) in g["etages"]:
            garder(els, f"drift {n_bas}-{n_haut}",
                   abs(dep[n_haut]["Ux"] - dep[n_bas]["Ux"]) / (h / 300.0), "drift")
        for n in g["noeuds_tete"]:
            garder(els, f"tête {n}", abs(dep[n]["Ux"]) / (g["hauteur_m"] / 500.0), "tête")
        dep_el = {}
        for r in m.beam_displacements(comb, positions=3):
            dep_el.setdefault(r["element"], []).append(r)
        for niveau, (elems, n_g, n_d) in g["poutres"].items():
            uz_g, uz_d = dep[n_g]["Uz"], dep[n_d]["Uz"]
            fl = 0.0
            for eid, x0, x1 in elems:
                pts = dep_el[eid]
                for k, r in enumerate(pts):
                    x = x0 + k / (len(pts) - 1) * (x1 - x0)
                    corde = uz_g + (uz_d - uz_g) * x / g["portee_m"]
                    fl = max(fl, abs(r["Uz"] - corde))
            garder(els, f"flèche poutre z={niveau:.2f}", fl / (g["portee_m"] / 250.0), "flèche")
        par_cas[comb] = {"taux": pire[0], "critere": pire[1]}

    mes = cs.Mesure([(f, c, t) for (f, c, _x), t in ruine.items()],
                    [(f, c, t) for (f, c, _x), t in glob.items()],
                    list(els.items()), {})
    return mes, par_cas


# ------------------------------------------------------------------ evaluateur
def _synthese(cas: cs.Cas, res: dict, par_cas: dict) -> dict:
    """Ce que le journal garde de chaque analyse."""
    fam = {f: {} for f in cas.familles}
    for f, c, t in res["taux"]["ruine"] + res["taux"]["stab_glob"]:
        cle = {"ELU": "elu", "stabilite": "stab", "stab. membre": "membre"}[c]
        fam[f][cle] = max(fam[f].get(cle, 0.0), t)
    els = {}
    for nom, t in res["taux"]["els"]:
        genre = nom.split()[0]
        els[genre] = max(els.get(genre, 0.0), t)
    return {"design": list(res["design"]), "noms": cas.noms(res["design"]),
            "masse_kg": res["masse_kg"], "cout_kg": res["cout_kg"], "K": res["K"],
            "K_ELS": res["K_ELS"], "ok": res["ok"], "gouvernant": res["critere_gouvernant"],
            "taux_max": res["taux_max"], "familles": fam, "els_max": els,
            "els_detail": {nom: t for nom, t in res["taux"]["els"]}, "par_cas": par_cas}


def _fini(x):
    return x if isinstance(x, (int, float)) and math.isfinite(x) else None


class EvaluateurFinal(Evaluateur):
    """Evaluateur de l'etude benchmarks, mesure sur C1..C5 et journal JSONL
    de toutes les analyses GSA reelles."""

    def __init__(self, cas: cs.Cas, etiquette: str, journal: Path | None = None):
        super().__init__(cas, etiquette, None)
        self._jsonl = journal
        self._fj = None
        self.n_echecs = 0
        self.n_reprises = 0

    def _ouvrir(self) -> None:
        import server as app                                       # appv2/server.py
        from commun.gsa_bridge.bridge import GsaModel
        from commun.stabilite_ec3.session import SessionStabilitePython
        self.app = app
        self.m = m = GsaModel(self.cas.fichier)
        self.longueur_el = {e["element"]: e["longueur_m"] for e in m.elements()}
        self.tous = " ".join(str(e) for e in sorted(self.longueur_el))
        self.geo = cs.geometrie_portique(m)
        if not self.cas.longueurs_m:
            lg = {f: 0.0 for f in self.cas.familles}
            for eid, f in self.geo["famille_el"].items():
                lg[f] += self.longueur_el[eid]
            self.cas.longueurs_m.update(lg)
        self.session = SessionStabilitePython()
        self.session.open()
        self.profils = {f: None for f in self.cas.familles}
        if self._jsonl is not None:
            self._jsonl.parent.mkdir(parents=True, exist_ok=True)
            self._fj = open(self._jsonl, "a", encoding="utf-8")

    def _mesurer(self, design: tuple[int, ...]) -> cs.Mesure:
        return self._analyser_et_mesurer(design, mesurer)

    def _analyser_et_mesurer(self, design: tuple[int, ...], mesure) -> cs.Mesure:
        """Pose les sections, analyse, mesure. Une analyse ratee laisse le
        modele GSA inutilisable (resultats vides ensuite, constate le
        09/11/2026 : un echec passager, puis tous les designs suivants en
        echec) : chaque nouvel essai repart donc d'une COPIE NEUVE du modele,
        apres une attente. Un design qui echoue a tous les essais est note
        non admissible (cout infini) et l'echec est journalise."""
        from commun.gsa_bridge.bridge import GsaModel
        if self.m is None:
            self._ouvrir()
        derniere = None
        for attente in ATTENTES_REPRISE_S:
            try:
                for f, i in zip(self.cas.familles, design):
                    profil = self.cas.catalogue[i]["profil_gsa"]
                    if self.profils[f] != profil:
                        self.m.set_section_profile(f, profil)
                        self.profils[f] = profil
                if not all(t["ok"] for t in self.m.analyse()):
                    raise RuntimeError("analyse GSA en echec")
                mes, par_cas = mesure(self, design)
                self._dernier_par_cas = par_cas
                return mes
            except Exception as ex:                                 # noqa: BLE001
                derniere = ex
                self.n_reprises += 1
                time.sleep(attente)
                self.m.close()
                self.m = GsaModel(self.cas.fichier)
                self.profils = {f: None for f in self.cas.familles}
        self.n_echecs += 1
        self._dernier_par_cas = {"echec": repr(derniere)}
        return cs.Mesure([(1, "ELU", math.inf)], [], [], {"echec": repr(derniere)})

    def evaluer(self, design) -> dict:
        cle = tuple(int(i) for i in design)
        nouveau = cle not in self.memo
        res = super().evaluer(cle)
        if nouveau:
            res["par_cas"] = self._dernier_par_cas
            if self._fj is not None:
                ligne = {"etiquette": self.etiquette, "n": self.n_gsa, "phase": self.phase,
                         "t_s": round(time.perf_counter() - self.t0, 3),
                         **_synthese(self.cas, res, self._dernier_par_cas)}
                self._fj.write(json.dumps(ligne, ensure_ascii=False,
                                          default=lambda x: _fini(float(x))) + "\n")
                self._fj.flush()
        return res

    def fermer(self) -> None:
        if self._fj is not None:
            self._fj.close()
            self._fj = None
        super().fermer()
