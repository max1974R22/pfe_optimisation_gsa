# -*- coding: utf-8 -*-
"""
Le portique 3 travees x 24 etages (168 barres) et sa mesure, sur les memes
criteres que le portique 10 etages FINAL (`cas_final`), etendus a plusieurs
travees :
  ruine      ELU §6.2 par element ; stabilite §6.3 des poteaux par element
             (Lcr = Ldev = hauteur d'etage) et des poutres sur la chaine de 4
             elements de la travee (Lcr = Ldev = portee) ;
  stab_glob  poteaux en membres de 2 etages consecutifs de la meme famille et
             de la meme file (moment uniforme egal au pire |M|) ;
  els        drift h/300 par etage et par file, tete H/500 sur les 4 files,
             fleche relative L/250 de chaque poutre de chaque travee.

Par rapport a `cas_final` (corrections issues de l'audit du 10/11/2026) :
  - un taux infini (section de classe 4, refusee par EC3) est plafonne a 20,
    la valeur deja vue par les reseaux : le design reste non admissible, mais
    son cout Phi est fini et ordonne les designs. Avec le catalogue W complet,
    un seul poteau de classe 4 en compression rendait Phi infini (19 designs
    aleatoires sur 20) et la descente comme le genetique perdaient toute
    information. Une analyse GSA en echec garde un cout infini ;
  - fy suit l'epaisseur de semelle dans l'ELU §6.2 (215 MPa au-dela de 40 mm
    en S235), comme deja dans la stabilite §6.3 ;
  - les erreurs du moteur de stabilite sont comptees et journalisees au lieu
    d'etre confondues avec un refus de section ;
  - un budget (analyses ou secondes) arrete proprement une execution ;
  - le journal est plus compact (ni `noms`, ni detail ELS) et le memo ne garde
    pas les taux de chaque barre : 384 elements font des dizaines de milliers
    de valeurs par analyse, 12 processus satureraient la memoire ;
  - une execution interrompue reprend depuis son journal : l'algorithme,
    deterministe, rejoue les designs deja analyses sans refaire GSA.
"""
from __future__ import annotations

import collections
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
for p in (str(ROOT / "Etude FINAL 10 etages"), str(ROOT / "Etude benchmarks litterature"),
          str(ROOT / "Modeles FINAL"), str(ROOT), str(ROOT / "appv2"), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)

import cas as cs  # noqa: E402
import cas_final as cf  # noqa: E402
import portique_24 as p24  # noqa: E402
from evaluation import Evaluateur  # noqa: E402

MODELES = {"f24_20": 20, "f24_60": 60}
COMBINAISONS = ("C1", "C2", "C3", "C4", "C5")
PLAFOND = 20.0                              # taux d'une section refusee (classe 4)
_TF_MM: dict[str, float] = {}


def _tf_mm(designation: str) -> float | None:
    if not _TF_MM:
        with open(ROOT / "catalogues" / "W.csv", encoding="utf-8-sig") as f:
            _TF_MM.update({r["nom"]: float(r["tf_m"]) * 1000.0 for r in csv.DictReader(f)})
    return _TF_MM.get(designation)


def fy_selon_epaisseur(secs: dict, nuance: str) -> None:
    """fy de calcul de chaque section selon son epaisseur de semelle (EN
    1993-1-1 tableau 3.1), comme le moteur de stabilite."""
    from commun.stabilite_ec3.section_catalogue import fy_nuance
    for s in secs.values():
        parts = (s.get("profil") or "").split()
        tf = _tf_mm(parts[2]) if len(parts) >= 3 else None
        if tf is None:
            raise RuntimeError(f"epaisseur de semelle inconnue pour {s.get('profil')!r}")
        s["fy_Pa"] = fy_nuance(nuance, tf)[0] * 1e6


