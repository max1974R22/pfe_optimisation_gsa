# -*- coding: utf-8 -*-
"""Interface web locale d'appv2 — dimensionneur GSA par GROUPES de barres.

Deuxieme version de l'interface (`app_old/`, la premiere, reste en place et
peut tourner en meme temps sur un autre port). Meme charte graphique
qu'`app_old/`, mais une AUTRE ORGANISATION DE PAGE et trois partis pris de
calcul differents.

DISPOSITION DE LA PAGE (01/09/2026) : entrees a gauche, sorties a droite.
  - le BANDEAU (en haut a droite) porte le chargement du modele : il n'est dans
    aucune des deux colonnes, parce que les deux en dependent ;
  - COLONNE GAUCHE, cinq onglets : Resume, Criteres (ELU / ELS / instabilite),
    Performances, Optimisation, Opt. globale. Les deux onglets d'optimisation
    n'y montrent qu'un RESUME (cartes de statistiques, bilan par famille, et
    pour la globale un graphique poids/essai) ;
  - COLONNE DROITE, deux onglets facon navigateur : Vue 3D (par defaut) et
    Detail optimisation — le tableau complet, une ligne par section essayee,
    exportable en CSV, et l'endroit ou l'on choisit la section a charger dans
    le modele.
Cote serveur, cette reorganisation n'a demande que deux champs de plus par
essai : `aire_m2` (colonne du tableau detaille) et, pour l'optimisation
globale, `poids_modele_kg` (l'ordonnee du graphique — poids du perimetre
optimise dans l'etat ou l'essai laisse le modele, cf. `_CtxGlobal.essayer`).

Les trois partis pris de calcul :

  1. GROUPES. On ne raisonne plus sur le modele entier d'un coup mais sur une
     FAMILLE de barres — celles qui partagent la meme propriete de section GSA.
     Le groupe se choisit AVANT les onglets ; tout ce qu'ils affichent porte sur
     lui seul (et l'extraction ne paie que ces barres).
  2. ELEMENTS SEULEMENT. Aucune lecture par MEMBRE GSA (`Member1dForce`) :
     l'element du maillage est la seule maille de raisonnement.
  3. QUATRE CRITERES COMPARABLES. Pour chaque barre, la combinaison
     dimensionnante est cherchee sur TOUTES les permutations de l'enveloppe ELU
     (aucune reduction max/min, cf. commun/gsa_bridge/permutations.py) et pour
     CHACUN des quatre criteres de `commun/criteres.py` — contrainte combinee,
     torsion, cisaillement, von Mises. Le serveur renvoie les quatre ; la page
     coche/decoche les trois derniers et recalcule le critere retenu SANS
     revenir au serveur (cf. `criteres.criteres_dimensionnants`).

STABILITE EC3 §6.3 : depuis le 01/09/2026 elle est calculee par
`commun/stabilite_ec3` (Python pur), plus par le classeur Predim. Meme
interface, meme dict d'entree, meme dict de sortie — la bascule tient dans
`_session_stabilite()` ci-dessous. Ce que ca change :
  - environ 2.10^4 fois plus rapide (0,60 s par barre contre ~30 us), donc plus
    aucune raison d'economiser les verifications ;
  - plus de verrou `EXCEL` sur les calculs, plus de classeur a ouvrir, plus
    d'erreur COM transitoire a encaisser ;
  - C1 et C2 (facteurs de moment du Mcr de deversement) ne sont plus SAISIS
    mais CALCULES barre par barre depuis le diagramme de moment (§3.5 de
    l'Annexe MCR) — ils ont donc disparu de l'encadre Instabilite, et k = kw = 1
    est impose (domaine de validite de ces formules) ;
  - la classe de section, que le classeur fournissait, est calculee elle aussi
    (`commun/stabilite_ec3/classe_section.py`).
Le classeur reste utilise pour UNE chose : le bouton « Ouvrir dans Excel »
d'une barre (`ouvrir_excel_barre`), qui sert a refaire le calcul a la main. Il
y est pre-rempli avec les C1/C2 QUE LE MODULE VIENT DE CALCULER, pour que les
deux donnent la meme chose.

L'onglet Optimisation reduit la section d'UN groupe : pour chaque section
catalogue plus legere de la meme categorie, elle est REELLEMENT ecrite dans
le modele GSA (`GsaModel.set_section_profile`) et l'analyse relancee — pas
une approximation sur les efforts de la section actuelle — puis les taux
ELU sont determines par la MEME methode que l'onglet Performances
(combinaison dimensionnante par critere retenu, cf. `_extraire_optim`), et les
criteres ELS du modele reevalues sur les deplacements frais. La stabilite EC3
(Excel) n'est verifiee que pour les candidats qui passent ELU et ELS, mais
alors pour TOUTES les barres du groupe (pas seulement la plus sollicitee en
ELU — la barre gouvernante en stabilite peut differer).

ELS PAR NOEUDS NOMMES. Le critere de service n'est plus une fleche de barre
comparee a L/denominateur : ce sont des DEPLACEMENTS DE NOEUDS que le modele
declare lui-meme en les NOMMANT (`ELS_glob_X`, `ELS_3pts_X`, `ELS_drift_X` —
cf. commun/els_noeuds.py). La page ne renseigne, par critere trouve, que la
direction comparee et la limite en mm. Consequence sur l'affichage : l'ELS
n'est plus une colonne du tableau par barre (il ne porte pas sur les barres)
mais un tableau a lui, qualifiant la structure entiere.

ARCHITECTURE DES THREADS : identique a `app_old/server.py` — serveur multi-thread
pour que la page ne soit jamais bloquee, mais UN SEUL thread travailleur pour
tous les appels GsaAPI (l'API .NET de GSA exige d'etre pilotee depuis un seul
thread).

API :
    GET  /api/etat                  modeles .gwb, criteres par defaut, criteres
                                    ELU comparables et leurs libelles
    GET  /api/progression           avancement des calculs longs, par canal
    GET  /api/resume?modele=<nom>   resume complet d'un modele — la page en
                                    deduit elle-meme les GROUPES (elements
                                    regroupes par propriete de section) — dont
                                    `criteres_els` : les criteres de service
                                    declares par les NOMS des noeuds
    GET  /api/vue-sections?modele=<nom>  geometrie 3D reelle (sections extrudees)
    POST /api/elu/start             {modele, sections?: [id], criteres?,
                                    nuance_modele?, elu?, els?, criteres_els?,
                                    coefs?} -> demarre
                                    le calcul EN FLUX du groupe (dont, EN PARALLELE,
                                    la stabilite EC3 de chaque barre — thread Excel
                                    separe, cf. _stabilite) et renvoie {job}
    GET  /api/elu/poll?job=<id>&depuis=<n>  nouvelles lignes depuis l'indice n,
                                    stabilites connues (`stab`), meta et etat
                                    (en_cours/fini/arrete/erreur), `stab_fini`
    POST /api/elu/stop              {job} -> arrete le job (coupe entre deux
                                    paquets de barres)
    POST /api/excel-barre           {modele, element, elu?, coefs?} -> ouvre
                                    le classeur Predim VISIBLE pre-rempli avec le
                                    torseur ELU de la barre sur SA combinaison
                                    dimensionnante ET avec les C1/C2 calcules
                                    pour elle (k = kw = 1), pour verification
                                    manuelle ; renvoie aussi `stabilite`, le
                                    resultat complet du module
    POST /api/excel-stab-globale    {modele, critere, elu?, reglages?} ->
                                    meme chose que /api/excel-barre, mais pour
                                    UN critere de stabilite globale (elements
                                    nommes instab_bar_X, cf. commun/
                                    stabilite_globale.py) plutot qu'une barre
    POST /api/optim/start           {modele, section: [id], criteres?, coefs?,
                                    elu?, els?, criteres_els?, avec_stabilite?,
                                    stabilite_approfondie?,
                                    autres_familles?: {section_id: {elu, stabilite}}}
                                    -> demarre l'optimisation du groupe (reanalyse
                                    GSA reelle par candidat, cf. _extraire_optim)
                                    et renvoie {job}
    GET  /api/optim/poll?job=<id>&depuis=<n>  nouveaux candidats depuis l'indice n,
                                    stabilites connues, meta, etat, `arret_auto`
                                    (arret automatique apres SEUIL_KO_CONSECUTIFS echecs)
    POST /api/optim/stop            {job} -> arrete le job (coupe entre deux candidats)
    POST /api/optim/charger-section {modele, section, elements?, profil_gsa} ->
                                    enregistre <modele>_opti.gwb avec cette section
                                    affectee au groupe et l'ouvre dans GSA
    POST /api/global/start          {modele, familles: [{section, coefs?}] DANS
                                    L'ORDRE, algo, profondeur?, criteres?, coefs?,
                                    elu?, els?, criteres_els?, avec_stabilite?,
                                    stabilite_approfondie?, elu_perimetre_complet?}
                                    -> demarre l'optimisation GLOBALE (plusieurs
                                    familles enchainees, cf. _optimiser_global)
    GET  /api/global/poll?job=<id>&depuis=<n>  nouveaux essais depuis l'indice n,
                                    bilan par famille, meta (etat initial/final,
                                    gain total) et etat
    POST /api/global/stop           {job} -> arrete (coupe entre deux essais)
    POST /api/global/charger        {modele, familles: [{section, elements, profil_gsa}]}
                                    -> enregistre <modele>_opti.gwb avec TOUTES les
                                    sections retenues et l'ouvre dans GSA
    POST /api/upload?nom=<f.gwb>    depose un .gwb dans GSA_model/

Usage :
    venv\\Scripts\\python.exe appv2\\server.py            # http://localhost:8767
    venv\\Scripts\\python.exe appv2\\server.py --port 9000 --no-browser
"""
from __future__ import annotations

import argparse
import json
import math
import os
import queue
import random
import sys
import threading
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "commun"))

from commun.gsa_bridge.bridge import GsaModel, ConfigurationAnalyseError
from commun.els_noeuds import (appliquer_reglages as appliquer_reglages_els,
                               criteres_du_modele as criteres_els_du_modele,
                               evaluer as evaluer_els, reglages_config,
                               taux_max as taux_els_max)
from commun.stabilite_globale import (
    appliquer_reglages as appliquer_reglages_stab_globale,
    criteres_du_modele as criteres_stab_globale_du_modele,
    diagramme as diagramme_stab_globale,
    exploitable as exploitable_stab_globale,
    interpoler as interpoler_stab_globale,
    StabiliteGlobaleError)
from dimensionnant import contraintes_c1_c2
from commun.gsa_bridge.permutations import (contraintes_derivees_par_permutation,
                                            deplacements_par_permutation,
                                            efforts_par_permutation,
                                            libelles_permutations, positions_pct)
from commun.excel_bridge.predim import ouvrir_predim
from commun.opti.cout import ParametresCout, cout_configuration
from criteres import CRITERES, CRITERE_BASE, LIBELLES, criteres_dimensionnants, taux_par_permutation
from dimensionner import DimensionnementError, lire_config, portee, trouver_combinaisons
from ec3 import sections_acier
from commun.catalogues import charger_catalogue
from commun.stabilite_ec3.section_catalogue import (
    NUANCE_DEFAUT,
    famille_catalogue as _famille_catalogue,
    nom_catalogue_par_dimensions as _nom_catalogue_par_dimensions,
    profil_predim as _profil_predim)

STATIC = Path(__file__).resolve().parent / "static"
MODEL_DIR = ROOT / "GSA_model"
WIKI_DIR = ROOT / "Wiki"

MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
        ".png": "image/png"}

# positions le long de chaque barre : 0/25/50/75/100 % — meme decoupage que le
# classeur Predim et que l'onglet Performances v2 d'`app_old/`
POSITIONS = 5

# barres extraites par PAQUET : le cout dominant est l'interop .NET, et un
# selecteur GSA portant 20 barres coute a peine plus qu'une seule (cf.
# tests/scripts/canopee_elu_permutations.py). Le stop est verifie entre deux
# paquets, ce qui reste assez fin pour rester reactif.
PAQUET = 20

# types d'elements 1D porteurs (les autres n'ont pas de torseur exploitable)
TYPES_1D = ("BAR", "BEAM", "TIE", "STRUT")

# onglet Optimisation : au-dela de ce nombre de candidats consecutifs qui ne
# verifient pas ELU/ELS (en descendant vers des sections de plus en plus
# legeres), on arrete d'en tester d'autres — au-dela, il est tres improbable
# qu'une section encore plus legere passe (cf. _extraire_optim)
SEUIL_KO_CONSECUTIFS = 10

# criteres ELU compares sur les candidats d'une optimisation (par groupe comme
# globale) : les trois qui se calculent depuis le seul torseur. Le von Mises est
# exclu — il se lit dans les contraintes derivees de GSA, non extraites la par
# economie (cf. `contraintes_derivees_par_permutation`).
CRITERES_OPTIM = ("combine", "torsion", "cisaillement")

# parametres de la fonction cout (`commun/opti/cout.py`), PARTAGES par les deux
# onglets : l'algorithme genetique de l'Opt. globale (son critere de selection)
# et le graphique de l'onglet Optimisation (son ordonnee). Les mêmes valeurs des
# deux cotes, pour que « le cout » designe la meme grandeur dans toute l'appli.
PARAMS_COUT = ParametresCout()

# masse equivalente d'une section dont la designation catalogue est inconnue
# (profil 'STD ...' saisi a la main) : aire GSA x densite acier
DENSITE_ACIER_KG_M3 = 7850.0

# nuances acceptees par l'entree "nuance_acier" du classeur Predim — meme
# constante que `app_old/server.py`.
NUANCES_PREDIM = {"S235", "S275", "S355", "S420", "S460"}

# longueurs de flambement / deversement editables depuis la page ; cle de
# requete -> cle io_map. Elles sont OPTIONNELLES (defaut = portee de la barre,
# formule '=Lo' du classeur, meme defaut cote module Python) ; le bouton
# « longueur = longueur de l'element » les ecrase PAR BARRE avec sa propre
# longueur (cf. _entrees_classeur), independamment de ces valeurs uniformes.
#
# C1, C2, k et kw N'Y SONT PLUS depuis la bascule vers `commun/stabilite_ec3` :
# C1/C2 sont calcules barre par barre (§3.5 de l'Annexe MCR) et k = kw = 1 est
# impose, parce que ces formules ne valent que dans ce cas (« Les valeurs de C1
# et C2 ont ete determinees pour kz = 1 et kw = 1 »). Rien n'est perdu : k*L et
# la longueur de deversement jouent le meme role dans Mcr, et `Ldev` reste
# libre. Les cles io_map correspondantes existent toujours et sont remplies par
# `ouvrir_excel_barre`, avec les valeurs CALCULEES.
COEFS_STABILITE = {
    "Lfy": "longueur_flambement_y_m", "Lfz": "longueur_flambement_z_m",
    "Ldev": "longueur_deversement_m",
}
REPARTITIONS_STABILITE = {"uniforme", "concentree", "noeuds_deplacables"}


def _session_stabilite():
    """LE POINT DE BASCULE du moteur de stabilite EC3 §6.3.

    Renvoie une session au contrat `open()` / `verifier(entree)` / `close()`,
    utilisable en context manager. Deux implementations existent, avec la MEME
    interface et le MEME dict de sortie :

      commun.stabilite_ec3.session.SessionStabilitePython   (actuelle)
      commun.excel_bridge.stabilite.SessionStabilite        (le classeur)

    Revenir au classeur = changer la ligne ci-dessous. L'egalite des deux a ete
    mesuree a 0,0000 % a coefficients egaux sur 63 barres et 3 modeles
    (`tests/scripts/comparaison_stabilite_excel_python.py`) ; le classeur reste
    l'oracle de ce test, il n'est donc pas du code mort.
    """
    from commun.stabilite_ec3.session import SessionStabilitePython
    return SessionStabilitePython()


# ------------------------------------------------------------------ thread GSA
class TravailGsa(threading.Thread):
    """Thread unique par lequel passent TOUS les appels GsaAPI (cf. en-tete)."""

    def __init__(self):
        super().__init__(daemon=True, name="gsa")
        self.file = queue.Queue()
        self.start()

    def run(self):
        while True:
            fonc, args, retour = self.file.get()
            try:
                retour.put(("ok", fonc(*args)))
            except BaseException as e:                          # noqa: BLE001
                retour.put(("erreur", e))

    def executer(self, fonc, *args):
        retour = queue.Queue(1)
        self.file.put((fonc, args, retour))
        statut, valeur = retour.get()
        if statut == "erreur":
            raise valeur
        return valeur

    def soumettre(self, fonc, *args):
        """Soumet du travail SANS attendre le resultat (tache longue pilotee par
        un etat partage). Le callable DOIT gerer ses propres exceptions."""
        self.file.put((fonc, args, queue.Queue(1)))


GSA = TravailGsa()
# Une seule ouverture de classeur Predim a la fois. Depuis la bascule de la
# stabilite vers `commun/stabilite_ec3`, ce verrou ne protege plus QUE le
# bouton « Ouvrir dans Excel » d'une barre (`ouvrir_excel_barre`) : les calculs
# de stabilite, eux, n'ouvrent plus rien.
EXCEL = threading.Lock()


# ------------------------------------------------------------ suivi d'avancement
PROGRES: dict[str, dict] = {}
_PROGRES_LOCK = threading.Lock()


def progres(canal: str, etape: str, fait: int | None = None,
            total: int | None = None) -> None:
    with _PROGRES_LOCK:
        PROGRES[canal] = {"etape": etape, "fait": fait, "total": total}


def etat_progression() -> dict:
    with _PROGRES_LOCK:
        return {k: dict(v) for k, v in PROGRES.items()}


# ------------------------------------------------------------------ metier
def liste_modeles() -> list[str]:
    return sorted(p.name for p in MODEL_DIR.glob("*.gwb"))


def liste_wiki() -> list[dict]:
    """Un onglet par fichier `Wiki/*.md`, trie par nom de fichier. Le titre de
    l'onglet est la premiere ligne '# ...' du fichier (marqdown), a defaut le
    nom de fichier. Contenu renvoye BRUT (markdown) : c'est app.js qui le
    transforme en HTML, apres avoir echappe tout le texte (cf. rendreMarkdown),
    donc un contenu malveillant dans un .md ne peut pas s'executer."""
    if not WIKI_DIR.is_dir():
        return []
    pages = []
    for chemin in sorted(WIKI_DIR.glob("*.md")):
        markdown = chemin.read_text(encoding="utf-8")
        titre = chemin.stem
        for ligne in markdown.splitlines():
            ligne = ligne.strip()
            if ligne.startswith("#"):
                titre = ligne.lstrip("#").strip() or titre
                break
            if ligne:
                break
        pages.append({"nom": chemin.stem, "titre": titre, "markdown": markdown})
    return pages


def resume_modele(nom: str) -> dict:
    """Tables resumees d'un modele, pour le controle visuel et le regroupement.

    L'analyse est TOUJOURS relancee ici : le fichier source peut porter des
    resultats perimes, et chaque calcul ulterieur travaille sur sa propre copie
    fraiche (cf. GsaModel.__init__). Un echec d'analyse ne bloque pas le resume
    (signale via `analysable`/`probleme`) : on doit pouvoir inspecter un modele
    non solvable.

    La page deduit les GROUPES de ce resume (elements regroupes par
    `propriete`), sans route dediee : tout y est deja.
    """
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modele introuvable : {chemin.name}")
    cfg = lire_config()
    progres("resume", "copie et ouverture du modèle (GsaAPI)…")
    with GsaModel(chemin) as m:
        try:
            m.check_analysis_setup()
            analysable, probleme = True, None
            progres("resume", "analyse GSA du modèle…")
            timings = m.analyse()
            if not all(t["ok"] for t in timings):
                analysable, probleme = False, "Analyse GSA en échec sur le modèle actuel."
        except ConfigurationAnalyseError as e:
            analysable, probleme = False, str(e)
        progres("resume", "lecture des tables du modèle…")
        try:
            refs = trouver_combinaisons(m, cfg["combinaisons"])
        except DimensionnementError:
            refs = None
        try:
            L = portee(m)
        except DimensionnementError:
            L = None
        progres("resume", "terminé")
        elements, sections, materiaux = m.elements(), m.sections(), m.materials()
        return {
            "modele": chemin.name,
            "analysable": analysable,
            "probleme": probleme,
            "combinaisons_trouvees": refs,
            "portee_m": L,
            # poids total Sigma L.A.rho (elements reels, densite reelle par
            # materiau de section, cf. _poids_total_kg) — affiche en tete du
            # panneau 3D, calcul pur (aucun appel GSA supplementaire)
            "poids_total_kg": _poids_total_kg(elements, sections, materiaux),
            # criteres de service declares par les NOMS des noeuds du modele
            # (cf. commun/els_noeuds.py) : la page en fait un encadre ou seules
            # la direction et la limite en mm restent a renseigner
            "criteres_els": _criteres_els(m),
            # criteres de stabilite EC3 GLOBAUX declares par les NOMS des
            # elements du modele (cf. commun/stabilite_globale.py) : une barre
            # physique maillee en plusieurs elements alignes ("instab_bar_X")
            # — la page en fait un encadre ou seules les longueurs de
            # flambement/deversement restent a renseigner (prefilies avec la
            # longueur totale de la chaine)
            "criteres_stabilite_globale": _stab_globale_du_modele(m),
            "noeuds": m.nodes(),
            "elements": elements,
            "sections": sections,
            "materiaux": materiaux,
            "cas_de_charge": m.load_cases(),
            "charges_poutre": m.beam_loads(),
            "charges_nodales": m.node_loads(),
            "charges_gravite": m.gravity_loads(),
            "listes": m.lists(),
            "taches": m.analysis_tasks(),
            "combinaisons": m.combination_cases(),
        }


def vue_sections_modele(nom: str) -> dict:
    """Geometrie 3D reelle du modele (sections extrudees, via GsaAPI Model.Draw)
    pour la vue « sections » du panneau 3D. Aucune analyse requise."""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modele introuvable : {chemin.name}")
    with GsaModel(chemin) as m:
        return m.rendu_geometrie()


def _ref_combinaison(m, valeur, cle: str) -> str:
    """Valide une combinaison choisie par l'utilisateur (id ou 'C<n>') contre le
    modele et la renvoie normalisee ('C<n>')."""
    v = str(valeur or "").strip().upper()
    if not v:
        raise DimensionnementError(f"Aucune combinaison {cle} choisie.")
    if not v.startswith("C"):
        v = "C" + v
    try:
        num = int(v[1:])
    except ValueError:
        raise DimensionnementError(f"Combinaison {cle} invalide : {valeur!r}.")
    if num not in {c["combinaison"] for c in m.combination_cases()}:
        raise DimensionnementError(f"Combinaison {cle} {v} absente du modèle.")
    return v


def refs_elu_els(m, elu: str = "", els: str = "") -> dict:
    """{'ELU': 'C47', 'ELS': 'C48'|None}.

    Difference volontaire avec `app_old/server.py::resoudre_refs`, qui exige les
    deux : ici l'ELU seul suffit a remplir le tableau (les quatre criteres sont
    des criteres ELU), l'ELS etant un bilan separe. Des modeles reels n'ont
    aucune combinaison ELS (la Canopee, par exemple) — refuser le calcul entier
    pour ce seul bilan n'aurait pas de sens.

    UNE SEULE combinaison ELS : tous les criteres nodaux du modele
    (ELS_glob_X, ELS_3pts_X, ELS_drift_X) sont verifies sous celle-ci.

    Une combinaison explicitement choisie est validee contre le modele ; sinon
    elle est detectee par NOM (config/dimensionnement.json).
    """
    voulues = lire_config()["combinaisons"]
    nommees = {}
    try:
        nommees = trouver_combinaisons(m, voulues)
    except DimensionnementError:
        pass
    ref_elu = _ref_combinaison(m, elu, "ELU") if elu else nommees.get("ELU")
    if not ref_elu:
        raise DimensionnementError(
            f"Aucune combinaison nommée {voulues.get('ELU', 'ELU')!r} dans ce "
            "modèle : choisir la combinaison ELU dans l'encadré Combinaisons.")
    ref_els = _ref_combinaison(m, els, "ELS") if els else nommees.get("ELS")
    return {"ELU": ref_elu, "ELS": ref_els}


def _criteres_els(m, reglages: dict | None = None) -> list[dict]:
    """Criteres de service du modele (noeuds nommes ELS_glob_X / ELS_3pts_X /
    ELS_drift_X), regles par la page (`reglages`) ou, a defaut, par
    config/dimensionnement.json.

    Les reglages de la page l'emportent sur ceux du fichier : l'encadre ELS
    est le pilote normal de ces limites, la configuration ne servant que de
    valeurs de depart (et aux entrees sans interface, cf.
    `commun/dimensionner.py`)."""
    par_config, defauts = reglages_config(lire_config())
    criteres = appliquer_reglages_els(criteres_els_du_modele(m), par_config, defauts)
    if reglages:
        criteres = appliquer_reglages_els(criteres, reglages)
    return criteres


def _stab_globale_du_modele(m, reglages: dict | None = None) -> list[dict]:
    """Criteres de stabilite EC3 GLOBAUX du modele (elements 1D nommes
    `instab_bar_X` : plusieurs elements alignes qui forment un seul membre
    physique, cf. `commun/stabilite_globale.py`), regles par la page.

    Meme principe que `_criteres_els` mais sans configuration de repli : les
    longueurs de flambement/deversement n'ont pas de valeur par defaut
    « projet », seulement le repli au niveau du moteur (longueur totale de la
    chaine, cf. `commun/stabilite_ec3/session.py`)."""
    criteres = criteres_stab_globale_du_modele(m)
    if reglages:
        criteres = appliquer_reglages_stab_globale(criteres, reglages)
    return criteres


