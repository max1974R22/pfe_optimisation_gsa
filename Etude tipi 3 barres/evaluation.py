# -*- coding: utf-8 -*-
"""
UNE SEULE fonction d'evaluation d'une configuration (montant, diagonales),
partagee par tous les livrables de l'etude. Ce sont les fonctions de l'APPV2
qui jugent (import direct de `appv2/server.py`), comme dans « Etude poutre 3
appuis » :

  1. pose des sections (GsaModel.set_section_profile) dans le bon modele :
     tipi_3_barres.gwb, ou tipi_sans_montant.gwb si le montant est ABSENT ;
  2. analyse statique lineaire GSA ;
  3. ELU de section par element (`criteres_dimensionnants` +
     `_critere_retenu`, criteres de l'optimisation : combine / torsion /
     cisaillement), 5 positions ;
  4. stabilite EC3 §6.3 par element, toutes les cases (position) — moteur
     Python de l'appli (`SessionStabilitePython`), Lcr,y = Lcr,z = Ldev =
     longueur de la barre (articulee aux deux bouts, maintenue hors plan au
     sommet) : ici c'est du flambement simple, N seul ;
  5. cout = commun/opti/cout.py::cout_configuration, parametres de l'appli
     (`PARAMS_COUT`) : taux_elu = un par element, taux_stab = un par element,
     pas d'ELS. Tous les seuils valent 1 (EC3 pur, pas de marge 0,9).

La stabilite est calculee PARTOUT (meme si l'ELU echoue deja) : pas de saut
de cout a la frontiere ELU, cf. etude poutre 3 appuis §5.

Cache : resultats/cache.csv (une ligne par configuration). Indice montant
0 = ABSENT, 1..n = sections du catalogue (indice catalogue + 1) ; indice
diagonales 0..n-1.
"""
from __future__ import annotations

import csv
import math
import sys
import time
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
for p in (str(ICI), str(ROOT), str(ROOT / "appv2"), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)

import modele as mo  # noqa: E402  (initialise le runtime .NET / GsaAPI)
import server as app  # noqa: E402  (les fonctions de calcul de l'appv2)
from commun.gsa_bridge.bridge import GsaModel  # noqa: E402
from commun.gsa_bridge.permutations import efforts_par_permutation  # noqa: E402
from commun.opti.cout import cout_configuration  # noqa: E402
from commun.stabilite_ec3.session import SessionStabilitePython  # noqa: E402

CHAMPS = ["iv", "id", "montant", "diag", "masse_kg",
          "N_montant_kN", "N_diag_kN", "uz_sommet_mm",
          "elu_montant", "stab_montant", "elu_diag", "stab_diag",
          "K", "cout_kg", "ok"]


def _reglages(longueur_m: float) -> dict:
    return {"longueur_flambement_y_m": longueur_m, "longueur_flambement_z_m": longueur_m,
            "longueur_deversement_m": longueur_m}


