# -*- coding: utf-8 -*-
"""
L'UNIQUE evaluation d'un design, partagee par la descente et le genetique :
pose des sections dans GSA, analyse, mesure des taux (`cas.mesurer`), puis
fonction cout CALIBREE (validee le 28/10/2026 sur les valeurs de la
litterature) :

    Phi = M x (1 + a K) x (1 + a_ELS K_ELS)      a = a_ELS = 10, b = b_ELS = 1
    K     = somme, sur chaque barre et chaque critere de ruine (ELU,
            stabilite par element, stabilite des membres continus), de
            max(0, taux - 1)
    K_ELS = somme, sur chaque critere ELS, de max(0, taux - 1)

C'est la forme de Rajeev & Krishnamoorthy (1992) : W (1 + K C), K = 10, C =
somme des violations normalisees. UN terme par barre et par critere (le pire
sur les positions et les combinaisons) : K ne depend pas du maillage.

Memo PAR INSTANCE : un design deja evalue n'est pas reanalyse (`n_gsa` =
analyses GSA reellement faites). Le meilleur design ADMISSIBLE vu est garde a
part (`meilleur_admissible`) : c'est lui le resultat, jamais le meilleur cout.
"""
from __future__ import annotations

import csv
import json
import math
import time
from pathlib import Path

import cas as cs
from commun.opti.cout import ParametresCout, cout_configuration

PARAMS_COUT = ParametresCout(a=10.0, b=1.0, coef_elu=1.0, exposant_elu=1.0,
                             coef_stab=1.0, exposant_stab=1.0,
                             a_els=10.0, b_els=1.0, coef_els=1.0, exposant_els=1.0,
                             coef_stab_glob=1.0, exposant_stab_glob=1.0)


