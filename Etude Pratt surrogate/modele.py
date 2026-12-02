# -*- coding: utf-8 -*-
"""
Donnees de l'etude « Pratt surrogate » : le modele GSA, le catalogue, les
familles et les reglages valides avec l'utilisateur le 27/10/2026.

Modele : GSA_model/Pratt_30_bar_truss.gwb, utilise TEL QUEL (rien n'est
modifie dans le fichier — l'evaluateur travaille sur la copie de travail de
`GsaModel`).

    q = 20 kN/m sur toute la membrure superieure (cas « Litt », combinaison
    « ELU » = A1, coefficient 1,0, pas de poids propre)
    ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
  ▐18═══11═══12═══13═══14═══15═══16═══17═══19▌   z = 6 m   (F1, instab_bar_1)
  ▐ ╲   │ ╲  │ ╲  │ ╲  │  ╱ │  ╱ │  ╱ │   ╱ ▌
  ▐  ╲  │  ╲ │  ╲ │  ╲ │ ╱  │ ╱  │ ╱  │  ╱  ▌
  ▐ 1═══2════3════4════5════6════7════8═══9 ▌   z = 0     (F2, instab_bar_2)
    0   6   12   18   24   30   36   42   48 m        noeud 5 = ELS_glob_1

  Encastrement total (6 ddl) aux noeuds 1, 18, 9, 19 ; modele plan (Y, XX, ZZ
  bloques partout = maintien hors plan a chaque noeud).
  Montants (BAR) : F3 x=6/42, F4 x=12/36, F5 x=18/30, F6 x=24.
  Diagonales (BAR) : F7 extremites, F8, F9, F10 centrales.

Reglages valides (point par point, 27/10/2026) :
  1. modele garde tel quel (appuis encastres aux 4 coins) ;
  2. Lfy = Lfz = Ldev = 6 m (distance entre noeuds) pour les deux membrures
     ET pour les montants. Les membrures sont donc verifiees ELEMENT PAR
     ELEMENT (un element = un panneau de 6 m = Lcr), comme la stabilite par
     barre « approfondie » de l'appli : chaque element, aux 5 positions, avec
     le diagramme de moment de CET element. Le critere de chaine instab_bar_X
     de l'appli n'est PAS utilise : il lit le moment de la chaine de 48 m
     seulement a 0 / 24 / 48 m (relecture du 27/10/2026 : -36 % a +266 %
     d'ecart sur 107 designs, non conservatif pour la membrure inferieure
     dans 11 cas) ;
  3. fleche au noeud 5 <= L/300 = 160 mm, suivant z, sous la seule
     combinaison du modele (C1, coefficient 1,0) ;
  4. sections de CLASSE 4 en compression pure retirees du catalogue (12 sur
     68 IPE) : l'appli les compte a 0 % a l'ELU (critere « combine » rejete,
     repli sur torsion/cisaillement nuls) — il reste 56 sections ;
  5. flambement EC3 §6.3.1 PAR BARRE des montants comprimes F3–F6 ajoute
     (les diagonales restent tendues sur tout l'espace : verifie) ;
  7. seuils = 1,0 partout (EC3 pur, pas de marge 0,9) ;
  + fonction cout du projet (commun/opti/cout.py) avec ses 12 parametres
    EGAUX A 1 : cout = masse x (1 + K) x (1 + K_ELS).
"""
from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
for p in (str(ROOT), str(ROOT / "appv2"), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)

from commun.opti.cout import ParametresCout  # noqa: E402

FICHIER_MODELE = ROOT / "GSA_model" / "Pratt_30_bar_truss.gwb"
CATALOGUE = ROOT / "catalogues" / "IPE.csv"
RESULTATS = ICI / "resultats"

COMBINAISON = "C1"                 # « ELU » = A1, seule combinaison du modele
NUANCE = "S235"
FY_PA = 235e6
RHO_KG_M3 = 7850.0

# ------------------------------------------------------------- familles
# famille i = section GSA i (1..10) ; longueurs totales relevees dans le
# modele et recontrolees par l'evaluateur a l'ouverture
FAMILLES = {
    1: "membrure sup.", 2: "membrure inf.",
    3: "montants x=6/42", 4: "montants x=12/36", 5: "montants x=18/30",
    6: "montant central",
    7: "diag. extremites", 8: "diag. 2", 9: "diag. 3", 10: "diag. centrales",
}
N_FAMILLES = len(FAMILLES)
_DIAG = 2 * 6.0 * math.sqrt(2.0)
LONGUEURS_M = {1: 48.0, 2: 48.0, 3: 12.0, 4: 12.0, 5: 12.0, 6: 6.0,
               7: _DIAG, 8: _DIAG, 9: _DIAG, 10: _DIAG}