class Evaluateur:
    def __init__(self):
        self.sections = mo.charger_sections()
        self.noms_montant = [mo.ABSENT] + [s["nom"] for s in self.sections]
        self.noms_diag = [s["nom"] for s in self.sections]
        self.cache_path = mo.RESULTATS / "cache.csv"
        self.cache: dict[tuple[int, int], dict] = {}
        if self.cache_path.exists():
            with open(self.cache_path, encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter=";"):
                    self.cache[(int(r["iv"]), int(r["id"]))] = _typer(r)
        nouveau = not self.cache_path.exists()
        mo.RESULTATS.mkdir(exist_ok=True)
        self._f = open(self.cache_path, "a", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._f, CHAMPS, delimiter=";")
        if nouveau:
            self._w.writeheader()
        self.m, self.avec_montant = None, None
        self.session = SessionStabilitePython()
        self.session.open()
        self.n_gsa, self.t_gsa = 0, 0.0

    # ------------------------------------------------------------- GSA
    def _ouvrir(self, avec_montant: bool) -> None:
        if self.m is not None and self.avec_montant == avec_montant:
            return
        if self.m is not None:
            self.m.close()
        self.m = GsaModel(mo.FICHIER_3_BARRES if avec_montant else mo.FICHIER_SANS_MONTANT)
        self.avec_montant = avec_montant
        self.refs = app.refs_elu_els(self.m)
        els = self.m.elements()
        self.longueur = {e["element"]: e["longueur_m"] for e in els}
        self.famille = {e["element"]: e["propriete"] for e in els}
        self.noeud_d = next(n["node"] for n in self.m.nodes() if (n["nom"] or "").strip() == "D")
        attendu = {1: 1, 2: 2, 3: 2} if avec_montant else {1: 2, 2: 2}
        if self.famille != attendu:
            raise RuntimeError(f"elements inattendus : {self.famille}")

    def masse_kg(self, iv: int, id_: int) -> float:
        mv = 0.0 if iv == 0 else self.sections[iv - 1]["masse_kg_m"] * mo.H_MONTANT
        return mv + 2 * self.sections[id_]["masse_kg_m"] * mo.L_DIAG

    def _stabilite(self, eid: int, eff: np.ndarray, profil: str) -> float:
        """Pire taux §6.3 sur toutes les cases (position) — +inf si le moteur
        refuse la section. Meme demarche que `Etude benchmarks litterature/
        cas.py::_stabilite` (etudes Pratt / treillis)."""
        pire = 0.0
        for perm in range(eff.shape[0]):
            for pos in range(eff.shape[1]):
                torseur, my_dmf, mz_dmf = app._torseur_dimensionnant(eff, perm, pos)
                bt = {"element": eid, "profil_gsa": profil, "longueur_m": self.longueur[eid],
                      "torseur": torseur, "my_debut_milieu_fin": my_dmf,
                      "mz_debut_milieu_fin": mz_dmf, "combinaison_gouvernante": "ELU",
                      "position_gouvernante_pct": 100.0 * pos / (eff.shape[1] - 1)}
                entree, _ = app._entrees_classeur(bt, mo.NUANCE, _reglages(self.longueur[eid]),
                                                  False)
                r = self.session.verifier({"element": eid, **entree})
                if r.get("erreur") or r.get("taux_stabilite_brut") is None:
                    return math.inf
                pire = max(pire, float(r["taux_stabilite_brut"]))
        return pire

    @staticmethod
    def _elu(eff: np.ndarray, sec: dict) -> float:
        blocs = app.criteres_dimensionnants(eff, None, sec)
        if blocs.get("combine") is None:
            return math.inf                        # classe 4 ou section inconnue
        retenu = app._critere_retenu(blocs, app.CRITERES_OPTIM)
        return math.inf if retenu is None else float(retenu[1]["taux"])

    def _mesurer(self, iv: int, id_: int) -> dict:
        self._ouvrir(iv > 0)
        m = self.m
        prof_d = self.sections[id_]["profil_gsa"]
        m.set_section_profile(1, self.sections[iv - 1]["profil_gsa"] if iv > 0 else prof_d)
        m.set_section_profile(2, prof_d)
        if not all(t["ok"] for t in m.analyse()):
            raise RuntimeError(f"analyse GSA en echec pour {iv, id_}")
        secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
        res = m._result(self.refs["ELU"])
        eff = efforts_par_permutation(res, " ".join(map(str, sorted(self.famille))), app.POSITIONS)
        par_el = {}
        for eid, fam in self.famille.items():
            par_el[eid] = {"elu": self._elu(eff[eid], secs[fam]),
                           "stab": self._stabilite(eid, eff[eid], secs[fam].get("profil", "")),
                           "N_kN": float(eff[eid][0, 2, 0]) / 1e3}
        dep = {d["node"]: d for d in m.node_displacements(self.refs["ELU"])}
        uz = float(dep[self.noeud_d]["Uz"]) * 1e3
        diag = [e for e, f in self.famille.items() if f == 2]
        mont = [e for e, f in self.famille.items() if f == 1]
        return {"par_el": par_el, "diag": diag, "mont": mont, "uz_mm": uz}

    def evaluer(self, iv: int, id_: int) -> dict:
        cle = (int(iv), int(id_))
        if cle in self.cache:
            return self.cache[cle]
        t0 = time.perf_counter()
        mes = self._mesurer(*cle)
        self.t_gsa += time.perf_counter() - t0
        self.n_gsa += 1
        pe, d, mt = mes["par_el"], mes["diag"], mes["mont"]
        r = {"iv": cle[0], "id": cle[1],
             "montant": self.noms_montant[cle[0]], "diag": self.noms_diag[cle[1]],
             "masse_kg": self.masse_kg(*cle),
             "N_montant_kN": pe[mt[0]]["N_kN"] if mt else 0.0,
             "N_diag_kN": pe[d[0]]["N_kN"], "uz_sommet_mm": mes["uz_mm"],
             "elu_montant": pe[mt[0]]["elu"] if mt else None,
             "stab_montant": pe[mt[0]]["stab"] if mt else None,
             "elu_diag": max(pe[e]["elu"] for e in d),
             "stab_diag": max(pe[e]["stab"] for e in d)}
        # cout : un taux par ELEMENT (les deux diagonales, symetriques,
        # comptent chacune) — construit par _completer depuis les champs du
        # cache, pour que le cache relu donne EXACTEMENT le meme cout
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
    """Cout + verdict a partir des taux MESURES (pure : le cache relu donne
    les memes nombres). Montant absent : seules les 2 diagonales comptent."""
    r["_taux_elu"] = ([] if r["elu_montant"] is None else [r["elu_montant"]]) + \
        [r["elu_diag"]] * 2
    r["_taux_stab"] = ([] if r["stab_montant"] is None else [r["stab_montant"]]) + \
        [r["stab_diag"]] * 2
    c = cout_configuration(r["masse_kg"], r["_taux_elu"], r["_taux_stab"], [], app.PARAMS_COUT)
    r["K"], r["cout_kg"] = c["K"], c["cout_kg"]
    r["ok"] = max(r["_taux_elu"] + r["_taux_stab"]) <= 1.0
    return r