def _stabilite(ctx, eid: int, eff: np.ndarray, profil: str, longueur_m: float,
               reglages: dict, nuance: str, moment_uniforme: bool = False) -> float:
    """`cas._stabilite`, avec les erreurs du moteur comptees par type dans
    `ctx.erreurs_stab` (un refus de section et une erreur de programmation ne
    doivent pas se confondre)."""
    app = ctx.app
    pire = 0.0
    my_max = float(np.abs(eff[:, :, 4]).max()) / 1e3
    mz_max = float(np.abs(eff[:, :, 5]).max()) / 1e3
    for perm in range(eff.shape[0]):
        for pos in range(eff.shape[1]):
            torseur, my_dmf, mz_dmf = app._torseur_dimensionnant(eff, perm, pos)
            if moment_uniforme:
                my_dmf, mz_dmf = [my_max] * 3, [mz_max] * 3
            bt = {"element": eid, "profil_gsa": profil, "longueur_m": longueur_m,
                  "torseur": torseur, "my_debut_milieu_fin": my_dmf,
                  "mz_debut_milieu_fin": mz_dmf, "combinaison_gouvernante": "C",
                  "position_gouvernante_pct": 100.0 * pos / (eff.shape[1] - 1)}
            try:
                entree, _note = app._entrees_classeur(bt, nuance, dict(reglages), False)
                r = ctx.session.verifier({"element": eid, **entree})
            except Exception as ex:                                 # noqa: BLE001
                ctx.erreurs_stab[type(ex).__name__] += 1
                return math.inf
            if r.get("erreur") or r.get("taux_stabilite_brut") is None:
                ctx.erreurs_stab["refus: " + str(r.get("erreur"))[:60]] += 1
                return math.inf
            pire = max(pire, float(r["taux_stabilite_brut"]))
    return pire


def fichier_modele(modele: str) -> Path:
    """F24_MODELES : copie des modeles hors OneDrive pour la campagne."""
    dossier = Path(os.environ.get("F24_MODELES", ROOT / "GSA_model"))
    return dossier / f"FINAL_24_story_frame_{MODELES[modele]}f.gwb"


def charger(modele: str) -> cs.Cas:
    d = MODELES[modele]
    return cs.Cas(modele, f"Portique 3 travées × 24 étages — {d} familles, 5 cas",
                  fichier_modele(modele), "C6", p24.familles(d),
                  cs._catalogue_csv(ROOT / "catalogues" / "W.csv", None), {}, nuance="S235")


def accelerer(app) -> None:
    """Met en cache la lecture des caracteristiques de section (fonctions
    pures de la designation) : 79 000 appels par 6 analyses pour 20 profils
    distincts, 19 % du temps mesure le 10/11/2026. Resultats identiques
    (verifie sur des designs tires au hasard, `verifier_cache`)."""
    import functools
    from commun.stabilite_ec3 import section_catalogue as sc
    from commun.stabilite_ec3 import session  # noqa: F401  (charge le module a corriger)
    sc_cache = functools.lru_cache(maxsize=4096)(sc.section_catalogue)
    pp_cache = functools.lru_cache(maxsize=4096)(sc.profil_predim)
    # les appelants importent ces fonctions par leur nom : on remplace la
    # reference dans chacun (le module peut etre charge sous deux noms)
    for nom, mod in list(sys.modules.items()):
        if mod is None or getattr(mod, "_cache_24", False):
            continue
        if nom.endswith("stabilite_ec3.session") or nom.split(".")[-1] == "criteres":
            if getattr(mod, "section_catalogue", None) is sc.section_catalogue:
                mod.section_catalogue = sc_cache
            if getattr(mod, "profil_predim", None) is sc.profil_predim:
                mod.profil_predim = pp_cache
            mod._cache_24 = True
    if not getattr(app, "_cache_24", False):
        if app._profil_predim is sc.profil_predim:
            app._profil_predim = pp_cache
        app._cache_24 = True


class BudgetEpuise(Exception):
    """Levee avant une analyse qui depasserait le budget de l'execution."""