class Evaluateur:
    def __init__(self, cas: cs.Cas, etiquette: str = "", journal: Path | None = None):
        self.cas = cas
        self.etiquette = etiquette
        self.memo: dict[tuple[int, ...], dict] = {}
        self.n_gsa = 0
        self.n_demandes = 0
        self.t_gsa = 0.0
        self.t0 = time.perf_counter()
        self.trace: list[tuple[float, int, float, float, bool]] = []
        self.phase = ""
        self.itineraire: list[tuple[tuple[int, ...], str, bool]] = []
        self.meilleur_admissible: dict | None = None
        self.m = None
        self._journal = journal
        self._f = self._w = None

    # ------------------------------------------------------------ ouverture
    def _ouvrir(self) -> None:
        import server as app                                       # appv2/server.py
        from commun.gsa_bridge.bridge import GsaModel
        from commun.stabilite_ec3.session import SessionStabilitePython
        self.app = app
        self.m = m = GsaModel(self.cas.fichier)
        self.longueur_el = {e["element"]: e["longueur_m"] for e in m.elements()}
        self.tous = " ".join(str(e) for e in sorted(self.longueur_el))
        if self.cas.nom == "portique":
            self.geo = cs.geometrie_portique(m)
            if not self.cas.longueurs_m:
                lg = {f: 0.0 for f in self.cas.familles}
                for eid, f in self.geo["famille_el"].items():
                    lg[f] += self.longueur_el[eid]
                self.cas.longueurs_m.update(lg)
        else:
            for f, l in self.cas.longueurs_m.items():
                if abs(self.longueur_el[f] - l) > 1e-6:
                    raise RuntimeError(f"barre {f} : {self.longueur_el[f]} m au lieu de {l}")
        self.session = SessionStabilitePython()
        self.session.open()
        self.profils = {f: None for f in self.cas.familles}
        if self._journal is not None:
            self._journal.parent.mkdir(parents=True, exist_ok=True)
            nouveau = not self._journal.exists()
            self._f = open(self._journal, "a", newline="", encoding="utf-8")
            self._w = csv.writer(self._f, delimiter=";")
            if nouveau:
                self._w.writerow(["etiquette", "t_s", "design", "masse_kg", "cout_kg",
                                  "K", "K_ELS", "ok", "gouvernant", "taux_max"])

    # ------------------------------------------------------------ mesure
    def _mesurer(self, design: tuple[int, ...]) -> cs.Mesure:
        if self.m is None:
            self._ouvrir()
        for f, i in zip(self.cas.familles, design):
            profil = self.cas.catalogue[i]["profil_gsa"]
            if self.profils[f] != profil:
                self.m.set_section_profile(f, profil)
                self.profils[f] = profil
        if not all(t["ok"] for t in self.m.analyse()):
            raise RuntimeError(f"analyse GSA en echec pour {design}")
        return cs.mesurer(self.cas, self, design)

    # ------------------------------------------------------------ API
    def evaluer(self, design) -> dict:
        cle = tuple(int(i) for i in design)
        if len(cle) != self.cas.n_familles or not all(0 <= i < self.cas.n_sections for i in cle):
            raise ValueError(f"design invalide : {design}")
        self.n_demandes += 1
        self.itineraire.append((cle, self.phase, cle not in self.memo))
        if cle in self.memo:
            return self.memo[cle]
        t = time.perf_counter()
        mes = self._mesurer(cle)
        self.t_gsa += time.perf_counter() - t
        self.n_gsa += 1
        res = completer(self.cas, cle, mes)
        self.memo[cle] = res
        if res["ok"] and (self.meilleur_admissible is None
                          or res["masse_kg"] < self.meilleur_admissible["masse_kg"]):
            self.meilleur_admissible = res
        self.trace.append((time.perf_counter() - self.t0, self.n_gsa, res["masse_kg"],
                           res["cout_kg"], res["ok"]))
        if self._w is not None:
            self._w.writerow([self.etiquette, round(time.perf_counter() - self.t0, 3),
                              " ".join(map(str, cle)), round(res["masse_kg"], 3),
                              round(res["cout_kg"], 3), res["K"], res["K_ELS"], res["ok"],
                              res["critere_gouvernant"], res["taux_max"]])
        return res

    def fermer(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = self._w = None
        if getattr(self, "session", None) is not None:
            self.session.close()
            self.session = None
        if self.m is not None:
            self.m.close()
            self.m = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()


def completer(cas: cs.Cas, design: tuple[int, ...], mes: cs.Mesure) -> dict:
    masse = cas.masse_kg(design)
    elu = [t for _f, c, t in mes.ruine if c != "stabilite"]
    stab = [t for _f, c, t in mes.ruine if c == "stabilite"]
    glob = [t for _f, _c, t in mes.stab_glob]
    els = [t for _c, t in mes.els]
    tous = elu + stab + glob + els
    fini = all(math.isfinite(t) for t in tous)
    if fini:
        c = cout_configuration(masse, elu, stab, els, PARAMS_COUT, glob)
        cout, k, k_els = c["cout_kg"], c["K"], c["K_ELS"]
    else:
        cout, k, k_els = math.inf, math.inf, 0.0
    # pire taux NON GLOBAL de chaque famille : ce que compare la descente
    par_famille = {f: 0.0 for f in cas.familles}
    for f, _c, t in mes.ruine:
        par_famille[f] = max(par_famille[f], t)
    etiquettes = ([(f"F{f} {c}", t) for f, c, t in mes.ruine]
                  + [(f"F{f} {c}", t) for f, c, t in mes.stab_glob]
                  + [(c, t) for c, t in mes.els])
    gouv, t_max = max(etiquettes, key=lambda e: e[1])
    return {"design": design, "masse_kg": masse, "cout_kg": cout, "K": k, "K_ELS": k_els,
            "ok": fini and t_max <= 1.0, "critere_gouvernant": gouv, "taux_max": t_max,
            "par_famille": par_famille,
            "taux": {"ruine": mes.ruine, "stab_glob": mes.stab_glob, "els": mes.els}}


def resume(cas: cs.Cas, r: dict | None) -> dict | None:
    if r is None:
        return None
    return {"design": list(r["design"]), "noms": cas.noms(r["design"]),
            "masse_kg": r["masse_kg"], "cout_kg": r["cout_kg"], "ok": r["ok"],
            "critere_gouvernant": r["critere_gouvernant"], "taux_max": r["taux_max"],
            "taux": json.loads(json.dumps(r["taux"], default=float))}