def _typer(r: dict) -> dict:
    out = {}
    for k, v in r.items():
        if k in ("iv", "id"):
            out[k] = int(v)
        elif k in ("montant", "diag"):
            out[k] = v
        elif k in ("ok", "K", "cout_kg"):
            continue
        else:
            out[k] = float(v) if v not in ("", "None") else None
    return _completer(out)


if __name__ == "__main__":
    with Evaluateur() as ev:
        nm, nd = ev.noms_montant, ev.noms_diag
        for a, b in (("absent", "IPE160"), ("IPE80", "IPE160"), ("IPE120", "IPE160"),
                     ("IPE160", "IPE80"), ("absent", "IPE140")):
            r = ev.evaluer(nm.index(a), nd.index(b))
            sm = "  -  " if r["stab_montant"] is None else f"{r['stab_montant']:.2f}"
            print(f"{a:7s}/{b:7s} {r['masse_kg']:6.1f} kg | N_m {r['N_montant_kN']:7.1f} "
                  f"N_d {r['N_diag_kN']:7.1f} kN | stab montant {sm} diag {r['stab_diag']:.2f} | "
                  f"ELU diag {r['elu_diag']:.2f} | uz {r['uz_sommet_mm']:.2f} mm | "
                  f"cout {r['cout_kg']:.1f} {'OK' if r['ok'] else 'KO'}")
        print(f"{ev.n_gsa} analyses, {ev.t_gsa / max(ev.n_gsa, 1):.2f} s/analyse")
