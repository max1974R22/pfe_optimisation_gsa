# -*- coding: utf-8 -*-
"""
L'UNIQUE evaluation GSA d'un design, partagee par les trois methodes
(descente, genetique, surrogate) — memes criteres, memes seuils, meme cout.

Ce sont les fonctions de l'APPV2 qui calculent (import direct de
`appv2/server.py`, meme demarche que « Etude poutre 3 appuis ») :

  1. pose des 10 sections (`GsaModel.set_section_profile`, seulement celles
     qui changent) puis analyse statique lineaire GSA ;
  2. ELU par famille : `criteres_dimensionnants` + `_critere_retenu` sur les
     criteres de l'optimisation (combine / torsion / cisaillement), toutes les
     barres, 5 positions — pire barre de la famille. Garde-fou : si le critere
     « combine » est rejete sur une barre (classe 4 ou indeterminable), le taux
     de la famille vaut +inf — jamais le repli silencieux a 0 % de l'appli.
     Avec le catalogue de l'etude (classe 4 exclue) cela ne doit pas arriver ;
  3. stabilite EC3 §6.3 PAR ELEMENT des membrures F1/F2 (flexion composee :
     flambement y/z + deversement) et des montants F3–F6 (compression) —
     meme chemin que la stabilite par barre « approfondie » de l'appli
     (`_CtxGlobal._stabilite`) : `_torseur_dimensionnant` + `_entrees_classeur`
     + moteur Python `SessionStabilitePython`, TOUTES les positions de chaque
     element (0/25/50/75/100 %), diagramme de moment 0/50/100 % de CET
     element (6 m = Lcr), Lfy = Lfz = Ldev = 6 m ; pire element de la
     famille. Le taux NON ARRONDI (`taux_stabilite_brut`) decide : l'arrondi a
     3 decimales faisait passer 1,0004 pour 1,000 ;
  4. ELS : `_bilan_els` sur ELS_glob_1 (noeud 5, |Uz| <= 160 mm) sous C1 ;
  5. cout = `commun/opti/cout.py::cout_configuration`, 12 parametres = 1 :
        taux_elu  = 10 taux ELU (un par famille)
        taux_stab = 6 taux de stabilite (F1, F2, F3..F6)
        taux_els  = 1 taux (ELS_glob_1)
     Tous les seuils valent 1 : aucune normalisation a faire.

Le critere de chaine `instab_bar_X` de l'appli n'est pas utilise (cf.
modele.py, point 2 : il lit le moment de la chaine de 48 m a 0/24/48 m
seulement).

Difference VOLONTAIRE avec l'appli (comme l'etude poutre 3 appuis) : la
stabilite est calculee pour TOUS les designs, meme ceux qui echouent deja a
l'ELU/ELS. Sinon le cout serait discontinu a la frontiere ELU — et le
surrogate, qui predit tous les taux a la fois, n'aurait pas la meme fonction
cout que les methodes GSA.

Memo PAR INSTANCE : un design deja evalue par CETTE instance n'est pas
recalcule (`n_gsa` = analyses reellement faites). Chaque execution d'une
methode cree sa propre instance : aucune methode ne profite des calculs d'une
autre. Le journal CSV (facultatif) garde toutes les evaluations reelles, pour
la verification a posteriori.
"""
from __future__ import annotations

import csv
import math
import time
from pathlib import Path

import numpy as np

import modele as mo
import server as app                                           # appv2/server.py
from commun.gsa_bridge.bridge import GsaModel
from commun.gsa_bridge.permutations import efforts_par_permutation
from commun.opti.cout import cout_configuration
from commun.stabilite_ec3.session import SessionStabilitePython

CHAMPS_JOURNAL = (["etiquette", "t_s"] + [f"i{f}" for f in mo.FAMILLES]
                  + [f"F{f}" for f in mo.FAMILLES] + ["masse_kg"] + mo.SORTIES
                  + ["els_1_mm", "cout_kg", "K", "K_ELS", "ok",
                     "critere_gouvernant", "N_min_diagonales_kN",
                     "N_max_montants_kN", "combine_rejete"])


