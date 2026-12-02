# -*- coding: utf-8 -*-
"""
Donnees de l'etude « Vierendeel surrogate » : la meme etude que « Etude Pratt
surrogate », sur une poutre VIERENDEEL tout encastree construite a partir du
Pratt (`creer_modele.py`, controlee par `verifier_modele.py`).

    q = 20 kN/m sur toute la membrure superieure (cas « Litt », combinaison
    « ELU » = A1, coefficient 1,0, pas de poids propre)
    ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
  ▐18═══11═══12═══13═══14═══15═══16═══17═══19▌   z = 6 m   (F1)
  ▐     ║    ║    ║    ║    ║    ║    ║     ▌
  ▐     ║    ║    ║    ║    ║    ║    ║     ▌
  ▐ 1═══2════3════4════5════6════7════8═══9 ▌   z = 0     (F2)
    0   6   12   18   24   30   36   42   48 m        noeud 5 = ELS_glob_1

  Encastrement total (6 ddl) aux noeuds 1, 18, 9, 19 ; modele plan (Y, XX, ZZ
  bloques partout). Tous les noeuds sont rigides (montants en BEAM).
  Montants : F3 x=6/42, F4 x=12/36, F5 x=18/30, F6 x=24. Pas de diagonale.

MEMES reglages que le Pratt (27/10/2026), point par point :
  - Lfy = Lfz = Ldev = 6 m pour les membrures ET les montants, stabilite EC3
    §6.3 PAR ELEMENT (flexion composee : les montants d'une Vierendeel sont
    flechis, la verification §6.3 avec diagramme de moment s'applique telle
    quelle) ;
  - fleche au noeud 5 <= L/300 = 160 mm suivant z, sous C1 ;
  - catalogue : les 56 IPE de l'etude Pratt (classes 4 en compression pure
    exclues), du plus leger au plus lourd ;
  - seuils = 1,0 partout ; cout.py avec ses 12 parametres egaux a 1.

CODE PARTAGE : l'evaluateur (`evaluation.py`), la descente, le genetique, le
surrogate et le script de comparaison sont CEUX DE L'ETUDE PRATT, inchanges.
Ils font `import modele as mo` : lances depuis ce dossier (cf. `etude.py`),
c'est CE module-ci qu'ils recoivent — la difference entre les deux etudes
tient entierement dans ce fichier.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
ETUDE_PRATT = ROOT / "Etude Pratt surrogate"
for p in (str(ROOT), str(ROOT / "appv2"), str(ROOT / "commun")):
    if p not in sys.path:
        sys.path.insert(0, p)
# APRES ce dossier : un module present ici (modele, paysage_2d) masque
# toujours son homonyme de l'etude Pratt
if str(ETUDE_PRATT) not in sys.path:
    sys.path.append(str(ETUDE_PRATT))

from commun.opti.cout import ParametresCout  # noqa: E402

FICHIER_MODELE = ROOT / "GSA_model" / "Vierendeel_48m_encastre.gwb"
CATALOGUE = ROOT / "catalogues" / "IPE.csv"
RESULTATS = ICI / "resultats"
NOM_MODELE = "Vierendeel_48m_encastre"

COMBINAISON = "C1"                 # « ELU » = A1, seule combinaison du modele
NUANCE = "S235"
FY_PA = 235e6
RHO_KG_M3 = 7850.0

# ------------------------------------------------------------- familles
# famille i = section GSA i (1..6) ; longueurs totales controlees par
# l'evaluateur a l'ouverture
FAMILLES = {
    1: "membrure sup.", 2: "membrure inf.",
    3: "montants x=6/42", 4: "montants x=12/36", 5: "montants x=18/30",
    6: "montant central",
}
N_FAMILLES = len(FAMILLES)
LONGUEURS_M = {1: 48.0, 2: 48.0, 3: 12.0, 4: 12.0, 5: 12.0, 6: 6.0}
FAMILLES_MONTANTS = (3, 4, 5, 6)
FAMILLES_DIAGONALES = ()
FAMILLES_STABILITE = (1, 2) + FAMILLES_MONTANTS

# ------------------------------------------------------------- criteres
LONGUEUR_FLAMBEMENT_M = 6.0
REGLAGES_STAB = {"longueur_flambement_y_m": LONGUEUR_FLAMBEMENT_M,
                 "longueur_flambement_z_m": LONGUEUR_FLAMBEMENT_M,
                 "longueur_deversement_m": LONGUEUR_FLAMBEMENT_M}
LIMITE_ELS_MM = 48000.0 / 300.0    # L/300 = 160 mm
REGLAGES_ELS = {"ELS_glob_1": {"direction": "z", "limite_mm": LIMITE_ELS_MM}}

PARAMS_COUT = ParametresCout(a=1.0, b=1.0, coef_elu=1.0, exposant_elu=1.0,
                             coef_stab=1.0, exposant_stab=1.0,
                             a_els=1.0, b_els=1.0, coef_els=1.0, exposant_els=1.0,
                             coef_stab_glob=1.0, exposant_stab_glob=1.0)

# les 13 taux mesures (et appris par le surrogate), seuil 1 pour tous
SORTIES = ([f"elu_F{f}" for f in FAMILLES]
           + [f"stab_F{f}" for f in FAMILLES_STABILITE]
           + ["els_1"])


# ------------------------------------------------------------- catalogue
def _est_classe4_compression(profil_gsa: str) -> bool:
    """Classe EC3 §5.5 en compression PURE — la meme regle que l'etude Pratt."""
    from criteres import _classe_combine
    return _classe_combine({"fy_Pa": FY_PA, "profil": profil_gsa},
                           -100e3, 0.0, 0.0) in (4, None)


def charger_catalogue() -> list[dict]:
    """Les 56 sections IPE de l'etude Pratt, de la plus LEGERE (0) a la plus
    LOURDE (55) — meme filtre, meme tri (masse, nom)."""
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
    """Sections plus legeres que `origine`, de la plus lourde a la plus
    legere — meme regle que l'etude Pratt (`_CtxGlobal.candidats`)."""
    aire0 = CATALOGUE_ETUDE[origine]["aire_m2"]
    return [s["indice"] for s in sorted(
        (s for s in CATALOGUE_ETUDE if s["aire_m2"] < aire0),
        key=lambda s: (-s["masse_kg_m"], s["rang_csv"]))]


def masse_kg(design) -> float:
    """Masse exacte d'un design (tuple de 6 indices catalogue, F1..F6)."""
    return sum(CATALOGUE_ETUDE[i]["masse_kg_m"] * LONGUEURS_M[f]
               for f, i in zip(FAMILLES, design))


def noms(design) -> list[str]:
    return [CATALOGUE_ETUDE[i]["nom"] for i in design]
