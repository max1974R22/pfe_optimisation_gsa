# -*- coding: utf-8 -*-
"""
UNE SEULE fonction d'evaluation d'une configuration (F1, F2), partagee par
tous les livrables de l'etude — et ce sont les fonctions de l'APPV2 qui
calculent (import direct de `appv2/server.py`), pas une copie : une
configuration est jugee exactement comme l'onglet « Opt. globale » la jugerait.

Pour chaque configuration jamais vue :
  1. pose des deux sections (GsaModel.set_section_profile, sections 1 et 2) ;
  2. analyse statique lineaire GSA ;
  3. ELU par famille : `criteres_dimensionnants` + `_critere_retenu` sur les
     criteres de l'optimisation (combine / torsion / cisaillement), toutes les
     barres de la famille, 5 positions par element — pire barre de la famille ;
  4. INSTABILITE : `_verifier_critere_stab_globale`, mode EXHAUSTIF, sur les
     deux chaines instab_bar_1 (travee de 8 m) et instab_bar_2 (2 m) —
     flambement §6.3.1, deversement §6.3.2 (C1/C2 depuis le diagramme de toute
     la travee, k = kw = 1, charge en semelle superieure), [6.61]/[6.62] ;
  5. ELS : `_bilan_els` sur les noeuds nommes ELS_glob_1 (<= 40 mm) et
     ELS_glob_2 (<= 10 mm), direction z ;
  6. cout = commun/opti/cout.py::cout_configuration, parametres de l'appli
     (`PARAMS_COUT`), MEME composition que `_CtxGlobal.cout` :
        taux_elu       = [taux ELU de F1, taux ELU de F2]
        taux_stab      = []            (pas de stabilite « par barre » de 0,5 m)
        taux_stab_glob = [instab_bar_1, instab_bar_2]   <- terme ajoute le 12/10
        taux_els       = [max des deux criteres ELS]
     Tous les seuils valent 1 (verification EC3 pure, pas de marge 0,9).

Difference VOLONTAIRE avec l'appli : ici la stabilite est calculee pour TOUTES
les configurations, meme celles qui echouent deja a l'ELU/ELS (l'appli ne la
calcule que si ELU et ELS passent). Sans cela le cout serait discontinu a la
frontiere ELU — un artefact qui brouillerait justement la carte qu'on veut lire.

Cache : resultats/cache_<serie>.csv (une ligne par configuration).
"""
from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "appv2"))

import modele as mo  # noqa: E402  (initialise le runtime .NET / GsaAPI)
import server as app  # noqa: E402  (les fonctions de calcul de l'appv2)
from commun.gsa_bridge.bridge import GsaModel  # noqa: E402
from commun.gsa_bridge.permutations import efforts_par_permutation  # noqa: E402
from commun.opti.cout import cout_configuration  # noqa: E402

REGLAGES_ELS = {nom: {"direction": "z", "limite_mm": lim}
                for nom, lim in mo.LIMITES_ELS_MM.items()}
NUANCE = mo.NUANCE

CHAMPS = ["i1", "i2", "F1", "F2", "masse_kg",
          "elu_F1", "critere_elu_F1", "elu_F2", "critere_elu_F2",
          "stab_1", "cas_stab_1", "C1_stab_1", "Mcr_stab_1_kNm",
          "stab_2", "cas_stab_2", "C1_stab_2", "Mcr_stab_2_kNm",
          "els_1_mm", "els_2_mm", "taux_els_1", "taux_els_2",
          "M_B_kNm", "K", "K_ELS", "cout_kg",
          "ok_elu", "ok_stab", "ok_els", "ok"]