class Evaluateur:
    def __init__(self, etiquette: str = "", journal: Path | None = None):
        self.etiquette = etiquette
        self.memo: dict[tuple[int, ...], dict] = {}
        self.n_gsa = 0              # analyses GSA reellement faites
        self.n_demandes = 0         # appels a evaluer() (memo compris)
        self.t_gsa = 0.0            # temps passe dans les evaluations reelles
        self.t0 = time.perf_counter()
        # une ligne par evaluation REELLE : (t depuis la creation, n_gsa,
        # masse, cout, ok) — sert aux courbes de convergence en temps
        self.trace: list[tuple[float, int, float, float, bool]] = []
        # itineraire : CHAQUE demande (memo compris), avec la phase que
        # l'algorithme a declaree (`ev.phase = "generation 3"`...) — sert a
        # rejouer le deplacement d'un algorithme (paysage_2d.py)
        self.phase = ""
        self.itineraire: list[tuple[tuple[int, ...], str, bool]] = []
        self.m = None
        self._journal_path = journal
        self._f = self._w = None

    # ------------------------------------------------------------ ouverture
    def _ouvrir(self) -> None:
        m = GsaModel(mo.FICHIER_MODELE)
        self.m = m
        self.elements: dict[int, list[int]] = {f: [] for f in mo.FAMILLES}
        self.longueur_el: dict[int, float] = {}
        for e in m.elements():
            self.elements[e["propriete"]].append(e["element"])
            self.longueur_el[e["element"]] = e["longueur_m"]
        for f, elems in self.elements.items():
            lt = sum(self.longueur_el[e] for e in elems)
            if abs(lt - mo.LONGUEURS_M[f]) > 1e-6:
                raise RuntimeError(f"famille {f} : {lt} m dans le modele, "
                                   f"{mo.LONGUEURS_M[f]} m attendus")
        self.tous = " ".join(str(e) for f in mo.FAMILLES for e in self.elements[f])
        self.criteres_els = app._criteres_els(m, mo.REGLAGES_ELS)
        if [c["nom"] for c in self.criteres_els] != ["ELS_glob_1"]:
            raise RuntimeError([c["nom"] for c in self.criteres_els])
        self.session = SessionStabilitePython()
        self.session.open()
        self.profils = {f: None for f in mo.FAMILLES}
        if self._journal_path is not None:
            self._journal_path.parent.mkdir(parents=True, exist_ok=True)
            nouveau = not self._journal_path.exists()
            self._f = open(self._journal_path, "a", newline="", encoding="utf-8")
            self._w = csv.DictWriter(self._f, CHAMPS_JOURNAL, delimiter=";")
            if nouveau:
                self._w.writeheader()

    # ------------------------------------------------------------ mesure
    def _stabilite_element(self, eid: int, eff: np.ndarray, sec: dict) -> float:
        """Pire taux de stabilite EC3 §6.3 (non arrondi) de l'element `eid`
        sur TOUTES ses cases (permutation, position) — mode « approfondi »
        de l'appli. Le diagramme de moment est celui de l'element."""
        pire = 0.0
        for perm in range(eff.shape[0]):
            for pos in range(eff.shape[1]):
                torseur, my_dmf, mz_dmf = app._torseur_dimensionnant(eff, perm, pos)
                bt = {"element": eid, "profil_gsa": sec.get("profil", ""),
                      "longueur_m": self.longueur_el[eid], "torseur": torseur,
                      "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                      "combinaison_gouvernante": mo.COMBINAISON,
                      "position_gouvernante_pct": 100.0 * pos / (eff.shape[1] - 1)}
                entree, _note = app._entrees_classeur(bt, mo.NUANCE,
                                                      dict(mo.REGLAGES_STAB), False)
                r = self.session.verifier({"element": eid, **entree})
                if r.get("erreur") or r.get("taux_stabilite_brut") is None:
                    raise RuntimeError(f"stabilite element {eid} : {r.get('erreur')}")
                pire = max(pire, float(r["taux_stabilite_brut"]))
        return pire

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
        res = m._result(mo.COMBINAISON)
        eff_tous = efforts_par_permutation(res, self.tous, app.POSITIONS)

        r: dict = {}
        combine_rejete = []
        for f in mo.FAMILLES:
            retenus = {}
            for eid in self.elements[f]:
                blocs = app.criteres_dimensionnants(eff_tous[eid], None, secs[f])
                if blocs.get("combine") is None:
                    combine_rejete.append(eid)
                retenu = app._critere_retenu(blocs, app.CRITERES_OPTIM)
                if retenu is None:
                    raise RuntimeError(f"aucun critere ELU sur la barre {eid}")
                retenus[eid] = retenu[1]
            rejete = any(e in self.elements[f] for e in combine_rejete)
            r[f"elu_F{f}"] = (math.inf if rejete
                              else max(float(b["taux"]) for b in retenus.values()))
            if f in mo.FAMILLES_STABILITE:
                r[f"stab_F{f}"] = max(self._stabilite_element(eid, eff_tous[eid], secs[f])
                                      for eid in self.elements[f])

        els = app._bilan_els(m, mo.COMBINAISON, self.criteres_els, None, 1.0)
        ligne_els = next(l for l in els["criteres"] if l["nom"] == "ELS_glob_1")
        r["els_1"] = float(ligne_els["taux"])
        r["els_1_mm"] = float(ligne_els["valeur_mm"])

        n_diag = [float(eff_tous[e][0, :, 0].min()) / 1e3
                  for f in mo.FAMILLES_DIAGONALES for e in self.elements[f]]
        n_mont = [float(eff_tous[e][0, :, 0].max()) / 1e3
                  for f in mo.FAMILLES_MONTANTS for e in self.elements[f]]
        # aucune diagonale dans la poutre Vierendeel (Etude Vierendeel surrogate)
        r["N_min_diagonales_kN"] = min(n_diag) if n_diag else math.nan
        r["N_max_montants_kN"] = max(n_mont)
        r["combine_rejete"] = " ".join(map(str, combine_rejete))
        return r

    # ------------------------------------------------------------ API
    def evaluer(self, design) -> dict:
        """Evaluation complete d'un design (10 indices catalogue, F1..F10)."""
        cle = tuple(int(i) for i in design)
        if len(cle) != mo.N_FAMILLES or not all(0 <= i < mo.N_SECTIONS for i in cle):
            raise ValueError(f"design invalide : {design}")
        self.n_demandes += 1
        self.itineraire.append((cle, self.phase, cle not in self.memo))
        if cle in self.memo:
            return self.memo[cle]
        t = time.perf_counter()
        mes = self._mesurer(cle)
        self.t_gsa += time.perf_counter() - t
        self.n_gsa += 1
        res = completer(cle, mes)
        self.memo[cle] = res
        self.trace.append((time.perf_counter() - self.t0, self.n_gsa,
                           res["masse_kg"], res["cout_kg"], res["ok"]))
        if self._w is not None:
            ligne = {"etiquette": self.etiquette,
                     "t_s": round(time.perf_counter() - self.t0, 3),
                     **{f"i{f}": i for f, i in zip(mo.FAMILLES, cle)},
                     **{f"F{f}": n for f, n in zip(mo.FAMILLES, mo.noms(cle))},
                     **{k: res[k] for k in CHAMPS_JOURNAL if k in res}}
            self._w.writerow(ligne)
        return res

    def fermer(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = self._w = None
        if self.m is not None:
            self.session.close()
            self.m.close()
            self.m = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()


def cout_et_verdict(masse: float, taux: dict) -> dict:
    """Cout (cout.py, parametres = 1) et verdict a partir des 17 taux — pure,
    utilisee AUSSI par le surrogate sur des taux predits."""
    taux_elu = [taux[f"elu_F{f}"] for f in mo.FAMILLES]
    taux_stab = [taux[f"stab_F{f}"] for f in mo.FAMILLES_STABILITE]
    taux_els = [taux["els_1"]]
    c = cout_configuration(masse, taux_elu, taux_stab, taux_els, mo.PARAMS_COUT)
    ok = all(math.isfinite(taux[s]) and taux[s] <= 1.0 for s in mo.SORTIES)
    return {"cout_kg": c["cout_kg"], "K": c["K"], "K_ELS": c["K_ELS"], "ok": ok}


def completer(design: tuple[int, ...], mes: dict) -> dict:
    masse = mo.masse_kg(design)
    cv = cout_et_verdict(masse, mes)
    sortie_max = max(mo.SORTIES, key=lambda s: mes[s])
    return {"design": design, "masse_kg": masse, **mes, **cv,
            "critere_gouvernant": sortie_max}
