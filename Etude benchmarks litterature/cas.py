# -*- coding: utf-8 -*-
"""
Les trois cas de l'etude « benchmarks de la litterature » : modele GSA,
catalogue, familles, et la MESURE d'un design (les taux de chaque barre et de
chaque critere, apres une analyse GSA).

  litt10    treillis 10 barres TEL QUE PUBLIE (Rajeev & Krishnamoorthy 1992,
            version discrete) : aluminium, 42 aires AISC, |sigma| <= 25 ksi
            par barre, |u| <= 2 in en x et z aux noeuds 1 a 4, pas de
            flambement. Meilleur poids publie : 5 490,74 lb.
  ec3_10    meme geometrie et memes charges, en ACIER S355, tubes CHS du
            catalogue (classes 4 en compression pure exclues) : resistance de
            section EC3 §6.2 + flambement §6.3.1 par barre (Lcr = longueur de
            la barre), meme limite de deplacement 50,8 mm.
  portique  portique 1 travee x 10 etages (Pezeshk 2000, Camp 2005...),
            GSA_model/10_story_frame_v2.gwb, combinaison ELU_litt (C7 =
            A3 + A4 + A5 : charges publiees, sans poids propre), profils W du
            catalogue en S235. Par element : ELU (combine, cisaillement,
            torsion) et stabilite §6.3 (poteaux : Lcr = hauteur d'etage ;
            poutres : Lcr = Ldev = portee) ; par file de poteau et par
            famille (2 etages) : stabilite du membre continu (Lcr = 2
            etages) ; ELS sous la meme combinaison : deplacement relatif entre
            etages <= h/300, deplacement en tete <= H/500, fleche relative des
            poutres <= L/250.

Toutes les limites valent 1 sur les taux : un taux est une utilisation
(sollicitation / resistance, ou deplacement / limite).
"""
from __future__ import annotations

import csv
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
for p in (str(ROOT), str(ROOT / "appv2"), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)

import creer_modeles as cm  # noqa: E402

IN = cm.IN
LB = 0.45359237

AIRES_AISC_IN2 = (1.62, 1.80, 1.99, 2.13, 2.38, 2.62, 2.63, 2.88, 2.93, 3.09, 3.13,
                  3.38, 3.47, 3.55, 3.63, 3.84, 3.87, 3.88, 4.18, 4.22, 4.49, 4.59,
                  4.80, 4.97, 5.12, 5.74, 7.22, 7.97, 11.50, 13.50, 13.90, 14.20,
                  15.50, 16.00, 16.90, 18.80, 19.90, 22.00, 22.90, 26.50, 30.00, 33.50)
MEILLEUR_PUBLIE_IN2 = (33.5, 1.62, 22.9, 14.2, 1.62, 1.62, 7.97, 22.9, 22.0, 1.62)


@dataclass
class Cas:
    nom: str
    titre: str
    fichier: Path
    combinaison: str
    familles: dict[int, str]
    catalogue: list[dict]
    longueurs_m: dict[int, float]
    nuance: str | None = None
    unite_masse: str = "kg"
    extra: dict = field(default_factory=dict)

    @property
    def n_familles(self) -> int:
        return len(self.familles)

    @property
    def n_sections(self) -> int:
        return len(self.catalogue)

    def masse_kg(self, design) -> float:
        return sum(self.catalogue[i]["masse_kg_m"] * self.longueurs_m[f]
                   for f, i in zip(self.familles, design))

    def noms(self, design) -> list[str]:
        return [self.catalogue[i]["nom"] for i in design]

    def candidats(self, origine: int) -> list[int]:
        """Sections d'aire plus petite qu'`origine`, de la plus lourde a la
        plus legere (`_CtxGlobal.candidats` de l'appli)."""
        a0 = self.catalogue[origine]["aire_m2"]
        return [s["indice"] for s in sorted(
            (s for s in self.catalogue if s["aire_m2"] < a0),
            key=lambda s: (-s["masse_kg_m"], s["rang_csv"]))]