class Evaluateur:
    def __init__(self, serie_pure: bool = True, ldev1_m: float | None = None):
        """`ldev1_m` : longueur de deversement de la travee principale
        (instab_bar_1). None = longueur de la chaine (8 m, aucun maintien
        lateral en travee — cas de reference). 2.0 = variante « solives tous
        les 2 m ». Le diagramme de moment qui alimente C1/C2 reste celui de
        TOUTE la travee (convention de l'appli pour les chaines)."""
        self.sections = mo.charger_sections(serie_pure)
        self.ldev1_m = ldev1_m
        self.serie = ("IPE" if serie_pure else "catalogue_complet") + \
            (f"_Ldev{ldev1_m:g}m" if ldev1_m is not None else "")
        self.cache_path = mo.RESULTATS / f"cache_{self.serie}.csv"
        self.cache: dict[tuple[int, int], dict] = {}
        if self.cache_path.exists():
            with open(self.cache_path, encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter=";"):
                    self.cache[(int(r["i1"]), int(r["i2"]))] = _typer(r)
        nouveau = not self.cache_path.exists()
        mo.RESULTATS.mkdir(exist_ok=True)
        self._f = open(self.cache_path, "a", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._f, CHAMPS, delimiter=";")
        if nouveau:
            self._w.writeheader()
        self.m = None
        self.n_gsa, self.t_gsa = 0, 0.0

    # ------------------------------------------------------------- GSA
    def _ouvrir(self) -> None:
        self.m = GsaModel(mo.FICHIER_MODELE)
        self.refs = app.refs_elu_els(self.m)
        self.criteres_els = app._criteres_els(self.m, REGLAGES_ELS)
        reglages = ({"instab_bar_1": {"longueur_deversement_m": self.ldev1_m}}
                    if self.ldev1_m is not None else None)
        self.criteres_stab = [c for c in app._stab_globale_du_modele(self.m, reglages)
                              if app.exploitable_stab_globale(c)]
        assert {c["nom"] for c in self.criteres_stab} == {"instab_bar_1", "instab_bar_2"}, \
            [c["nom"] for c in self.criteres_stab]
        self.elements = {1: list(range(1, mo.N1 + 1)),
                         2: list(range(mo.N1 + 1, mo.N_ELEMENTS + 1))}

    def masse_kg(self, i1: int, i2: int) -> float:
        return (self.sections[i1]["masse_kg_m"] * mo.L1
                + self.sections[i2]["masse_kg_m"] * mo.L2)

    def _mesurer(self, i1: int, i2: int) -> dict:
        if self.m is None:
            self._ouvrir()
        m = self.m
        m.set_section_profile(1, self.sections[i1]["profil_gsa"])
        m.set_section_profile(2, self.sections[i2]["profil_gsa"])
        if not all(t["ok"] for t in m.analyse()):
            raise RuntimeError(f"analyse GSA en echec pour {i1, i2}")
        secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
        res = m._result(self.refs["ELU"])

        # ELU par famille (pire barre, criteres de l'optimisation)
        elu = {}
        for fam, elems in self.elements.items():
            eff = efforts_par_permutation(res, f"{elems[0]} to {elems[-1]}", app.POSITIONS)
            pire = None
            for eid in elems:
                retenu = app._critere_retenu(
                    app.criteres_dimensionnants(eff[eid], None, secs[fam]),
                    app.CRITERES_OPTIM)
                if retenu and (pire is None or retenu[1]["taux"] > pire[1]["taux"]):
                    pire = retenu
            elu[fam] = (pire[1]["taux"], pire[0]) if pire else (float("inf"), "classe 4 / indisponible")

        # moment sur appui B (fin de l'element 16), pour l'interpretation
        eff16 = efforts_par_permutation(res, str(mo.N1), app.POSITIONS)[mo.N1]
        m_b = float(eff16[0, -1, 4]) / 1e3

        # instabilite : chaines instab_bar_1 / instab_bar_2, mode exhaustif
        stab = {}
        for c in self.criteres_stab:
            r = app._verifier_critere_stab_globale(c, res, secs, NUANCE, 1.0, exhaustif=True)
            if r.get("erreur") or r.get("taux_stabilite") is None:
                raise RuntimeError(f"{c['nom']} : {r.get('erreur')}")
            stab[int(c["nom"].split("_")[-1])] = r

        # ELS : noeuds nommes, sous la combinaison ELS
        els = app._bilan_els(m, self.refs["ELS"], self.criteres_els, None, 1.0)
        par_nom = {l["nom"]: l for l in els["criteres"]}
        return {"elu": elu, "stab": stab, "els": par_nom, "M_B_kNm": m_b}

    def evaluer(self, i1: int, i2: int) -> dict:
        cle = (int(i1), int(i2))
        if cle in self.cache:
            return self.cache[cle]
        t0 = time.perf_counter()
        mes = self._mesurer(*cle)
        self.t_gsa += time.perf_counter() - t0
        self.n_gsa += 1
        e1, e2 = mes["els"]["ELS_glob_1"], mes["els"]["ELS_glob_2"]
        r = {"i1": cle[0], "i2": cle[1],
             "F1": self.sections[cle[0]]["nom"], "F2": self.sections[cle[1]]["nom"],
             "masse_kg": self.masse_kg(*cle),
             "elu_F1": mes["elu"][1][0], "critere_elu_F1": mes["elu"][1][1],
             "elu_F2": mes["elu"][2][0], "critere_elu_F2": mes["elu"][2][1],
             "stab_1": mes["stab"][1]["taux_stabilite"], "cas_stab_1": mes["stab"][1].get("cas"),
             "C1_stab_1": mes["stab"][1].get("C1"), "Mcr_stab_1_kNm": mes["stab"][1].get("Mcr_kNm"),
             "stab_2": mes["stab"][2]["taux_stabilite"], "cas_stab_2": mes["stab"][2].get("cas"),
             "C1_stab_2": mes["stab"][2].get("C1"), "Mcr_stab_2_kNm": mes["stab"][2].get("Mcr_kNm"),
             "els_1_mm": e1.get("valeur_mm"), "els_2_mm": e2.get("valeur_mm"),
             "taux_els_1": e1.get("taux"), "taux_els_2": e2.get("taux"),
             "M_B_kNm": mes["M_B_kNm"]}
        r = _completer(r)
        self.cache[cle] = r
        self._w.writerow({k: r[k] for k in CHAMPS})
        if self.n_gsa % 20 == 0:
            self._f.flush()
        return r

    def fermer(self) -> None:
        self._f.flush()
        self._f.close()
        if self.m is not None:
            self.m.close()
            self.m = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()