# ------------------------------------------------------------------ geometrie
def geometrie(m) -> dict:
    noeuds = {n["node"]: n for n in m.nodes()}
    famille_el, poteaux, morceaux = {}, [], {}
    for e in m.elements():
        a, b = e["topologie"]
        na, nb = noeuds[a], noeuds[b]
        famille_el[e["element"]] = e["propriete"]
        if abs(na["x"] - nb["x"]) < 1e-6:
            bas, haut = (na, nb) if na["z"] < nb["z"] else (nb, na)
            poteaux.append((e["element"], bas["node"], haut["node"], round(na["x"], 3), bas["z"]))
        else:
            morceaux.setdefault(round(na["z"], 3), []).append((e["element"], na["x"], nb["x"]))
    x_files = sorted({p[3] for p in poteaux})
    if len(x_files) != p24.N_FILES:
        raise RuntimeError(f"{len(x_files)} files de poteaux au lieu de {p24.N_FILES}")

    def noeud(x, z):
        return next(n["node"] for n in noeuds.values() if abs(n["x"] - x) < 1e-3 and abs(n["z"] - z) < 1e-3)

    poutres = {}
    for niveau, els in morceaux.items():
        for b, (xg, xd) in enumerate(zip(x_files, x_files[1:])):
            dans = [(eid, x0 - xg, x1 - xg) for eid, x0, x1 in els
                    if xg - 1e-3 <= min(x0, x1) and max(x0, x1) <= xd + 1e-3]
            if len(dans) != 4:
                raise RuntimeError(f"poutre z={niveau} travee {b} : {len(dans)} elements")
            poutres[(niveau, b)] = (dans, noeud(xg, niveau), noeud(xd, niveau), xd - xg)
    zmax = max(n["z"] for n in noeuds.values())
    chaines = []
    for x in x_files:
        file_ = sorted((p for p in poteaux if p[3] == x), key=lambda p: p[4])
        for p1, p2 in zip(file_, file_[1:]):
            if famille_el[p1[0]] == famille_el[p2[0]]:
                if p1[2] != p2[1]:
                    raise RuntimeError(f"poteaux non consecutifs : {p1} {p2}")
                chaines.append((famille_el[p1[0]], (p1[0], p2[0])))
    return {"famille_el": famille_el, "poteaux": {p[0] for p in poteaux},
            "etages": [(bas, haut, abs(noeuds[haut]["z"] - noeuds[bas]["z"]))
                       for _e, bas, haut, _x, _z in poteaux],
            "noeuds_tete": [noeud(x, zmax) for x in x_files], "hauteur_m": zmax,
            "chaines": chaines, "poutres": poutres}


