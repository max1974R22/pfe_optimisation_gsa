# -*- coding: utf-8 -*-
"""
Les deux poutres de 48 m « FINAL » (GSA_model/FINAL_Pratt.gwb,
GSA_model/FINAL_Vierendeel.gwb : memes noeuds, memes appuis, memes cinq cas
de charge, cf. Modeles FINAL/) et la MESURE des taux d'un design, avec
EXACTEMENT les memes criteres pour les deux modeles, sur les cinq
combinaisons C1..C5 separement (chaque taux retenu = le max sur les cinq) :

  ruine  ELU §6.2 de chaque element ;
         stabilite §6.3 de chaque element, Lcr y = Lcr z = Ldev = longueur
         de l'element (6 m pour les membrures et les montants, 8,49 m pour
         les diagonales du Pratt) : membrures et montants en flexion
         composee, diagonales (BAR) en flambement si elles sont comprimees.
         C'est la regle des etudes Pratt et Vierendeel (Lcr = 6 m, maintien
         hors plan a chaque noeud), etendue aux diagonales : les nouveaux
         cas (suspendues, oblique) peuvent les comprimer.
  els    fleche du noeud ELS_glob_1 (noeud 5, mi-portee inf.) suivant z,
         limite L/300 = 160 mm.

Catalogue : les 56 IPE des etudes Pratt et Vierendeel (classes 4 en
compression pure exclues). Fonction cout : celle de l'etude benchmarks,
a = 10, b = 1 (comme la campagne du portique 10 etages).

L'evaluateur est celui de la campagne 10 etages (`cas_final.EvaluateurFinal`,
memo, archive du meilleur admissible, journal JSONL de chaque analyse GSA),
avec l'ouverture et la mesure propres aux poutres.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
ETUDE_10 = ROOT / "Etude FINAL 10 etages"
for p in (str(ETUDE_10), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import cas_final as cf  # noqa: E402  (ajoute l'etude benchmarks, appv2, commun)
import cas as cs  # noqa: E402

COMBINAISONS = cf.COMBINAISONS
NOMS_CAS = {"C1": "Litt", "C2": "Ponctuelle", "C3": "Demi-travee", "C4": "Suspendues",
            "C5": "Oblique"}
MODELES = {
    "pratt": (ROOT / "GSA_model" / "FINAL_Pratt.gwb", {
        1: "membrure sup.", 2: "membrure inf.",
        3: "montants x=6/42", 4: "montants x=12/36", 5: "montants x=18/30",
        6: "montant central",
        7: "diag. extremites", 8: "diag. 2", 9: "diag. 3", 10: "diag. centrales"}),
    "vierendeel": (ROOT / "GSA_model" / "FINAL_Vierendeel.gwb", {
        1: "membrure sup.", 2: "membrure inf.",
        3: "montants x=6/42", 4: "montants x=12/36", 5: "montants x=18/30",
        6: "montant central"}),
}
PORTEE_M = 48.0
LIMITE_ELS_M = PORTEE_M / 300.0
NOEUD_ELS = "ELS_glob_1"
N_SECTIONS = 56


def charger(nom: str) -> cs.Cas:
    fichier, familles = MODELES[nom]
    catalogue = cs._catalogue_csv(ROOT / "catalogues" / "IPE.csv", 235e6)
    if len(catalogue) != N_SECTIONS:
        raise RuntimeError(f"{len(catalogue)} IPE au lieu de {N_SECTIONS}")
    return cs.Cas(nom, f"Poutre 48 m {nom} — FINAL, 5 cas", fichier, "C6", dict(familles),
                  catalogue, {}, nuance="S235")


def mesurer(ctx, design) -> tuple[cs.Mesure, dict]:
    from commun.gsa_bridge.permutations import efforts_par_permutation
    m, app = ctx.m, ctx.app
    secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
    ruine, els, par_cas = {}, {}, {}
    for comb in COMBINAISONS:
        eff = efforts_par_permutation(m._result(comb), ctx.tous, app.POSITIONS)
        pire = (0.0, "")
        for eid, f in ctx.famille_el.items():
            for crit, t in (
                    ("ELU", cs._elu(ctx, eff[eid], secs[f])),
                    ("stabilite", cs._stabilite(ctx, eid, eff[eid], secs[f].get("profil", ""),
                                                ctx.longueur_el[eid],
                                                cs._reglages(ctx.longueur_el[eid]),
                                                ctx.cas.nuance))):
                ruine[(f, crit, eid)] = max(ruine.get((f, crit, eid), -math.inf), t)
                if t > pire[0]:
                    pire = (t, f"F{f} {crit}")
        dep = {d["node"]: d for d in m.node_displacements(comb)}
        t = abs(dep[ctx.noeud_els]["Uz"]) / LIMITE_ELS_M
        cle = f"glob {NOEUD_ELS}"
        els[cle] = max(els.get(cle, -math.inf), t)
        if t > pire[0]:
            pire = (t, "flèche")
        par_cas[comb] = {"taux": pire[0], "critere": pire[1]}
    mes = cs.Mesure([(f, c, t) for (f, c, _e), t in ruine.items()], [], list(els.items()), {})
    return mes, par_cas


class EvaluateurTreillis(cf.EvaluateurFinal):
    def _ouvrir(self) -> None:
        import server as app                                       # appv2/server.py
        from commun.gsa_bridge.bridge import GsaModel
        from commun.stabilite_ec3.session import SessionStabilitePython
        self.app = app
        self.m = m = GsaModel(self.cas.fichier)
        elements = m.elements()
        self.longueur_el = {e["element"]: e["longueur_m"] for e in elements}
        self.famille_el = {e["element"]: e["propriete"] for e in elements}
        self.tous = " ".join(str(e) for e in sorted(self.longueur_el))
        if set(self.famille_el.values()) != set(self.cas.familles):
            raise RuntimeError(f"familles du modele : {sorted(set(self.famille_el.values()))}")
        noeuds = [n["node"] for n in m.nodes() if (n["nom"] or "").strip() == NOEUD_ELS]
        if len(noeuds) != 1:
            raise RuntimeError(f"{NOEUD_ELS} : {noeuds}")
        self.noeud_els = noeuds[0]
        if not self.cas.longueurs_m:
            lg = {f: 0.0 for f in self.cas.familles}
            for eid, f in self.famille_el.items():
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
