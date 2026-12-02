# -*- coding: utf-8 -*-
"""
Extraction GSA -> JSON pour le classeur de VERIFICATION (construire.py).

Pour un profil IPE donne applique aux 10 familles du treillis Pratt
(`GSA_model/Pratt_30_bar_truss.gwb`, par defaut IPE600 = l'etat du modele),
ce script lit dans GSA tout ce que le pipeline de l'etude lit, et refait
chaque etape du calcul avec les memes fonctions que l'evaluateur
(`Etude Pratt surrogate/evaluation.py`, appv2, commun/stabilite_ec3) :

  - efforts N, Fy, Fz, Mxx, My, Mz de chaque element, 5 positions (0/25/50/75/
    100 %), combinaison C1 (« ELU » = A1) — lus par `efforts_par_permutation` ;
  - caracteristiques de section GSA (`sections_acier`) et du catalogue
    (`section_catalogue`) ;
  - ELU : `criteres_dimensionnants` + classe EC3 §5.5 (reference Python) ;
  - stabilite EC3 §6.3 PAR ELEMENT des familles F1..F6, a chaque position :
    classe, flambement, deversement, [6.61]/[6.62] — chaque resultat
    intermediaire de `verifier_stabilite` est conserve ;
  - deplacements des noeuds et reactions (ELS_glob_1 : noeud 5, Uz) ;
  - critere de chaine instab_bar_X de l'appli (INFORMATIF, non utilise dans
    le cout de l'etude).

Rien n'est ecrit dans le modele du projet : GsaModel travaille sur une copie.

    python extraire.py                 # IPE600 partout (l'etat du modele)
    python extraire.py --profil IPE300 # un autre profil, pour comparer
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
ETUDE = ICI.parent
sys.path.insert(0, str(ETUDE))

import modele as mo                                             # noqa: E402
import server as app                                            # noqa: E402
from commun import criteres as crit                             # noqa: E402
from commun.gsa_bridge.bridge import GsaModel                   # noqa: E402
from commun.gsa_bridge.permutations import (                    # noqa: E402
    deplacements_noeuds_par_permutation, efforts_par_permutation)
from commun.opti.cout import cout_configuration                 # noqa: E402
from commun.stabilite_ec3._commun import ALPHA_COURBES, ParametresBarre, Torseur, lambda_1  # noqa: E402
from commun.stabilite_ec3.classe_section import classe_section, epsilon  # noqa: E402
from commun.stabilite_ec3.coefficients_cm_b3 import cm_tableau_b3  # noqa: E402
from commun.stabilite_ec3.section_catalogue import section_catalogue  # noqa: E402
from commun.stabilite_ec3.session import (                      # noqa: E402
    K_DEVERSEMENT, KW_DEVERSEMENT, SessionStabilitePython)
from commun.stabilite_ec3.verification import SectionClasse4, verifier_stabilite  # noqa: E402

POSITIONS = app.POSITIONS            # 5
COMBINAISON = mo.COMBINAISON         # "C1"
FAMILLES_STAB = mo.FAMILLES_STABILITE


def _nombre(v):
    """JSON : float('inf') -> chaine, numpy -> python."""
    if isinstance(v, (np.floating, np.integer)):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return "inf" if v > 0 else "-inf"
    return v


def _nettoyer(o):
    if isinstance(o, dict):
        return {k: _nettoyer(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_nettoyer(v) for v in o]
    if isinstance(o, np.ndarray):
        return _nettoyer(o.tolist())
    return _nombre(o)


def ligne_catalogue(nom: str) -> dict:
    with open(ETUDE.parent / "catalogues" / "IPE.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["nom"] == nom:
                return r
    raise SystemExit(f"{nom} absent de catalogues/IPE.csv")


def classif_details(sc, N_kN: float, My_kNm: float, Mz_kNm: float, fy_nom: float) -> dict:
    """Etapes de la classification EC3 §5.5 d'un I/H (memes formules que
    `classe_section._classe_i_h`), valeurs affichees dans le classeur. My et
    Mz sont pris en valeur ABSOLUE (la fonction du pipeline prend le max des
    valeurs absolues). La classe elle-meme vient de `classe_section`."""
    My, Mz = abs(My_kNm), abs(Mz_kNm)
    c_ame = sc.h - 2 * sc.r - 2 * sc.tf
    sigma_N = N_kN / sc.A * 1000.0
    sigma_My = 1e6 * My * (sc.h / 2 - sc.tf - sc.r) / sc.Iy
    c_sem = 0.5 * sc.b - 0.5 * sc.tw - sc.r
    sigma_base = sigma_N - 1e6 * My * (sc.h / 2) / sc.Iy
    sigma_racine = sigma_base - 1e6 * Mz * (0.5 * sc.tw + sc.r) / sc.Iz
    sigma_bout = sigma_base - 1e6 * Mz / sc.Wzel
    return {"epsilon": epsilon(fy_nom), "My_abs": My, "Mz_abs": Mz,
            "c_ame": c_ame, "c_sur_tw": c_ame / sc.tw,
            "sigma_N": sigma_N, "sigma_My": sigma_My,
            "sigma_comprime": sigma_N - sigma_My, "sigma_oppose": sigma_N + sigma_My,
            "c_semelle": c_sem, "c_sur_tf": c_sem / sc.tf,
            "sigma_base": sigma_base, "sigma_racine": sigma_racine, "sigma_bout": sigma_bout}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--profil", default="IPE600", help="un profil IPE applique aux 10 familles")
    ap.add_argument("--profils", default=None,
                    help="10 profils separes par des virgules (un par famille F1..F10)")
    ap.add_argument("--tag", default=None, help="nom du jeu de donnees (defaut : le profil, ou « mixte »)")
    a = ap.parse_args()
    noms = ([n.strip() for n in a.profils.split(",")] if a.profils else [a.profil] * mo.N_FAMILLES)
    if len(noms) != mo.N_FAMILLES:
        raise SystemExit(f"{len(noms)} profils donnes, {mo.N_FAMILLES} attendus")
    tag = a.tag or (noms[0] if len(set(noms)) == 1 else "mixte")
    cats = [ligne_catalogue(n) for n in noms]

    m = GsaModel(mo.FICHIER_MODELE)
    for f, c_ in zip(mo.FAMILLES, cats):
        m.set_section_profile(f, c_["profil_gsa"])
    if not all(t["ok"] for t in m.analyse()):
        raise SystemExit("analyse GSA en echec")

    # ------------------------------------------------------------ modele
    noeuds = m.nodes()
    elements = sorted(m.elements(), key=lambda e: e["element"])
    secs = app.sections_acier(m, fy_Pa=None, source_av="gsa")
    res = m._result(COMBINAISON)
    tous = " ".join(str(e["element"]) for e in elements)
    eff = efforts_par_permutation(res, tous, POSITIONS)
    longueurs = {e["element"]: e["longueur_m"] for e in elements}

    sections = []
    for f, nom_fam in mo.FAMILLES.items():
        s = secs[f]
        famille_p, nom_p, _ = app._profil_predim(s["profil"])
        sc, fy_cat, fy_nom = section_catalogue(famille_p, nom_p, mo.NUANCE)
        sections.append({
            "section": f, "famille": nom_fam, "profil_gsa": s["profil"], "profil": nom_p,
            "masse_kg_m": float(cats[f - 1]["masse_kg_m"]),
            "gsa": {k: s.get(k) for k in ("aire_m2", "Iyy_m4", "Izz_m4", "J_m4", "Zy_m3",
                                          "Zz_m3", "Zpy_m3", "Zpz_m3", "Wt", "Avy", "Avz", "fy_Pa")},
            "cat": {"h": sc.h, "b": sc.b, "tw": sc.tw, "tf": sc.tf, "r": sc.r, "A": sc.A,
                    "Iy": sc.Iy, "Iz": sc.Iz, "Wyel": sc.Wyel, "Wypl": sc.Wypl,
                    "Wzel": sc.Wzel, "Wzpl": sc.Wzpl, "iy": sc.iy, "iz": sc.iz,
                    "It": sc.It, "Iw": sc.Iw, "courbe_y": sc.courbe_flambement_y,
                    "courbe_z": sc.courbe_flambement_z, "courbe_LT": sc.courbe_deversement,
                    "fy": fy_cat, "fy_nominale": fy_nom}})

    # ------------------------------------------------------------ efforts + ELU
    lignes_elu = {}
    for e in elements:
        eid, f = e["element"], e["propriete"]
        sec, E = secs[f], eff[eid]                      # E : (1, 5, 6) N, Fy, Fz, Mxx, My, Mz
        blocs = app.criteres_dimensionnants(E, None, sec)
        retenu = app._critere_retenu(blocs, app.CRITERES_OPTIM)
        # 1ere passe (Wpl) : case gouvernante et classe, comme taux_par_permutation
        c1, c2 = crit.contraintes_c1_c2(E, sec["aire_m2"], sec["Zpy_m3"], sec["Zpz_m3"])
        ip, ipos, _ = crit._argmax_2d(np.maximum(c1, -c2))
        N_g, My_g, Mz_g = (float(E[ip, ipos, i]) for i in (0, 4, 5))
        classe_elu = crit._classe_combine(sec, N_g, My_g, Mz_g)
        famille_p, nom_p, _ = app._profil_predim(sec["profil"])
        sc, _, fy_nom = section_catalogue(famille_p, nom_p, mo.NUANCE)
        lignes_elu[eid] = {
            "pos_gouvernante_pl": int(ipos), "classe": classe_elu,
            "classif": classif_details(sc, N_g / 1e3, My_g / 1e3, Mz_g / 1e3, fy_nom),
            "combine": None if blocs["combine"] is None else
                {"taux": blocs["combine"]["taux"], "position": blocs["combine"]["position"],
                 "signe": blocs["combine"].get("signe")},
            "torsion": {"taux": blocs["torsion"]["taux"], "position": blocs["torsion"]["position"]},
            "cisaillement": {"taux": blocs["cisaillement"]["taux"],
                             "position": blocs["cisaillement"]["position"],
                             "axe": blocs["cisaillement"].get("axe")},
            "retenu": {"critere": retenu[0], "taux": retenu[1]["taux"]},
            "combine_rejete": blocs["combine"] is None}

    # ------------------------------------------------------------ stabilite par element
    session = SessionStabilitePython()
    session.open()
    stab = []
    for e in elements:
        eid, f = e["element"], e["propriete"]
        if f not in FAMILLES_STAB:
            continue
        sec, E = secs[f], eff[eid]
        _, nom_p, _ = app._profil_predim(sec["profil"])
        for pos in range(POSITIONS):
            torseur_d, my_dmf, mz_dmf = app._torseur_dimensionnant(E, 0, pos)
            bt = {"element": eid, "profil_gsa": sec["profil"], "longueur_m": longueurs[eid],
                  "torseur": torseur_d, "my_debut_milieu_fin": my_dmf,
                  "mz_debut_milieu_fin": mz_dmf, "combinaison_gouvernante": COMBINAISON,
                  "position_gouvernante_pct": 100.0 * pos / (POSITIONS - 1)}
            entree, _note = app._entrees_classeur(bt, mo.NUANCE, dict(mo.REGLAGES_STAB), False)
            section, fy, fy_nom = section_catalogue(
                str(entree["profil_famille"]), str(entree["profil_nom"]), mo.NUANCE)
            tors = Torseur(N_Ed_kN=entree["torseur_N_ELU_kN"], My_Ed_kNm=entree["torseur_My_ELU_kNm"],
                           Mz_Ed_kNm=entree["torseur_Mz_ELU_kNm"],
                           My_debut_kNm=entree["my_debut_kNm"], My_milieu_kNm=entree["my_milieu_kNm"],
                           My_fin_kNm=entree["my_fin_kNm"], Mz_debut_kNm=entree["mz_debut_kNm"],
                           Mz_milieu_kNm=entree["mz_milieu_kNm"], Mz_fin_kNm=entree["mz_fin_kNm"])
            cl = classe_section(section, tors, fy_nom)
            My_cl = max(abs(v) for v in (tors.My_Ed_kNm, tors.My_debut_kNm, tors.My_milieu_kNm, tors.My_fin_kNm))
            Mz_cl = max(abs(v) for v in (tors.Mz_Ed_kNm, tors.Mz_debut_kNm, tors.Mz_milieu_kNm, tors.Mz_fin_kNm))
            ligne = {"element": eid, "famille": f, "pos": pos,
                     "N_kN": tors.N_Ed_kN, "My_kNm": tors.My_Ed_kNm, "Mz_kNm": tors.Mz_Ed_kNm,
                     "My_dmf": my_dmf, "Mz_dmf": mz_dmf,
                     "classif": classif_details(section, tors.N_Ed_kN, My_cl, Mz_cl, fy_nom),
                     "classe": cl["classe"], "classe_ame": cl["classe_ame"],
                     "classe_semelle": cl["classe_semelle"], "erreur": None}
            parametres = ParametresBarre(
                fy=fy, Lcr_y_m=mo.LONGUEUR_FLAMBEMENT_M, Lcr_z_m=mo.LONGUEUR_FLAMBEMENT_M,
                L_deversement_m=mo.LONGUEUR_FLAMBEMENT_M, k=K_DEVERSEMENT, kw=KW_DEVERSEMENT,
                classe_section=cl["classe"], sensible_torsion=True, repartition_charge="uniforme")
            try:
                r = verifier_stabilite(section, parametres, tors)
            except SectionClasse4 as ex:
                ligne["erreur"] = "classe 4"
                stab.append(ligne)
                continue
            d = r["detail"]
            ligne.update({
                "taux": r["taux_stabilite"], "cas": r["cas"],
                "taux_4": {"flambement": d["flambement"]["taux"], "deversement": d["deversement"]["taux"],
                           "yy": d["flechie_comprimee_yy"]["taux"], "zz": d["flechie_comprimee_zz"]["taux"]},
                "flambement": d["flambement"], "deversement": d["deversement"],
                "yy": d["flechie_comprimee_yy"], "zz": d["flechie_comprimee_zz"],
                "Cmy": cm_tableau_b3(*my_dmf, "uniforme"), "Cmz": cm_tableau_b3(*mz_dmf, "uniforme")})
            # controle : la session officielle de l'evaluateur donne le meme taux (non arrondi)
            officiel = session.verifier({"element": eid, **entree})
            ligne["taux_session_brut"] = officiel.get("taux_stabilite_brut")
            stab.append(ligne)
    session.close()

    # ------------------------------------------------------------ ELS
    dep = deplacements_noeuds_par_permutation(res, "all")
    reactions = {r["node"]: r for r in m.node_reactions(COMBINAISON)}
    criteres_els = app._criteres_els(m, mo.REGLAGES_ELS)
    bilan = app._bilan_els(m, COMBINAISON, criteres_els, None, 1.0)
    ligne_els = next(l for l in bilan["criteres"] if l["nom"] == "ELS_glob_1")
    noeuds_out = []
    for n in noeuds:
        u = dep[n["node"]][0]
        r = reactions.get(n["node"], {})
        noeuds_out.append({"node": n["node"], "x": n["x"], "y": n["y"], "z": n["z"], "nom": n["nom"],
                           "appui": [bool(n[k]) for k in ("res_x", "res_y", "res_z", "res_xx", "res_yy", "res_zz")],
                           "Ux_m": float(u[0]), "Uy_m": float(u[1]), "Uz_m": float(u[2]),
                           "Fx": r.get("Fx", 0.0), "Fz": r.get("Fz", 0.0), "Myy": r.get("Myy", 0.0)})
    charges = [{"liste": c["liste"], "valeur": c["valeur"], "direction": c["direction"]}
               for c in m.beam_loads()]

    # ------------------------------------------------------------ stabilite de chaine (info)
    chaine = []
    reglages = {n: dict(mo.REGLAGES_STAB) for n in ("instab_bar_1", "instab_bar_2")}
    for c in app._stab_globale_du_modele(m, reglages):
        if not app.exploitable_stab_globale(c):
            continue
        r = app._verifier_critere_stab_globale(c, res, secs, mo.NUANCE, 1.0, exhaustif=True)
        chaine.append({"nom": c["nom"], "elements": c["elements"], "longueur_m": c["longueur_totale_m"],
                       "section": c.get("section"),
                       **{k: r.get(k) for k in ("taux_stabilite", "cas", "C1", "C2", "classe", "erreur",
                                                "longueur_flambement_y_m", "longueur_flambement_z_m",
                                                "longueur_deversement_m")}})

    # ------------------------------------------------------------ reference : l'evaluateur de l'etude
    reference = None
    nom_cat = {s["nom"]: s["indice"] for s in mo.CATALOGUE_ETUDE}
    if all(n in nom_cat for n in noms):
        from evaluation import Evaluateur
        with Evaluateur("verif") as ev:
            r = ev.evaluer(tuple(nom_cat[n] for n in noms))
        reference = {k: r[k] for k in mo.SORTIES}
        reference.update({"masse_kg": r["masse_kg"], "cout_kg": r["cout_kg"], "K": r["K"],
                          "K_ELS": r["K_ELS"], "ok": r["ok"], "els_1_mm": r["els_1_mm"]})

    sortie = {
        "meta": {"profil": tag, "profils": noms,
                 "libelle": (f"{noms[0]} sur les 10 familles" if len(set(noms)) == 1
                             else "sections différentes par famille : " + ", ".join(
                                 f"F{f} {n}" for f, n in zip(mo.FAMILLES, noms))),
                 "modele": str(mo.FICHIER_MODELE.name), "combinaison": COMBINAISON,
                 "nuance": mo.NUANCE, "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                 "reglages_stab": mo.REGLAGES_STAB, "limite_els_mm": mo.LIMITE_ELS_MM,
                 "familles": {str(k): v for k, v in mo.FAMILLES.items()},
                 "familles_stabilite": list(FAMILLES_STAB),
                 "params_cout": {k: getattr(mo.PARAMS_COUT, k) for k in mo.PARAMS_COUT.__dataclass_fields__}},
        "sections": sections,
        "elements": [{"element": e["element"], "type": e["type"], "famille": e["propriete"], "nom": e["nom"],
                      "noeuds": e["topologie"], "longueur_m": e["longueur_m"]} for e in elements],
        "efforts": {str(eid): E[0].tolist() for eid, E in eff.items()},
        "elu": {str(k): v for k, v in lignes_elu.items()},
        "stab": stab, "noeuds": noeuds_out, "charges": charges,
        "els": {"valeur_mm": ligne_els["valeur_mm"], "taux": ligne_els["taux"], "noeud": ligne_els["noeud"],
                "limite_mm": ligne_els["limite_mm"], "noeuds_critere": ligne_els["noeuds"],
                "direction": ligne_els["direction"]},
        "chaine": chaine, "reference_evaluateur": reference}
    sortie = _nettoyer(sortie)
    chemin = ICI / f"donnees_{tag}.json"
    chemin.write_text(json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")
    m.close()
    print(f"{chemin.name} : {len(elements)} elements, {len(stab)} cas de stabilite "
          f"({sum(1 for s in stab if s['erreur'])} refuses classe 4)")


if __name__ == "__main__":
    main()