# ------------------------------------------------------------- catalogues
def _catalogue_csv(chemin: Path, fy_Pa: float | None) -> list[dict]:
    """Catalogue CSV du projet trie par masse ; si `fy_Pa` est donne, les
    sections de CLASSE 4 en compression pure sont exclues (meme regle que
    l'etude Pratt)."""
    from criteres import _classe_combine
    with open(chemin, encoding="utf-8-sig") as f:
        lignes = list(csv.DictReader(f))
    for k, r in enumerate(lignes):
        r["rang_csv"] = k
    if fy_Pa is not None:
        lignes = [r for r in lignes
                  if _classe_combine({"fy_Pa": fy_Pa, "profil": r["profil_gsa"]},
                                     -100e3, 0.0, 0.0) not in (4, None)]
    lignes.sort(key=lambda r: (float(r["masse_kg_m"]), r["nom"]))
    return [{"indice": i, "nom": r["nom"], "profil_gsa": r["profil_gsa"],
             "rang_csv": r["rang_csv"], "masse_kg_m": float(r["masse_kg_m"]),
             "aire_m2": float(r["aire_m2"]), "Iyy_m4": float(r["Iyy_m4"]),
             "Izz_m4": float(r["Izz_m4"])} for i, r in enumerate(lignes)]


def _catalogue_aires() -> list[dict]:
    out = []
    for i, a in enumerate(AIRES_AISC_IN2):
        aire = a * IN ** 2
        out.append({"indice": i, "nom": f"{a:.2f} in²", "profil_gsa": cm.profil_cercle_plein(aire),
                    "rang_csv": i, "masse_kg_m": cm.RHO_ALU * aire, "aire_m2": aire,
                    "Iyy_m4": math.pi * (aire / math.pi) ** 2 / 4.0,
                    "Izz_m4": math.pi * (aire / math.pi) ** 2 / 4.0})
    return out


def _longueurs_treillis() -> dict[int, float]:
    out = {}
    for k, (a, b) in cm.BARRES.items():
        (xa, za), (xb, zb) = cm.NOEUDS_IN[a], cm.NOEUDS_IN[b]
        out[k] = math.hypot(xb - xa, zb - za) * IN
    return out


def charger(nom: str) -> Cas:
    if nom == "litt10":
        return Cas("litt10", "Treillis 10 barres — version publiée", cm.CIBLE_LITT, "C1",
                   {k: f"barre {k}" for k in cm.BARRES}, _catalogue_aires(),
                   _longueurs_treillis(), unite_masse="lb",
                   extra={"sigma_lim_Pa": 25 * cm.KSI, "u_lim_m": 2 * IN})
    if nom == "ec3_10":
        return Cas("ec3_10", "Treillis 10 barres — acier S355, EC3", cm.CIBLE_EC3, "C1",
                   {k: f"barre {k}" for k in cm.BARRES},
                   _catalogue_csv(ROOT / "catalogues" / "CHS.csv", 355e6),
                   _longueurs_treillis(), nuance="S355",
                   extra={"u_lim_m": 2 * IN})
    if nom == "portique":
        familles = {1: "poteaux étages 1-2", 2: "poteaux étages 3-4", 3: "poteaux étages 5-6",
                    4: "poteaux étages 7-8", 5: "poteaux étages 9-10",
                    6: "poutres étages 1-3", 7: "poutres étages 4-6",
                    8: "poutres étages 7-9", 9: "poutre toiture"}
        return Cas("portique", "Portique 1 travée × 10 étages — EC3",
                   ROOT / "GSA_model" / "10_story_frame_v2.gwb", "C7", familles,
                   _catalogue_csv(ROOT / "catalogues" / "W.csv", None),
                   {}, nuance="S235")          # longueurs relevees a l'ouverture
    raise KeyError(nom)


CAS = ("litt10", "ec3_10", "portique")


# ------------------------------------------------------------- mesures
@dataclass
class Mesure:
    """Les taux d'un design : une entree par (barre, critere)."""
    ruine: list[tuple[int, str, float]]          # (famille, critere, taux) ELU / stabilite
    stab_glob: list[tuple[int, str, float]]      # (famille, critere, taux) membres continus
    els: list[tuple[str, float]]                 # (critere, taux)
    infos: dict


def mesurer(cas: Cas, ctx, design) -> Mesure:
    return {"litt10": _mesurer_litt10, "ec3_10": _mesurer_ec3_treillis,
            "portique": _mesurer_portique}[cas.nom](cas, ctx, design)


def _deplacements_treillis(cas: Cas, m) -> list[tuple[str, float]]:
    dep = {d["node"]: d for d in m.node_displacements(cas.combinaison)}
    u_lim = cas.extra["u_lim_m"]
    return [(f"u{c.lower()}_noeud{n}", abs(dep[n][f"U{c.lower()}"]) / u_lim)
            for n in (1, 2, 3, 4) for c in ("X", "Z")]