# ------------------------------------------------------------------ mesure
def mesurer(ctx, design, combinaisons=COMBINAISONS, calage: bool = False) -> tuple[cs.Mesure, dict]:
    """Taux du design (max sur les combinaisons). `calage` : ELU §6.2 et drift
    seulement, ce qui sert a calibrer les cas de charge."""
    from commun.gsa_bridge.permutations import efforts_par_permutation
    m, app = ctx.m, ctx.app
    secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
    fy_selon_epaisseur(secs, ctx.cas.nuance)
    g = ctx.geo
    ruine, glob, els = {}, {}, {}
    par_cas = {}
    for comb in combinaisons:
        eff = efforts_par_permutation(m._result(comb), ctx.tous, app.POSITIONS)
        pire = (0.0, "")
        par_genre: dict[str, float] = {}

        def garder(dico, cle, t, libelle, genre):
            nonlocal pire
            dico[cle] = max(dico.get(cle, -math.inf), t)
            par_genre[genre] = max(par_genre.get(genre, 0.0), t)
            if t > pire[0]:
                pire = (t, libelle)

        for eid, f in g["famille_el"].items():
            garder(ruine, (f, "ELU", eid), cs._elu(ctx, eff[eid], secs[f]), f"F{f} ELU", "elu")
            if not calage and eid in g["poteaux"]:
                l = ctx.longueur_el[eid]
                t = _stabilite(ctx, eid, eff[eid], secs[f].get("profil", ""), l, cs._reglages(l),
                               ctx.cas.nuance)
                garder(ruine, (f, "stabilite", eid), t, f"F{f} stabilite", "stab")
        if not calage:
            for (niveau, b), (elems, _g, _d, l) in g["poutres"].items():
                f = g["famille_el"][elems[0][0]]
                chaine = cf._chaine_poutre(eff, elems)
                t = _stabilite(ctx, elems[0][0], chaine, secs[f].get("profil", ""), l,
                               cs._reglages(l), ctx.cas.nuance)
                garder(ruine, (f, "stabilite", f"poutre z={niveau:.2f} t{b}"), t, f"F{f} stabilite", "stab")
            for f, (bas, haut) in g["chaines"]:
                chaine = np.concatenate([eff[bas], eff[haut]], axis=1)
                l = ctx.longueur_el[bas] + ctx.longueur_el[haut]
                t = _stabilite(ctx, bas, chaine, secs[f].get("profil", ""), l, cs._reglages(l),
                               ctx.cas.nuance, moment_uniforme=True)
                garder(glob, (f, "stab. membre", bas), t, f"F{f} stab. membre", "membre")

        dep = {d["node"]: d for d in m.node_displacements(comb)}
        for (n_bas, n_haut, h) in g["etages"]:
            garder(els, f"drift {n_bas}-{n_haut}",
                   abs(dep[n_haut]["Ux"] - dep[n_bas]["Ux"]) / (h / 300.0), "drift", "drift")
        if not calage:
            for n in g["noeuds_tete"]:
                garder(els, f"tête {n}", abs(dep[n]["Ux"]) / (g["hauteur_m"] / 500.0), "tête", "tete")
            dep_el = {}
            for r in m.beam_displacements(comb, positions=3):
                dep_el.setdefault(r["element"], []).append(r)
            for (niveau, b), (elems, n_g, n_d, l) in g["poutres"].items():
                uz_g, uz_d = dep[n_g]["Uz"], dep[n_d]["Uz"]
                fl = 0.0
                for eid, x0, x1 in elems:
                    pts = dep_el[eid]
                    for k, r in enumerate(pts):
                        x = x0 + k / (len(pts) - 1) * (x1 - x0)
                        fl = max(fl, abs(r["Uz"] - (uz_g + (uz_d - uz_g) * x / l)))
                garder(els, f"flèche z={niveau:.2f} t{b}", fl / (l / 250.0), "flèche", "fleche")
        par_cas[comb] = {"taux": pire[0], "critere": pire[1], "par_genre": par_genre}
    mes = cs.Mesure([(f, c, t) for (f, c, _x), t in ruine.items()],
                    [(f, c, t) for (f, c, _x), t in glob.items()],
                    list(els.items()), {})
    return mes, par_cas


def _leger(res: dict) -> dict:
    return {k: res[k] for k in ("design", "masse_kg", "cout_kg", "K", "K_ELS", "ok",
                                "critere_gouvernant", "taux_max")}


def _fini(x):
    return x if isinstance(x, (int, float)) and math.isfinite(x) else None