def _completer(r: dict) -> dict:
    """Cout + verdicts a partir des taux MESURES (pure : le cache relu donne
    exactement les memes nombres). Composition identique a `_CtxGlobal.cout`,
    tous seuils = 1."""
    taux_elu = [r["elu_F1"], r["elu_F2"]]
    taux_stab_glob = [r["stab_1"], r["stab_2"]]
    taux_els = [max(r["taux_els_1"], r["taux_els_2"])]
    c = cout_configuration(r["masse_kg"], taux_elu, [], taux_els, app.PARAMS_COUT,
                           taux_stab_glob)
    r["K"], r["K_ELS"], r["cout_kg"] = c["K"], c["K_ELS"], c["cout_kg"]
    r["ok_elu"] = max(taux_elu) <= 1.0
    r["ok_stab"] = max(taux_stab_glob) <= 1.0
    r["ok_els"] = taux_els[0] <= 1.0
    r["ok"] = r["ok_elu"] and r["ok_stab"] and r["ok_els"]
    return r


def _typer(r: dict) -> dict:
    out = {}
    for k, v in r.items():
        if k in ("i1", "i2"):
            out[k] = int(v)
        elif k in ("F1", "F2", "critere_elu_F1", "critere_elu_F2", "cas_stab_1", "cas_stab_2"):
            out[k] = v
        elif k in ("ok_elu", "ok_stab", "ok_els", "ok"):
            continue
        else:
            out[k] = float(v) if v not in ("", "None") else None
    return _completer(out)


if __name__ == "__main__":
    with Evaluateur() as ev:
        noms = [s["nom"] for s in ev.sections]
        for a, b in (("IPE400", "IPE400"), ("IPE400", "IPE80"), ("IPE600", "IPE600"),
                     ("IPE500", "IPE200"), ("IPE550", "IPE80")):
            r = ev.evaluer(noms.index(a), noms.index(b))
            print(f"{a:7s}/{b:7s} {r['masse_kg']:6.1f} kg | ELU {r['elu_F1']:.2f} {r['elu_F2']:.2f} | "
                  f"stab {r['stab_1']:.2f} ({r['cas_stab_1']}, C1={r['C1_stab_1']}) {r['stab_2']:.2f} | "
                  f"ELS {r['els_1_mm']:.1f} mm {r['els_2_mm']:.1f} mm | M_B {r['M_B_kNm']:.1f} | "
                  f"cout {r['cout_kg']:.1f} {'OK' if r['ok'] else 'KO'}")
        print(f"{ev.n_gsa} analyses, {ev.t_gsa / max(ev.n_gsa, 1):.2f} s/analyse")