def _mesurer_litt10(cas: Cas, ctx, design) -> Mesure:
    m = ctx.m
    efforts = m.beam_forces(cas.combinaison, positions=3)
    n_max: dict[int, float] = {}
    for r in efforts:
        n_max[r["element"]] = max(n_max.get(r["element"], 0.0), abs(r["Fx"]))
    sig = cas.extra["sigma_lim_Pa"]
    ruine = [(k, "contrainte", n_max[k] / cas.catalogue[design[k - 1]]["aire_m2"] / sig)
             for k in cas.familles]
    return Mesure(ruine, [], _deplacements_treillis(cas, m), {})


def _stabilite(ctx, eid: int, eff: np.ndarray, profil: str, longueur_m: float,
               reglages: dict, nuance: str, moment_uniforme: bool = False) -> float:
    """Pire taux de stabilite EC3 §6.3 (non arrondi) sur TOUTES les cases
    (permutation, position) de `eff` — comme l'etude Pratt ; +inf si le
    moteur refuse la section (classe 4...). `moment_uniforme` : diagramme
    de moment remplace par un moment constant egal au pire |My| / |Mz|."""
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
            except Exception:                                       # noqa: BLE001
                return math.inf
            if r.get("erreur") or r.get("taux_stabilite_brut") is None:
                return math.inf
            pire = max(pire, float(r["taux_stabilite_brut"]))
    return pire


def _elu(ctx, eff: np.ndarray, sec: dict) -> float:
    app = ctx.app
    blocs = app.criteres_dimensionnants(eff, None, sec)
    if blocs.get("combine") is None:
        return math.inf                            # classe 4 ou section inconnue
    retenu = app._critere_retenu(blocs, app.CRITERES_OPTIM)
    return math.inf if retenu is None else float(retenu[1]["taux"])


def _reglages(l: float, ldev: float | None = None) -> dict:
    return {"longueur_flambement_y_m": l, "longueur_flambement_z_m": l,
            "longueur_deversement_m": ldev if ldev is not None else l}


def _mesurer_ec3_treillis(cas: Cas, ctx, design) -> Mesure:
    from commun.gsa_bridge.permutations import efforts_par_permutation
    m, app = ctx.m, ctx.app
    secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
    eff = efforts_par_permutation(m._result(cas.combinaison), ctx.tous, app.POSITIONS)
    ruine = []
    for k in cas.familles:
        sec = secs[k]
        ruine.append((k, "ELU", _elu(ctx, eff[k], sec)))
        l = ctx.longueur_el[k]
        ruine.append((k, "stabilite", _stabilite(ctx, k, eff[k], sec.get("profil", ""), l,
                                                 _reglages(l), cas.nuance)))
    return Mesure(ruine, [], _deplacements_treillis(cas, m), {})


def _mesurer_portique(cas: Cas, ctx, design) -> Mesure:
    from commun.gsa_bridge.permutations import efforts_par_permutation
    m, app = ctx.m, ctx.app
    secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
    eff = efforts_par_permutation(m._result(cas.combinaison), ctx.tous, app.POSITIONS)
    g = ctx.geo
    ruine, glob = [], []
    for eid, f in g["famille_el"].items():
        sec = secs[f]
        ruine.append((f, "ELU", _elu(ctx, eff[eid], sec)))
        if f <= 5:
            reg = _reglages(ctx.longueur_el[eid])
        else:
            reg = _reglages(g["portee_m"])
        ruine.append((f, "stabilite", _stabilite(ctx, eid, eff[eid], sec.get("profil", ""),
                                                 ctx.longueur_el[eid], reg, cas.nuance)))
    for f, (bas, haut) in g["chaines"]:
        # membre continu sur 2 etages (Lcr = 2 etages) : toutes les cases des
        # deux elements, avec un moment UNIFORME egal au pire |M| du membre
        # (C1 = Cm = 1, du cote de la securite) — independant du sens des
        # elements, que le modele ne garantit pas
        chaine = np.concatenate([eff[bas], eff[haut]], axis=1)
        l = ctx.longueur_el[bas] + ctx.longueur_el[haut]
        glob.append((f, "stab. membre", _stabilite(ctx, bas, chaine, secs[f].get("profil", ""),
                                                   l, _reglages(l), cas.nuance,
                                                   moment_uniforme=True)))
    dep = {d["node"]: d for d in m.node_displacements(cas.combinaison)}
    els = []
    for (n_bas, n_haut, h) in g["etages"]:
        els.append((f"drift {n_bas}-{n_haut}",
                    abs(dep[n_haut]["Ux"] - dep[n_bas]["Ux"]) / (h / 300.0)))
    for n in g["noeuds_tete"]:
        els.append((f"tête {n}", abs(dep[n]["Ux"]) / (g["hauteur_m"] / 500.0)))
    dep_el = {}
    for r in m.beam_displacements(cas.combinaison, positions=3):
        dep_el.setdefault(r["element"], []).append(r)
    for niveau, (elems, n_g, n_d) in g["poutres"].items():
        uz_g, uz_d = dep[n_g]["Uz"], dep[n_d]["Uz"]
        pire = 0.0
        for eid, x0, x1 in elems:
            pts = dep_el[eid]
            for k, r in enumerate(pts):
                t = k / (len(pts) - 1)
                x = x0 + t * (x1 - x0)
                corde = uz_g + (uz_d - uz_g) * x / g["portee_m"]
                pire = max(pire, abs(r["Uz"] - corde))
        els.append((f"flèche poutre z={niveau:.2f}", pire / (g["portee_m"] / 250.0)))
    return Mesure(ruine, glob, els, {})