FAMILLES_MONTANTS = (3, 4, 5, 6)   # flambement par barre (point 5)
FAMILLES_DIAGONALES = (7, 8, 9, 10)
# familles verifiees en stabilite EC3 §6.3 PAR ELEMENT : les deux membrures
# (flexion composee, flambement + deversement) et les montants comprimes
FAMILLES_STABILITE = (1, 2) + FAMILLES_MONTANTS

# ------------------------------------------------------------- criteres
LONGUEUR_FLAMBEMENT_M = 6.0        # Lfy = Lfz = Ldev (point 2)
REGLAGES_STAB = {"longueur_flambement_y_m": LONGUEUR_FLAMBEMENT_M,
                 "longueur_flambement_z_m": LONGUEUR_FLAMBEMENT_M,
                 "longueur_deversement_m": LONGUEUR_FLAMBEMENT_M}
LIMITE_ELS_MM = 48000.0 / 300.0    # L/300 = 160 mm (point 3)
REGLAGES_ELS = {"ELS_glob_1": {"direction": "z", "limite_mm": LIMITE_ELS_MM}}

# fonction cout du projet, 12 parametres egaux a 1
PARAMS_COUT = ParametresCout(a=1.0, b=1.0, coef_elu=1.0, exposant_elu=1.0,
                             coef_stab=1.0, exposant_stab=1.0,
                             a_els=1.0, b_els=1.0, coef_els=1.0, exposant_els=1.0,
                             coef_stab_glob=1.0, exposant_stab_glob=1.0)

# les 17 taux mesures (et appris par le surrogate), seuil 1 pour tous
SORTIES = ([f"elu_F{f}" for f in FAMILLES]
           + [f"stab_F{f}" for f in FAMILLES_STABILITE]
           + ["els_1"])


# ------------------------------------------------------------- catalogue
def _est_classe4_compression(profil_gsa: str) -> bool:
    """Classe EC3 §5.5 en compression PURE (N = -100 kN, S235) — la meme
    fonction que le critere ELU de l'appli (`criteres._classe_combine`). None
    (indeterminable) est traite comme une classe 4, comme dans l'appli."""
    from criteres import _classe_combine
    return _classe_combine({"fy_Pa": FY_PA, "profil": profil_gsa},
                           -100e3, 0.0, 0.0) in (4, None)


def charger_catalogue() -> list[dict]:
    """Les 56 sections IPE de l'etude, de la plus LEGERE (indice 0) a la plus
    LOURDE (indice 55) — tri (masse, nom), deterministe. Les 12 sections de
    classe 4 en compression pure sont exclues (point 4)."""
    with open(CATALOGUE, encoding="utf-8-sig") as f:
        lignes = list(csv.DictReader(f))
    for k, r in enumerate(lignes):
        r["rang_csv"] = k
    gardees = [r for r in lignes if not _est_classe4_compression(r["profil_gsa"])]
    if len(lignes) - len(gardees) != 12:
        raise RuntimeError(f"{len(lignes) - len(gardees)} sections classe 4 au lieu de 12")
    gardees.sort(key=lambda r: (float(r["masse_kg_m"]), r["nom"]))
    return [{"indice": i, "nom": r["nom"], "profil_gsa": r["profil_gsa"],
             "rang_csv": r["rang_csv"],
             "masse_kg_m": float(r["masse_kg_m"]), "aire_m2": float(r["aire_m2"]),
             "Iyy_m4": float(r["Iyy_m4"]), "Izz_m4": float(r["Izz_m4"])}
            for i, r in enumerate(gardees)]


CATALOGUE_ETUDE = charger_catalogue()
N_SECTIONS = len(CATALOGUE_ETUDE)          # 56
INDICE_ORIGINE = N_SECTIONS - 1            # la plus lourde : depart des descentes


def candidats(origine: int) -> list[int]:
    """Sections plus legeres (aire < aire d'origine), de la plus lourde a la
    plus legere — `_CtxGlobal.candidats` : tri STABLE par masse decroissante
    dans l'ordre du CSV, donc les egalites de masse (IPE240/IPEA270,
    IPE220/IPEA240) gardent l'ordre du fichier, comme dans l'appli."""
    aire0 = CATALOGUE_ETUDE[origine]["aire_m2"]
    return [s["indice"] for s in sorted(
        (s for s in CATALOGUE_ETUDE if s["aire_m2"] < aire0),
        key=lambda s: (-s["masse_kg_m"], s["rang_csv"]))]


def masse_kg(design) -> float:
    """Masse exacte d'un design (tuple de 10 indices catalogue, F1..F10)."""
    return sum(CATALOGUE_ETUDE[i]["masse_kg_m"] * LONGUEURS_M[f]
               for f, i in zip(FAMILLES, design))


def noms(design) -> list[str]:
    return [CATALOGUE_ETUDE[i]["nom"] for i in design]