def _verifier_critere_stab_globale(critere: dict, resultat, sections: dict,
                                   nuance: str, coefficient_defaut: float = 1.0,
                                   exhaustif: bool = False) -> dict:
    """Verifie UN critere de stabilite globale sous UNE combinaison ELU.

    `coefficient_defaut` : seuil OK/KO a utiliser si le critere n'a pas le
    sien (`critere["coefficient"]`, saisi dans l'encadre — cf.
    `commun/stabilite_globale.py::appliquer_reglages`) — meme convention que
    les longueurs de flambement/deversement, mais pour le taux. Toujours
    renvoye sous `coefficient_effectif`, pour que l'appelant n'ait pas a
    refaire le repli lui-meme.

    `exhaustif` : FAUX (defaut) — UNE seule case verifiee, celle qui gouverne
    le critere ELU « combine » (max(|C1|,|C2|)/fy, cf. `dimensionnant.
    contraintes_c1_c2`) ; rapide, mais approximatif — rien ne garantit que le
    point le plus sollicite en contrainte elastique combinee soit aussi celui
    qui gouverne le flambement/deversement (les facteurs de reduction §6.3
    dependent aussi de la FORME du diagramme de moment — Cm/kyy — et du
    rapport N/M, pas seulement de leur amplitude au point verifie). VRAI —
    TOUTES les cases (permutation, position) de la chaine sont verifiees et
    la PIRE (taux_stabilite maximal) est retenue : exhaustif, plus couteux
    (une verification EC3 par case au lieu d'une seule), meme principe que
    `_CtxGlobal._cases_stabilite` pour les barres.

    Meme demarche que `_torseur_dimensionnant`/`_entrees_classeur` pour une
    barre isolee, generalisee a la CHAINE entiere (cf.
    `commun/stabilite_globale.py::diagramme`, qui la ramene a un tableau
    (permutation, position, 6) identique en forme a celui d'une seule barre) :
    le torseur N/My/Mz de chaque case verifiee vient du tableau ; le diagramme
    de moment (My/Mz a 0/50/100 % de la longueur TOTALE de la chaine, PAS de
    l'element qui porte la case) est echantillonne dans la MEME permutation
    par interpolation lineaire sur l'abscisse globale (`interpoler`) — c'est
    lui qui alimente C1/C2 de l'Annexe MCR pour le deversement ; il ne depend
    que de la permutation (pas de la position dans la chaine), et n'est donc
    calcule qu'UNE FOIS par permutation meme en mode exhaustif.

    Renvoie le dict de metadonnees du critere (nom, longueur totale, longueurs
    de flambement/deversement effectives) fusionne avec le resultat de
    `session.verifier` (taux_stabilite, cas, C1/C2...) de la case retenue, ou
    un champ `erreur` explicatif si le critere n'est pas exploitable (chaine
    mal formee, section non acier, aucun resultat)."""
    ligne = {
        "nom": critere["nom"], "actif": critere.get("actif", True),
        "probleme": critere.get("probleme"),
        "elements": critere.get("elements", []),
        "longueur_totale_m": critere.get("longueur_totale_m"),
        "longueur_flambement_y_m": critere.get("longueur_flambement_y_m"),
        "longueur_flambement_z_m": critere.get("longueur_flambement_z_m"),
        "longueur_deversement_m": critere.get("longueur_deversement_m"),
        "erreur": None, "taux_stabilite": None,
    }
    if not exploitable_stab_globale(critere):
        if not ligne["probleme"] and not ligne["actif"]:
            ligne["probleme"] = "critère désactivé"
        return ligne
    sect = sections.get(critere["section"])
    if sect is None:
        ligne["erreur"] = "section non acier ou introuvable"
        return ligne
    aire, wpl_y, wpl_z = sect.get("aire_m2"), sect.get("Zpy_m3"), sect.get("Zpz_m3")
    fy_Pa = sect.get("fy_Pa")
    if not (aire and wpl_y and wpl_z and fy_Pa):
        ligne["erreur"] = "caractéristiques de section incomplètes"
        return ligne
    try:
        efforts, abscisses_m = diagramme_stab_globale(resultat, critere, POSITIONS)
    except StabiliteGlobaleError as ex:
        ligne["erreur"] = str(ex)
        return ligne

    longueur_totale = critere["longueur_totale_m"]
    nperm, npos_tot = efforts.shape[0], efforts.shape[1]
    if exhaustif:
        cases = [(p, i) for p in range(nperm) for i in range(npos_tot)]
    else:
        c1, c2 = contraintes_c1_c2(efforts, aire, wpl_y, wpl_z)
        amplitude = np.maximum(c1, -c2)
        plat = int(np.argmax(amplitude))
        cases = [divmod(plat, npos_tot)]

    try:
        famille, nom_profil, _ = _profil_predim(sect.get("profil", ""))
    except DimensionnementError as ex:
        ligne["erreur"] = str(ex)
        return ligne

    # `is not None`, PAS une verite Python : une longueur EXPLICITEMENT
    # saisie a 0 doit atteindre `session.py` telle quelle (cf. son en-tete,
    # bug du 08/09/2026), pas etre ecartee comme une valeur absente (0.0 est
    # fausse en Python — meme piege que le `or portee` corrige la-bas).
    coefs = {}
    if critere.get("longueur_flambement_y_m") is not None:
        coefs["longueur_flambement_y_m"] = critere["longueur_flambement_y_m"]
    if critere.get("longueur_flambement_z_m") is not None:
        coefs["longueur_flambement_z_m"] = critere["longueur_flambement_z_m"]
    if critere.get("longueur_deversement_m") is not None:
        coefs["longueur_deversement_m"] = critere["longueur_deversement_m"]

    # diagramme de moment (0/50/100 % de la chaine) : ne depend que de la
    # permutation, mis en cache pour ne pas le recalculer a chaque position
    # verifiee de la meme permutation (mode exhaustif)
    diagrammes_perm: dict[int, tuple[list[float], list[float]]] = {}

    def _diagramme(perm: int) -> tuple[list[float], list[float]]:
        if perm not in diagrammes_perm:
            diagrammes_perm[perm] = (
                [interpoler_stab_globale(efforts[perm, :, _I_MYY], abscisses_m, x) / 1e3
                 for x in (0.0, longueur_totale / 2.0, longueur_totale)],
                [interpoler_stab_globale(efforts[perm, :, _I_MZZ], abscisses_m, x) / 1e3
                 for x in (0.0, longueur_totale / 2.0, longueur_totale)])
        return diagrammes_perm[perm]

    pire, erreurs = None, []
    with _session_stabilite() as session:
        for perm, pos in cases:
            my_dmf, mz_dmf = _diagramme(perm)
            N, Vy, Vz, Mxx, My, Mz = _composantes_torseur(efforts, perm, pos)
            torseur = {"N": {"max": N, "min": N, "enveloppe": N},
                      "Vz": {"max": Vz, "min": Vz, "enveloppe": Vz},
                      "Vy": {"max": Vy, "min": Vy, "enveloppe": Vy},
                      "My": {"max": My, "min": My, "enveloppe": My},
                      "Mz": {"max": Mz, "min": Mz, "enveloppe": Mz}}
            bt = {"element": critere["nom"], "profil_gsa": sect.get("profil", ""),
                  "longueur_m": longueur_totale, "torseur": torseur,
                  "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf}
            entree_dict, _ = _entrees_classeur(bt, nuance, coefs, False,
                                               profil_force=(famille, nom_profil))
            r = session.verifier({"element": critere["nom"], **entree_dict})
            if r.get("erreur") or r.get("taux_stabilite") is None:
                erreurs.append(r.get("erreur") or "taux illisible")
                continue
            if pire is None or r["taux_stabilite"] > pire["taux_stabilite"]:
                # decode la position-chaine gouvernante vers l'element
                # PHYSIQUE et l'abscisse globale ou elle a ete lue
                idx_element, _idx_local = divmod(pos, POSITIONS)
                pire = {
                    **r, "perm": perm + 1,
                    "element_gouvernant": critere["chaine"][idx_element]["element"],
                    "abscisse_gouvernante_m": round(float(abscisses_m[pos]), 3),
                    "torseur_kN": {"N_kN": N, "Vy_kN": Vy, "Vz_kN": Vz,
                                  "Mxx_kNm": Mxx, "My_kNm": My, "Mz_kNm": Mz},
                    "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                }
    if pire is None:
        ligne["erreur"] = erreurs[0] if erreurs else \
            "aucun taux de stabilité lisible sur cette chaîne"
        return ligne
    ligne.update(pire)
    ligne.update({
        "longueur_flambement_y_m_effective": coefs.get(
            "longueur_flambement_y_m", longueur_totale),
        "longueur_flambement_z_m_effective": coefs.get(
            "longueur_flambement_z_m", longueur_totale),
        "longueur_deversement_m_effective": coefs.get(
            "longueur_deversement_m", longueur_totale),
        # seuil OK/KO EFFECTIVEMENT applique (le sien, sinon le partage) —
        # cf. docstring
        "coefficient_effectif": critere.get("coefficient") or coefficient_defaut,
        "profil_gsa": sect.get("profil", ""),
        "profil_famille": famille, "profil_nom": nom_profil,
        "nuance": nuance,
    })
    return ligne


def stabilite_globale_verifier(params: dict) -> dict:
    """Verifie tous les criteres de stabilite globaux (elements nommes
    `instab_bar_X`) du modele, sous la combinaison ELU choisie (ou detectee
    par nom, cf. `refs_elu_els`). Calcul SYNCHRONE (un critere = une
    extraction GSA + un appel `commun/stabilite_ec3` PAR CASE, cf. ci-dessous),
    contrairement aux jobs ELU/Optimisation — pas de file d'attente necessaire.

    EXHAUSTIF (`exhaustif=True`, cf. `_verifier_critere_stab_globale`) : bouton
    manuel, un seul appel — le cout de verifier toutes les cases (permutation,
    position) au lieu d'une seule est negligeable ici, et c'est la seule facon
    de garantir que le taux affiche est bien le MAXIMUM reel sur toute la
    chaine (le point le plus sollicite en contrainte elastique combinee n'est
    pas forcement celui qui gouverne le flambement/deversement, cf. son
    docstring)."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    with GsaModel(chemin) as m:
        m.check_analysis_setup()
        refs = refs_elu_els(m, params.get("elu") or "", params.get("els") or "")
        m.analyse()
        criteres = _stab_globale_du_modele(m, params.get("reglages") or {})
        cfg = lire_config()
        crit = params.get("criteres") or {}
        fy_Pa = float(crit["fy_Pa"]) if crit.get("fy_Pa") else \
            cfg["critere_contrainte"]["fy_Pa"]
        coefficient_stabilite = float(crit["coefficient_stabilite"]) \
            if crit.get("coefficient_stabilite") else cfg["critere_stabilite"]["coefficient"]
        fy_force = None if params.get("nuance_modele") else fy_Pa
        sections = sections_acier(m, fy_Pa=fy_force, source_av="gsa")
        nuance = _nuance_acier(m.materials())
        resultat = m._result(refs["ELU"])
        lignes = [_verifier_critere_stab_globale(c, resultat, sections, nuance,
                                                 coefficient_stabilite, exhaustif=True)
                 for c in criteres]
    return {"combinaison": refs["ELU"], "criteres": lignes}


def _stab_globale_pour_excel(chemin: Path, nom_critere: str, params: dict) -> dict:
    """Partie GSA de `ouvrir_excel_stab_globale` — a executer sur le thread
    GSA (cf. son appelant). Recalcule LE critere demande exactement comme
    `stabilite_globale_verifier`, mais un seul (pas besoin d'evaluer tous les
    autres pour ouvrir Excel sur celui-ci)."""
    with GsaModel(chemin) as m:
        m.check_analysis_setup()
        refs = refs_elu_els(m, params.get("elu") or "", params.get("els") or "")
        m.analyse()
        criteres = _stab_globale_du_modele(m, params.get("reglages") or {})
        critere = next((c for c in criteres if c["nom"] == nom_critere), None)
        if critere is None:
            raise DimensionnementError(
                f"Critère de stabilité globale {nom_critere!r} introuvable "
                "dans ce modèle.")
        cfg = lire_config()
        crit = params.get("criteres") or {}
        fy_Pa = float(crit["fy_Pa"]) if crit.get("fy_Pa") else \
            cfg["critere_contrainte"]["fy_Pa"]
        coefficient_stabilite = float(crit["coefficient_stabilite"]) \
            if crit.get("coefficient_stabilite") else cfg["critere_stabilite"]["coefficient"]
        fy_force = None if params.get("nuance_modele") else fy_Pa
        sections = sections_acier(m, fy_Pa=fy_force, source_av="gsa")
        nuance = _nuance_acier(m.materials())
        resultat = m._result(refs["ELU"])
        return _verifier_critere_stab_globale(critere, resultat, sections, nuance,
                                              coefficient_stabilite, exhaustif=True)


def ouvrir_excel_stab_globale(params: dict) -> dict:
    """Ouvre le classeur Predim VISIBLE pour UN critere de stabilite globale
    (elements nommes instab_bar_X, onglet Critères) — meme principe que
    `ouvrir_excel_barre` (bouton a cote du critere plutot que d'une barre) :
    recalcule le critere a la volee (`_stab_globale_pour_excel`, sur le
    thread GSA), puis ouvre Excel avec le torseur, le diagramme de moment et
    les coefficients C1/C2/k/kw QUE LE MODULE VIENT DE CALCULER (memes
    hypotheses, cf. la docstring de `ouvrir_excel_barre` — le meme
    raisonnement s'applique ici : sans ce report, le classeur retomberait sur
    ses valeurs d'abaque par defaut et afficherait un taux different)."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    nom_critere = str(params.get("critere") or "").strip()
    if not nom_critere:
        raise DimensionnementError("Aucun critère de stabilité globale choisi.")

    r = GSA.executer(_stab_globale_pour_excel, chemin, nom_critere, params)
    if r.get("probleme"):
        raise DimensionnementError(f"{nom_critere} : {r['probleme']}")
    if r.get("erreur"):
        raise DimensionnementError(f"{nom_critere} : {r['erreur']}")

    coefs = {cle: r[cle] for cle in
            ("longueur_flambement_y_m", "longueur_flambement_z_m",
             "longueur_deversement_m") if r.get(cle) is not None}
    etiquette = f"stabilite_globale_{Path(nom).stem}_{nom_critere}".replace(" ", "_")
    resultat = _ouvrir_excel_connu(
        profil_gsa=r["profil_gsa"], element=r["element_gouvernant"],
        longueur_m=r["longueur_totale_m"], combinaison=None,
        torseur=r["torseur_kN"],
        C1=r.get("C1"), C2=r.get("C2"), k=r.get("k"), kw=r.get("kw"),
        nuance=r["nuance"], coefs=coefs, longueur_par_element=False,
        etiquette=etiquette,
        my_debut_milieu_fin=r.get("my_debut_milieu_fin"),
        mz_debut_milieu_fin=r.get("mz_debut_milieu_fin"))
    resultat["critere"] = nom_critere
    resultat["taux_stabilite"] = r.get("taux_stabilite")
    return resultat


def _paquets(elements: list[dict], taille: int = PAQUET):
    for i in range(0, len(elements), taille):
        yield elements[i:i + taille]


def _libelles_els(m, ref: str | None, temoin: int, POSITIONS: int) -> list[str] | None:
    """Etiquettes des permutations de la combinaison ELS ('C48p03'...), pour
    nommer la sous-combinaison qui gouverne chaque critere de service.

    Meme mecanique que l'etiquetage ELU (cf. `_extraire`) : mesure sur UNE
    barre temoin, valable pour tout le modele — l'expansion d'une enveloppe ne
    depend que de sa definition. Les tableaux nodaux suivent le MEME ordre de
    permutations que les tableaux 1D de la meme combinaison (cf.
    `deplacements_noeuds_par_permutation`), donc ces etiquettes valent aussi
    pour eux.

    None si la combinaison n'est pas choisie ou n'a pas de resultat exploitable
    sur la barre temoin : les criteres restent calcules, seule leur
    sous-combinaison gouvernante retombe sur 'perm001'."""
    if not ref:
        return None
    dep0 = deplacements_par_permutation(m._result(ref), str(temoin), POSITIONS).get(temoin)
    if dep0 is None:
        return None
    return libelles_permutations(m, int(ref[1:]), temoin, dep0.shape[0],
                                 POSITIONS)["libelles"]


def _bilan_els(m, ref: str | None, criteres: list[dict],
               libelles: list[str] | None, coefficient: float = 1.0) -> dict:
    """Bilan ELS de l'etat COURANT du modele : une ligne par critere declare,
    plus le taux retenu (le max) et le critere qui le gouverne.

    GLOBAL par nature — un critere porte sur des noeuds nommes, pas sur les
    barres d'un groupe : il qualifie la structure entiere, quel que soit le
    groupe etudie dans l'onglet Performances.

    `coefficient` : seuil de verdict ELS (cf. commun/els_noeuds.py::evaluer),
    meme principe que le coefficient ELU — 1.0 par defaut (pas de marge)."""
    if not ref:
        return {"combinaison": None, "taux": None, "gouvernant": None,
                "criteres": [dict(c, taux=None, valeur_mm=None, ok=None)
                             for c in criteres]}
    lignes = evaluer_els(m._result(ref), criteres, libelles, coefficient)
    taux, gouvernant = taux_els_max(lignes)
    return {"combinaison": ref, "taux": taux, "gouvernant": gouvernant,
            "criteres": lignes}


def _critere_retenu(blocs: dict[str, dict | None],
                    actifs: list[str]) -> tuple[str, dict] | None:
    """(critere, case brute de `criteres.critere_dimensionnant`) de taux
    maximal parmi les criteres ACTIFS (cases cochees cote page, cf.
    `app.js::critereRetenu`, dont c'est la contrepartie serveur) et
    effectivement calculables sur cette barre. None si aucun ne l'est.

    Necessaire depuis que la stabilite EC3 est calculee sur LA combinaison
    dimensionnante du critere retenu plutot que sur une enveloppe (cf.
    `_torseur_dimensionnant`) : contrairement au tableau ELU (recalcule cote
    page a chaque coche/decoche, cf. en-tete d'`app.js`), la stabilite est un
    calcul SERVEUR — elle doit donc connaitre les criteres actifs AU MOMENT DU
    LANCEMENT (`job.criteres_actifs`), et la page relance le calcul quand ils
    changent (cf. `Object.values(CASES_CRITERES)` dans app.js) pour que les
    deux restent coherents."""
    meilleur = None
    for c in actifs:
        b = blocs.get(c)
        if b is None:
            continue
        if meilleur is None or b["taux"] > meilleur[1]["taux"]:
            meilleur = (c, b)
    return meilleur


# index des moments de flexion dans les 6 composantes du torseur, cf.
# commun/gsa_bridge/permutations.py::COMPOSANTES (Fx, Fy, Fz, Mxx, Myy, Mzz)
_I_MYY, _I_MZZ = 4, 5


def _composantes_torseur(eff: np.ndarray, perm: int,
                         position: int) -> tuple[float, float, float, float, float, float]:
    """(N, Vy, Vz, Mxx, My, Mz) en kN/kNm, valeurs BRUTES (non arrondies) de LA
    case (permutation, position) — cf. `_torseur_dimensionnant`, qui les met en
    forme pour la stabilite EC3, et `_valeurs_torseur`, qui les arrondit pour
    l'affichage. N > 0 = traction (convention classeur)."""
    fx, fy_, fz, mxx, myy, mzz = (float(v) for v in eff[perm, position])
    return fx / 1e3, fy_ / 1e3, fz / 1e3, mxx / 1e3, myy / 1e3, mzz / 1e3


def _valeurs_torseur(eff: np.ndarray, perm: int, position: int) -> dict:
    """Les 6 composantes du torseur a LA case (permutation, position), ARRONDIES
    pour l'affichage — mêmes arrondis que `_bloc_critere` (2 decimales pour les
    forces, 3 pour les moments) —, plus le LIEU (`lieu_pct`, 0/25/50/75/100 %)
    ou cette case a ete lue. Sert aux colonnes d'EFFORTS du tableau detaille
    (onglets Optimisation et Opt. globale) : la combinaison et la position
    dimensionnantes y sont deja affichees en texte (`combinaison_elu`,
    `combinaison_stab`...), ces colonnes montrent le TORSEUR qui va avec —
    `lieu_pct` precise A QUEL ENDROIT de la barre il a ete extrait (les 5
    positions du decoupage `POSITIONS = 5` sont toutes accessibles ; la case
    dimensionnante peut tomber sur n'importe laquelle, pas seulement 0 ou 100 %)."""
    N, Vy, Vz, Mxx, My, Mz = _composantes_torseur(eff, perm, position)
    return {"N_kN": round(N, 2), "Vy_kN": round(Vy, 2), "Vz_kN": round(Vz, 2),
            "Mxx_kNm": round(Mxx, 3), "My_kNm": round(My, 3), "Mz_kNm": round(Mz, 3),
            "lieu_pct": positions_pct(eff.shape[1])[position]}


# valeurs par defaut (case dimensionnante inconnue) des 6 colonnes d'efforts
# + le lieu ou elles ont ete lues
_EFFORT_VIDE = {"N_kN": None, "Vy_kN": None, "Vz_kN": None,
                "Mxx_kNm": None, "My_kNm": None, "Mz_kNm": None, "lieu_pct": None}


def _prefixer(prefixe: str, valeurs: dict) -> dict:
    """{"N_kN": v, ...} -> {"elu_N_kN": v, ...} ou {"stab_N_kN": v, ...} : les
    lignes de l'onglet Opt. globale portent l'ELU et la stabilite dans le MEME
    dict a plat (`_CtxGlobal.etat_courant`), le prefixe evite toute collision ;
    on l'applique aussi cote « un groupe » pour que les deux tableaux du
    detail (Un groupe / Globale) partagent exactement les memes noms de
    colonnes cote page (`celulesEfforts` dans app.js)."""
    return {f"{prefixe}_{cle}": v for cle, v in valeurs.items()}


def _torseur_dimensionnant(eff: np.ndarray, perm: int,
                           position: int) -> tuple[dict, list[float], list[float]]:
    """Torseur ELU pour la stabilite EC3, a partir de LA SEULE combinaison
    dimensionnante (`perm`) identifiee par `_critere_retenu`
    — PAS une enveloppe qui melangerait, composante par composante, des
    permutations differentes (`dimensionner._torseur_barre` fait ce melange ;
    utilise ailleurs dans le projet mais plus par appv2 depuis que le bouton
    « Ouvrir dans Excel » a lui aussi ete bascule sur cette methode, pour
    rester coherent avec la combinaison affichee dans le tableau).

    Renvoie (torseur au format attendu par `_entrees_classeur` — kN/kNm,
    N > 0 = traction —, distribution de My/Mz a 0/50/100 % DANS CETTE MEME
    permutation pour les facteurs Cm du deversement, §6.3.3). Les 0/50/100 %
    sont les positions 1/3/5 du decoupage 0/25/50/75/100 % (`POSITIONS = 5`).

    Reutilise `_composantes_torseur` pour l'extraction (valeurs BRUTES, non
    arrondies : ce sont elles qui alimentent le calcul de stabilite, pas
    `_valeurs_torseur`, reservee a l'affichage)."""
    N, Vy, Vz, Mxx, My, Mz = _composantes_torseur(eff, perm, position)
    torseur = {
        "N":  {"max": N,  "min": N,  "enveloppe": N},
        "Vz": {"max": Vz, "min": Vz, "enveloppe": Vz},
        "Vy": {"max": Vy, "min": Vy, "enveloppe": Vy},
        "My": {"max": My, "min": My, "enveloppe": My},
        "Mz": {"max": Mz, "min": Mz, "enveloppe": Mz},
    }
    npos = eff.shape[1]
    i0, imid, ifin = 0, npos // 2, npos - 1
    my_dmf = [float(eff[perm, i, _I_MYY]) / 1e3 for i in (i0, imid, ifin)]
    mz_dmf = [float(eff[perm, i, _I_MZZ]) / 1e3 for i in (i0, imid, ifin)]
    return torseur, my_dmf, mz_dmf


def _bloc_critere(d: dict | None, libelles: list[str], combinaisons: dict,
                  npos: int, fy_Pa: float | None,
                  coefficient: float | None) -> dict | None:
    """Met en forme, pour la page, la case dimensionnante d'UN critere.

    `d` vient de `criteres.critere_dimensionnant` : les six composantes du
    torseur y coexistent (meme permutation, meme position), contrairement a une
    enveloppe reduite max/min.
    """
    if d is None:
        return None
    perm = d["perm"]
    lib = libelles[perm] if perm < len(libelles) else f"perm{perm + 1:03d}"
    info = combinaisons.get(lib, {})
    fx, fy_eff, fz, mxx, myy, mzz = d["efforts"]
    taux = d["taux"]
    bloc = {
        "taux": round(taux, 4),
        "ok": (taux <= coefficient) if coefficient is not None else None,
        "perm": perm + 1,
        "libelle": lib,
        "combinaison": info.get("combinaison", lib),
        "nom_combinaison": info.get("nom", ""),
        "position_pct": positions_pct(npos)[d["position"]],
        "N_kN": round(fx / 1e3, 2), "Vy_kN": round(fy_eff / 1e3, 2),
        "Vz_kN": round(fz / 1e3, 2), "Mxx_kNm": round(mxx / 1e3, 3),
        "My_kNm": round(myy / 1e3, 3), "Mz_kNm": round(mzz / 1e3, 3),
    }
    if d["critere"] == "combine" and fy_Pa:
        # sigma = taux x fy : le taux combine EST max(|C1|,|C2|)/fy
        bloc["sigma_MPa"] = round(taux * fy_Pa / 1e6, 2)
    if "St_Pa" in d:
        bloc["St_MPa"] = round(d["St_Pa"] / 1e6, 2)
        bloc["SEy_MPa"] = round(d["SEy_Pa"] / 1e6, 2)
        bloc["SEz_MPa"] = round(d["SEz_Pa"] / 1e6, 2)
        bloc["VM_MPa"] = round(d["VM_Pa"] / 1e6, 2)
    if "axe" in d:
        bloc["axe"] = d["axe"]
    if "signe" in d:
        bloc["signe"] = d["signe"]
    return bloc


# ============================================================================
#  STABILITE EC3 §6.3 — resolution du profil
#
#  Le CALCUL, lui, est dans `commun/stabilite_ec3` (cf. `_session_stabilite`).
#  La traduction « profil GSA -> (famille, designation) » (`_profil_predim`,
#  `_nom_catalogue_par_dimensions`, `_famille_catalogue`, importees plus haut)
#  vit desormais dans
#  `commun/stabilite_ec3/section_catalogue.py` : elle sert a la fois a choisir
#  le CATALOGUE ou lire les caracteristiques de section, a l'ONGLET du classeur
#  Predim quand on ouvre celui-ci a la main, et — depuis le 01/09/2026 — a la
#  classification EC3 §5.5 du critere ELU « combine » (`commun/criteres.py`),
#  qui a besoin de la meme geometrie catalogue que la stabilite.
# ============================================================================


def _nuance_acier(mats: list[dict]) -> str:
    """Nuance lue dans le nom du materiau acier (S235 a defaut)."""
    noms = [str(m["nom"] or "").strip().upper().replace(" ", "")
            for m in mats if m["type"] == "acier"]
    return next((n for n in noms if n in NUANCES_PREDIM), "S235")


# GsaAPI (anglais, Section.MaterialTypeAsString()) -> cle francaise de materials()
_TYPE_GSA_VERS_FR = {
    "STEEL": "acier", "CONCRETE": "beton", "TIMBER": "bois",
    "ALUMINIUM": "aluminium", "FRP": "frp", "GLASS": "verre", "FABRIC": "textile",
    "REBAR": "armature",
}


def _densites_sections(mats: list[dict], sections) -> dict[int, float]:
    """Densite REELLE (kg/m3) de chaque section, par SON materiau effectif —
    et non une densite unique appliquee a tout le modele (cf. app_old/server.py,
    meme logique : un modele mixte acier/bois... aurait sinon des masses
    fausses sur le materiau minoritaire).

    Repli (materiau non resolu) : densite acier du modele, sinon 7850.
    """
    par_cle = {(m["type"], m["id"]): m["densite_kg_m3"] for m in mats
               if m["densite_kg_m3"]}
    secours = next((m["densite_kg_m3"] for m in mats
                    if m["type"] == "acier" and m["densite_kg_m3"]),
                   next((m["densite_kg_m3"] for m in mats if m["densite_kg_m3"]), 7850.0))
    return {s["section"]: par_cle.get(
                (_TYPE_GSA_VERS_FR.get(s["materiau"]), s.get("materiau_grade")), secours)
            for s in sections}


def _poids_total_kg(elements: list[dict], sections: list[dict], mats: list[dict]) -> float:
    """Poids total de la structure : Sigma L.A.rho sur les elements REELS
    (les elements factices n'ont pas de matiere), avec la densite reelle du
    materiau de CHAQUE section (cf. _densites_sections)."""
    aires = {s["section"]: s["aire_m2"] for s in sections}
    densites = _densites_sections(mats, sections)
    total = sum(e["longueur_m"] * aires.get(e["propriete"], 0.0)
                * densites.get(e["propriete"], 7850.0)
                for e in elements if not e["factice"])
    return round(total, 1)


def valider_coefs(params: dict) -> tuple[dict, bool]:
    """Coefficients k/kw/C1/C2/repartition + longueurs de flambement/
    deversement de la requete -> entrees io_map (vide si absents), plus le
    drapeau « longueur = longueur de l'element » (bool) : quand actif, il
    ECRASE Lfy/Lfz/Ldev PAR BARRE une fois sa longueur reelle connue (cf.
    `_entrees_classeur`), independamment des trois valeurs uniformes ci-dessus.

    Accepte aussi bien un dict facon parse_qs (valeurs en listes) qu'un objet
    JSON plat (k/kw/C1/C2/Lfy/Lfz/Ldev -> nombre, repartition -> chaine)."""
    coefs = {}
    for cle, cle_io in COEFS_STABILITE.items():
        v = params.get(cle)
        if v not in (None, "", []):
            coefs[cle_io] = float(v[0] if isinstance(v, list) else v)
    rep = params.get("repartition")
    if isinstance(rep, list):
        rep = rep[0] if rep else None
    if rep in REPARTITIONS_STABILITE:
        coefs["repartition_charge"] = rep
    return coefs, bool(params.get("longueur_par_element"))


def _entrees_classeur(b: dict, nuance: str, coefs: dict,
                      longueur_par_element: bool,
                      profil_force: tuple[str, str] | None = None) -> tuple[dict, str | None]:
    """Dict d'entrees io_map pour la verification d'UNE barre isolee, + la
    note de repli catalogue de `_profil_predim` (None pour un profil
    catalogue normal).

    `b` : {"profil_gsa", "longueur_m", "torseur", "my_debut_milieu_fin",
    "mz_debut_milieu_fin"} — meme forme que `dimensionner._torseur_barre` (+
    profil_gsa/longueur_m). `coefs` : sortie de `valider_coefs` (k/kw/C1/C2/
    repartition, et Lfy/Lfz/Ldev si saisis a la main). `longueur_par_element`
    (bool) : si vrai, Lfy/Lfz/Ldev sont EGALES A LA LONGUEUR DE CETTE BARRE,
    quelle que soit la valeur manuelle de `coefs` — la longueur reelle de
    chaque element est connue barre par barre, pas une valeur unique.
    `profil_force` : (famille, nom) deja resolus, court-circuite
    `_profil_predim` — utilise par l'onglet Optimisation, qui teste une
    section CATALOGUE choisie par la page (donc deja connue), pas celle
    reellement affectee a la barre dans GSA.

    `b["combinaison_gouvernante"]`/`b["position_gouvernante_pct"]` : notent
    dans le classeur (cellules C2/C3, prevues a cet effet a cote des libelles
    'Combi'/'Pos', SANS EFFET sur le calcul) quelle combinaison et quelle
    position ont fourni le torseur saisi ci-dessus — fournis par LES TROIS
    appelants (Performances, Optimisation, verification manuelle d'une barre
    isolee), qui identifient tous une combinaison dimensionnante unique
    (`_critere_retenu`) depuis que `ouvrir_excel_barre` ne s'appuie plus sur
    une enveloppe.

    `b["my_debut_milieu_fin"]`/`b["mz_debut_milieu_fin"]` sont OPTIONNELS
    (None) : `_torseur_dimensionnant` les calcule TOUJOURS en meme temps que le
    torseur (meme case, meme appel), donc `ouvrir_excel_barre` et
    `ouvrir_excel_candidat` les fournissent tous les deux depuis le 02/09/2026
    (ce dernier via `job.stab[nom]`/l'essai, qui les gardent desormais). None
    ne reste possible que si la stabilite n'a pas ete verifiee pour ce candidat
    (case decochee) : les cellules D31:D33/D35:D37 restent alors VIDES plutot
    que de recevoir un faux plat (le torseur repete trois fois), et le classeur
    retombe sur ses Cmy/Cmz manuels (1,0) — degrade mais honnete, cf. `Torseur`
    dans `commun/stabilite_ec3/_commun.py`. Sans effet sur C1/C2/k/kw, qui sont
    recopiees telles quelles par l'appelant (cf. son docstring)."""
    if profil_force is not None:
        famille, nom_profil, note = profil_force[0], profil_force[1], None
    else:
        famille, nom_profil, note = _profil_predim(b["profil_gsa"])
    t = b["torseur"]
    entree = {
        "profil_famille": famille,
        "profil_nom": nom_profil,
        "nuance_acier": nuance,
        "portee_m": b["longueur_m"],
        "conditions_appui": "appuye-appuye",
        "prise_en_compte_poids_propre": "non",
        # torseur ELU = enveloppe signee ; ELS sans objet (pas de chargement)
        "torseur_N_ELU_kN":  t["N"]["enveloppe"],
        "torseur_Vz_ELU_kN": t["Vz"]["enveloppe"],
        "torseur_Vy_ELU_kN": t["Vy"]["enveloppe"],
        "torseur_My_ELU_kNm": t["My"]["enveloppe"],
        "torseur_Mz_ELU_kNm": t["Mz"]["enveloppe"],
        "torseur_N_ELS_kN": 0, "torseur_Vz_ELS_kN": 0, "torseur_Vy_ELS_kN": 0,
        "torseur_My_ELS_kNm": 0, "torseur_Mz_ELS_kNm": 0,
        **coefs,
    }
    # distribution de moments -> facteurs Cm du §6.3.3, cf. docstring
    if b.get("my_debut_milieu_fin") is not None:
        entree["my_debut_kNm"], entree["my_milieu_kNm"], entree["my_fin_kNm"] = \
            b["my_debut_milieu_fin"]
    if b.get("mz_debut_milieu_fin") is not None:
        entree["mz_debut_kNm"], entree["mz_milieu_kNm"], entree["mz_fin_kNm"] = \
            b["mz_debut_milieu_fin"]
    if longueur_par_element:
        entree["longueur_flambement_y_m"] = b["longueur_m"]
        entree["longueur_flambement_z_m"] = b["longueur_m"]
        entree["longueur_deversement_m"] = b["longueur_m"]
    if b.get("combinaison_gouvernante") is not None:
        entree["combinaison_dimensionnante"] = b["combinaison_gouvernante"]
    if b.get("position_gouvernante_pct") is not None:
        entree["position_dimensionnante"] = f"{b['position_gouvernante_pct']:.0f} %"
    return entree, note


def _donnees_torseur_barre(nom: str, elu: str, element: int, fy_Pa: float | None,
                           criteres_actifs: list[str]) -> tuple[dict, str]:
    """Torseur ELU d'UNE SEULE barre (mode Excel visible), sur SA combinaison
    dimensionnante — EXACTEMENT la meme methode que le calcul en flux
    (`_critere_retenu`/`_torseur_dimensionnant`), pas une enveloppe qui
    melangerait, composante par composante, des permutations differentes
    (ancien comportement, source du desaccord constate entre la combinaison
    affichee dans le tableau et le torseur transmis a Excel : `_torseur_barre`
    prenait le pire Vy, le pire Vz et le pire Mz chacun sur SA PROPRE
    combinaison, independamment de N/My). + nuance du modele, pour
    `ouvrir_excel_barre`. L'ELS n'est pas utilise ici (torseur ELU seul : les
    criteres de service portent sur des noeuds, pas sur une barre isolee). `criteres_actifs` : memes criteres coches que le tableau affiche
    a la page (cf. `app.js::criteresActifs`), pour que la combinaison retenue
    ici soit CELLE MONTREE dans la colonne « Combinaison ELU dimensionnante »."""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    with GsaModel(chemin) as m:
        m.check_analysis_setup()
        refs = refs_elu_els(m, elu)
        timings = m.analyse()
        if not all(t["ok"] for t in timings):
            raise DimensionnementError("Analyse GSA en échec sur le modèle actuel.")
        e = next((x for x in m.elements() if x["element"] == element), None)
        if e is None:
            raise DimensionnementError(f"Barre {element} introuvable dans le modèle.")
        sections = sections_acier(m, fy_Pa=fy_Pa, source_av="gsa")
        sec = sections.get(e["propriete"], {})
        nuance = _nuance_acier(m.materials())

        resultat = m._result(refs["ELU"])
        eff = efforts_par_permutation(resultat, str(element), POSITIONS).get(element)
        if eff is None:
            raise DimensionnementError(
                f"La combinaison {refs['ELU']} n'a pas de résultats sur la barre {element}.")
        try:
            der = contraintes_derivees_par_permutation(resultat, str(element), POSITIONS).get(element)
        except Exception:                                        # noqa: BLE001
            der = None                     # von Mises indisponible, le reste tient

        blocs = criteres_dimensionnants(eff, der, sec)
        retenu = _critere_retenu(blocs, criteres_actifs)
        if retenu is None:
            raise DimensionnementError(
                f"Aucun critère ELU actif calculable sur la barre {element} : "
                "combinaison dimensionnante indéterminée.")
        _, bloc_gouv = retenu
        perm_g, pos_g = bloc_gouv["perm"], bloc_gouv["position"]

        etiq = libelles_permutations(m, int(refs["ELU"][1:]), element, eff.shape[0], POSITIONS)
        libelles = etiq["libelles"]
        lib_gouv = libelles[perm_g] if perm_g < len(libelles) else f"perm{perm_g + 1:03d}"

        torseur, my_dmf, mz_dmf = _torseur_dimensionnant(eff, perm_g, pos_g)
        b = {"element": element, "profil_gsa": sec.get("profil", ""),
             "longueur_m": round(e["longueur_m"], 3), "torseur": torseur,
             "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
             "combinaison_gouvernante": lib_gouv,
             "position_gouvernante_pct": positions_pct(eff.shape[1])[pos_g]}
        return b, nuance


def ouvrir_excel_barre(params: dict) -> dict:
    """Ouvre le classeur Predim VISIBLE, pre-rempli avec le torseur d'une barre
    sur SA combinaison dimensionnante (mode barre isolee, sans chargement),
    pour refaire le calcul a la main.

    C'est le SEUL usage du classeur depuis que la stabilite est calculee par
    `commun/stabilite_ec3` (cf. `_session_stabilite`) — et il n'a de sens que
    si les deux partent des memes hypotheses. Le classeur recoit donc, en plus
    du torseur, les COEFFICIENTS QUE LE MODULE VIENT DE CALCULER pour cette
    barre : C1 et C2 (§3.5 de l'Annexe MCR, deduits de son diagramme de moment)
    et k = kw = 1. Sans ce report, le classeur retomberait sur ses valeurs
    d'abaque par defaut (1,13 / 0,46 et k = 0,5) et afficherait un taux de
    deversement different de celui du tableau — ce qui est precisement ce qu'on
    vient a verifier.

    La reponse porte `stabilite`, le resultat complet du module (les quatre
    taux, le cas dimensionnant, la classe, C1/C2, Mcr) : la page l'affiche a
    cote du torseur, pour que la comparaison avec l'ecran d'Excel soit
    immediate."""
    nom = params.get("modele") or ""
    element = int(params.get("element") or 0)
    coefs, longueur_par_element = valider_coefs(params.get("coefs") or {})
    crit = params.get("criteres") or {}
    cfg = lire_config()
    fy_Pa = float(crit["fy_Pa"]) if crit.get("fy_Pa") else cfg["critere_contrainte"]["fy_Pa"]
    criteres_actifs = [c for c in (params.get("criteres_actifs") or []) if c in CRITERES]
    if CRITERE_BASE not in criteres_actifs:
        criteres_actifs.insert(0, CRITERE_BASE)
    b, nuance = GSA.executer(_donnees_torseur_barre, nom, params.get("elu") or "",
                             element, fy_Pa, criteres_actifs)
    donnees, note = _entrees_classeur(b, nuance, coefs, longueur_par_element)

    # 1) on calcule d'abord la stabilite comme le fait le tableau…
    stabilite = _session_stabilite().verifier({"element": element, **donnees})
    if note and not stabilite.get("erreur") and not stabilite.get("profil_substitue"):
        stabilite["profil_substitue"] = note
    # 2) …puis on recopie DANS LE CLASSEUR les coefficients qui en sortent, pour
    #    qu'il reparte des memes hypotheses (cf. docstring)
    if not stabilite.get("erreur"):
        donnees["facteur_C1_deversement"] = stabilite["C1"]
        donnees["facteur_C2_deversement"] = stabilite["C2"]
        donnees["facteur_k_deversement"] = stabilite["k"]
        donnees["facteur_kw_deversement"] = stabilite["kw"]

    etiquette = f"stabilite_appv2_{Path(nom).stem}_barre{element}".replace(" ", "_")
    with EXCEL:
        chemin, profil_substitue = ouvrir_predim(donnees, etiquette)
    r = {"ok": True, "fichier": chemin.name, "chemin": str(chemin),
         "element": element, "torseur": b["torseur"],
         "combinaison": b["combinaison_gouvernante"],
         "position_pct": b["position_gouvernante_pct"],
         "stabilite": stabilite,
         "my_debut_milieu_fin": b["my_debut_milieu_fin"],
         "mz_debut_milieu_fin": b["mz_debut_milieu_fin"],
         # profil saisi a la main (note non nulle) : on montre le profil GSA
         # d'origine plutot que la designation catalogue approchee (dans
         # `donnees["profil_nom"]`), donnee ci-dessous comme substitution —
         # meme convention que le repli catalogue normal (cf. _profil_predim)
         "profil": b["profil_gsa"] if note else donnees["profil_nom"],
         "nuance": donnees["nuance_acier"],
         "longueur_m": b["longueur_m"]}
    substitution = profil_substitue or (donnees["profil_nom"] if note else None)
    if substitution:
        r["profil_substitue"] = substitution
    return r


def _ouvrir_excel_connu(*, profil_gsa: str, element: int, longueur_m: float,
                        combinaison: str | None, torseur: dict,
                        C1: float | None, C2: float | None,
                        k: float | None, kw: float | None,
                        nuance: str, coefs: dict, longueur_par_element: bool,
                        etiquette: str,
                        my_debut_milieu_fin: list[float] | None = None,
                        mz_debut_milieu_fin: list[float] | None = None) -> dict:
    """Ouvre le classeur Predim VISIBLE, pre-rempli avec un torseur et des
    COEFFICIENTS DEJA CONNUS — sans rouvrir GSA, contrairement a
    `ouvrir_excel_barre`.

    C'est le coeur de `ouvrir_excel_candidat` (bouton Excel du detail
    Optimisation/Opt. globale, cf. son docstring) : la source de verite y est
    le CANDIDAT deja calcule (`job.stab[nom]` ou l'essai retenu), qui porte
    deja tout ce qu'il faut — torseur gouvernant, C1/C2/k/kw, classe — puisque
    c'est exactement ce que le tableau affiche. Reinterroger GSA recalculerait
    la MEME chose, plus lentement, avec un risque reel de diverger si le
    modele a bouge depuis (autre optimisation lancee, GSA ferme...).

    `torseur` : {"N_kN", "Vy_kN", "Vz_kN", "Mxx_kNm", "My_kNm", "Mz_kNm"} —
    memes cles que `_valeurs_torseur`/`_prefixer` (prefixe deja retire par
    l'appelant). `C1`/`C2`/`k`/`kw` : None si la stabilite n'a pas ete
    verifiee pour ce candidat (case « prendre en compte » decochee) — dans ce
    cas, le classeur retombe sur ses valeurs d'abaque par defaut (1,13/0,46 et
    k=0,5) plutot que d'ecrire des cellules vides à la place de nombres.

    `my_debut_milieu_fin`/`mz_debut_milieu_fin` : diagramme des moments a 0/50/
    100 % DEJA CALCULE par `_torseur_dimensionnant` au moment ou la stabilite du
    candidat a ete verifiee (cf. `_extraire_optim`/`_CtxGlobal._stabilite`, qui
    le gardent desormais dans `job.stab[nom]`/l'essai) — None seulement si la
    stabilite n'a pas ete verifiee pour ce candidat (case decochee), auquel cas
    le classeur retombe sur ses Cmy/Cmz manuels par defaut (1,0), cf. la note
    dans `_entrees_classeur`."""
    b = {"element": element, "profil_gsa": profil_gsa, "longueur_m": longueur_m,
         "torseur": {
             "N":  {"enveloppe": torseur["N_kN"]},
             "Vy": {"enveloppe": torseur["Vy_kN"]},
             "Vz": {"enveloppe": torseur["Vz_kN"]},
             "My": {"enveloppe": torseur["My_kNm"]},
             "Mz": {"enveloppe": torseur["Mz_kNm"]},
         },
         "my_debut_milieu_fin": my_debut_milieu_fin,
         "mz_debut_milieu_fin": mz_debut_milieu_fin,
         "combinaison_gouvernante": combinaison,
         "position_gouvernante_pct": torseur.get("lieu_pct")}
    donnees, note = _entrees_classeur(b, nuance, coefs, longueur_par_element)
    if C1 is not None and C2 is not None and k is not None and kw is not None:
        donnees["facteur_C1_deversement"] = C1
        donnees["facteur_C2_deversement"] = C2
        donnees["facteur_k_deversement"] = k
        donnees["facteur_kw_deversement"] = kw
    with EXCEL:
        chemin, profil_substitue = ouvrir_predim(donnees, etiquette)
    r = {"ok": True, "fichier": chemin.name, "chemin": str(chemin),
         "element": element, "torseur": torseur, "combinaison": combinaison,
         "profil": profil_gsa if note else donnees["profil_nom"],
         "nuance": donnees["nuance_acier"], "longueur_m": longueur_m}
    substitution = profil_substitue or (donnees["profil_nom"] if note else None)
    if substitution:
        r["profil_substitue"] = substitution
    return r


def ouvrir_excel_candidat(params: dict) -> dict:
    """Ouvre le classeur Predim pour LA LIGNE SELECTIONNEE du detail
    Optimisation (« un groupe » ou « globale ») — bouton a cote de « Charger
    dans le modele ».

    Contrairement a `ouvrir_excel_barre` (barre isolee, Performances), la
    source ici n'est PAS une barre a reinterroger dans GSA : c'est un candidat
    DEJA CALCULE par `_extraire_optim`/`_optimiser_global`, dont le job garde
    tout ce qu'il faut en memoire (cf. `JobOptim.stab`/`JobOptim.longueurs` et
    `JobGlobal.essais`/`JobGlobal.longueurs_par_famille`) — pas la peine de
    rouvrir une copie du modele, changer une section et relancer une analyse
    pour un simple export vers Excel.

    `params` : {"contexte": "optim"|"global", "job": id du job, "nom": nom du
    candidat (onglet Optimisation) ou "famille"+"nom" (Opt. globale, un meme
    nom de candidat existant dans plusieurs familles), "cible": "barre"
    (par defaut) ou "globale"}.

    `cible: "globale"` (onglet Optimisation seulement) ouvre le critere de
    STABILITE GLOBALE (elements nommes instab_bar_X) le plus sollicite pour ce
    candidat, au lieu de la barre/famille elle-meme — meme source deja en
    memoire (`job.stab[nom]["globales"]["pire"]`, rempli par `_extraire_optim`
    a chaque candidat qui passe ELU/ELS, cf. `_verifier_critere_stab_globale`
    qui y range deja torseur/C1/C2/k/kw/diagramme), donc pas de rappel GSA ici
    non plus.

    Les coefficients de stabilite (Lfy/Lfz/Ldev, repartition) NE VIENNENT PAS
    de la requete : ils sont relus sur le JOB (`job.coefs_stabilite`, et pour
    Opt. globale, ecrases par le repli par famille de `_CtxGlobal._coefs`) —
    exactement ceux qui ont servi au calcul DEJA AFFICHE. Les prendre dans
    l'encadre Instabilite tel qu'il est AU MOMENT DU CLIC serait fragile : rien
    n'empeche l'utilisateur de l'avoir modifie entre la fin du calcul et ce
    clic, ce qui ouvrirait un classeur incoherent avec le taux montre a l'ecran."""
    contexte = params.get("contexte")
    jid = params.get("job") or ""
    nom = params.get("nom") or ""
    cible = params.get("cible") or "barre"

    if contexte == "optim":
        with OPTIM_JOBS_LOCK:
            job = OPTIM_JOBS.get(jid)
        if job is None:
            raise DimensionnementError("Calcul d'optimisation inconnu ou expiré.")
        with job.lock:
            candidat = next((c for c in job.candidats if c["nom"] == nom), None)
            stab = job.stab.get(nom)
            nuance = job.meta.get("nuance")
            coefs, longueur_par_element = dict(job.coefs_stabilite), job.longueur_par_element
        if candidat is None:
            raise DimensionnementError(f"Candidat introuvable : {nom!r}.")

        if cible == "globale":
            pire = (stab or {}).get("globales", {}).get("pire")
            if not pire:
                raise DimensionnementError(
                    "Stabilité globale non disponible pour ce candidat — coche « "
                    "prendre en compte » (critères globaux) et relance "
                    "l'optimisation.")
            coefs_g = {cle: pire[cle] for cle in
                      ("longueur_flambement_y_m", "longueur_flambement_z_m",
                       "longueur_deversement_m") if pire.get(cle) is not None}
            etiquette = (f"stabilite_globale_optim_{Path(job.nom).stem}_"
                        f"{nom}_{pire['nom']}").replace(" ", "_")
            resultat = _ouvrir_excel_connu(
                profil_gsa=pire["profil_gsa"], element=pire["element_gouvernant"],
                longueur_m=pire.get("longueur_totale_m") or 0.0, combinaison=None,
                torseur=pire["torseur_kN"],
                C1=pire.get("C1"), C2=pire.get("C2"), k=pire.get("k"), kw=pire.get("kw"),
                nuance=pire.get("nuance") or nuance or NUANCE_DEFAUT, coefs=coefs_g,
                longueur_par_element=False, etiquette=etiquette,
                my_debut_milieu_fin=pire.get("my_debut_milieu_fin"),
                mz_debut_milieu_fin=pire.get("mz_debut_milieu_fin"))
            resultat["critere"] = pire["nom"]
            resultat["taux_stabilite"] = pire.get("taux_stabilite")
            return resultat

        if not stab or stab.get("erreur") or stab.get("element_gouvernant") is None:
            raise DimensionnementError(
                "Stabilité EC3 non disponible pour ce candidat — coche « prendre "
                "en compte » et relance l'optimisation, ou ouvre-le depuis "
                "Performances une fois chargé dans le modèle.")
        element = stab["element_gouvernant"]
        etiquette = f"stabilite_appv2_optim_{Path(job.nom).stem}_{nom}".replace(" ", "_")
        torseur = {cle: stab.get(f"stab_{cle}") for cle in
                  ("N_kN", "Vy_kN", "Vz_kN", "Mxx_kNm", "My_kNm", "Mz_kNm", "lieu_pct")}
        return _ouvrir_excel_connu(
            profil_gsa=candidat["profil_gsa"], element=element,
            longueur_m=job.longueurs.get(element, 0.0),
            combinaison=stab.get("combinaison"), torseur=torseur,
            C1=stab.get("C1"), C2=stab.get("C2"), k=stab.get("k"), kw=stab.get("kw"),
            nuance=nuance or NUANCE_DEFAUT, coefs=coefs,
            longueur_par_element=longueur_par_element, etiquette=etiquette,
            my_debut_milieu_fin=stab.get("my_debut_milieu_fin"),
            mz_debut_milieu_fin=stab.get("mz_debut_milieu_fin"))

    if contexte == "global":
        famille = int(params.get("famille") or 0)
        with GLOBAL_JOBS_LOCK:
            job = GLOBAL_JOBS.get(jid)
        if job is None:
            raise DimensionnementError("Calcul d'optimisation globale inconnu ou expiré.")
        with job.lock:
            essai = next((e for e in job.essais
                         if e["famille"] == famille and e["nom"] == nom), None)
            longueurs = job.longueurs_par_famille.get(famille, {})
            nuance = job.meta.get("nuance")
            # meme repli famille que `_CtxGlobal._coefs` : les valeurs saisies
            # sur SA ligne (page Opt. globale) ecrasent celles de l'encadre
            # Instabilite, un champ laisse vide cote page n'etant pas transmis
            entree_famille = next((f for f in job.familles if f.get("section") == famille), {})
            coefs = {**job.coefs_stabilite, **(entree_famille.get("coefs") or {})}
            longueur_par_element = bool(
                entree_famille.get("longueur_par_element", job.longueur_par_element))
        if essai is None:
            raise DimensionnementError(f"Essai introuvable : famille {famille}, {nom!r}.")
        element = essai.get("element_stab")
        if not element or essai.get("erreur_stab") or essai.get("taux_stabilite") is None:
            raise DimensionnementError(
                "Stabilité EC3 non disponible pour cet essai — coche « prendre "
                "en compte » l'instabilité et relance l'optimisation globale.")
        etiquette = f"stabilite_appv2_global_{Path(job.nom).stem}_{nom}".replace(" ", "_")
        torseur = {cle: essai.get(f"stab_{cle}") for cle in
                  ("N_kN", "Vy_kN", "Vz_kN", "Mxx_kNm", "My_kNm", "Mz_kNm", "lieu_pct")}
        return _ouvrir_excel_connu(
            profil_gsa=essai["profil_gsa"], element=element,
            longueur_m=longueurs.get(element, 0.0),
            combinaison=essai.get("combinaison_stab"), torseur=torseur,
            C1=essai.get("C1_stab"), C2=essai.get("C2_stab"),
            k=essai.get("k_stab"), kw=essai.get("kw_stab"),
            nuance=nuance or NUANCE_DEFAUT, coefs=coefs,
            longueur_par_element=longueur_par_element, etiquette=etiquette,
            my_debut_milieu_fin=essai.get("my_debut_milieu_fin"),
            mz_debut_milieu_fin=essai.get("mz_debut_milieu_fin"))

    raise DimensionnementError(f"Contexte inconnu : {contexte!r} (attendu 'optim' ou 'global').")


# ============================================================================
#  CALCUL EN FLUX — un groupe de barres, quatre criteres, toutes permutations
# ============================================================================
class JobElu:
    """Etat partage entre le thread GSA (extraction) et les polls de la page.
    Tout acces a lignes/meta/etat passe par `lock`."""

    def __init__(self, nom: str, elu: str, els: str,
                 sections: list[int] | None,
                 fy_Pa: float | None, coefficient: float,
                 reglages_els: dict | None, nuance_modele: bool,
                 coefs_stabilite: dict | None = None,
                 longueur_par_element: bool = False,
                 criteres_actifs: list[str] | None = None,
                 coefficient_els: float = 1.0,
                 coefficient_stabilite: float = 1.0):
        self.nom = nom
        self.elu = elu
        self.els = els
        self.sections = sections            # None = toutes les sections acier
        self.fy_Pa = fy_Pa
        self.coefficient = coefficient
        self.coefficient_els = coefficient_els
        self.coefficient_stabilite = coefficient_stabilite
        # {nom de critere: {direction, limite_mm, actif}} saisis dans l'encadre
        # ELS de la page ; les criteres eux-memes viennent du MODELE
        self.reglages_els = reglages_els or {}
        self.nuance_modele = nuance_modele
        # criteres COCHES cote page au lancement (toujours "combine" au moins) —
        # decide QUELLE combinaison sert de torseur a la stabilite EC3, cf.
        # _critere_retenu/_torseur_dimensionnant
        actifs = [c for c in (criteres_actifs or []) if c in CRITERES]
        if CRITERE_BASE not in actifs:
            actifs.insert(0, CRITERE_BASE)
        self.criteres_actifs = actifs
        self.coefs_stabilite = coefs_stabilite or {}
        self.longueur_par_element = longueur_par_element
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.lignes: list[dict] = []        # une ligne par barre retenue, en ordre
        self.calculables: dict[str, bool] = {c: False for c in CRITERES}
        self.meta: dict = {}
        self.etat = "en_cours"              # en_cours | fini | arrete | erreur
        self.erreur: str | None = None
        # stabilite EC3, thread separe alimente EN PARALLELE de l'extraction GSA
        # par une file de torseurs. Le decoupage date de l'epoque ou chaque
        # barre coutait ~0,6 s de classeur Excel ; il ne coute plus rien
        # (~30 us) mais on le garde tel quel : c'est le contrat de `poll`
        # (`stab`, `stab_fini`) que la page consomme, et le producteur/
        # consommateur reste juste — il finit simplement tout de suite.
        self.stab: dict[int, dict] = {}     # element -> resultat de stabilite EC3
        self.torseurs: queue.Queue = queue.Queue()  # (eid, entree|None, erreur|None) ; None = fin
        self.stab_fini = False
        self.stab_erreur: str | None = None


ELU_JOBS: dict[str, JobElu] = {}
ELU_JOBS_LOCK = threading.Lock()


def _extraire(job: JobElu) -> None:
    """Thread GSA : ouvre + analyse une fois, puis extrait le groupe par paquets
    de barres — efforts et contraintes derivees sur TOUTES les permutations de
    l'enveloppe ELU.

    Le bilan ELS (criteres nodaux du modele) est calcule UNE FOIS, hors de la
    boucle par paquets : il porte sur des noeuds nommes, pas sur les barres du
    groupe — il ne depend donc pas du groupe etudie et n'a pas de colonne dans
    le tableau par barre. Il est rendu dans `meta["els"]`.

    Ne leve jamais : les echecs sont stockes dans job.erreur."""
    try:
        chemin = MODEL_DIR / Path(job.nom).name
        if not chemin.exists():
            raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
        progres("elu", "copie et ouverture du modèle (GsaAPI)…")
        with GsaModel(chemin) as m:
            m.check_analysis_setup()
            refs = refs_elu_els(m, job.elu, job.els)
            progres("elu", "analyse GSA du modèle…")
            timings = m.analyse()
            if not all(t["ok"] for t in timings):
                raise DimensionnementError("Analyse GSA en échec sur le modèle actuel.")

            try:
                portee_m = portee(m)        # information du resume, plus un critere
            except DimensionnementError:
                portee_m = None

            criteres_service = _criteres_els(m, job.reglages_els)

            sections = sections_acier(
                m, fy_Pa=None if job.nuance_modele else job.fy_Pa, source_av="gsa")
            voulues = set(job.sections or [])
            elements = sorted(
                (e for e in m.elements()
                 if not e["factice"] and e["propriete"] in sections
                 and e["type"] in TYPES_1D
                 and (not voulues or e["propriete"] in voulues)),
                key=lambda e: e["element"])
            if not elements:
                raise DimensionnementError(
                    "Aucune barre acier dans ce groupe (sections non aciers, "
                    "éléments factices ou type d'élément sans torseur).")
            nuances_MPa = sorted({round(s["fy_Pa"] / 1e6) for s in sections.values()
                                  if s.get("fy_Pa")})
            nuance = _nuance_acier(m.materials())   # pour la stabilite EC3 (Predim)

            resultat = m._result(refs["ELU"])

            # etiquetage des permutations sur une barre temoin : la meme
            # combinaison ELU s'applique a tout le modele, donc le meme
            # decoupage en sous-combinaisons vaut pour toutes les barres
            progres("elu", "étiquetage des permutations de l'enveloppe…")
            temoin = elements[0]["element"]
            efforts0 = efforts_par_permutation(resultat, str(temoin), POSITIONS) \
                .get(temoin)
            if efforts0 is None:
                raise DimensionnementError(
                    f"La combinaison {refs['ELU']} n'a pas de résultats sur ce modèle.")
            nperm = efforts0.shape[0]
            etiq = libelles_permutations(m, int(refs["ELU"][1:]), temoin,
                                         nperm, POSITIONS)
            libelles = etiq["libelles"]

            # bilan ELS : UNE FOIS pour tout le modele (criteres nodaux,
            # independants du groupe etudie et des barres extraites plus bas)
            progres("elu", "vérification des critères ELS (nœuds nommés)…")
            els = _bilan_els(m, refs.get("ELS"), criteres_service,
                             _libelles_els(m, refs.get("ELS"), temoin, POSITIONS),
                             job.coefficient_els)

            with job.lock:
                job.meta = {
                    "total": len(elements), "elu": refs["ELU"],
                    "els": els,
                    "nb_perm": nperm, "libelles": libelles,
                    "libelles_valides": etiq["valide"],
                    "nuance_modele": job.nuance_modele,
                    "fy_MPa": round(job.fy_Pa / 1e6, 1) if job.fy_Pa else None,
                    "coefficient": job.coefficient,
                    "coefficient_els": job.coefficient_els,
                    "coefficient_stabilite": job.coefficient_stabilite,
                    "nuances_MPa": nuances_MPa,
                    "criteres": list(CRITERES), "critere_base": CRITERE_BASE,
                    "criteres_actifs": list(job.criteres_actifs),
                    "libelles_criteres": LIBELLES,
                    "portee_m": portee_m,
                }

            for paquet in _paquets(elements):
                if job.stop.is_set():
                    break
                sel = " ".join(str(e["element"]) for e in paquet)
                efforts = efforts_par_permutation(resultat, sel, POSITIONS)
                # contraintes derivees : source du von Mises (cf. commun/criteres.py)
                try:
                    derivees = contraintes_derivees_par_permutation(
                        resultat, sel, POSITIONS)
                except Exception:                               # noqa: BLE001
                    derivees = {}          # von Mises indisponible, le reste tient

                lignes = []
                for e in paquet:
                    eid = e["element"]
                    eff = efforts.get(eid)
                    if eff is None or eff.shape[0] != nperm:
                        continue          # barre sans resultat exploitable : ecartee
                    sec = sections[e["propriete"]]
                    der = derivees.get(eid)
                    blocs = criteres_dimensionnants(eff, der, sec)

                    ligne = {
                        "element": eid,
                        "section": e["propriete"],
                        "profil": sec.get("profil", ""),
                        "nom_section": sec.get("nom", ""),
                        "longueur_m": round(e["longueur_m"], 3),
                        "fy_MPa": round(sec["fy_Pa"] / 1e6, 1)
                                  if sec.get("fy_Pa") else None,
                        "criteres": {
                            c: _bloc_critere(blocs[c], libelles, etiq["combinaisons"],
                                             eff.shape[1], sec.get("fy_Pa"),
                                             job.coefficient)
                            for c in CRITERES},
                    }
                    lignes.append(ligne)

                    # torseur -> entree de stabilite -> file consommee par
                    # `_stabilite` : UNIQUEMENT la combinaison dimensionnante du
                    # critere ELU RETENU (parmi job.criteres_actifs), pas une
                    # enveloppe qui melangerait des permutations differentes
                    # composante par composante (cf. _torseur_dimensionnant)
                    retenu = _critere_retenu(blocs, job.criteres_actifs)
                    if retenu is not None:
                        _, bloc_gouv = retenu
                        perm_g, pos_g = bloc_gouv["perm"], bloc_gouv["position"]
                        torseur, my_dmf, mz_dmf = _torseur_dimensionnant(eff, perm_g, pos_g)
                        lib_gouv = libelles[perm_g] if perm_g < len(libelles) else f"perm{perm_g + 1:03d}"
                        bt = {"element": eid, "profil_gsa": sec.get("profil", ""),
                              "longueur_m": ligne["longueur_m"], "torseur": torseur,
                              "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                              "combinaison_gouvernante": lib_gouv,
                              "position_gouvernante_pct": positions_pct(eff.shape[1])[pos_g]}
                        # colonnes d'efforts/combinaison de la stabilite du tableau
                        # detaille (onglet Performances) — memes noms de cles que
                        # les onglets Optimisation/Opt. globale (`_prefixer`), pour
                        # que `celulesEfforts`/`celluleLieu` cote page marchent SANS
                        # code specifique (cf. app.js)
                        extra = {"combinaison": lib_gouv,
                                 **_prefixer("stab", _valeurs_torseur(eff, perm_g, pos_g))}
                        try:
                            entree_dict, note = _entrees_classeur(
                                bt, nuance, job.coefs_stabilite, job.longueur_par_element)
                            entree = {"element": eid, **entree_dict}
                            job.torseurs.put((eid, entree, None, note, extra))
                        except DimensionnementError as ex:
                            job.torseurs.put((eid, None, str(ex), None, extra))
                    else:
                        job.torseurs.put((eid, None,
                            "Aucun critère ELU actif calculable sur cette barre : "
                            "combinaison dimensionnante indéterminée.", None, None))

                with job.lock:
                    job.lignes.extend(lignes)
                    for ligne in lignes:
                        for c, bloc in ligne["criteres"].items():
                            if bloc is not None:
                                job.calculables[c] = True
                    fait = len(job.lignes)
                progres("elu", "extraction des permutations…", fait, len(elements))

        with job.lock:
            job.meta["criteres_calculables"] = dict(job.calculables)
            job.etat = "arrete" if job.stop.is_set() else "fini"
        progres("elu", "terminé")
    except BaseException as e:                                  # noqa: BLE001
        with job.lock:
            job.etat = "erreur"
            job.erreur = str(e)
        progres("elu", "terminé")
        if not isinstance(e, (DimensionnementError, ConfigurationAnalyseError,
                              FileNotFoundError, ValueError, KeyError)):
            traceback.print_exc()
    finally:
        job.torseurs.put(None)                 # sentinelle : fin pour la stabilite


def _stabilite(job: JobElu) -> None:
    """Thread de stabilite : consomme les torseurs produits par l'extraction et
    calcule les quatre taux EC3 §6.3 barre par barre (`_session_stabilite`,
    aujourd'hui `commun/stabilite_ec3`).

    Tourne en parallele de l'extraction GSA. Le decoupage en thread + file
    vient de l'epoque du classeur Excel, ou chaque barre coutait ~0,6 s ; il ne
    coute plus rien mais reste la structure la plus simple qui respecte le
    contrat de `poll` (les stabilites arrivent dans `stab`, `stab_fini` clot le
    suivi). Aucun verrou `EXCEL` : plus aucun classeur n'est ouvert ici."""
    session = None
    try:
        while True:
            item = job.torseurs.get()
            if item is None or job.stop.is_set():
                break
            eid, entree, erreur, note, extra = item
            if erreur is not None:
                with job.lock:
                    job.stab[eid] = {"element": eid, "erreur": erreur, **(extra or {})}
                continue
            if session is None:
                session = _session_stabilite()
                session.open()
            r = session.verifier(entree)
            # profil saisi a la main (note non nulle, cf. _profil_predim) :
            # signale la designation catalogue de repli utilisee — la seule
            # substitution qui subsiste, celle du classeur (section absente de
            # son onglet) n'ayant plus lieu d'etre
            if note and not r.get("erreur") and not r.get("profil_substitue"):
                r["profil_substitue"] = note
            # colonnes d'efforts/combinaison de la stabilite (tableau detaille
            # de l'onglet Performances), cf. leur calcul dans `_extraire`
            if extra:
                r.update(extra)
            with job.lock:
                job.stab[eid] = r
    except BaseException as e:                                  # noqa: BLE001
        with job.lock:
            job.stab_erreur = str(e)
        traceback.print_exc()
    finally:
        if session is not None:
            session.close()
        with job.lock:
            job.stab_fini = True


def elu_demarrer(params: dict) -> dict:
    """Demarre le calcul d'un groupe en flux et renvoie son identifiant."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    crit = params.get("criteres") or {}
    cfg = lire_config()
    fy_Pa = float(crit["fy_Pa"]) if crit.get("fy_Pa") else \
        cfg["critere_contrainte"]["fy_Pa"]
    coefficient = float(crit["coefficient"]) if crit.get("coefficient") else \
        cfg["critere_contrainte"]["coefficient"]
    coefficient_els = float(crit["coefficient_els"]) if crit.get("coefficient_els") else \
        cfg["critere_els"]["coefficient"]
    coefficient_stabilite = float(crit["coefficient_stabilite"]) if crit.get("coefficient_stabilite") else \
        cfg["critere_stabilite"]["coefficient"]
    sections = [int(s) for s in (params.get("sections") or [])] or None
    coefs_stabilite, longueur_par_element = valider_coefs(params.get("coefs") or {})
    criteres_actifs = [str(c) for c in (params.get("criteres_actifs") or [])]
    job = JobElu(nom, params.get("elu") or "", params.get("els") or "",
                 sections, fy_Pa, coefficient,
                 params.get("criteres_els") or {},
                 bool(params.get("nuance_modele")),
                 coefs_stabilite, longueur_par_element, criteres_actifs,
                 coefficient_els, coefficient_stabilite)
    jid = uuid.uuid4().hex
    with ELU_JOBS_LOCK:
        for k in [k for k, j in ELU_JOBS.items() if j.etat != "en_cours"]:
            del ELU_JOBS[k]
        ELU_JOBS[jid] = job
    GSA.soumettre(_extraire, job)
    threading.Thread(target=_stabilite, args=(job,),
                     daemon=True, name=f"stab-{jid[:8]}").start()
    return {"job": jid, "modele": chemin.name}


def elu_etat(jid: str, depuis: int) -> dict:
    """Etat d'un job : nouvelles lignes depuis `depuis`, stabilites connues,
    meta et statut. N'utilise PAS le thread GSA (lecture d'etat partage)."""
    with ELU_JOBS_LOCK:
        job = ELU_JOBS.get(jid)
    if job is None:
        raise DimensionnementError("Calcul inconnu ou expiré.")
    with job.lock:
        return {"lignes": job.lignes[depuis:], "recus": len(job.lignes),
                "stab": {str(k): v for k, v in job.stab.items()},
                "meta": job.meta, "etat": job.etat, "erreur": job.erreur,
                "stab_fini": job.stab_fini, "stab_erreur": job.stab_erreur}


def elu_arreter(jid: str) -> dict:
    """Demande l'arret d'un job (coupe entre deux paquets de barres)."""
    with ELU_JOBS_LOCK:
        job = ELU_JOBS.get(jid)
    if job is not None:
        job.stop.set()
    return {"ok": True}


# ============================================================================
#  OPTIMISATION — reduire la section d'UN groupe (catalogue, meme categorie)
# ============================================================================
def _nom_predim_depuis_catalogue(feuille: str, nom: str) -> tuple[str, str]:
    """Designation catalogue -> (onglet, designation) du classeur Predim.

    La designation ne change JAMAIS : le classeur est rempli depuis ce meme
    catalogue et en garde les noms (un tube carre y est 'SHS70x70x8' dans
    l'onglet RHS). Seul l'onglet peut differer du prefixe du nom, ce dont
    `feuille` tient deja compte (cf. `_famille_catalogue`, dont le remap
    ONGLET_PREDIM vient de `commun/stabilite_ec3/section_catalogue.py`, et
    la note de `_profil_predim` sur le renommage SHS -> RHS retire)."""
    return feuille, nom


class JobOptim:
    """Etat partage entre le thread GSA (evaluation ELU/ELS, PUIS stabilite
    EC3 en ligne pour les candidats qui passent — tout dans `_extraire_optim`,
    pas de thread Excel separe contrairement a `JobElu`) et les polls de la
    page. `stab`/`lock`/`stop`/`stab_fini`/`stab_erreur` gardent les memes
    noms que `JobElu` pour que la page les lise de la meme maniere."""

    def __init__(self, nom: str, elu: str, els: str,
                 section_id: int,
                 fy_Pa: float | None, coefficient: float,
                 reglages_els: dict | None, nuance_modele: bool,
                 coefs_stabilite: dict | None = None,
                 longueur_par_element: bool = False,
                 stabilite_approfondie: bool = False,
                 avec_stabilite: bool = True,
                 coefficient_els: float = 1.0,
                 coefficient_stabilite: float = 1.0,
                 autres_familles: dict[int, dict] | None = None,
                 reglages_stab_globale: dict | None = None,
                 avec_stab_globale: bool = True):
        self.nom = nom
        self.elu = elu
        self.els = els
        self.section_id = section_id        # UNE section GSA : le groupe optimise
        self.fy_Pa = fy_Pa
        self.coefficient = coefficient
        self.coefficient_els = coefficient_els
        self.coefficient_stabilite = coefficient_stabilite
        self.reglages_els = reglages_els or {}
        # longueurs de flambement/deversement des criteres de stabilite
        # GLOBAUX (elements nommes instab_bar_X, cf. commun/stabilite_globale.py),
        # saisies dans l'encadre du meme nom de l'onglet Criteres — MEME
        # convention que reglages_els : la page ne transmet que les reglages,
        # le modele reste la seule source de verite sur quels criteres existent.
        self.reglages_stab_globale = reglages_stab_globale or {}
        self.nuance_modele = nuance_modele
        self.coefs_stabilite = coefs_stabilite or {}
        self.longueur_par_element = longueur_par_element
        # case « prendre en compte » de l'encadre Instabilite : False = aucune
        # verification EC3 6.3 (aucun classeur Excel ouvert), le verdict d'un
        # candidat se limite alors a ELU + ELS. Seuls les criteres de STABILITE
        # sont concernes : ELU et ELS restent verifies dans tous les cas.
        self.avec_stabilite = avec_stabilite
        # case « prendre en compte » PROPRE aux criteres de stabilite GLOBAUX
        # (encadre du meme nom) — INDEPENDANTE de `avec_stabilite` : on peut
        # verifier la stabilite par barre sans les criteres globaux, ou
        # l'inverse (ex. modele sans stabilite par barre calculable mais avec
        # une membrure continue a surveiller).
        self.avec_stab_globale = avec_stab_globale
        # stabilite EC3 : False (defaut) = seulement la barre gouvernant l'ELU
        # du groupe, a SA case dimensionnante (rapide, 1 verification/candidat) ;
        # True = TOUTES les barres du groupe, sur TOUTES leurs permutations ET
        # TOUTES leurs positions -- exhaustif (cf. _extraire_optim)
        self.stabilite_approfondie = stabilite_approfondie
        # liste, par la page, des AUTRES familles acier du modele a surveiller :
        # {section_id: {"elu": bool, "stabilite": bool, "coefs": dict}}. Alleger
        # le groupe REDISTRIBUE les efforts sur tout le modele (la reanalyse GSA
        # est reelle), donc une autre famille deja limite peut devenir
        # insuffisante — sans cette verification, rien ne le signale. Ne cocher
        # AUCUNE famille ne se justifie que sur une structure ISOSTATIQUE, ou
        # cette redistribution n'existe pas.
        # ELU : meme critere que le groupe, sur les efforts (redistribues) de
        # la famille, SANS toucher a sa section.
        # Stabilite : EC3 6.3 exhaustif ou rapide selon `stabilite_approfondie`
        # comme pour le groupe, avec ses PROPRES longueurs de flambement/
        # deversement (`coefs`, memes cles io_map que `coefs_stabilite` du
        # groupe, sortie de `valider_coefs`) — a defaut, meme repli que
        # `verifier_barre` : longueur = portee de la barre (cf. `_entrees_classeur`).
        # Une famille absente de ce dict (ou sans le module concerne) n'est PAS
        # verifiee sur ce critere.
        self.autres_familles = autres_familles or {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.candidats: list[dict] = []     # une ligne par section catalogue plus legere
        self.meta: dict = {}
        self.etat = "en_cours"
        self.erreur: str | None = None
        self.stab: dict[str, dict] = {}     # nom candidat -> resultat stabilite EC3 (pire barre)
        self.stab_fini = False
        self.stab_erreur: str | None = None
        # message si la boucle s'est arretee d'elle-meme (SEUIL_KO_CONSECUTIFS
        # atteint) plutot que d'avoir epuise tous les candidats ou avoir ete
        # arretee par l'utilisateur (job.stop) — cf. _extraire_optim
        self.arret_auto: str | None = None
        # {element: longueur_m} de TOUTES les barres du groupe — rempli une
        # fois par `_extraire_optim` (la longueur ne depend pas du candidat),
        # sert UNIQUEMENT a `ouvrir_excel_candidat` (bouton Excel du detail
        # optimisation) pour reconstruire les entrees du classeur SANS rouvrir
        # GSA. `nuance`, meme role, ajoutee a `job.meta` (cf. _extraire_optim).
        self.longueurs: dict[int, float] = {}
        # {nom de section candidate: cout en kg} — l'ordonnee du graphique de
        # l'onglet (cf. `_cout_candidat_optim`). Dict a part, renvoye ENTIER a
        # chaque sondage comme `stab` : le cout n'est connu qu'APRES la
        # verification de stabilite, donc apres l'envoi du candidat lui-meme
        # (`job.candidats[depuis:]`, par tranche). None = rien a tracer.
        self.couts: dict[str, float | None] = {}


OPTIM_JOBS: dict[str, JobOptim] = {}
OPTIM_JOBS_LOCK = threading.Lock()


def _cout_candidat_optim(job: JobOptim, masse_kg: float, ligne: dict,
                         stab: dict | None) -> float | None:
    """Cout (`commun/opti/cout.py`) d'UN candidat de l'onglet Optimisation —
    l'ordonnee de son graphique, pendant exact de `_CtxGlobal.cout` pour
    l'Opt. globale (memes parametres `PARAMS_COUT`, meme normalisation).

    `masse_kg` : masse du GROUPE avec la section essayee (masse lineique x
    longueur totale de ses barres), pas celle du modele entier — c'est le
    perimetre que cet onglet optimise, et donc la grandeur a laquelle le
    graphique compare le depart. Un candidat qui verifie TOUT a K = 0, donc
    un cout EXACTEMENT egal a cette masse ; des qu'un taux depasse, la
    penalite lissee de `cout.py` le fait monter — d'autant plus vite que le
    depassement est grand (c'est ce qui fait « exploser » les configurations
    qui ne passent pas, au lieu de les laisser au niveau de leur seule masse).

    Taux normalises PAR LEUR PROPRE COEFFICIENT (`taux / coefficient`), meme
    raison que `_CtxGlobal.cout` : la penalite demarre a taux = 1 alors que le
    verdict `ok` de l'appli demarre au coefficient de marge (souvent 0,9) —
    sans cette normalisation, un candidat DEJA refuse afficherait un cout sans
    aucune penalite.

    Entrent dans le cout : l'ELU du groupe et des autres familles surveillees,
    l'ELS global, la stabilite EC3 par barre (groupe + autres familles) quand
    elle a ete verifiee, et — depuis le 12/10/2026 — la stabilite GLOBALE
    (instab_bar_X, `stab["globales"]`), un terme par critere, meme convention
    que l'Opt. globale.

    Renvoie None si meme le taux ELU manque (analyse GSA en echec, section
    introuvable) : il n'y a alors rien a tracer, le point est ecarte du
    graphique plutot que dessine a une valeur inventee."""
    if ligne.get("taux_elu") is None:
        return None
    coef_elu = job.coefficient or 1.0
    coef_stab = job.coefficient_stabilite or 1.0
    coef_els = job.coefficient_els or 1.0

    taux_elu = [ligne["taux_elu"] / coef_elu]
    if ligne.get("taux_elu_autres") is not None:
        taux_elu.append(ligne["taux_elu_autres"] / coef_elu)

    taux_stab: list[float] = []
    if job.avec_stabilite and stab:
        if stab.get("taux_stabilite") is not None:
            taux_stab.append(stab["taux_stabilite"] / coef_stab)
        autres = stab.get("autres") or {}
        if autres.get("taux_stabilite") is not None:
            taux_stab.append(autres["taux_stabilite"] / coef_stab)

    taux_els = [ligne["taux_els"] / coef_els] if ligne.get("taux_els") is not None else []

    taux_stab_glob = (_taux_stab_globale_normalises((stab.get("globales") or {}).get("resultats"))
                      if job.avec_stab_globale and stab else [])

    resultat = cout_configuration(masse_kg, taux_elu, taux_stab, taux_els, PARAMS_COUT,
                                  taux_stab_glob)
    return round(resultat["cout_kg"], 1)


def _taux_stab_globale_normalises(resultats: list[dict] | None) -> list[float]:
    """Taux des criteres de stabilite GLOBALE (sortie de
    `_verifier_critere_stab_globale`, un dict par critere instab_bar_X),
    chacun divise par SON seuil (`coefficient_effectif`) — la penalite de
    `cout.py` demarre a 1, comme pour les autres taux. Les criteres en erreur
    ou sans taux lisible sont ignores : ils rendent deja le verdict
    indetermine, le cout n'a pas a inventer de valeur."""
    return [r["taux_stabilite"] / (r.get("coefficient_effectif") or 1.0)
            for r in (resultats or [])
            if not r.get("erreur") and r.get("taux_stabilite") is not None]


def _extraire_optim(job: JobOptim) -> None:
    """Thread GSA : pour CHAQUE section catalogue plus legere que la section
    actuelle, MODIFIE REELLEMENT la propriete de section du groupe dans la
    copie de travail GSA (`GsaModel.set_section_profile`, meme mecanique que
    `commun/algo_opti`), RELANCE L'ANALYSE, puis reextrait les efforts (ELU)
    de ce groupe pour determiner, PAR BARRE, la combinaison dimensionnante de
    chaque critere — EXACTEMENT la meme methode que l'onglet Performances
    (`_critere_retenu`) — et reevalue les criteres ELS du modele sur les
    deplacements frais des noeuds nommes (`_bilan_els`, GLOBAL : ils portent
    sur la structure entiere, pas sur le groupe optimise, mais changent bien
    avec la section testee puisque la raideur change),
    plutot que de recalculer des taux sur les efforts de la section actuelle
    (ancienne approche, sans reanalyse — abandonnee sur demande explicite :
    dans une structure hyperstatique, changer la raideur d'un groupe
    redistribue reellement les efforts, ce qu'une simple recombinaison de
    caracteristiques de section ne peut pas reproduire).

    L'instabilite (EC3 6.3) n'entre dans le verdict que si la case « prendre
    en compte » de l'encadre Instabilite est cochee (`job.avec_stabilite`) :
    decochee, aucun classeur Excel n'est ouvert et un candidat est retenu sur
    ELU + ELS seuls — beaucoup plus rapide, mais le flambement et le
    deversement ne sont alors PAS verifies.

    Les candidats qui passent ELU ET ELS voient leur stabilite EC3 verifiee
    (demande explicite) pour TOUTES les barres du groupe, pas seulement la
    plus sollicitee en ELU : le taux de stabilite depend de N, de la
    distribution My/Mz et des longueurs de flambement/deversement, pas
    seulement du taux de contrainte — la barre gouvernante peut differer de
    celle qui gouverne l'ELU. Fait de maniere SYNCHRONE, en ligne dans cette
    meme boucle (pas de thread separe comme pour l'onglet Performances
    `_stabilite`) : plus simple a raisonner, et le cout supplementaire n'est
    paye que pour les candidats qui passent deja ELU/ELS (peu nombreux en
    pratique, cf. arret sur `SEUIL_KO_CONSECUTIFS`). Une seule session de
    stabilite pour tout le job (`session`, ouverte au premier besoin, fermee
    dans le `finally`) — depuis la bascule vers `commun/stabilite_ec3` elle
    n'ouvre plus rien et ne prend plus de verrou.

    BEAUCOUP plus couteux que l'ancienne version : une analyse GSA complete
    est relancee PAR CANDIDAT (pas seulement une fois pour la section de
    depart). Le bouton Arreter (`job.stop`) reste verifie entre deux
    candidats et entre deux barres de la verification de stabilite."""
    session = None
    try:
        chemin = MODEL_DIR / Path(job.nom).name
        if not chemin.exists():
            raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
        progres("optim", "copie et ouverture du modèle (GsaAPI)…")
        with GsaModel(chemin) as m:
            m.check_analysis_setup()
            refs = refs_elu_els(m, job.elu, job.els)
            progres("optim", "analyse GSA du modèle (section actuelle)…")
            timings = m.analyse()
            if not all(t["ok"] for t in timings):
                raise DimensionnementError("Analyse GSA en échec sur le modèle actuel.")

            criteres_service = _criteres_els(m, job.reglages_els)
            # criteres de stabilite GLOBAUX (elements nommes instab_bar_X,
            # cf. commun/stabilite_globale.py) : decouverts une fois, comme
            # les criteres ELS — verifies a CHAQUE candidat plus bas (leurs
            # efforts changent avec la redistribution), cf. le bloc a cote de
            # celui des « autres familles ».
            criteres_globales = _stab_globale_du_modele(m, job.reglages_stab_globale)

            sections = sections_acier(
                m, fy_Pa=None if job.nuance_modele else job.fy_Pa, source_av="gsa")
            sec_actuelle = sections.get(job.section_id)
            if sec_actuelle is None:
                raise DimensionnementError(
                    "Section du groupe introuvable ou non acier — choisir un "
                    "groupe acier avant de lancer l'optimisation.")
            elements = sorted(
                (e for e in m.elements()
                 if not e["factice"] and e["propriete"] == job.section_id
                 and e["type"] in TYPES_1D),
                key=lambda e: e["element"])
            if not elements:
                raise DimensionnementError("Aucune barre acier dans ce groupe.")
            ids = [e["element"] for e in elements]
            sel = " ".join(str(i) for i in ids)

            # AUTRES familles acier du modele, pour la liste a cocher de la
            # page (ELU/stabilite independants par famille, cf. job.autres_familles) :
            # elles ne changent pas de section, mais leurs efforts changent a
            # chaque candidat (redistribution).
            familles_autres_toutes = _familles_acier(m, sections)
            familles_autres_toutes.pop(job.section_id, None)
            selection_autres = job.autres_familles
            ids_elu_autres = {sid for sid, sel_f in selection_autres.items()
                              if sel_f.get("elu") and sid in familles_autres_toutes}
            ids_stab_autres = {sid for sid, sel_f in selection_autres.items()
                               if sel_f.get("stabilite") and sid in familles_autres_toutes}
            # union : barres dont il faut suivre les efforts a chaque candidat
            # (une famille peut n'etre cochee que pour l'un des deux criteres)
            autres = sorted(
                (e for e in m.elements()
                 if not e["factice"] and e["type"] in TYPES_1D
                 and e["propriete"] != job.section_id
                 and e["propriete"] in (ids_elu_autres | ids_stab_autres)),
                key=lambda e: e["element"])
            sel_autres = " ".join(str(e["element"]) for e in autres)
            propriete_autres = {e["element"]: e["propriete"] for e in autres}
            longueurs_autres = {e["element"]: round(e["longueur_m"], 3) for e in autres}
            # profil famille/nom de chaque autre barre POUR LA STABILITE,
            # fige une fois pour toutes : leur section, elle, ne change jamais
            # (contrairement a celle du groupe optimise, testee candidat par
            # candidat) — non transposable (None) = barre ignorée en stabilite
            profil_autres_stab: dict[int, tuple[str, str]] = {}
            for e in autres:
                if e["propriete"] not in ids_stab_autres:
                    continue
                try:
                    fam_p, nom_p, _ = _profil_predim(sections[e["propriete"]].get("profil", ""))
                    profil_autres_stab[e["element"]] = (fam_p, nom_p)
                except DimensionnementError:
                    continue

            longueurs = {e["element"]: round(e["longueur_m"], 3) for e in elements}
            job.longueurs = longueurs
            temoin = elements[0]["element"]

            feuille, forme = _famille_catalogue(sec_actuelle.get("profil", ""))
            if feuille is None:
                raise DimensionnementError(
                    "Optimisation indisponible pour ce profil : "
                    f"{sec_actuelle.get('profil', '')!r} — aucun catalogue de "
                    "sections comparables (formes ouvertes saisies à la main : "
                    "I, cornières... non transposables).")

            nuance = _nuance_acier(m.materials())
            fy_force = None if job.nuance_modele else job.fy_Pa

            # etiquetage sur la section ACTUELLE, avant toute modification —
            # le nombre de permutations et leur decoupage en sous-combinaisons
            # ne dependent QUE de la structure de l'enveloppe (definition de la
            # combinaison), jamais de la raideur des barres : valable pour
            # tous les candidats, pas la peine de le refaire a chaque tour.
            # Sert aussi a noter, dans le classeur Predim (C2/C3), la
            # combinaison et la position dont proviennent les efforts saisis
            # (cf. _entrees_classeur).
            resultat0 = m._result(refs["ELU"])
            efforts0 = efforts_par_permutation(resultat0, str(temoin), POSITIONS).get(temoin)
            nb_perm = efforts0.shape[0] if efforts0 is not None else 0
            libelles_elu = libelles_permutations(
                m, int(refs["ELU"][1:]), temoin, nb_perm, POSITIONS)["libelles"]
            # meme argument pour l'ELS : l'expansion d'une enveloppe ne depend
            # que de sa definition, jamais de la raideur des barres
            libelles_els = _libelles_els(m, refs.get("ELS"), temoin, POSITIONS)

            # propriete DEDIEE au groupe : on la mute a chaque candidat sans
            # jamais toucher aux autres groupes du modele — meme garde-fou que
            # `commun/algo_opti` (le groupe appv2 = une propriete de section,
            # deja exclusive par construction, mais section_dediee reste le
            # point d'entree standard du projet pour muter une section).
            prop_id = m.section_dediee(ids, nom=f"Optim {sec_actuelle.get('nom', '')}")

            aire_actuelle = sec_actuelle.get("aire_m2") or 0.0
            catalogue = charger_catalogue(feuille)
            candidats_rows = sorted(
                (r for r in catalogue if float(r["aire_m2"] or 0) < aire_actuelle),
                key=lambda r: -float(r["masse_kg_m"]))       # plus proche de l'actuelle d'abord

            # masse actuelle EQUIVALENTE (aire x densite acier) : la section
            # affectee dans GSA n'a pas forcement de masse catalogue (profil
            # 'STD ...' saisi a la main) — l'aire, elle, vient toujours de GSA.
            # Sert de reference pour le poids gagne par candidat et sur tout
            # le groupe (barre x longueur totale des elements du groupe).
            masse_actuelle_kg_m = aire_actuelle * DENSITE_ACIER_KG_M3
            longueur_totale_m = sum(longueurs.values())

            with job.lock:
                job.meta = {
                    "section_actuelle": sec_actuelle.get("profil"),
                    "nom_actuel": sec_actuelle.get("nom"),
                    "aire_actuelle_m2": aire_actuelle,
                    "masse_actuelle_kg_m": round(masse_actuelle_kg_m, 2),
                    "longueur_totale_m": round(longueur_totale_m, 2),
                    # plafond du graphique en COUT (cf. `_cout_candidat_optim`
                    # et `dessinerGrapheOptim`) : la masse du groupe AVANT
                    # optimisation. C'est exactement le cout de l'etat de
                    # depart quand celui-ci verifie tout (K = 0 -> cout =
                    # masse), le cas normal — on part d'une section jugee
                    # bonne pour chercher plus leger. Si l'etat de depart ne
                    # verifiait PAS, son vrai cout serait plus haut : le
                    # plafond reste alors volontairement plus severe, ce qui
                    # ne masque que des candidats deja au-dessus de la masse
                    # actuelle (aucun interet pour un allegement).
                    "cout_initial_kg": round(masse_actuelle_kg_m * longueur_totale_m, 1),
                    "feuille_catalogue": feuille, "forme": forme,
                    "nb_candidats": len(candidats_rows),
                    "nb_barres": len(elements), "nb_perm": nb_perm,
                    "coefficient": job.coefficient,
                    "coefficient_els": job.coefficient_els,
                    "coefficient_stabilite": job.coefficient_stabilite,
                    "els_combinaison": refs.get("ELS"),
                    "criteres_els": criteres_service,
                    "fy_MPa": round(sec_actuelle.get("fy_Pa") / 1e6, 1)
                              if sec_actuelle.get("fy_Pa") else None,
                    "avec_stabilite": job.avec_stabilite,
                    "avec_stab_globale": job.avec_stab_globale,
                    "stabilite_approfondie": job.stabilite_approfondie,
                    "nb_barres_autres_elu": sum(1 for e in autres
                                               if e["propriete"] in ids_elu_autres),
                    "nb_barres_autres_stab": sum(1 for e in autres
                                                if e["propriete"] in ids_stab_autres),
                    # liste de TOUTES les autres familles acier (cochees ou
                    # non) : la page en a besoin pour redessiner la liste a
                    # cocher meme sans re-sonder le resume
                    "autres_familles": [
                        {"section": sid, "nom": f["nom"], "profil": f["profil_initial"],
                         "nb_barres": len(f["elements"]),
                         "elu": sid in ids_elu_autres, "stabilite": sid in ids_stab_autres}
                        for sid, f in sorted(familles_autres_toutes.items())],
                    # nuance du modele (lue une fois, valable pour tous les
                    # candidats) : sert a `ouvrir_excel_candidat`, qui pre-remplit
                    # le classeur SANS rouvrir GSA — cf. son docstring
                    "nuance": nuance,
                    # criteres de stabilite globaux declares dans le modele
                    # (nom, longueur totale, longueurs effectives) — la page
                    # en a besoin pour l'entete de la colonne du detail, meme
                    # avant le premier candidat verifie
                    "criteres_stab_globale": [
                        {"nom": c["nom"], "actif": c["actif"], "probleme": c.get("probleme"),
                         "longueur_totale_m": c.get("longueur_totale_m")}
                        for c in criteres_globales],
                }

            ko_consecutifs = 0
            for i_r, row in enumerate(candidats_rows):
                if job.stop.is_set():
                    break
                nom_gsa = row.get("profil_gsa") or row["nom"]
                progres("optim", f"{row['nom']} : modification du modèle + analyse GSA…",
                        i_r, len(candidats_rows))

                m.set_section_profile(prop_id, nom_gsa)
                timings = m.analyse()
                masse_gagnee_kg_m = masse_actuelle_kg_m - float(row["masse_kg_m"])
                base_ligne = {
                    "nom": row["nom"], "profil_gsa": nom_gsa,
                    "masse_kg_m": float(row["masse_kg_m"]),
                    # aire de la section essayee : colonne du tableau detaille
                    # (cote sortie), a cote de la reduction en pourcentage
                    "aire_m2": float(row["aire_m2"] or 0.0),
                    "reduction_pct": round(100.0 * (1.0 - float(row["aire_m2"]) / aire_actuelle), 1)
                                     if aire_actuelle else None,
                    "masse_gagnee_kg_m": round(masse_gagnee_kg_m, 2),
                    "masse_gagnee_kg_total": round(masse_gagnee_kg_m * longueur_totale_m, 1),
                }
                if not all(t["ok"] for t in timings):
                    with job.lock:
                        job.candidats.append({**base_ligne, "taux_elu": None,
                            "critere_elu": None, "signe_elu": None,
                            "combinaison_elu": None, "element_gouvernant": None,
                            **_prefixer("elu", _EFFORT_VIDE),
                            "taux_els": None, "critere_els": None,
                            "combinaison_els": None, "noeud_gouvernant_els": None,
                            "verdict_elu_els": False,
                            "erreur": "Analyse GSA en échec avec cette section."})
                        job.couts[row["nom"]] = None
                    ko_consecutifs += 1
                    if ko_consecutifs >= SEUIL_KO_CONSECUTIFS:
                        with job.lock:
                            job.arret_auto = (
                                f"{SEUIL_KO_CONSECUTIFS} sections consécutives en échec — "
                                "arrêt automatique (les plus légères ne feraient "
                                "vraisemblablement pas mieux).")
                        break
                    continue

                sections_c = sections_acier(m, fy_Pa=fy_force, source_av="gsa")
                sec_c = sections_c.get(prop_id)
                if sec_c is None:
                    with job.lock:
                        job.candidats.append({**base_ligne, "taux_elu": None,
                            "critere_elu": None, "signe_elu": None,
                            "combinaison_elu": None, "element_gouvernant": None,
                            **_prefixer("elu", _EFFORT_VIDE),
                            "taux_els": None, "critere_els": None,
                            "combinaison_els": None, "noeud_gouvernant_els": None,
                            "verdict_elu_els": False,
                            "erreur": "Section candidate introuvable après modification du modèle."})
                        job.couts[row["nom"]] = None
                    ko_consecutifs += 1
                    if ko_consecutifs >= SEUIL_KO_CONSECUTIFS:
                        with job.lock:
                            job.arret_auto = (
                                f"{SEUIL_KO_CONSECUTIFS} sections consécutives en échec — "
                                "arrêt automatique (les plus légères ne feraient "
                                "vraisemblablement pas mieux).")
                        break
                    continue

                # meme sequence que _extraire, restreinte a ce groupe : efforts
                # ELU non reduits, sur l'analyse FRAICHE de cette section
                # candidate
                resultat = m._result(refs["ELU"])
                efforts = efforts_par_permutation(resultat, sel, POSITIONS)
                efforts = {eid: e for eid, e in efforts.items() if e.size}
                nperm = next(iter(efforts.values())).shape[0] if efforts else 0

                # criteres de service, sur les deplacements FRAIS des noeuds
                # nommes : globaux (toute la structure), donc hors de la boucle
                # par barre ci-dessous
                els_candidat = _bilan_els(m, refs.get("ELS"), criteres_service,
                                          libelles_els, job.coefficient_els)

                # combinaison dimensionnante ELU (combine/torsion/cisaillement —
                # jamais von Mises : indisponible sans derivees GSA, non
                # extraites ici par economie, cf. contraintes_derivees_par_permutation),
                # MAX sur les barres du groupe.
                # `elu_par_barre` garde le detail de CHAQUE barre (pas
                # seulement la gouvernante) : necessaire plus bas pour
                # verifier la stabilite de TOUTES les barres, pas seulement
                # celle qui gouverne l'ELU (cf. docstring de la fonction).
                elu_par_barre: dict[int, dict] = {}
                taux_elu_max, elem_gouv, critere_gouv, signe_gouv = 0.0, None, None, None
                perm_gouv = pos_gouv = None
                for e in elements:
                    eid = e["element"]
                    eff = efforts.get(eid)
                    if eff is not None and eff.shape[0] == nperm:
                        blocs = criteres_dimensionnants(eff, None, sec_c)
                        retenu = _critere_retenu(blocs, CRITERES_OPTIM)
                        if retenu is not None:
                            c, b = retenu
                            elu_par_barre[eid] = {"critere": c, "perm": b["perm"],
                                "position": b["position"], "eff": eff, "signe": b.get("signe"),
                                "taux": b["taux"]}
                            if b["taux"] > taux_elu_max:
                                taux_elu_max, elem_gouv, critere_gouv = b["taux"], eid, c
                                perm_gouv, pos_gouv, signe_gouv = b["perm"], b["position"], b.get("signe")

                # ELU/stabilite des AUTRES familles cochees : meme critere que
                # pour le groupe, mais CHAQUE barre garde sa propre section
                # (inchangee) — seuls ses efforts ont bouge. `autres_par_barre`
                # garde le detail de CHAQUE barre suivie (ELU et/ou stabilite),
                # pas seulement la gouvernante — necessaire plus bas pour
                # verifier la stabilite de barres qui ne gouvernent pas l'ELU.
                autres_par_barre: dict[int, dict] = {}
                taux_autres, elem_autres, critere_autres, famille_autres = None, None, None, None
                if autres:
                    efforts_autres = efforts_par_permutation(resultat, sel_autres, POSITIONS)
                    pire_autres = 0.0
                    for e in autres:
                        eid_a = e["element"]
                        eff_a = efforts_autres.get(eid_a)
                        if eff_a is None or not eff_a.size:
                            continue
                        retenu_a = _critere_retenu(
                            criteres_dimensionnants(eff_a, None, sections[e["propriete"]]),
                            CRITERES_OPTIM)
                        if retenu_a is None:
                            continue
                        c_a, b_a = retenu_a
                        autres_par_barre[eid_a] = {"critere": c_a, "perm": b_a["perm"],
                            "position": b_a["position"], "eff": eff_a, "taux": b_a["taux"]}
                        if e["propriete"] in ids_elu_autres and b_a["taux"] > pire_autres:
                            pire_autres = b_a["taux"]
                            elem_autres, critere_autres = eid_a, c_a
                            famille_autres = (sections[e["propriete"]].get("nom")
                                             or f"section {e['propriete']}")
                    if ids_elu_autres:
                        taux_autres = round(pire_autres, 4)

                taux_els_candidat = els_candidat["taux"]
                els_gouv = els_candidat["gouvernant"]

                combinaison_elu = None
                if perm_gouv is not None:
                    combinaison_elu = libelles_elu[perm_gouv] if perm_gouv < len(libelles_elu) \
                        else f"perm{perm_gouv + 1:03d}"
                # torseur (N, Vy, Vz, Mxx, My, Mz) de LA case dimensionnante —
                # colonnes d'efforts du tableau detaille, a cote de la
                # combinaison et de la barre gouvernantes deja affichees
                effort_elu = (_valeurs_torseur(elu_par_barre[elem_gouv]["eff"],
                                               perm_gouv, pos_gouv)
                             if elem_gouv is not None else _EFFORT_VIDE)

                # gouvernant REEL du perimetre verifie : le groupe optimise si
                # sa contrainte est la plus haute, sinon l'autre famille — sans
                # ca, le tableau ne montre que la barre du groupe meme quand
                # une autre famille est plus sollicitee (source de confusion :
                # "la case marche" mais son resultat restait invisible).
                if taux_autres is not None and taux_autres > taux_elu_max:
                    taux_elu_perimetre, element_gouvernant_perimetre = taux_autres, elem_autres
                    critere_elu_perimetre = critere_autres
                    famille_gouvernante_perimetre = famille_autres
                else:
                    taux_elu_perimetre = round(taux_elu_max, 4)
                    element_gouvernant_perimetre = elem_gouv
                    critere_elu_perimetre = critere_gouv
                    famille_gouvernante_perimetre = None       # None = le groupe optimise

                ok_elu = taux_elu_max <= job.coefficient
                # aucun critere de service verifiable (modele sans noeud nomme
                # ELS_*) : le candidat n'est pas recale pour autant
                ok_els = taux_els_candidat is None or taux_els_candidat <= job.coefficient_els
                # meme seuil que le groupe : c'est le meme critere de contrainte
                ok_autres = taux_autres is None or taux_autres <= job.coefficient
                ligne = {
                    **base_ligne,
                    "taux_elu": round(taux_elu_max, 4), "critere_elu": critere_gouv,
                    "signe_elu": signe_gouv, "combinaison_elu": combinaison_elu,
                    "element_gouvernant": elem_gouv,
                    **_prefixer("elu", effort_elu),
                    "taux_els": taux_els_candidat,
                    "critere_els": els_gouv["nom"] if els_gouv else None,
                    "combinaison_els": els_gouv["libelle"] if els_gouv else None,
                    "noeud_gouvernant_els": els_gouv["noeud"] if els_gouv else None,
                    "criteres_els": els_candidat["criteres"],
                    "taux_elu_autres": taux_autres,
                    "element_autres_gouvernant": elem_autres,
                    "critere_elu_autres": critere_autres,
                    "famille_autres_gouvernante": famille_autres,
                    # gouvernant reel du perimetre verifie (groupe OU autre
                    # famille cochee, cf. plus haut) — a afficher a la place de
                    # "element_gouvernant" des que des familles ELU sont cochees
                    "taux_elu_perimetre": taux_elu_perimetre,
                    "element_gouvernant_perimetre": element_gouvernant_perimetre,
                    "critere_elu_perimetre": critere_elu_perimetre,
                    "famille_gouvernante_perimetre": famille_gouvernante_perimetre,
                    "verdict_elu_els": bool(ok_elu and ok_els and ok_autres),
                }
                with job.lock:
                    job.candidats.append(ligne)
                progres("optim", "évaluation des sections candidates (GSA réel : ELU/ELS)…",
                        i_r + 1, len(candidats_rows))

                if ligne["verdict_elu_els"]:
                    ko_consecutifs = 0
                else:
                    ko_consecutifs += 1
                    if ko_consecutifs >= SEUIL_KO_CONSECUTIFS:
                        with job.lock:
                            job.arret_auto = (
                                f"{SEUIL_KO_CONSECUTIFS} sections consécutives qui ne "
                                "vérifient pas ELU/ELS — arrêt automatique (les plus "
                                "légères ne feraient vraisemblablement pas mieux).")
                            # cout AVANT de sortir : ce candidat-la ne verra pas
                            # le calcul de fin de boucle, et il resterait sinon
                            # le seul point sans ordonnee du graphique
                            job.couts[row["nom"]] = _cout_candidat_optim(
                                job, float(row["masse_kg_m"]) * longueur_totale_m,
                                ligne, job.stab.get(row["nom"]))
                        break

                # stabilite EC3 : seulement pour les candidats qui passent ELU
                # ET ELS (demande explicite). Deux modes (case a cocher cote
                # page, `job.stabilite_approfondie`) :
                #   - defaut (False) : UNE seule verification, sur la barre qui
                #     gouverne l'ELU du groupe (`elem_gouv`), a SA case
                #     dimensionnante — rapide.
                #   - approfondi (True) : TOUTES les barres du groupe, sur
                #     TOUTES leurs permutations ET TOUTES leurs positions (0/25/
                #     50/75/100 %) — chaque case donnant deja le MAX des 4 taux
                #     EC3 §6.3 (flambement, deversement, flechie+comprimee yy,
                #     flechie+comprimee zz, cf. verification.py::verifier_stabilite),
                #     le pire de TOUTES ces cases est le maximum absolu sur le
                #     perimetre complet — exhaustif, pas une heuristique. Couvre
                #     a la fois le cas ou une AUTRE barre que la gouvernante ELU
                #     gouverne la stabilite, et celui ou c'est une AUTRE
                #     permutation/position de la MEME barre qui la gouverne (les
                #     deux constates separement, cf. etudes P2_bracons et P1_sup
                #     des 05-06/08/2026 : la case gouvernant la stabilite d'une
                #     barre ne coincide pas TOUJOURS avec celle qui gouverne son
                #     ELU).
                # Dans les deux cas, le pire taux (et sa barre/permutation) est
                # retenu comme resultat du candidat. Depuis la bascule vers
                # `commun/stabilite_ec3`, la verification ne coute plus que
                # ~30 us : verifier TOUT le perimetre (barres x permutations x
                # positions) reste de l'ordre de quelques dizaines de ms par
                # candidat (autrefois ~80 s/candidat avec l'ancien classeur Excel).
                if ligne["verdict_elu_els"] and elu_par_barre and job.avec_stabilite:
                    try:
                        if session is None:
                            session = _session_stabilite()
                            session.open()
                        famille_predim, nom_predim = _nom_predim_depuis_catalogue(
                            feuille, row["nom"])

                        cases: list[tuple[int, int, int]] = []     # (element, perm, position)
                        if job.stabilite_approfondie:
                            for eid, info in elu_par_barre.items():
                                nperm_b, npos_b = info["eff"].shape[0], info["eff"].shape[1]
                                for ip in range(nperm_b):
                                    for pos in range(npos_b):
                                        cases.append((eid, ip, pos))
                        elif elem_gouv is not None and elem_gouv in elu_par_barre:
                            info = elu_par_barre[elem_gouv]
                            cases.append((elem_gouv, info["perm"], info["position"]))

                        pire = None
                        for eid, perm, position in cases:
                            if job.stop.is_set():
                                break
                            eff = elu_par_barre[eid]["eff"]
                            torseur, my_dmf, mz_dmf = _torseur_dimensionnant(eff, perm, position)
                            lib = libelles_elu[perm] if perm < len(libelles_elu) \
                                else f"perm{perm + 1:03d}"
                            bt = {"element": eid, "profil_gsa": nom_gsa,
                                  "longueur_m": longueurs.get(eid, 0.0), "torseur": torseur,
                                  "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                                  "combinaison_gouvernante": lib,
                                  "position_gouvernante_pct": positions_pct(eff.shape[1])[position]}
                            try:
                                entree_dict, _ = _entrees_classeur(
                                    bt, nuance, job.coefs_stabilite, job.longueur_par_element,
                                    profil_force=(famille_predim, nom_predim))
                                entree = {"element": eid, **entree_dict}
                                r = session.verifier(entree)
                            except DimensionnementError as ex:
                                r = {"element": eid, "erreur": str(ex)}
                            if not r.get("erreur") and (
                                    pire is None or r["taux_stabilite"] > pire["taux_stabilite"]):
                                # torseur de LA case qui gouverne desormais la
                                # stabilite du candidat — colonnes d'efforts du
                                # tableau detaille, a cote de sa barre/combinaison
                                pire = {**r, "element_gouvernant": eid, "combinaison": lib,
                                        "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                                        **_prefixer("stab", _valeurs_torseur(eff, perm, position))}
                        if pire is None:
                            pire = {"erreur": "aucun taux de stabilité lisible sur les "
                                              "barres de ce candidat"}
                        with job.lock:
                            job.stab[row["nom"]] = pire
                        progres("optim",
                                f"{row['nom']} : stabilité EC3 ({len(cases)} case(s))…",
                                i_r + 1, len(candidats_rows))
                    except BaseException as exc:                      # noqa: BLE001
                        with job.lock:
                            job.stab_erreur = str(exc)
                        traceback.print_exc()

                # stabilite EC3 des AUTRES familles cochees pour ce critere
                # (case a cocher par famille, cf. job.autres_familles) : meme
                # principe que ci-dessus (rapide/approfondi selon
                # `stabilite_approfondie`), avec les longueurs de flambement/
                # deversement PROPRES A CHAQUE FAMILLE (`selection_autres[sid]
                # ["coefs"]`, saisies dans le tableau des autres familles) — a
                # defaut de saisie, repli sur la longueur de la barre, comme
                # pour le groupe (cf. `_entrees_classeur`/`verifier_barre`).
                # Resultat range a cote de celui du groupe, sous la meme cle
                # candidat (`job.stab[nom]["autres"]`), pour que la page les
                # recoive en un seul sondage.
                if (ligne["verdict_elu_els"] and job.avec_stabilite
                        and ids_stab_autres and autres_par_barre):
                    try:
                        if session is None:
                            session = _session_stabilite()
                            session.open()

                        cibles = {eid: info for eid, info in autres_par_barre.items()
                                 if propriete_autres.get(eid) in ids_stab_autres
                                 and eid in profil_autres_stab}
                        cases_a: list[tuple[int, int, int]] = []
                        if job.stabilite_approfondie:
                            for eid, info in cibles.items():
                                nperm_b, npos_b = info["eff"].shape[0], info["eff"].shape[1]
                                for ip in range(nperm_b):
                                    for pos in range(npos_b):
                                        cases_a.append((eid, ip, pos))
                        else:
                            cases_a = [(eid, info["perm"], info["position"])
                                      for eid, info in cibles.items()]

                        pire_a = None
                        for eid, perm, position in cases_a:
                            if job.stop.is_set():
                                break
                            eff = autres_par_barre[eid]["eff"]
                            torseur, my_dmf, mz_dmf = _torseur_dimensionnant(eff, perm, position)
                            lib = libelles_elu[perm] if perm < len(libelles_elu) \
                                else f"perm{perm + 1:03d}"
                            bt = {"element": eid, "longueur_m": longueurs_autres.get(eid, 0.0),
                                  "torseur": torseur, "my_debut_milieu_fin": my_dmf,
                                  "mz_debut_milieu_fin": mz_dmf, "combinaison_gouvernante": lib,
                                  "position_gouvernante_pct": positions_pct(eff.shape[1])[position]}
                            coefs_f = selection_autres.get(
                                propriete_autres[eid], {}).get("coefs") or {}
                            try:
                                entree_dict, _ = _entrees_classeur(
                                    bt, nuance, coefs_f, False,
                                    profil_force=profil_autres_stab[eid])
                                entree = {"element": eid, **entree_dict}
                                r = session.verifier(entree)
                            except DimensionnementError as ex:
                                r = {"element": eid, "erreur": str(ex)}
                            if not r.get("erreur") and (
                                    pire_a is None or r["taux_stabilite"] > pire_a["taux_stabilite"]):
                                pire_a = {**r, "element_gouvernant": eid, "combinaison": lib,
                                         "famille": sections[propriete_autres[eid]].get("nom")
                                                   or f"section {propriete_autres[eid]}"}
                        if pire_a is None and cases_a:
                            pire_a = {"erreur": "aucun taux de stabilité lisible sur les "
                                                "barres des autres familles cochées"}
                        with job.lock:
                            job.stab.setdefault(row["nom"], {})["autres"] = pire_a
                    except BaseException as exc:                      # noqa: BLE001
                        with job.lock:
                            job.stab_erreur = str(exc)
                        traceback.print_exc()

                # stabilite EC3 des criteres GLOBAUX (elements nommes
                # instab_bar_X, cf. commun/stabilite_globale.py) : verifies
                # sur CHAQUE candidat qui passe ELU/ELS, comme le groupe et
                # les autres familles — leurs efforts changent eux aussi avec
                # la redistribution. Resultat range a cote des precedents,
                # sous la meme cle candidat (`job.stab[nom]["globales"]`),
                # pour un seul sondage cote page. MEME case `stabilite_
                # approfondie` que la stabilite par barre ci-dessus : coche,
                # TOUTES les cases (permutation, position) de la chaine sont
                # verifiees et la pire est retenue (le point le plus sollicite
                # en contrainte ELU n'est pas forcement celui qui gouverne le
                # flambement/deversement, cf. `_verifier_critere_stab_globale`).
                if ligne["verdict_elu_els"] and job.avec_stab_globale and criteres_globales:
                    try:
                        resultats_g = [
                            _verifier_critere_stab_globale(
                                c, resultat, sections_c, nuance, job.coefficient_stabilite,
                                exhaustif=job.stabilite_approfondie)
                            for c in criteres_globales if exploitable_stab_globale(c)]
                        # « pire » = le plus au-dessus de SON PROPRE seuil (pas
                        # forcement le plus haut taux brut : chaque critere
                        # peut avoir son coefficient, cf. `coefficient_effectif`)
                        pire_g, pire_depassement = None, None
                        for r in resultats_g:
                            if r.get("erreur") or r.get("taux_stabilite") is None:
                                continue
                            depassement = r["taux_stabilite"] / (r.get("coefficient_effectif") or 1.0)
                            if pire_depassement is None or depassement > pire_depassement:
                                pire_g, pire_depassement = r, depassement
                        with job.lock:
                            job.stab.setdefault(row["nom"], {})["globales"] = {
                                "resultats": resultats_g, "pire": pire_g}
                    except BaseException as exc:                      # noqa: BLE001
                        with job.lock:
                            job.stab_erreur = str(exc)
                        traceback.print_exc()

                # cout du candidat (ordonnee de son graphique) — EN DERNIER :
                # il agrege l'ELU/l'ELS de `ligne` ET les taux de stabilite
                # ranges juste au-dessus dans `job.stab[nom]`, qui n'existent
                # pas avant. Range dans `job.couts` (renvoye ENTIER a chaque
                # sondage, comme `job.stab`) et NON dans `ligne` : les
                # candidats, eux, sont envoyes une seule fois, par tranche
                # (`job.candidats[depuis:]`, cf. `optim_etat`) — une valeur
                # ecrite sur `ligne` apres coup n'atteindrait jamais la page.
                with job.lock:
                    job.couts[row["nom"]] = _cout_candidat_optim(
                        job, float(row["masse_kg_m"]) * longueur_totale_m,
                        ligne, job.stab.get(row["nom"]))

        with job.lock:
            job.etat = "arrete" if job.stop.is_set() else "fini"
        progres("optim", "terminé")
    except BaseException as e:                                    # noqa: BLE001
        with job.lock:
            job.etat = "erreur"
            job.erreur = str(e)
        progres("optim", "terminé")
        if not isinstance(e, (DimensionnementError, ConfigurationAnalyseError,
                              FileNotFoundError, ValueError, KeyError)):
            traceback.print_exc()
    finally:
        if session is not None:
            session.close()
        with job.lock:
            job.stab_fini = True


def optim_demarrer(params: dict) -> dict:
    """Demarre l'optimisation d'un groupe (une section) et renvoie son
    identifiant."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    section_id = int(params.get("section") or 0)
    if not section_id:
        raise DimensionnementError(
            "Choisir un groupe (une section) avant de lancer l'optimisation — "
            "« toutes les barres acier » n'est pas transposable à un catalogue unique.")
    crit = params.get("criteres") or {}
    cfg = lire_config()
    fy_Pa = float(crit["fy_Pa"]) if crit.get("fy_Pa") else \
        cfg["critere_contrainte"]["fy_Pa"]
    coefficient = float(crit["coefficient"]) if crit.get("coefficient") else \
        cfg["critere_contrainte"]["coefficient"]
    coefficient_els = float(crit["coefficient_els"]) if crit.get("coefficient_els") else \
        cfg["critere_els"]["coefficient"]
    coefficient_stabilite = float(crit["coefficient_stabilite"]) if crit.get("coefficient_stabilite") else \
        cfg["critere_stabilite"]["coefficient"]
    coefs_stabilite, longueur_par_element = valider_coefs(params.get("coefs") or {})
    # {section_id: {"elu": bool, "stabilite": bool, "coefs": dict}} — cles JSON
    # forcement des chaines, reconverties en id de section ; "coefs" (Lfy/Lfz/
    # Ldev de CETTE famille, saisis uniquement si sa case stabilite est cochee)
    # passe par le meme validateur que celui du groupe optimise.
    autres_familles = {}
    for sid, sel in (params.get("autres_familles") or {}).items():
        coefs_f, _ = valider_coefs(sel.get("coefs") or {})
        autres_familles[int(sid)] = {"elu": bool(sel.get("elu")),
                                     "stabilite": bool(sel.get("stabilite")),
                                     "coefs": coefs_f}
    job = JobOptim(nom, params.get("elu") or "", params.get("els") or "",
                   section_id, fy_Pa, coefficient,
                   params.get("criteres_els") or {},
                   bool(params.get("nuance_modele")),
                   coefs_stabilite, longueur_par_element,
                   bool(params.get("stabilite_approfondie")),
                   params.get("avec_stabilite", True) is not False,
                   coefficient_els, coefficient_stabilite,
                   autres_familles, params.get("reglages_stab_globale") or {},
                   params.get("avec_stab_globale", True) is not False)
    jid = uuid.uuid4().hex
    with OPTIM_JOBS_LOCK:
        for k in [k for k, j in OPTIM_JOBS.items() if j.etat != "en_cours"]:
            del OPTIM_JOBS[k]
        OPTIM_JOBS[jid] = job
    # stabilite EC3 verifiee EN LIGNE dans _extraire_optim (pas de thread
    # Excel separe pour Optimisation, cf. docstring de _extraire_optim)
    GSA.soumettre(_extraire_optim, job)
    return {"job": jid, "modele": chemin.name}


def optim_etat(jid: str, depuis: int) -> dict:
    """Etat d'un job d'optimisation : nouveaux candidats depuis `depuis`,
    stabilites et couts connus, meta et statut.

    `candidats` est INCREMENTAL (par tranche), `stab` et `couts` sont renvoyes
    ENTIERS : les deux derniers se remplissent APRES l'envoi du candidat
    auquel ils se rapportent (cf. `JobOptim.couts`)."""
    with OPTIM_JOBS_LOCK:
        job = OPTIM_JOBS.get(jid)
    if job is None:
        raise DimensionnementError("Calcul inconnu ou expiré.")
    with job.lock:
        return {"candidats": job.candidats[depuis:], "recus": len(job.candidats),
                "stab": {str(k): v for k, v in job.stab.items()},
                "couts": {str(k): v for k, v in job.couts.items()},
                "meta": job.meta, "etat": job.etat, "erreur": job.erreur,
                "stab_fini": job.stab_fini, "stab_erreur": job.stab_erreur,
                "arret_auto": job.arret_auto}


def optim_arreter(jid: str) -> dict:
    """Demande l'arret d'un job d'optimisation (coupe entre deux candidats)."""
    with OPTIM_JOBS_LOCK:
        job = OPTIM_JOBS.get(jid)
    if job is not None:
        job.stop.set()
    return {"ok": True}


def charger_section_optim(params: dict) -> dict:
    """Enregistre une COPIE du modele — `<modele>_opti.gwb`, a cote du modele
    source dans GSA_model/, ECRASEE a chaque appel (pas d'historique) — avec,
    pour le groupe optimise, la section du candidat choisi dans le tableau
    Optimisation, puis l'ouvre dans l'application GSA (association Windows du
    .gwb) pour inspection manuelle. Le fichier source n'est jamais modifie."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    section_id = int(params.get("section") or 0)
    if not section_id:
        raise DimensionnementError(
            "Section du groupe manquante — choisir un groupe avant de charger "
            "une section candidate dans le modèle.")
    profil_gsa = str(params.get("profil_gsa") or "").strip()
    if not profil_gsa:
        raise DimensionnementError("Profil de la section candidate manquant.")
    elements = [int(e) for e in (params.get("elements") or [])]
    destination = MODEL_DIR / f"{chemin.stem}_opti.gwb"

    with GsaModel(chemin) as m:
        # propriete DEDIEE au groupe (meme garde-fou que _extraire_optim) :
        # ne touche jamais a la section d'une autre famille de barres
        prop_id = m.section_dediee(elements, nom="Optim") if elements else section_id
        m.set_section_profile(prop_id, profil_gsa)
        # RE-ANALYSE AVANT D'ENREGISTRER : changer une section invalide les
        # resultats deja stockes dans le modele (cf. GsaModel.set_section_profile).
        # Sans cela, le .gwb enregistre porte la NOUVELLE section mais les
        # ANCIENS resultats — a l'ouverture dans GSA, deplacements et
        # contraintes sont ceux de la section precedente, jusqu'a ce que
        # l'utilisateur relance l'analyse a la main.
        avertissement = None
        timings = m.analyse()
        if not all(t["ok"] for t in timings):
            avertissement = ("Section appliquée et fichier enregistré, mais "
                             "l'analyse GSA a échoué : les résultats du fichier "
                             "ne correspondent pas à cette section — relancer "
                             "l'analyse dans GSA.")
        m.save_to(destination)

    reponse = {"ok": True, "modele": destination.name, "modeles": liste_modeles()}
    if avertissement:
        reponse["avertissement"] = avertissement
    try:
        os.startfile(destination)                  # ouvre avec GSA (association Windows)
    except OSError as ex:
        # ne pas ecraser un avertissement d'analyse deja pose
        reponse["avertissement"] = " ".join(filter(None, [
            reponse.get("avertissement"),
            f"Fichier enregistré mais l'ouverture a échoué : {ex}"]))
    return reponse


# ============================================================================
#  OPTIMISATION GLOBALE — plusieurs familles, dans un ORDRE choisi
# ============================================================================
#  L'onglet Optimisation reduit UNE famille en laissant tout le reste du modele
#  fige. « Opt. globale » en enchaine PLUSIEURS : la page choisit lesquelles,
#  dans quel ordre, et par quel algorithme.
#
#  Un algorithme est une fonction `f(ctx)` enregistree dans ALGOS_GLOBAUX. Il ne
#  voit que les operations elementaires de `_CtxGlobal` (candidats d'une
#  famille, essayer une section, figer une famille) : il n'ouvre ni GSA ni
#  Excel, et n'a pas a savoir comment un taux est calcule — meme principe que
#  `commun/algo_opti`, mais sur la maille « propriete de section » d'appv2
#  plutot que sur les familles de config/familles.json.
#
#  CE QUI EST VERIFIE A CHAQUE ESSAI (une analyse GSA reelle par candidat,
#  comme l'onglet Optimisation) :
#    - ELU sur TOUTES les barres du PERIMETRE, pas seulement la famille qu'on
#      allege : alleger une famille redistribue les efforts sur les autres, et
#      une famille deja optimisee peut redevenir insuffisante ;
#    - ELS sur les criteres nodaux du modele — GLOBAUX par nature (le taux
#      retenu est le MAX des criteres declares, cf. els_noeuds.taux_max) ;
#    - stabilite EC3 (`commun/stabilite_ec3`) seulement si la case « prendre en
#      compte » de l'encadre Instabilite est cochee, et alors seulement pour
#      les candidats qui passent deja ELU et ELS.
# ============================================================================

def _familles_acier(m, sections: dict[int, dict]) -> dict[int, dict]:
    """Familles acier du modele : {id de section: fiche}.

    Une famille = toutes les barres 1D reelles qui portent la MEME propriete de
    section — exactement le « groupe » du reste d'appv2 (cf. `app.js::groupes`),
    de sorte que l'onglet Opt. globale parle des memes objets que les deux
    autres. Aucune analyse requise : tables Elements/Sections seules."""
    par: dict[int, dict] = {}
    for e in m.elements():
        if e["factice"] or e["type"] not in TYPES_1D:
            continue
        sec = sections.get(e["propriete"])
        if sec is None:                    # section non acier : hors sujet EC3
            continue
        f = par.setdefault(e["propriete"], {
            "section": e["propriete"],
            "nom": sec.get("nom") or f"section {e['propriete']}",
            "profil_initial": sec.get("profil", ""),
            "aire_initiale_m2": sec.get("aire_m2") or 0.0,
            "elements": [], "longueurs": {}})
        f["elements"].append(e["element"])
        f["longueurs"][e["element"]] = round(e["longueur_m"], 3)
    for f in par.values():
        f["elements"].sort()
        f["sel"] = " ".join(str(i) for i in f["elements"])
        f["longueur_totale_m"] = round(sum(f["longueurs"].values()), 2)
        f["masse_initiale_kg_m"] = round(f["aire_initiale_m2"] * DENSITE_ACIER_KG_M3, 2)
        f["prop_id"] = f["section"]        # ecrase par section_dediee si optimisee
        # masse lineique de la section que la famille porte A CET INSTANT :
        # suivie par `_CtxGlobal.essayer` et `figer_famille` pour donner, essai
        # par essai, le poids du modele (`poids_modele_kg`) — l'ordonnee du
        # graphique de l'onglet Opt. globale
        f["_masse_courante_kg_m"] = f["masse_initiale_kg_m"]
    return par


class _CtxGlobal:
    """Contexte de travail d'une optimisation globale : le modele GSA ouvert, le
    perimetre de familles, et les operations qu'un algorithme enchaine.

    Deux listes de familles, volontairement distinctes :
      `familles`  — celles que l'algorithme a le droit de MODIFIER, dans
                    l'ordre choisi par la page ;
      `perimetre` — celles dont l'ELU est VERIFIE a chaque essai (les
                    precedentes, plus, si la page le demande, toutes les autres
                    familles acier du modele : elles subissent la
                    redistribution sans etre touchees).
    """

    def __init__(self, job: "JobGlobal", m, refs: dict, nuance: str,
                 familles: list[dict], perimetre: list[dict],
                 criteres_service: list[dict], nb_perm: int,
                 libelles_elu: list[str], libelles_els: list[str] | None,
                 criteres_globales: list[dict] | None = None):
        self.job = job
        self.m = m
        self.refs = refs
        self.nuance = nuance
        self.familles = familles
        self._par_id = {f["section"]: f for f in familles}
        self.perimetre = perimetre
        self.criteres_service = criteres_service
        # criteres de stabilite GLOBAUX (elements nommes instab_bar_X),
        # decouverts une fois par `_optimiser_global` — cf. `_stabilite_globale`
        self.criteres_globales = criteres_globales or []
        self.nb_perm = nb_perm
        self.libelles_elu = libelles_elu
        self.libelles_els = libelles_els
        self.fy_force = None if job.nuance_modele else job.fy_Pa
        self.session = None                # stabilite EC3, ouverte au 1er besoin

    # ---------------------------------------------------------------- outils
    def stop(self) -> bool:
        return self.job.stop.is_set()

    def poids_perimetre_kg(self) -> float:
        """Poids des familles A OPTIMISER dans l'etat courant du modele :
        somme de (masse lineique de la section qu'elles portent) x (longueur
        totale de leurs barres). Meme perimetre que `meta["poids_initial_kg"]`,
        pour que les deux soient comparables — donc les familles seulement
        VERIFIEES (perimetre ELU etendu) n'y comptent pas : elles ne changent
        jamais de section, elles n'ajouteraient qu'une constante."""
        return round(sum(f["_masse_courante_kg_m"] * f["longueur_totale_m"]
                         for f in self.familles), 1)

    def _libelle_elu(self, perm: int) -> str:
        return self.libelles_elu[perm] if perm < len(self.libelles_elu) \
            else f"perm{perm + 1:03d}"

    def _coefs(self, f: dict) -> tuple[dict, bool]:
        """Coefficients de stabilite applicables a UNE famille : ceux de
        l'encadre Instabilite, ecrases par les valeurs saisies sur sa ligne
        (longueurs de flambement/deversement notamment). Un champ laisse vide
        cote page n'est pas transmis : la valeur globale reste en place."""
        return ({**self.job.coefs_stabilite, **(f.get("coefs") or {})},
                bool(f.get("longueur_par_element", self.job.longueur_par_element)))

    # ------------------------------------------------------- evaluation ELU
    def _elu(self) -> tuple[dict, dict]:
        """(resume, detail) de l'ELU sur tout le perimetre, dans l'etat COURANT
        du modele (deja analyse).

        `resume` : le pire taux et ce qui le gouverne (famille, barre, critere,
        combinaison). `detail` : par famille, sa section et, barre par barre, sa
        case dimensionnante — necessaire pour la stabilite EC3, qui a besoin du
        torseur exact de la combinaison retenue (`_torseur_dimensionnant`)."""
        secs = sections_acier(self.m, fy_Pa=self.fy_force, source_av="gsa")
        resultat = self.m._result(self.refs["ELU"])
        detail: dict[int, dict] = {}
        pire = {"taux": 0.0, "famille": None, "element": None, "critere": None,
                "signe": None, "combinaison": None}
        par_famille: dict[int, dict] = {}
        for f in self.perimetre:
            sec = secs.get(f["prop_id"])
            if sec is None:
                continue
            efforts = efforts_par_permutation(resultat, f["sel"], POSITIONS)
            barres: dict[int, dict] = {}
            meilleur = None
            for eid in f["elements"]:
                eff = efforts.get(eid)
                if eff is None or eff.size == 0 or eff.shape[0] != self.nb_perm:
                    continue           # barre sans resultat exploitable : ecartee
                retenu = _critere_retenu(criteres_dimensionnants(eff, None, sec),
                                         CRITERES_OPTIM)
                if retenu is None:
                    continue
                critere, b = retenu
                barres[eid] = {"critere": critere, "perm": b["perm"],
                               "position": b["position"], "taux": b["taux"],
                               "signe": b.get("signe"), "eff": eff}
                if meilleur is None or b["taux"] > barres[meilleur]["taux"]:
                    meilleur = eid
            if not barres:
                continue
            detail[f["section"]] = {"famille": f, "sec": sec, "barres": barres}
            g = barres[meilleur]
            par_famille[f["section"]] = {
                "taux": round(g["taux"], 4), "element": meilleur,
                "critere": g["critere"], "signe": g["signe"],
                "combinaison": self._libelle_elu(g["perm"])}
            if g["taux"] > pire["taux"]:
                pire = {"taux": round(g["taux"], 4), "famille": f["section"],
                        "element": meilleur, "critere": g["critere"],
                        "signe": g["signe"], "combinaison": self._libelle_elu(g["perm"]),
                        # torseur de la case gouvernante : colonnes d'efforts
                        # de l'essai (cf. etat_courant) — jamais serialise tel
                        # quel, `eff` est un tableau numpy
                        "perm": g["perm"], "position": g["position"], "eff": g["eff"]}
        pire["par_famille"] = par_famille
        return pire, detail

    # ------------------------------------------------------- stabilite EC3
    def _session(self):
        """Session de stabilite EC3, ouverte au premier besoin
        (`_session_stabilite`). Ne prend plus aucun verrou : le module Python
        n'ouvre ni processus ni fichier."""
        if self.session is None:
            self.session = _session_stabilite()
            self.session.open()
        return self.session

    def fermer(self) -> None:
        """Libere la session de stabilite. Toujours appelee, meme en cas
        d'echec — la contrainte date du classeur Excel (un classeur non ferme
        laissait un EXCEL.EXE orphelin qui verrouillait le maitre) ; on la
        garde parce que le contrat de session, lui, n'a pas change."""
        if self.session is not None:
            self.session.close()
            self.session = None

    def _cases_stabilite(self, detail: dict) -> list[tuple[dict, int, int, int]]:
        """Cases (famille, barre, permutation, position) a verifier en
        stabilite. Rapide : la barre qui gouverne l'ELU de CHAQUE famille du
        perimetre, a sa case dimensionnante. Approfondi : TOUTES les barres de
        chaque famille, sur TOUTES leurs permutations ET TOUTES leurs positions
        (0/25/50/75/100 %) — exhaustif, pas une heuristique sur les barres les
        plus sollicitees en ELU (la case qui gouverne la stabilite d'une barre
        n'est pas toujours celle qui gouverne son ELU, cf. l'etude P1_sup)."""
        cases: list[tuple[dict, int, int, int]] = []
        for d in detail.values():
            barres = d["barres"]
            if not barres:
                continue
            if self.job.stabilite_approfondie:
                for eid, info in barres.items():
                    nperm_b, npos_b = info["eff"].shape[0], info["eff"].shape[1]
                    for ip in range(nperm_b):
                        for pos in range(npos_b):
                            cases.append((d["famille"], eid, ip, pos))
            else:
                eid = max(barres, key=lambda k: barres[k]["taux"])
                cases.append((d["famille"], eid, barres[eid]["perm"],
                              barres[eid]["position"]))
        return cases

    def _stabilite(self, detail: dict, profils_predim: dict) -> dict:
        """Pire taux de stabilite EC3 du perimetre, dans l'etat courant.

        `profils_predim` : {id de famille: (famille Predim, nom)} pour les
        familles dont la designation catalogue est deja connue (celle qu'on est
        en train d'essayer) ; les autres sont resolues depuis leur profil GSA
        par `_entrees_classeur`/`_profil_predim`, avec son repli catalogue.

        Le resultat porte aussi `par_famille` : {id de famille: son PROPRE
        pire cas}, au meme prix (aucun appel Excel/session en plus) — utilise
        par `_famille_la_plus_sollicitee` pour classer les familles entre
        elles sans reevaluer la stabilite une 2e fois."""
        cases = self._cases_stabilite(detail)
        if not cases:
            return {"erreur": "aucune barre exploitable pour la stabilité"}
        pire, par_famille, erreurs = None, {}, []
        for i, (f, eid, perm, position) in enumerate(cases):
            if self.stop():
                break
            progres("global", f"stabilité EC3 — barre {eid} ({f['nom']})…",
                    i, len(cases))
            d = detail[f["section"]]
            eff = d["barres"][eid]["eff"]
            torseur, my_dmf, mz_dmf = _torseur_dimensionnant(eff, perm, position)
            lib = self._libelle_elu(perm)
            bt = {"element": eid, "profil_gsa": d["sec"].get("profil", ""),
                  "longueur_m": f["longueurs"].get(eid, 0.0), "torseur": torseur,
                  "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                  "combinaison_gouvernante": lib,
                  "position_gouvernante_pct": positions_pct(eff.shape[1])[position]}
            coefs, longueur_par_element = self._coefs(f)
            try:
                entree_dict, note = _entrees_classeur(
                    bt, self.nuance, coefs, longueur_par_element,
                    profil_force=profils_predim.get(f["section"]))
                r = self._session().verifier({"element": eid, **entree_dict})
                if note and not r.get("erreur") and not r.get("profil_substitue"):
                    r["profil_substitue"] = note
            except DimensionnementError as ex:
                r = {"element": eid, "erreur": str(ex)}
            if r.get("erreur"):
                # la cause REELLE (profil absent du classeur, Excel muet...) est
                # remontee telle quelle si aucune barre ne repond : sans elle,
                # un « aucun taux lisible » generique masquerait le diagnostic
                erreurs.append(f"barre {eid} : {r['erreur']}")
                continue
            # torseur de LA case qui gouverne desormais la stabilite de CETTE
            # famille — colonnes d'efforts de l'essai (cf. etat_courant)
            cand = {**r, "element_gouvernant": eid, "famille": f["section"],
                    "famille_nom": f["nom"], "combinaison": lib,
                    "my_debut_milieu_fin": my_dmf, "mz_debut_milieu_fin": mz_dmf,
                    **_valeurs_torseur(eff, perm, position)}
            if f["section"] not in par_famille \
               or cand["taux_stabilite"] > par_famille[f["section"]]["taux_stabilite"]:
                par_famille[f["section"]] = cand
            if pire is None or cand["taux_stabilite"] > pire["taux_stabilite"]:
                pire = cand
        if pire is None:
            return {"erreur": erreurs[0] if erreurs
                    else "aucun taux de stabilité lisible sur ces barres"}
        pire["par_famille"] = par_famille
        return pire

    # ------------------------------------------ stabilite EC3 GLOBALE
    def _stabilite_globale(self) -> list[dict]:
        """Verifie tous les criteres de stabilite globaux (elements nommes
        instab_bar_X, cf. commun/stabilite_globale.py) dans l'etat COURANT du
        modele — meme demarche que `stabilite_globale_verifier` (route
        `/api/stabilite-globale`), mais sur les tables/resultats DEJA en
        memoire (pas de re-ouverture du modele) : un essai de l'algorithme a
        deja fait l'analyse GSA et lu les sections, ca n'a pas a etre refait
        pour ces criteres, qui portent sur des elements INDEPENDANTS des
        familles en cours d'optimisation.

        Renvoie une ligne par critere ACTIF et bien forme, au meme format que
        `_verifier_critere_stab_globale` (taux_stabilite/erreur/...)."""
        if not self.criteres_globales:
            return []
        sections = sections_acier(self.m, fy_Pa=self.fy_force, source_av="gsa")
        resultat = self.m._result(self.refs["ELU"])
        return [_verifier_critere_stab_globale(
                    c, resultat, sections, self.nuance, self.job.coefficient_stabilite,
                    exhaustif=self.job.stabilite_approfondie)
               for c in self.criteres_globales if exploitable_stab_globale(c)]

    # ------------------------------------------- etat courant du modele
    def _evaluer_complet(self, profils_predim: dict | None = None
                         ) -> tuple[dict, dict, dict | None]:
        """(etat, detail, stab) de l'etat COURANT du modele (deja analyse) : ELU
        sur tout le perimetre, ELS global, et stabilite si elle est prise en
        compte — dans ce cas seulement quand ELU et ELS passent deja (meme
        economie que l'onglet Optimisation : inutile de payer Excel pour un
        etat deja recale).

        `detail`/`stab` (bruts, jamais serialises) sont le sous-produit de ce
        calcul dont `cout` a besoin (taux ELU et de stabilite PAR FAMILLE,
        cf. `_elu`/`_stabilite`) — les exposer ici evite a un appelant qui en a
        besoin (`evaluer_configuration`, algorithme genetique) de refaire un
        second appel a `_stabilite`, qui coute une verification Excel/session
        par barre. `etat_courant` reste le point d'entree pour les appelants
        qui ne veulent que le verdict (les deux autres algorithmes)."""
        resume, detail = self._elu()
        els = _bilan_els(self.m, self.refs.get("ELS"), self.criteres_service,
                         self.libelles_els, self.job.coefficient_els)
        gouv_els = els["gouvernant"]
        ok_elu = bool(resume["taux"] <= self.job.coefficient)
        ok_els = els["taux"] is None or els["taux"] <= self.job.coefficient_els
        # torseur (N, Vy, Vz, Mxx, My, Mz) de LA barre qui gouverne l'ELU du
        # perimetre — colonnes d'efforts du tableau detaille, a cote de la
        # combinaison et de la barre deja affichees
        effort_elu = (_valeurs_torseur(resume["eff"], resume["perm"], resume["position"])
                     if resume.get("element") is not None else _EFFORT_VIDE)
        etat = {
            "taux_elu": resume["taux"], "critere_elu": resume["critere"],
            "signe_elu": resume["signe"], "combinaison_elu": resume["combinaison"],
            "element_gouvernant": resume["element"],
            "famille_gouvernante": resume["famille"],
            "taux_elu_par_famille": resume["par_famille"],
            **_prefixer("elu", effort_elu),
            "taux_els": els["taux"],
            "critere_els": gouv_els["nom"] if gouv_els else None,
            "combinaison_els": gouv_els["libelle"] if gouv_els else None,
            "noeud_gouvernant_els": gouv_els["noeud"] if gouv_els else None,
            "ok_elu": ok_elu, "ok_els": ok_els,
            "taux_stabilite": None, "combinaison_stab": None,
            "element_stab": None, "famille_stab": None, "cas_stab": None,
            "erreur_stab": None, "profil_substitue": None,
            # coefficients EFFECTIVEMENT utilises par la stabilite EC3 de CET
            # essai (§3.5 Annexe MCR + classe §5.5) : sans objet tant qu'elle
            # n'a pas ete verifiee. Sert UNIQUEMENT a `ouvrir_excel_candidat`
            # (bouton Excel du detail Opt. globale), pour pre-remplir le
            # classeur sans rouvrir GSA — meme role que `job.stab[nom]["C1"]`
            # etc. cote onglet Optimisation (`_extraire_optim`).
            "C1_stab": None, "C2_stab": None, "k_stab": None, "kw_stab": None,
            "classe_stab": None,
            "my_debut_milieu_fin": None, "mz_debut_milieu_fin": None,
            **_prefixer("stab", _EFFORT_VIDE),
            # stabilite EC3 GLOBALE (elements nommes instab_bar_X) : une ligne
            # par critere actif (`criteres_stab_globale`), et le pire taux
            # retenu pour le verdict (`taux_stab_globale`) — cf. plus bas.
            # Case « prendre en compte » INDEPENDANTE de celle de la
            # stabilite par barre (`avec_stab_globale`, cf. son champ sur
            # JobGlobal) : les deux mecanismes se decochent separement.
            "criteres_stab_globale": [], "taux_stab_globale": None,
            "erreur_stab_globale": None,
        }
        stab: dict | None = None
        if ok_elu and ok_els and self.job.avec_stabilite:
            stab = self._stabilite(detail, profils_predim or {})
            if stab.get("erreur"):
                etat["erreur_stab"] = stab["erreur"]
            else:
                etat.update(
                    taux_stabilite=stab["taux_stabilite"],
                    combinaison_stab=stab.get("combinaison"),
                    element_stab=stab.get("element_gouvernant"),
                    famille_stab=stab.get("famille"),
                    cas_stab=stab.get("cas"),
                    profil_substitue=stab.get("profil_substitue"),
                    C1_stab=stab.get("C1"), C2_stab=stab.get("C2"),
                    k_stab=stab.get("k"), kw_stab=stab.get("kw"),
                    classe_stab=stab.get("classe"),
                    my_debut_milieu_fin=stab.get("my_debut_milieu_fin"),
                    mz_debut_milieu_fin=stab.get("mz_debut_milieu_fin"),
                    **_prefixer("stab", {cle: stab.get(cle) for cle in
                                         ("N_kN", "Vy_kN", "Vz_kN", "Mxx_kNm",
                                          "My_kNm", "Mz_kNm", "lieu_pct")}))
        # « pire » = le plus au-dessus de SON PROPRE seuil (pas forcement le
        # plus haut taux brut : chaque critere peut avoir son coefficient,
        # cf. `coefficient_effectif`) — meme logique que le bloc equivalent
        # de `_extraire_optim`.
        depassement_globale = None
        if ok_elu and ok_els and self.job.avec_stab_globale:
            resultats_g = self._stabilite_globale()
            etat["criteres_stab_globale"] = resultats_g
            erreurs_g = [r for r in resultats_g
                        if r.get("erreur") or r.get("taux_stabilite") is None]
            if erreurs_g:
                etat["erreur_stab_globale"] = erreurs_g[0].get("erreur") or \
                    "aucun taux de stabilité globale lisible"
            else:
                pire_g = None
                for r in resultats_g:
                    d = r["taux_stabilite"] / (r.get("coefficient_effectif") or 1.0)
                    if depassement_globale is None or d > depassement_globale:
                        depassement_globale, pire_g = d, r
                if pire_g is not None:
                    etat["taux_stab_globale"] = pire_g["taux_stabilite"]
        # verdict : la stabilite ne recale un etat que si elle a pu etre lue —
        # une erreur Excel laisse le verdict indetermine (None), jamais un OK
        # silencieux. Meme principe pour la stabilite GLOBALE : un critere
        # actif dont le taux n'a pas pu etre lu rend le verdict indetermine,
        # il ne le laisse pas passer silencieusement. Les deux mecanismes
        # sont INDEPENDANTS (chacun sa case « prendre en compte ») : dechoche
        # l'un ne rend pas l'autre indetermine.
        if not (ok_elu and ok_els):
            etat["ok"] = False
        else:
            indetermine = ((self.job.avec_stabilite and etat["taux_stabilite"] is None)
                          or (self.job.avec_stab_globale and etat["erreur_stab_globale"]))
            if indetermine:
                etat["ok"] = None
            else:
                ok_stab = (not self.job.avec_stabilite
                          or etat["taux_stabilite"] <= self.job.coefficient_stabilite)
                ok_stab_globale = (not self.job.avec_stab_globale
                                  or depassement_globale is None
                                  or depassement_globale <= 1.0)
                etat["ok"] = ok_stab and ok_stab_globale
        return etat, detail, stab

    def etat_courant(self, profils_predim: dict | None = None) -> dict:
        """Verdict de l'etat COURANT du modele — cf. `_evaluer_complet`, dont
        c'est le seul champ dont la plupart des appelants ont besoin."""
        return self._evaluer_complet(profils_predim)[0]

    # ------------------------------------------ operations des algorithmes
    def candidats(self, f: dict) -> list[dict]:
        """Sections catalogue plus LEGERES que celle que porte actuellement la
        famille, de la plus lourde a la plus legere (la plus proche de
        l'actuelle d'abord)."""
        feuille = f.get("feuille_catalogue")
        if not feuille:
            return []
        aire = f["aire_initiale_m2"]
        return sorted((r for r in charger_catalogue(feuille)
                       if float(r["aire_m2"] or 0) < aire),
                      key=lambda r: -float(r["masse_kg_m"]))

    def essayer(self, f: dict, row: dict) -> dict:
        """Ecrit la section `row` sur la famille `f`, RELANCE L'ANALYSE et rend
        la ligne de journal du candidat (verdict compris)."""
        profil = row.get("profil_gsa") or row["nom"]
        self.m.set_section_profile(f["prop_id"], profil)
        f["_dernier_profil"] = profil
        f["_masse_courante_kg_m"] = float(row["masse_kg_m"])
        timings = self.m.analyse()
        masse_gagnee = f["masse_initiale_kg_m"] - float(row["masse_kg_m"])
        ligne = {
            "famille": f["section"], "famille_nom": f["nom"], "ordre": f["ordre"],
            "nom": row["nom"], "profil_gsa": profil,
            "masse_kg_m": float(row["masse_kg_m"]),
            "aire_m2": float(row["aire_m2"] or 0.0),
            "poids_modele_kg": self.poids_perimetre_kg(),
            "reduction_pct": round(100.0 * (1.0 - float(row["aire_m2"])
                                            / f["aire_initiale_m2"]), 1)
                             if f["aire_initiale_m2"] else None,
            "masse_gagnee_kg_m": round(masse_gagnee, 2),
            "masse_gagnee_kg_total": round(masse_gagnee * f["longueur_totale_m"], 1),
        }
        if not all(t["ok"] for t in timings):
            return {**ligne, "ok": False,
                    "erreur": "Analyse GSA en échec avec cette section."}
        predim = {f["section"]: _nom_predim_depuis_catalogue(
            f["feuille_catalogue"], row["nom"])}
        return {**ligne, **self.etat_courant(predim)}

    def _appliquer_retenue(self, f: dict, retenue: dict | None) -> bool:
        """Remet la famille `f` sur la section RETENUE (ou son origine) si ce
        n'est pas deja le cas, et relance l'analyse : etape commune a
        `figer_famille` (fin de famille) et `_revenir` (retour arriere apres
        un essai en echec, cf. `_algo_plus_sollicite`). Renvoie True si cette
        analyse a echoue."""
        profil = (retenue.get("profil_gsa") or retenue["nom"]) if retenue \
            else f["profil_initial"]
        echec_analyse = False
        if f.get("_dernier_profil") != profil:
            self.m.set_section_profile(f["prop_id"], profil)
            f["_dernier_profil"] = profil
            # le succes de CETTE analyse doit etre verifie comme celui des
            # autres : les familles suivantes travaillent sur l'etat du modele
            # laisse ici, et `m._result()` renverrait sinon les resultats de la
            # section PRECEDENTE sans que rien ne le signale
            echec_analyse = not all(t["ok"] for t in self.m.analyse())
        f["_masse_courante_kg_m"] = float(retenue["masse_kg_m"]) if retenue \
            else f["masse_initiale_kg_m"]
        return echec_analyse

    def figer_famille(self, f: dict, retenue: dict | None) -> dict:
        """Remet la famille sur la section RETENUE (ou sur sa section d'origine
        si aucune n'a passe) et relance l'analyse : les familles optimisees
        ensuite travaillent sur la structure DEJA allegee, et l'etat final du
        modele est celui du dernier candidat accepte — jamais celui du dernier
        candidat essaye, qui vient d'echouer."""
        echec_analyse = self._appliquer_retenue(f, retenue)
        masse = f["_masse_courante_kg_m"]
        gain = f["masse_initiale_kg_m"] - masse
        maj = {
            "etat": "terminée",
            "nom_retenu": retenue["nom"] if retenue else None,
            "profil_retenu": f["_dernier_profil"],
            "masse_retenue_kg_m": round(masse, 2),
            "reduction_pct": round(100.0 * (1.0 - float(retenue["aire_m2"])
                                            / f["aire_initiale_m2"]), 1)
                             if retenue and f["aire_initiale_m2"] else None,
            "masse_gagnee_kg_m": round(gain, 2),
            "masse_gagnee_kg_total": round(gain * f["longueur_totale_m"], 1),
        }
        if echec_analyse:
            maj["message"] = ("Analyse GSA en échec en figeant cette section : "
                              "les familles suivantes et l'état final du modèle "
                              "reposent sur des résultats non recalculés.")
        self.job.majer_famille(f["section"], maj)
        return maj

    def _revenir(self, f: dict, retenue: dict | None) -> None:
        """Comme `figer_famille`, mais SANS toucher au bilan (la famille reste
        candidate aux tours suivants) : utilise par `_algo_plus_sollicite`
        apres un essai en echec qui ne l'epuise pas encore. L'etat du modele
        doit rester COHERENT avant de determiner l'endroit le plus sollicite
        au tour suivant — `essayer` fixe la section du candidat qu'on lui
        donne mais ne revient jamais en arriere tout seul en cas d'echec."""
        self._appliquer_retenue(f, retenue)

    def journaliser(self, ligne: dict) -> None:
        self.job.ajouter_essai(ligne)

    # --------------------------------- operations pour un algorithme genetique
    def poser_sections(self, genes: dict[int, dict | None]) -> None:
        """Pose en une fois les sections de PLUSIEURS familles — un gene par
        famille de `genes` (une ligne de `candidats()`, ou None pour la section
        D'ORIGINE) —, SANS relancer l'analyse (cf. `analyser`).

        `essayer` couple pose + analyse pour UNE famille ; un algorithme qui
        doit evaluer un INDIVIDU complet (plusieurs familles a la fois, une
        seule analyse GSA — cf. `evaluer_configuration`) a besoin de poser
        toutes les sections d'abord. Une famille absente de `genes` est
        laissee telle quelle."""
        for f in self.familles:
            if f["section"] not in genes:
                continue
            row = genes[f["section"]]
            profil = (row.get("profil_gsa") or row["nom"]) if row else f["profil_initial"]
            if f.get("_dernier_profil") != profil:
                self.m.set_section_profile(f["prop_id"], profil)
                f["_dernier_profil"] = profil
            f["_masse_courante_kg_m"] = float(row["masse_kg_m"]) if row \
                else f["masse_initiale_kg_m"]

    def analyser(self) -> bool:
        """Relance l'analyse GSA sur l'etat pose par `poser_sections` ; True si
        elle a reussi."""
        return all(t["ok"] for t in self.m.analyse())

    def cout(self, etat: dict, stab: dict | None, params: ParametresCout) -> dict:
        """Fonction cout (`commun/opti/cout.py`) de l'etat COURANT : la masse du
        perimetre optimise, penalisee si l'ELU, la stabilite ou l'ELS sont
        depasses — 0 penalite (cout = masse) si tout est tenu.

        Taux normalises PAR LEUR PROPRE COEFFICIENT (`taux / coefficient`,
        meme technique que `_famille_la_plus_sollicitee`) : la penalite de
        `cout.py` demarre a taux=1, alors que le verdict `ok` de l'appli
        demarre a `coefficient` (marge de dimensionnement, ex. 90 %) — sans
        cette normalisation, un individu deja EN ECHEC cote `ok` pourrait
        afficher un cout sans aucune penalite. Resolution PAR FAMILLE (un taux
        ELU + un taux de stabilite par famille du perimetre) plutot que par
        triplet permutation/position/element (cf. `commun/opti/extraction.py`,
        pense pour des etudes hors-ligne) : `_elu`/`_stabilite` la calculent
        deja pour classer les familles entre elles, aucun appel GSA/Excel
        supplementaire ici. La stabilite GLOBALE (instab_bar_X) a son propre
        terme depuis le 12/10/2026 (un taux par critere, normalise par SON
        `coefficient_effectif`) : elle gate toujours `etat["ok"]`, et entre
        desormais aussi dans le cout."""
        coef_elu = self.job.coefficient or 1.0
        coef_stab = self.job.coefficient_stabilite or 1.0
        coef_els = self.job.coefficient_els or 1.0
        taux_elu = [r["taux"] / coef_elu
                   for r in (etat.get("taux_elu_par_famille") or {}).values()]
        taux_stab = ([r["taux_stabilite"] / coef_stab
                     for r in (stab or {}).get("par_famille", {}).values()]
                    if self.job.avec_stabilite else [])
        taux_els = [etat["taux_els"] / coef_els] if etat.get("taux_els") is not None else []
        taux_stab_glob = _taux_stab_globale_normalises(etat.get("criteres_stab_globale"))
        resultat = cout_configuration(self.poids_perimetre_kg(), taux_elu, taux_stab,
                                      taux_els, params, taux_stab_glob)
        return {"cout_kg": round(resultat["cout_kg"], 1)}

    def evaluer_configuration(self, genes: dict[int, dict | None],
                              params_cout: ParametresCout) -> dict:
        """Pose un INDIVIDU complet (plusieurs familles a la fois, cf.
        `poser_sections`), analyse UNE fois, et renvoie une ligne de journal
        avec le cout en plus du contrat habituel de `essayer` — necessaire a
        l'algorithme genetique, qui evalue une combinaison de familles d'un
        coup plutot qu'une famille apres l'autre."""
        self.poser_sections(genes)
        poids = self.poids_perimetre_kg()
        if not self.analyser():
            return {"poids_modele_kg": poids, "ok": False, "cout_kg": None,
                    "erreur": "Analyse GSA en échec avec cette configuration."}
        predim = {sid: _nom_predim_depuis_catalogue(self._par_id[sid]["feuille_catalogue"],
                                                    row["nom"])
                 for sid, row in genes.items() if row is not None}
        etat, _detail, stab = self._evaluer_complet(predim)
        return {"poids_modele_kg": poids, **etat, **self.cout(etat, stab, params_cout)}


# ------------------------------------------------------------- algorithmes
def _algo_escalier(ctx: _CtxGlobal) -> None:
    """Famille par famille, dans l'ordre choisi : on descend le catalogue de la
    famille courante (des sections les plus lourdes vers les plus legeres) tant
    que la STRUCTURE ENTIERE verifie ELU + ELS (+ stabilite si elle est prise en
    compte), et on passe a la suivante apres `profondeur` echecs consecutifs.

    La section retenue reste en place pour l'optimisation des familles
    suivantes : chacune est donc optimisee sur la structure DEJA allegee par
    celles qui la precedent — c'est ce qui rend l'ORDRE decisif (l'etude de
    sensibilite de `comparaison_modele/` mesure un facteur 3,4 entre deux
    ordres sur le meme treillis).

    Une famille est descendue en entier (pas arretee au premier echec) : les
    catalogues melangent hauteur et epaisseur, une section plus legere d'une
    autre serie peut passer la ou la precedente a echoue. `profondeur` (10 par
    defaut, comme l'onglet Optimisation) borne cette obstination."""
    for f in ctx.familles:
        if ctx.stop():
            return
        if not f.get("feuille_catalogue"):
            ctx.job.majer_famille(f["section"], {
                "etat": "non optimisable",
                "message": f"aucun catalogue comparable pour {f['profil_initial']!r}"})
            continue
        ctx.job.majer_famille(f["section"], {"etat": "en cours"})
        candidats = ctx.candidats(f)
        ctx.job.majer_famille(f["section"], {"nb_candidats": len(candidats)})
        retenue, ko = None, 0
        for i, row in enumerate(candidats):
            if ctx.stop():
                break
            progres("global", f"{f['nom']} — {row['nom']} : analyse GSA + ELU/ELS…",
                    i, len(candidats))
            ligne = ctx.essayer(f, row)
            ctx.journaliser(ligne)
            if ligne.get("ok"):
                retenue, ko = row, 0
            else:
                ko += 1
                if ko >= ctx.job.profondeur:
                    ctx.job.majer_famille(f["section"], {
                        "message": f"{ko} sections consécutives en échec — "
                                   "arrêt de cette famille"})
                    break
        ctx.figer_famille(f, retenue)


def _famille_la_plus_sollicitee(ctx: _CtxGlobal, actives: list[dict]) -> dict | None:
    """Parmi `actives`, la famille dont un critere NON global — ELU ou
    stabilite par barre, jamais la stabilite globale instab_bar_X qui ne
    designe aucune famille a modifier — est le plus proche de son seuil : le
    ratio taux/seuil le plus eleve, pas le taux brut, pour comparer
    equitablement des criteres a seuils differents (coefficient ELU vs
    coefficient de stabilite). Utilise par `_algo_plus_sollicite`.

    Reevalue l'ELU (et la stabilite si prise en compte) sur l'etat COURANT du
    modele — un cout en plus de celui deja paye par `essayer` sur l'etat
    RESULTANT de l'essai, cf. la note de cout dans `_algo_plus_sollicite`."""
    resume, detail = ctx._elu()
    sections_actives = {f["section"] for f in actives}
    par_id = {f["section"]: f for f in actives}
    meilleure_id, meilleur_ratio = None, -1.0
    for sid, r in resume["par_famille"].items():
        if sid not in sections_actives:
            continue
        ratio = r["taux"] / ctx.job.coefficient
        if ratio > meilleur_ratio:
            meilleure_id, meilleur_ratio = sid, ratio
    if ctx.job.avec_stabilite:
        stab = ctx._stabilite(detail, {})
        for sid, r in (stab.get("par_famille") or {}).items():
            if sid not in sections_actives:
                continue
            ratio = r["taux_stabilite"] / ctx.job.coefficient_stabilite
            if ratio > meilleur_ratio:
                meilleure_id, meilleur_ratio = sid, ratio
    return par_id.get(meilleure_id)


def _algo_plus_sollicite(ctx: _CtxGlobal) -> None:
    """A chaque etape, identifie — sur la structure ENTIERE — la famille la
    plus sollicitee au sens des criteres NON globaux (ELU et stabilite par
    barre ; jamais la stabilite globale instab_bar_X, qui porte sur des
    elements independants des familles et continue seulement a GATER chaque
    essai comme d'habitude, cf. `etat_courant`), et ne descend QUE celle-la
    d'une section. La structure est reevaluee entierement apres chaque essai
    — une famille allegee peut redistribuer les efforts et rendre une AUTRE
    famille plus critique : contrairement a `_algo_escalier`, l'ordre n'est
    donc jamais fige a l'avance, il decoule de l'etat courant du modele.

    Une famille reste en lice tant qu'elle a des candidats ET moins de
    `profondeur` echecs CONSECUTIFS — meme tolerance et meme raison que
    l'escalier (un catalogue melange hauteur et epaisseur, une section plus
    legere d'une autre serie peut passer la ou la precedente a echoue).

    Un essai en echec est TOUJOURS annule avant le tour suivant (retour a la
    derniere section acceptee, `_revenir`) : sans ca, l'etat casse laisse par
    un echec fausserait aussi bien le classement que la verification d'une
    AUTRE famille au tour suivant. L'algorithme s'arrete quand plus aucune
    famille active ne reste : « jusqu'a ce que plus rien ne fonctionne ».

    Cout : une evaluation ELU (+ stabilite si prise en compte) de PLUS par
    tour, dediee au classement, en plus de celle que fait deja `essayer` sur
    l'etat resultant de l'essai — deux etats du modele differents
    (avant/apres), donc pas mutualisables. Comme le mode stabilite
    approfondie, cet algorithme privilegie la justesse a la vitesse."""
    candidats = {f["section"]: ctx.candidats(f) for f in ctx.familles}
    index = {f["section"]: 0 for f in ctx.familles}
    ko = {f["section"]: 0 for f in ctx.familles}
    retenue: dict[int, dict | None] = {f["section"]: None for f in ctx.familles}
    epuisees: set[int] = set()
    demarrees: set[int] = set()
    for f in ctx.familles:
        if not f.get("feuille_catalogue"):
            ctx.job.majer_famille(f["section"], {
                "etat": "non optimisable",
                "message": f"aucun catalogue comparable pour {f['profil_initial']!r}"})
            epuisees.add(f["section"])

    while not ctx.stop():
        actives = [f for f in ctx.familles
                  if f["section"] not in epuisees
                  and index[f["section"]] < len(candidats[f["section"]])]
        if not actives:
            break
        f = _famille_la_plus_sollicitee(ctx, actives)
        if f is None:
            break
        sid = f["section"]
        if sid not in demarrees:
            ctx.job.majer_famille(sid, {"etat": "en cours",
                                        "nb_candidats": len(candidats[sid])})
            demarrees.add(sid)
        row = candidats[sid][index[sid]]
        index[sid] += 1
        progres("global",
                f"{f['nom']} — {row['nom']} (le plus sollicité) : "
                "analyse GSA + ELU/ELS…")
        ligne = ctx.essayer(f, row)
        ctx.journaliser(ligne)
        if ligne.get("ok"):
            retenue[sid] = row
            ko[sid] = 0
            continue
        ko[sid] += 1
        epuise = index[sid] >= len(candidats[sid])
        if ko[sid] >= ctx.job.profondeur or epuise:
            if ko[sid] >= ctx.job.profondeur:
                ctx.job.majer_famille(sid, {
                    "message": f"{ko[sid]} sections consécutives en échec — "
                               "arrêt de cette famille"})
            ctx.figer_famille(f, retenue[sid])
            epuisees.add(sid)
        else:
            ctx._revenir(f, retenue[sid])

    for f in ctx.familles:
        sid = f["section"]
        if sid in epuisees:
            continue
        if sid in demarrees:
            ctx.figer_famille(f, retenue[sid])
        elif not ctx.stop():
            ctx.job.majer_famille(sid, {
                "message": "jamais la plus sollicitée : aucun essai nécessaire"})
            ctx.figer_famille(f, retenue[sid])


# Reglages PROPRES a l'algorithme genetique, reglables sur la page (encadre
# « Paramètres génétiques »). Volontairement DISTINCTS de `profondeur`, qui
# reste le reglage de la descente famille par famille (escalier / plus
# sollicite) : une population n'a pas de « sections consecutives en echec ».
GENETIQUE_DEFAUTS = {
    "population": 24,        # individus evalues par generation
    "generations": 60,       # borne dure sur le nombre de generations
    "stagnation": 10,        # generations sans amelioration avant l'arret
    "mutation_pct": 15.0,    # probabilite de muter CHAQUE gene d'un enfant
    "croisement_pct": 90.0,  # probabilite de croiser deux parents (sinon clone)
}


def _valider_genetique(params: dict | None) -> dict:
    """Reglages genetiques de la page, bornes puis completes par leurs valeurs
    par defaut. Bornes : une population de 2 individus au moins (un tournoi
    n'aurait sinon personne a comparer), et des taux dans [0, 100] %."""
    valides = dict(GENETIQUE_DEFAUTS)
    for cle, mini, maxi in (("population", 2, 500), ("generations", 1, 1000),
                            ("stagnation", 1, 1000)):
        valeur = (params or {}).get(cle)
        if valeur not in (None, ""):
            try:
                valides[cle] = max(mini, min(maxi, int(valeur)))
            except (TypeError, ValueError):
                pass
    for cle in ("mutation_pct", "croisement_pct"):
        valeur = (params or {}).get(cle)
        if valeur not in (None, ""):
            try:
                valides[cle] = max(0.0, min(100.0, float(valeur)))
            except (TypeError, ValueError):
                pass
    return valides


def _algo_genetique(ctx: _CtxGlobal) -> None:
    """Recherche par ALGORITHME GENETIQUE sur TOUTES les familles A LA FOIS —
    contrairement a l'escalier et au « plus sollicité », qui ne changent
    jamais qu'UNE SEULE famille par essai, un individu ici porte une section
    par famille (`_CtxGlobal.evaluer_configuration`) : les familles sont donc
    cherchees EN COMBINAISON, pas les unes apres les autres — la dependance a
    l'ORDRE choisi qui caracterise l'escalier ([[comparaison-escalade-pratt]],
    facteur 3,4 sur le meme treillis) n'existe plus ici.

    FITNESS = la fonction cout (`_CtxGlobal.cout`, cf. `commun/opti/cout.py`),
    PAS un simple poids : contrairement aux deux autres algorithmes, qui ne
    retiennent jamais qu'un candidat verifiant TOUT (essai rejete sinon), un
    individu genetique PEUT violer un critere — la penalite (lissee) guide
    quand meme la recherche vers le domaine admissible au lieu de rejeter
    l'essai en bloc. Un individu qui verifie tout a un cout EXACTEMENT egal a
    sa masse (aucune penalite).

    REPRESENTATION : {section de famille: indice dans `candidats(f)`, ou -1
    pour la section D'ORIGINE} — jamais une section plus LOURDE que l'origine
    (meme catalogue que les deux autres algorithmes, deja filtre par
    `candidats`). SELECTION par tournoi (3 individus tires au sort, le
    meilleur cout gagne) ; CROISEMENT uniforme (chaque gene vient au hasard
    d'un parent ou de l'autre) ; MUTATION par « fluage » (+-1 cran dans le
    catalogue, 70 % du temps) ou tirage complet (30 %) ; ELITISME (le meilleur
    individu d'une generation est toujours reconduit tel quel).

    REGLAGES : `job.genetique` (population, generations, stagnation, taux de
    mutation et de croisement — cf. `GENETIQUE_DEFAUTS`), saisis dans l'encadre
    « Paramètres génétiques » de la page. `profondeur` n'est PAS utilisee ici :
    elle compte des sections consecutives en echec, notion qui n'a pas de sens
    pour une population — l'arret par stagnation a son propre reglage.

    ARRET : `stagnation` generations consecutives sans amelioration du meilleur
    cout, ou `generations` generations, ou catalogue de toutes les familles
    epuise (population entierement figee sur -1).

    A la fin, chaque famille est figee (`figer_famille`) sur le gene du
    MEILLEUR individu trouve — meme mecanique que les deux autres
    algorithmes, donc le bilan par famille fonctionne sans adaptation."""
    for f in ctx.familles:
        if not f.get("feuille_catalogue"):
            ctx.job.majer_famille(f["section"], {
                "etat": "non optimisable",
                "message": f"aucun catalogue comparable pour {f['profil_initial']!r}"})
    actives = [f for f in ctx.familles if f.get("feuille_catalogue")]
    if not actives:
        return

    candidats = {f["section"]: ctx.candidats(f) for f in actives}
    for f in actives:
        ctx.job.majer_famille(f["section"], {
            "etat": "en cours", "nb_candidats": len(candidats[f["section"]])})

    # cout de l'etat D'ORIGINE (le modele n'a encore ete touche par aucun
    # essai a ce stade) : sert de PLAFOND au graphique cote page (app.js::
    # dessinerGrapheGlobal n'affiche jamais un individu plus cher que ca).
    etat0, _detail0, stab0 = ctx._evaluer_complet()
    cout_initial = ctx.cout(etat0, stab0, PARAMS_COUT)["cout_kg"]
    with ctx.job.lock:
        ctx.job.meta["cout_initial_kg"] = cout_initial

    reglages = ctx.job.genetique
    taille_population = int(reglages["population"])
    generations_max = int(reglages["generations"])
    stagnation_max = int(reglages["stagnation"])
    proba_mutation = float(reglages["mutation_pct"]) / 100.0
    proba_croisement = float(reglages["croisement_pct"]) / 100.0

    rng = random.Random()

    def gene_aleatoire(sid: int) -> int:
        n = len(candidats[sid])
        return rng.randint(-1, n - 1) if n else -1

    def individu_aleatoire() -> dict[int, int]:
        return {f["section"]: gene_aleatoire(f["section"]) for f in actives}

    def row_de(sid: int, allele: int) -> dict | None:
        return candidats[sid][allele] if allele is not None and allele >= 0 else None

    def genes_lignes(individu: dict[int, int]) -> dict[int, dict | None]:
        return {sid: row_de(sid, allele) for sid, allele in individu.items()}

    def tournoi(evalues: list[tuple[float, dict[int, int]]]) -> dict[int, int]:
        echantillon = rng.sample(evalues, min(3, len(evalues)))
        return min(echantillon, key=lambda t: t[0])[1]

    def croiser(a: dict[int, int], b: dict[int, int]) -> dict[int, int]:
        if rng.random() > proba_croisement:
            return dict(a)
        return {sid: (a[sid] if rng.random() < 0.5 else b[sid]) for sid in a}

    def muter(individu: dict[int, int]) -> dict[int, int]:
        resultat = dict(individu)
        for f in actives:
            sid = f["section"]
            if rng.random() >= proba_mutation:
                continue
            n = len(candidats[sid])
            if not n:
                continue
            if rng.random() < 0.7:                      # fluage : +-1 cran
                resultat[sid] = max(-1, min(n - 1, resultat[sid] + rng.choice((-1, 1))))
            else:                                         # sinon : tirage complet
                resultat[sid] = rng.randint(-1, n - 1)
        return resultat

    etat_boucle = {"generation": 0}

    def evaluer(individu: dict[int, int], indice: int) -> dict:
        genes = genes_lignes(individu)
        generation = etat_boucle["generation"]
        ligne = {
            "famille": None, "famille_nom": "Algorithme génétique", "ordre": None,
            "nom": f"génération {generation} · individu {indice}", "profil_gsa": "",
            "masse_kg_m": None, "aire_m2": None, "reduction_pct": None,
            "masse_gagnee_kg_m": None, "masse_gagnee_kg_total": None,
            "generation": generation, "individu": indice,
            "resume": " · ".join(
                f"{ctx._par_id[sid]['nom']} = " + (row["nom"] if row else "origine")
                for sid, row in genes.items()),
            **ctx.evaluer_configuration(genes, PARAMS_COUT),
        }
        ctx.journaliser(ligne)
        return ligne

    population = [{f["section"]: -1 for f in actives}]        # etat d'origine
    while len(population) < taille_population:
        population.append(individu_aleatoire())

    meilleur_individu: dict[int, int] | None = None
    meilleur_cout = math.inf
    stagnation = 0
    for generation in range(1, generations_max + 1):
        if ctx.stop():
            break
        etat_boucle["generation"] = generation
        evalues: list[tuple[float, dict[int, int]]] = []
        arret = False
        for i, individu in enumerate(population):
            if ctx.stop():
                arret = True
                break
            progres("global",
                    f"génétique — génération {generation}/{generations_max}, "
                    f"individu {i + 1}/{len(population)}…", i, len(population))
            ligne = evaluer(individu, i + 1)
            cout = ligne.get("cout_kg")
            evalues.append((cout if cout is not None else math.inf, individu))
        if evalues:
            evalues.sort(key=lambda t: t[0])
            if evalues[0][0] < meilleur_cout - 1e-9:
                meilleur_cout, meilleur_individu = evalues[0]
                stagnation = 0
            else:
                stagnation += 1
        if arret or not evalues:
            break
        if stagnation >= stagnation_max:
            break
        nouvelle = [evalues[0][1]]                             # elitisme
        while len(nouvelle) < len(population):
            enfant = croiser(tournoi(evalues), tournoi(evalues))
            nouvelle.append(muter(enfant))
        population = nouvelle

    for f in actives:
        allele = (meilleur_individu or {}).get(f["section"], -1)
        ctx.figer_famille(f, row_de(f["section"], allele))


ALGOS_GLOBAUX: dict[str, dict] = {
    "escalier": {
        "libelle": "Escalier (famille par famille)",
        "description": ("Dans l'ordre choisi, chaque famille est réduite tant "
                        "que la structure entière vérifie ELU, ELS (et la "
                        "stabilité si elle est prise en compte) ; on passe à la "
                        "suivante après 10 échecs consécutifs. La section "
                        "retenue reste en place pour les familles suivantes : "
                        "l'ordre change le résultat."),
        "fonction": _algo_escalier,
    },
    "plus_sollicite": {
        "libelle": "Le plus sollicité d'abord (ordre dynamique)",
        "description": ("À chaque étape, la famille la plus proche de son "
                        "seuil (ELU ou stabilité par barre — jamais la "
                        "stabilité globale) est réduite d'une section, puis "
                        "toute la structure est réévaluée pour retrouver le "
                        "nouvel endroit le plus sollicité : l'ordre n'est "
                        "donc pas fixé à l'avance, il dépend de l'état "
                        "courant du modèle. Une famille est écartée après 10 "
                        "échecs consécutifs ou un catalogue épuisé. Plus lent "
                        "que l'escalier (l'état le plus sollicité est "
                        "recalculé à chaque essai)."),
        "fonction": _algo_plus_sollicite,
    },
    "genetique": {
        "libelle": "Algorithme génétique (toutes les familles à la fois)",
        "description": ("Recherche par population : chaque individu porte une "
                        "section par famille à la fois, jugé par la fonction "
                        "coût (masse pénalisée si l'ELU, la stabilité ou l'ELS "
                        "sont dépassés — un individu qui vérifie tout coûte "
                        "exactement sa masse). Contrairement aux deux "
                        "algorithmes ci-dessus, les familles sont cherchées EN "
                        "COMBINAISON, pas les unes après les autres : aucune "
                        "dépendance à l'ordre choisi. Ses réglages lui sont "
                        "propres (encadré « Paramètres génétiques ») ; la "
                        "profondeur, qui compte des sections consécutives en "
                        "échec, ne s'applique pas à une population."),
        "fonction": _algo_genetique,
    },
}


class JobGlobal:
    """Etat partage entre le thread GSA (qui deroule l'algorithme) et les polls
    de la page — memes conventions que `JobOptim` (lock/stop/etat/erreur)."""

    def __init__(self, nom: str, elu: str, els: str, familles: list[dict],
                 algo: str, profondeur: int,
                 fy_Pa: float | None, coefficient: float,
                 reglages_els: dict | None, nuance_modele: bool,
                 coefs_stabilite: dict | None, longueur_par_element: bool,
                 avec_stabilite: bool, stabilite_approfondie: bool,
                 elu_perimetre_complet: bool,
                 coefficient_els: float = 1.0,
                 coefficient_stabilite: float = 1.0,
                 reglages_stab_globale: dict | None = None,
                 avec_stab_globale: bool = True,
                 genetique: dict | None = None):
        self.nom = nom
        self.elu = elu
        self.els = els
        # familles A OPTIMISER, DANS L'ORDRE de la page : [{section, coefs,
        # longueur_par_element}] — l'ordre est le parametre principal de
        # l'algorithme escalier, pas un detail d'affichage
        self.familles = familles
        self.algo = algo
        # profondeur : sections consecutives en echec avant de passer a la
        # famille suivante — propre a la descente famille par famille
        # (escalier, plus sollicite). L'algorithme genetique l'ignore : ses
        # reglages a lui sont dans `genetique` (cf. `_algo_genetique`).
        self.profondeur = profondeur
        self.genetique = _valider_genetique(genetique)
        self.fy_Pa = fy_Pa
        self.coefficient = coefficient
        self.coefficient_els = coefficient_els
        self.coefficient_stabilite = coefficient_stabilite
        self.reglages_els = reglages_els or {}
        self.nuance_modele = nuance_modele
        self.coefs_stabilite = coefs_stabilite or {}
        self.longueur_par_element = longueur_par_element
        self.avec_stabilite = avec_stabilite
        self.stabilite_approfondie = stabilite_approfondie
        # True : l'ELU est verifie sur TOUTES les familles acier du modele, pas
        # seulement celles qu'on optimise (plus lent, mais couvre les familles
        # figees qui subissent la redistribution)
        self.elu_perimetre_complet = elu_perimetre_complet
        # longueurs de flambement/deversement des criteres de stabilite
        # GLOBAUX (elements nommes instab_bar_X) — meme convention que
        # `JobOptim.reglages_stab_globale`.
        self.reglages_stab_globale = reglages_stab_globale or {}
        # case « prendre en compte » PROPRE aux criteres globaux — cf.
        # `JobOptim.avec_stab_globale` (meme independance vis-a-vis de
        # `avec_stabilite`)
        self.avec_stab_globale = avec_stab_globale
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.essais: list[dict] = []       # journal : une ligne par candidat essaye
        self.bilan: list[dict] = []        # une ligne par famille, mise a jour en continu
        self.meta: dict = {}
        self.etat = "en_cours"
        self.erreur: str | None = None
        # {section de famille: {element: longueur_m}} de tout le PERIMETRE —
        # rempli une fois par `_optimiser_global` (la longueur ne depend pas de
        # l'essai), sert UNIQUEMENT a `ouvrir_excel_candidat` pour reconstruire
        # les entrees du classeur SANS rouvrir GSA (meme role que
        # `JobOptim.longueurs`, par famille plutot que par groupe unique ici).
        self.longueurs_par_famille: dict[int, dict[int, float]] = {}

    def ajouter_essai(self, ligne: dict) -> None:
        with self.lock:
            self.essais.append(ligne)

    def majer_famille(self, section: int, maj: dict) -> None:
        with self.lock:
            for b in self.bilan:
                if b["section"] == section:
                    b.update(maj)
                    return


GLOBAL_JOBS: dict[str, JobGlobal] = {}
GLOBAL_JOBS_LOCK = threading.Lock()


def _optimiser_global(job: JobGlobal) -> None:
    """Thread GSA : prepare le perimetre, evalue l'etat initial, deroule
    l'algorithme choisi, puis reevalue l'etat final. Ne leve jamais : les
    echecs partent dans `job.erreur`."""
    ctx = None
    try:
        chemin = MODEL_DIR / Path(job.nom).name
        if not chemin.exists():
            raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
        algo = ALGOS_GLOBAUX.get(job.algo)
        if algo is None:
            raise DimensionnementError(f"Algorithme inconnu : {job.algo!r}.")
        progres("global", "copie et ouverture du modèle (GsaAPI)…")
        with GsaModel(chemin) as m:
            m.check_analysis_setup()
            refs = refs_elu_els(m, job.elu, job.els)
            criteres_service = _criteres_els(m, job.reglages_els)
            # criteres de stabilite GLOBAUX (elements nommes instab_bar_X,
            # cf. commun/stabilite_globale.py) : decouverts une fois, comme
            # les criteres ELS — verifies a chaque etat courant du modele
            # (`_CtxGlobal._stabilite_globale`), donc a chaque essai.
            criteres_globales = _stab_globale_du_modele(m, job.reglages_stab_globale)
            nuance = _nuance_acier(m.materials())
            fy_force = None if job.nuance_modele else job.fy_Pa

            # tables seules (aucune analyse necessaire a ce stade) : on decoupe
            # les familles AVANT d'analyser, pour que les proprietes dediees
            # soient en place des la premiere analyse
            fiches = _familles_acier(
                m, sections_acier(m, fy_Pa=fy_force, source_av="gsa"))
            choisies = []
            for i, entree in enumerate(job.familles):
                fiche = fiches.get(entree["section"])
                if fiche is None:
                    continue
                fiche.update(entree)
                fiche["ordre"] = i + 1
                fiche["feuille_catalogue"] = _famille_catalogue(
                    fiche["profil_initial"])[0]
                choisies.append(fiche)
            if not choisies:
                raise DimensionnementError(
                    "Aucune famille à optimiser : cocher au moins une famille "
                    "acier dans le tableau.")

            perimetre = ([fiches[k] for k in sorted(fiches)]
                         if job.elu_perimetre_complet else list(choisies))

            with job.lock:
                job.bilan = [{
                    "section": f["section"], "ordre": f["ordre"], "nom": f["nom"],
                    "profil_initial": f["profil_initial"],
                    "masse_initiale_kg_m": f["masse_initiale_kg_m"],
                    "longueur_totale_m": f["longueur_totale_m"],
                    "nb_barres": len(f["elements"]),
                    "feuille_catalogue": f["feuille_catalogue"],
                    "elements": f["elements"],
                    "etat": "en attente" if f["feuille_catalogue"] else "non optimisable",
                    "message": None if f["feuille_catalogue"] else
                               f"aucun catalogue comparable pour {f['profil_initial']!r}",
                    "nb_candidats": None, "nom_retenu": None, "profil_retenu": None,
                    "masse_retenue_kg_m": None, "reduction_pct": None,
                    "masse_gagnee_kg_m": None, "masse_gagnee_kg_total": None,
                } for f in choisies]

            # propriete DEDIEE a chaque famille optimisee : on la mute sans
            # jamais toucher aux autres (meme garde-fou que _extraire_optim)
            for f in choisies:
                f["prop_id"] = m.section_dediee(f["elements"],
                                                nom=f"Optim {f['nom']}")

            progres("global", "analyse GSA du modèle (état initial)…")
            timings = m.analyse()
            if not all(t["ok"] for t in timings):
                raise DimensionnementError("Analyse GSA en échec sur le modèle actuel.")

            # etiquetage des permutations sur une barre temoin : l'expansion
            # d'une enveloppe ne depend que de sa definition, jamais de la
            # raideur des barres — valable pour tous les candidats
            temoin = perimetre[0]["elements"][0]
            efforts0 = efforts_par_permutation(
                m._result(refs["ELU"]), str(temoin), POSITIONS).get(temoin)
            if efforts0 is None:
                raise DimensionnementError(
                    f"La combinaison {refs['ELU']} n'a pas de résultats sur ce modèle.")
            nb_perm = efforts0.shape[0]
            libelles_elu = libelles_permutations(
                m, int(refs["ELU"][1:]), temoin, nb_perm, POSITIONS)["libelles"]
            libelles_els = _libelles_els(m, refs.get("ELS"), temoin, POSITIONS)

            ctx = _CtxGlobal(job, m, refs, nuance, choisies, perimetre,
                             criteres_service, nb_perm, libelles_elu, libelles_els,
                             criteres_globales)
            job.longueurs_par_famille = {f["section"]: f["longueurs"] for f in perimetre}

            progres("global", "état initial : ELU + ELS"
                    + (" + stabilité EC3" if job.avec_stabilite else "") + "…")
            initial = ctx.etat_courant()
            if initial["famille_gouvernante"] is None:
                raise DimensionnementError(
                    "Aucune barre exploitable à l'ELU dans le périmètre : "
                    "vérifier la combinaison ELU et le choix des familles.")
            poids_initial = sum(f["masse_initiale_kg_m"] * f["longueur_totale_m"]
                                for f in choisies)
            with job.lock:
                job.meta = {
                    "algo": job.algo, "libelle_algo": algo["libelle"],
                    "profondeur": job.profondeur, "coefficient": job.coefficient,
                    # reglages genetiques REELLEMENT utilises (bornes comprises)
                    # — la carte de statistiques les affiche a la place de la
                    # profondeur quand c'est cet algorithme qui a tourne
                    "genetique": job.genetique,
                    "coefficient_els": job.coefficient_els,
                    "coefficient_stabilite": job.coefficient_stabilite,
                    "elu": refs["ELU"], "els_combinaison": refs.get("ELS"),
                    "criteres_els": criteres_service, "nb_perm": nb_perm,
                    "avec_stabilite": job.avec_stabilite,
                    "avec_stab_globale": job.avec_stab_globale,
                    "stabilite_approfondie": job.stabilite_approfondie,
                    "elu_perimetre_complet": job.elu_perimetre_complet,
                    "nb_familles": len(choisies),
                    "nb_familles_perimetre": len(perimetre),
                    "nb_barres_perimetre": sum(len(f["elements"]) for f in perimetre),
                    "poids_initial_kg": round(poids_initial, 1),
                    "initial": initial,
                    "nuance": nuance,
                    "criteres_stab_globale": [
                        {"nom": c["nom"], "actif": c["actif"], "probleme": c.get("probleme"),
                         "longueur_totale_m": c.get("longueur_totale_m")}
                        for c in criteres_globales],
                }

            algo["fonction"](ctx)

            progres("global", "état final : vérification du modèle optimisé…")
            with job.lock:
                gain = sum(b["masse_gagnee_kg_total"] or 0.0 for b in job.bilan)
            final = ctx.etat_courant()
            with job.lock:
                job.meta["final"] = final
                job.meta["gain_kg_total"] = round(gain, 1)
                job.meta["gain_pct"] = round(100.0 * gain / poids_initial, 1) \
                    if poids_initial else None
                job.etat = "arrete" if job.stop.is_set() else "fini"
        progres("global", "terminé")
    except BaseException as e:                                    # noqa: BLE001
        with job.lock:
            job.etat = "erreur"
            job.erreur = str(e)
        progres("global", "terminé")
        if not isinstance(e, (DimensionnementError, ConfigurationAnalyseError,
                              FileNotFoundError, ValueError, KeyError)):
            traceback.print_exc()
    finally:
        if ctx is not None:
            ctx.fermer()


def global_demarrer(params: dict) -> dict:
    """Demarre une optimisation globale et renvoie son identifiant."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    familles = []
    for f in params.get("familles") or []:
        try:
            sid = int(f.get("section") or 0)
        except (TypeError, ValueError):
            continue
        if not sid:
            continue
        coefs, longueur_par_element = valider_coefs(f.get("coefs") or {})
        familles.append({"section": sid, "coefs": coefs,
                         "longueur_par_element": longueur_par_element})
    if not familles:
        raise DimensionnementError(
            "Aucune famille sélectionnée : cocher au moins une famille acier.")
    algo = str(params.get("algo") or "escalier")
    if algo not in ALGOS_GLOBAUX:
        raise DimensionnementError(f"Algorithme inconnu : {algo!r}.")
    crit = params.get("criteres") or {}
    cfg = lire_config()
    fy_Pa = float(crit["fy_Pa"]) if crit.get("fy_Pa") else \
        cfg["critere_contrainte"]["fy_Pa"]
    coefficient = float(crit["coefficient"]) if crit.get("coefficient") else \
        cfg["critere_contrainte"]["coefficient"]
    coefficient_els = float(crit["coefficient_els"]) if crit.get("coefficient_els") else \
        cfg["critere_els"]["coefficient"]
    coefficient_stabilite = float(crit["coefficient_stabilite"]) if crit.get("coefficient_stabilite") else \
        cfg["critere_stabilite"]["coefficient"]
    profondeur = int(params.get("profondeur") or SEUIL_KO_CONSECUTIFS)
    coefs_stabilite, longueur_par_element = valider_coefs(params.get("coefs") or {})
    job = JobGlobal(nom, params.get("elu") or "", params.get("els") or "",
                    familles, algo, max(1, profondeur),
                    fy_Pa, coefficient, params.get("criteres_els") or {},
                    bool(params.get("nuance_modele")),
                    coefs_stabilite, longueur_par_element,
                    params.get("avec_stabilite", True) is not False,
                    bool(params.get("stabilite_approfondie")),
                    # coche par defaut cote page : absente de la requete, on
                    # retient le perimetre COMPLET (le cas sur), pas l'inverse
                    params.get("elu_perimetre_complet", True) is not False,
                    coefficient_els, coefficient_stabilite,
                    params.get("reglages_stab_globale") or {},
                    params.get("avec_stab_globale", True) is not False,
                    params.get("genetique") or {})
    jid = uuid.uuid4().hex
    with GLOBAL_JOBS_LOCK:
        for k in [k for k, j in GLOBAL_JOBS.items() if j.etat != "en_cours"]:
            del GLOBAL_JOBS[k]
        GLOBAL_JOBS[jid] = job
    GSA.soumettre(_optimiser_global, job)
    return {"job": jid, "modele": chemin.name}


def global_etat(jid: str, depuis: int) -> dict:
    """Etat d'une optimisation globale : nouveaux essais depuis `depuis`, bilan
    par famille (reenvoye en entier : il est court et change en place), meta et
    statut."""
    with GLOBAL_JOBS_LOCK:
        job = GLOBAL_JOBS.get(jid)
    if job is None:
        raise DimensionnementError("Calcul inconnu ou expiré.")
    with job.lock:
        return {"essais": job.essais[depuis:], "recus": len(job.essais),
                "bilan": job.bilan, "meta": job.meta,
                "etat": job.etat, "erreur": job.erreur}


def global_arreter(jid: str) -> dict:
    """Demande l'arret d'une optimisation globale (coupe entre deux essais)."""
    with GLOBAL_JOBS_LOCK:
        job = GLOBAL_JOBS.get(jid)
    if job is not None:
        job.stop.set()
    return {"ok": True}


def charger_global(params: dict) -> dict:
    """Enregistre `<modele>_opti.gwb` avec la section retenue de CHAQUE famille
    optimisee, puis l'ouvre dans GSA. Meme convention que
    `charger_section_optim` (copie ecrasee a chaque appel, source jamais
    modifiee), mais pour plusieurs familles d'un coup."""
    nom = params.get("modele") or ""
    chemin = MODEL_DIR / Path(nom).name
    if not chemin.exists():
        raise FileNotFoundError(f"Modèle introuvable : {chemin.name}")
    familles = params.get("familles") or []
    if not familles:
        raise DimensionnementError("Aucune section retenue à charger.")
    destination = MODEL_DIR / f"{chemin.stem}_opti.gwb"
    appliquees = []
    with GsaModel(chemin) as m:
        for f in familles:
            profil = str(f.get("profil_gsa") or "").strip()
            if not profil:
                continue
            elements = [int(e) for e in (f.get("elements") or [])]
            prop_id = m.section_dediee(elements, nom="Optim") if elements \
                else int(f.get("section") or 0)
            if not prop_id:
                continue
            m.set_section_profile(prop_id, profil)
            appliquees.append(profil)
        if not appliquees:
            raise DimensionnementError("Aucune section retenue à charger.")
        # meme raison que `charger_section_optim` : sans re-analyse, le fichier
        # enregistre porte les nouvelles sections et les anciens resultats
        avertissement = None
        timings = m.analyse()
        if not all(t["ok"] for t in timings):
            avertissement = ("Sections appliquées et fichier enregistré, mais "
                             "l'analyse GSA a échoué : les résultats du fichier "
                             "ne correspondent pas à ces sections — relancer "
                             "l'analyse dans GSA.")
        m.save_to(destination)

    reponse = {"ok": True, "modele": destination.name, "sections": appliquees,
               "modeles": liste_modeles()}
    if avertissement:
        reponse["avertissement"] = avertissement
    try:
        os.startfile(destination)                  # ouvre avec GSA (association Windows)
    except OSError as ex:
        # ne pas ecraser un avertissement d'analyse deja pose
        reponse["avertissement"] = " ".join(filter(None, [
            reponse.get("avertissement"),
            f"Fichier enregistré mais l'ouverture a échoué : {ex}"]))
    return reponse


# ------------------------------------------------------------------ serveur
class Handler(BaseHTTPRequestHandler):

    timeout = 30        # une connexion muette (preconnexion navigateur) est lachee

    def log_message(self, fmt, *args):          # journal compact
        print(f"  [{self.log_date_time_string()}] {fmt % args}")

    def _json(self, data, code=200):
        corps = json.dumps(data, ensure_ascii=False,
                           default=_json_defaut).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _erreur(self, e: Exception, code=400):
        if not isinstance(e, (DimensionnementError, ConfigurationAnalyseError,
                              FileNotFoundError, ValueError, KeyError)):
            traceback.print_exc()
            code = 500
        self._json({"erreur": str(e)}, code)

    def _fichier(self, chemin: Path):
        if not chemin.is_file():
            self.send_error(404)
            return
        corps = chemin.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(chemin.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    # -- routes ------------------------------------------------------------
    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path in ("/", "/index.html"):
                self._fichier(STATIC / "index.html")
            elif url.path.startswith("/static/"):
                self._fichier(STATIC / Path(url.path).name)
            elif url.path == "/api/etat":
                cfg = lire_config()
                self._json({
                    "modeles": liste_modeles(),
                    "criteres": {
                        "fy_MPa": cfg["critere_contrainte"]["fy_Pa"] / 1e6,
                        "coefficient": cfg["critere_contrainte"]["coefficient"],
                        "coefficient_els": cfg["critere_els"]["coefficient"],
                        "coefficient_stabilite": cfg["critere_stabilite"]["coefficient"],
                    },
                    "criteres_elu": list(CRITERES),
                    "critere_base": CRITERE_BASE,
                    "libelles_criteres": LIBELLES,
                    # algorithmes de l'onglet Opt. globale : la page remplit son
                    # menu deroulant avec ce que le serveur declare, un
                    # algorithme ajoute a ALGOS_GLOBAUX y apparait sans toucher
                    # au HTML (meme principe que commun/algo_opti::ALGOS)
                    "algos_globaux": [
                        {"cle": k, "libelle": a["libelle"],
                         "description": a["description"]}
                        for k, a in ALGOS_GLOBAUX.items()],
                    "profondeur_defaut": SEUIL_KO_CONSECUTIFS,
                    # reglages de l'algorithme genetique : la page pre-remplit
                    # son encadre avec, comme pour `profondeur_defaut`
                    "genetique_defauts": GENETIQUE_DEFAUTS,
                })
            elif url.path == "/api/wiki":
                self._json({"pages": liste_wiki()})
            elif url.path == "/api/progression":
                self._json(etat_progression())
            elif url.path == "/api/resume":
                nom = parse_qs(url.query).get("modele", [""])[0]
                self._json(GSA.executer(resume_modele, nom))
            elif url.path == "/api/vue-sections":
                nom = parse_qs(url.query).get("modele", [""])[0]
                self._json(GSA.executer(vue_sections_modele, nom))
            elif url.path == "/api/elu/poll":
                q = parse_qs(url.query)
                jid = q.get("job", [""])[0]
                depuis = int(q.get("depuis", ["0"])[0] or 0)
                self._json(elu_etat(jid, depuis))
            elif url.path == "/api/optim/poll":
                q = parse_qs(url.query)
                jid = q.get("job", [""])[0]
                depuis = int(q.get("depuis", ["0"])[0] or 0)
                self._json(optim_etat(jid, depuis))
            elif url.path == "/api/global/poll":
                q = parse_qs(url.query)
                jid = q.get("job", [""])[0]
                depuis = int(q.get("depuis", ["0"])[0] or 0)
                self._json(global_etat(jid, depuis))
            else:
                self.send_error(404)
        except Exception as e:                                  # noqa: BLE001
            self._erreur(e)

    def do_POST(self):
        url = urlparse(self.path)
        try:
            taille = int(self.headers.get("Content-Length", 0))
            corps = self.rfile.read(taille)
            if url.path == "/api/upload":
                nom = Path(parse_qs(url.query).get("nom", [""])[0]).name
                if not nom.lower().endswith(".gwb"):
                    raise ValueError("Seuls les fichiers .gwb sont acceptés.")
                if not corps:
                    raise ValueError("Fichier vide.")
                (MODEL_DIR / nom).write_bytes(corps)
                self._json({"ok": True, "modele": nom, "modeles": liste_modeles()})
            elif url.path == "/api/elu/start":
                self._json(elu_demarrer(json.loads(corps or b"{}")))
            elif url.path == "/api/elu/stop":
                params = json.loads(corps or b"{}")
                self._json(elu_arreter(params.get("job") or ""))
            elif url.path == "/api/optim/start":
                self._json(optim_demarrer(json.loads(corps or b"{}")))
            elif url.path == "/api/optim/stop":
                params = json.loads(corps or b"{}")
                self._json(optim_arreter(params.get("job") or ""))
            elif url.path == "/api/optim/charger-section":
                self._json(charger_section_optim(json.loads(corps or b"{}")))
            elif url.path == "/api/global/start":
                self._json(global_demarrer(json.loads(corps or b"{}")))
            elif url.path == "/api/global/stop":
                params = json.loads(corps or b"{}")
                self._json(global_arreter(params.get("job") or ""))
            elif url.path == "/api/global/charger":
                self._json(charger_global(json.loads(corps or b"{}")))
            elif url.path == "/api/stabilite-globale":
                self._json(GSA.executer(stabilite_globale_verifier,
                                        json.loads(corps or b"{}")))
            elif url.path == "/api/excel-barre":
                self._json(ouvrir_excel_barre(json.loads(corps or b"{}")))
            elif url.path == "/api/excel-candidat":
                self._json(ouvrir_excel_candidat(json.loads(corps or b"{}")))
            elif url.path == "/api/excel-stab-globale":
                self._json(ouvrir_excel_stab_globale(json.loads(corps or b"{}")))
            else:
                self.send_error(404)
        except Exception as e:                                  # noqa: BLE001
            self._erreur(e)


def _json_defaut(o):
    """Sauve-qui-peut du serialiseur. Les scalaires numpy sont convertis en
    nombres Python (les stringifier — ce que fait `default=str` — donnerait des
    chaines la ou la page attend des nombres) ; tout le reste retombe sur str,
    comme dans `app_old/server.py`."""
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        v = float(o)
        return None if math.isnan(v) or math.isinf(v) else v
    return str(o)


def main() -> None:
    parser = argparse.ArgumentParser(description="Interface web appv2 du dimensionneur GSA")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--no-browser", action="store_true",
                        help="ne pas ouvrir le navigateur au demarrage")
    args = parser.parse_args()

    adresse = f"http://localhost:{args.port}"

    # allow_reuse_address laisserait, sous Windows, DEUX instances se lier au
    # meme port sans erreur (le navigateur tombe alors sur la mauvaise et la
    # page ne repond plus) : on exige un port libre et on echoue clairement.
    class Serveur(ThreadingHTTPServer):
        allow_reuse_address = False

    try:
        serveur = Serveur(("127.0.0.1", args.port), Handler)
    except OSError:
        sys.exit(f"Le port {args.port} est deja pris : appv2 est probablement "
                 "deja lance (verifier les processus python), ou choisir un "
                 "autre port avec --port.")
    print(f"appv2 -> {adresse}   (Ctrl+C pour arreter)")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(adresse)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArret.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