class Evaluateur24(cf.EvaluateurFinal):
    def __init__(self, cas: cs.Cas, etiquette: str, journal: Path | None = None,
                 budget_gsa: int | None = None, budget_s: float | None = None,
                 reprendre: bool = False, combinaisons=COMBINAISONS, calage: bool = False):
        super().__init__(cas, etiquette, journal)
        self.budget_gsa, self.budget_s = budget_gsa, budget_s
        self.combinaisons, self.calage = combinaisons, calage
        self.n_rejoues = 0
        self.erreurs_stab: collections.Counter = collections.Counter()
        self.n_infinis: int | None = 0
        if reprendre and journal is not None and journal.exists():
            self._recharger(journal)

    def _recharger(self, journal: Path) -> None:
        """Remplit le memo depuis le journal. Une derniere ligne incomplete
        (arret en pleine ecriture) est retiree du fichier."""
        brut = journal.read_bytes()
        lignes, valides = [], 0
        for l in brut.split(b"\n"):
            if not l.strip():
                continue
            try:
                lignes.append(json.loads(l))
            except ValueError:
                break
            valides += len(l) + 1
        if valides < len(brut):
            with open(journal, "r+b") as f:
                f.truncate(valides)
        t_s = 0.0
        for r in lignes:
            cle = tuple(r["design"])
            leger = {"design": cle, "masse_kg": r["masse_kg"],
                     "cout_kg": math.inf if r["cout_kg"] is None else r["cout_kg"],
                     "K": r["K"], "K_ELS": r["K_ELS"], "ok": r["ok"],
                     "critere_gouvernant": r["gouvernant"], "taux_max": r["taux_max"]}
            self.memo[cle] = leger
            self.n_gsa += 1
            t_s = r["t_s"]
            if r["ok"] and (self.meilleur_admissible is None
                            or r["masse_kg"] < self.meilleur_admissible["masse_kg"]):
                self.meilleur_admissible = leger
            self.trace.append((t_s, self.n_gsa, r["masse_kg"], leger["cout_kg"], r["ok"]))
        self.n_rejoues = len(lignes)
        self.t0 = time.perf_counter() - t_s

    def _ouvrir(self) -> None:
        import server as app                                       # appv2/server.py
        from commun.gsa_bridge.bridge import GsaModel
        from commun.stabilite_ec3.session import SessionStabilitePython
        self.app = app
        if os.environ.get("F24_SANS_CACHE") != "1":
            accelerer(app)
        self.m = m = GsaModel(self.cas.fichier)
        self.longueur_el = {e["element"]: e["longueur_m"] for e in m.elements()}
        self.tous = " ".join(str(e) for e in sorted(self.longueur_el))
        self.geo = geometrie(m)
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

    def _mesurer(self, design):
        self.erreurs_stab = collections.Counter()

        def mesure(ctx, d):
            return mesurer(ctx, d, self.combinaisons, self.calage)
        mes = self._analyser_et_mesurer(design, mesure)
        if "echec" in self._dernier_par_cas:
            self.n_infinis = None
            return mes
        n = 0

        def plafond(t: float) -> float:
            nonlocal n
            if math.isinf(t):
                n += 1
                return PLAFOND
            return t

        mes = cs.Mesure([(f, c, plafond(t)) for f, c, t in mes.ruine],
                        [(f, c, plafond(t)) for f, c, t in mes.stab_glob],
                        [(c, plafond(t)) for c, t in mes.els], mes.infos)
        self.n_infinis = n
        return mes

    def evaluer(self, design) -> dict:
        cle = tuple(int(i) for i in design)
        nouveau = cle not in self.memo
        if nouveau:
            if self.budget_gsa is not None and self.n_gsa >= self.budget_gsa:
                raise BudgetEpuise(f"{self.n_gsa} analyses")
            if self.budget_s is not None and time.perf_counter() - self.t0 >= self.budget_s:
                raise BudgetEpuise(f"{time.perf_counter() - self.t0:.0f} s")
        res = Evaluateur.evaluer(self, cle)
        if nouveau:
            res["par_cas"] = self._dernier_par_cas
            if self._fj is not None:
                s = cf._synthese(self.cas, res, self._dernier_par_cas)
                for k in ("noms", "els_detail"):
                    s.pop(k, None)
                ligne = {"etiquette": self.etiquette, "n": self.n_gsa, "phase": self.phase,
                         "t_s": round(time.perf_counter() - self.t0, 3), **s,
                         "n_infinis": self.n_infinis}
                if self.erreurs_stab:
                    ligne["erreurs_stab"] = dict(self.erreurs_stab)
                self._fj.write(json.dumps(ligne, ensure_ascii=False, separators=(",", ":"),
                                          default=lambda x: _fini(float(x))) + "\n")
                self._fj.flush()
            self.memo[cle] = _leger(res)
        return res


def resume(cas: cs.Cas, r: dict | None) -> dict | None:
    """Comme `evaluation.resume`, sans exiger les taux par barre."""
    if r is None:
        return None
    return {"design": list(r["design"]), "noms": cas.noms(r["design"]), "masse_kg": r["masse_kg"],
            "cout_kg": r["cout_kg"], "ok": r["ok"], "critere_gouvernant": r["critere_gouvernant"],
            "taux_max": r["taux_max"]}


def cle_env(nom: str, defaut: str) -> str:
    return os.environ.get(nom, defaut)