def geometrie_portique(m) -> dict:
    """Relevee dans le modele : familles par element, files de poteaux,
    etages, poutres (eventuellement coupees en plusieurs elements)."""
    noeuds = {n["node"]: n for n in m.nodes()}
    elements = m.elements()
    xs = sorted({round(n["x"], 3) for n in noeuds.values()})
    portee = xs[-1] - xs[0]
    famille_el, poteaux, poutres = {}, [], {}
    for e in elements:
        a, b = e["topologie"]
        na, nb = noeuds[a], noeuds[b]
        famille_el[e["element"]] = e["propriete"]
        if abs(na["x"] - nb["x"]) < 1e-6:                    # vertical : poteau
            bas, haut = (na, nb) if na["z"] < nb["z"] else (nb, na)
            poteaux.append((e["element"], bas["node"], haut["node"], na["x"], bas["z"]))
        else:
            # abscisses DANS LE SENS de l'element (les positions de resultat
            # vont du 1er noeud de la topologie au 2e)
            poutres.setdefault(round(na["z"], 3), []).append(
                (e["element"], na["x"], nb["x"]))
    # etages : par file, chaque poteau = un etage
    etages = [(bas, haut, abs(noeuds[haut]["z"] - noeuds[bas]["z"]))
              for _e, bas, haut, _x, _z in poteaux]
    zmax = max(n["z"] for n in noeuds.values())
    tete = [n["node"] for n in noeuds.values() if abs(n["z"] - zmax) < 1e-6
            and any(abs(n["x"] - x) < 1e-6 for x in (xs[0], xs[-1]))]
    # chaines : 2 poteaux consecutifs de la meme file et de la meme famille
    chaines = []
    for x in (xs[0], xs[-1]):
        file_ = sorted((p for p in poteaux if abs(p[3] - x) < 1e-6), key=lambda p: p[4])
        for p1, p2 in zip(file_[::2], file_[1::2]):
            if famille_el[p1[0]] != famille_el[p2[0]] or p1[2] != p2[1]:
                raise RuntimeError(f"chaine de poteaux inattendue : {p1} {p2}")
            chaines.append((famille_el[p1[0]], (p1[0], p2[0])))
    poutres_out = {}
    for niveau, els in poutres.items():
        n_g = next(n["node"] for n in noeuds.values()
                   if abs(n["z"] - niveau) < 1e-3 and abs(n["x"] - xs[0]) < 1e-6)
        n_d = next(n["node"] for n in noeuds.values()
                   if abs(n["z"] - niveau) < 1e-3 and abs(n["x"] - xs[-1]) < 1e-6)
        poutres_out[niveau] = ([(eid, x0 - xs[0], x1 - xs[0]) for eid, x0, x1 in els], n_g, n_d)
    return {"famille_el": famille_el, "portee_m": portee, "etages": etages,
            "noeuds_tete": tete, "hauteur_m": zmax, "chaines": chaines,
            "poutres": poutres_out}
