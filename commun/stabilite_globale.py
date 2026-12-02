# -*- coding: utf-8 -*-
"""Criteres de stabilite EC3 §6.3 GLOBAUX, lus dans le MODELE par le NOM des
ELEMENTS — pendant de `commun/els_noeuds.py` (criteres ELS par noms de
NOEUDS), pour la meme raison : un ouvrage reel a des membres continus
(membrure d'un treillis, poteau file sur plusieurs etages...) que le maillage
GSA decoupe en plusieurs elements 1D pour des besoins d'analyse — le
flambement/deversement de CE membre porte sur sa longueur REELLE, pas sur
celle d'un seul element du decoupage.

CONVENTION DE NOMMAGE
----------------------
`instab_bar_X` — X un indice libre (un chiffre en general). TOUS les elements
1D portant ce nom forment UNE chaine : mis bout a bout par leur topologie
(noeuds partages), ils doivent former un unique segment continu, sans
embranchement ni boucle, et porter tous le MEME PROFIL — pas forcement la
MEME PROPRIETE GSA : un modele peut tres bien donner une propriete distincte
a chaque element (pour que chacun reste selectionnable individuellement dans
l'app) tout en leur affectant le meme profil catalogue, c'est le cas normal
d'un membre physique maille en plusieurs elements.

CE QUE CE MODULE CALCULE (et rien de plus — l'appelant fait le lien avec
`commun/stabilite_ec3`, comme `appv2/server.py` le fait deja pour une barre
isolee via `_entrees_classeur`) :

  - la DECOUVERTE des chaines et leur ORDRE (`criteres_du_modele`) ;
  - la LONGUEUR TOTALE de chaque chaine (somme des longueurs d'element) ;
  - pour une combinaison GSA donnee, le VECTEUR DE REPONSE concatene de toute
    la chaine (`diagramme`) : les 6 composantes du torseur, permutation par
    permutation, a chaque position echantillonnee de CHAQUE element, mises
    bout a bout dans l'ORDRE DE LA CHAINE (en retournant l'echantillonnage
    des elements pris a l'envers), avec l'ABSCISSE GLOBALE (en m depuis le
    debut de la chaine) de chaque colonne.

Une fois ce vecteur construit, il se comporte EXACTEMENT comme celui d'une
seule barre (meme forme (permutation, position, 6)) : la recherche de la
case dimensionnante (`dimensionnant.permutation_dimensionnante`) et
l'echantillonnage du diagramme de moment a une abscisse quelconque
(`interpoler`, via l'abscisse globale) s'appliquent sans modification.

CE QUE CE MODULE NE FAIT PAS : aucune formule EC3, aucune resolution de
profil catalogue — c'est le role d'`appv2/server.py` (qui a deja tout cela
pour une barre isolee) et de `commun/stabilite_ec3`.
"""
from __future__ import annotations

import re

import numpy as np

from commun.gsa_bridge.permutations import efforts_par_permutation, positions_pct

# nom d'element -> critere. Meme convention que `commun/els_noeuds.py` : X est
# un indice libre, insensible a la casse.
MOTIF = re.compile(r"^\s*instab_bar_(\S+?)\s*$", re.IGNORECASE)


class StabiliteGlobaleError(ValueError):
    """Critere declare dans le modele mais inexploitable (chaine invalide,
    sections differentes...)."""


def _cle_indice(indice: str):
    """Tri naturel des indices, meme logique que `commun/els_noeuds.py`."""
    return (0, int(indice), "") if indice.isdigit() else (1, 0, indice.lower())


def _chainer(elems: list[dict], profils: dict[int, str]
            ) -> tuple[list[dict], float, int]:
    """Ordonne des elements 1D en chaine simple depuis leur topologie.

    Renvoie (chaine, longueur_totale_m, section) — `chaine` : une entree par
    element, dans l'ordre de parcours, `{"element", "inverse", "longueur_m"}`
    ou `inverse` dit si l'element est oriente a l'ENVERS du sens de parcours
    de la chaine (son noeud de topologie[1] vient AVANT topologie[0] dans le
    sens choisi) — l'appelant doit alors LIRE SES RESULTATS A L'ENVERS pour
    que la position 0 % corresponde au debut de la chaine.

    `profils` : {propriete: designation GSA} (`m.sections()`, cf. l'appelant).
    Le test d'homogeneite compare la DESIGNATION, pas l'id de propriete : un
    meme profil physique peut tres bien etre porte par plusieurs proprietes
    GSA distinctes (ex. une propriete par barre pour que chacune reste
    selectionnable individuellement dans l'app), c'est le cas normal d'un
    modele comme `Poutre_ENCASTR.gwb` (20 proprietes, toutes 'CAT IPE-AM
    IPE750x220') — exiger la MEME propriete rejetait a tort toute chaine de
    ce genre de modele (bug constate le 08/09/2026).

    Une chaine d'un seul element est valide (longueur = celle de l'element).

    Leve `StabiliteGlobaleError` si les elements ne portent pas tous le meme
    PROFIL, ou ne forment pas un unique segment continu (embranchement,
    boucle, ou composantes disjointes)."""
    # Une chaine d'UN seul element est admise (depuis le 30/11/2026) : elle
    # sert a nommer une barre simple a verifier (la plus sollicitee d'une
    # famille de diagonales ou de montants, par exemple) sans activer la
    # verification de stabilite de toutes les barres, une par une.
    if not elems:
        raise StabiliteGlobaleError("aucun élément ne porte ce nom.")
    vus = {profils.get(e["propriete"], "") for e in elems}
    if len(vus) > 1:
        raise StabiliteGlobaleError(
            f"les éléments n'ont pas tous le même profil ({sorted(vus)}) "
            "— ce doit être un seul membre physique maillé en plusieurs éléments.")
    par_noeud: dict[int, list[dict]] = {}
    for e in elems:
        a, b = e["topologie"]
        par_noeud.setdefault(a, []).append(e)
        par_noeud.setdefault(b, []).append(e)
    if any(len(es) > 2 for es in par_noeud.values()):
        raise StabiliteGlobaleError(
            "les éléments ne forment pas une chaîne simple (un nœud est "
            "partagé par plus de deux éléments : embranchement).")
    extremites = [n for n, es in par_noeud.items() if len(es) == 1]
    if len(extremites) != 2:
        raise StabiliteGlobaleError(
            "les éléments ne forment pas une chaîne simple reliant deux "
            "extrémités (boucle fermée, ou plusieurs tronçons disjoints).")
    noeud = extremites[0]
    restants = list(elems)
    chaine: list[dict] = []
    while restants:
        suivant = next((e for e in restants if noeud in e["topologie"]), None)
        if suivant is None:
            raise StabiliteGlobaleError(
                "la chaîne est interrompue : tous les éléments ne sont pas "
                "connectés bout à bout.")
        a, b = suivant["topologie"]
        inverse = (b == noeud)
        chaine.append({"element": suivant["element"], "inverse": inverse,
                       "longueur_m": suivant["longueur_m"]})
        noeud = a if inverse else b
        restants.remove(suivant)
    return chaine, sum(c["longueur_m"] for c in chaine), elems[0]["propriete"]


def criteres_du_modele(m) -> list[dict]:
    """Criteres de stabilite globaux declares dans le modele, deduits des NOMS
    de ses elements 1D — un critere par nom `instab_bar_X` rencontre.

    Chacun porte sa chaine ordonnee, sa longueur totale et sa section (pour un
    critere bien forme), ou un champ `probleme` explicatif sinon — meme parti
    pris que `commun/els_noeuds.py::criteres_du_modele` : un modele dont UN
    critere est mal declare doit rester calculable sur les autres."""
    profils = {s["section"]: s.get("profil", "") for s in m.sections()}
    par_nom: dict[str, list[dict]] = {}
    for e in m.elements():
        if e["factice"]:
            continue
        mo = MOTIF.match(str(e.get("nom") or ""))
        if mo is None:
            continue
        par_nom.setdefault(mo.group(1), []).append(e)

    criteres = []
    for indice, elems in par_nom.items():
        c = {"nom": f"instab_bar_{indice}", "indice": indice,
             "elements": sorted(e["element"] for e in elems),
             "actif": True, "probleme": None,
             "longueur_flambement_y_m": None, "longueur_flambement_z_m": None,
             "longueur_deversement_m": None,
             # seuil OK/KO propre a CE critere — None = repli sur le
             # coefficient partage de l'encadre Instabilite (meme convention
             # que les longueurs ci-dessus)
             "coefficient": None}
        try:
            chaine, longueur_totale_m, section = _chainer(elems, profils)
            c.update(chaine=chaine, longueur_totale_m=round(longueur_totale_m, 4),
                     section=section)
        except StabiliteGlobaleError as ex:
            c["probleme"] = str(ex)
        criteres.append(c)
    criteres.sort(key=lambda c: _cle_indice(c["indice"]))
    return criteres


def appliquer_reglages(criteres: list[dict], reglages: dict | None) -> list[dict]:
    """Reporte sur les criteres decouverts les reglages saisis par
    l'utilisateur — {"instab_bar_1": {"longueur_flambement_y_m": 12.5, ...,
    "coefficient": 0.9, "actif": true}, ...}. Meme principe que
    `commun/els_noeuds.py::appliquer_reglages` : un critere absent des
    reglages garde ses valeurs par defaut (None -> repli sur la longueur
    totale de la chaine pour les longueurs, cf. `commun/stabilite_ec3/
    session.py` ; repli sur le coefficient PARTAGE de l'encadre Instabilite
    pour `coefficient`, cf. l'appelant)."""
    par_nom = {str(k).strip().upper(): v for k, v in (reglages or {}).items()}
    for c in criteres:
        r = par_nom.get(c["nom"].upper())
        if not isinstance(r, dict):
            continue
        for cle in ("longueur_flambement_y_m", "longueur_flambement_z_m",
                   "longueur_deversement_m"):
            try:
                v = float(r.get(cle))
                if v >= 0:
                    c[cle] = v
            except (TypeError, ValueError):
                pass
        try:
            coef = float(r.get("coefficient"))
            if coef > 0:
                c["coefficient"] = coef
        except (TypeError, ValueError):
            pass
        if "actif" in r:
            c["actif"] = bool(r["actif"])
    return criteres


def exploitable(c: dict) -> bool:
    """Critere actif et bien declare (chaine valide)."""
    return bool(c.get("actif") and not c.get("probleme"))


def selecteur(critere: dict) -> str:
    """Selecteur GSA de tous les elements de la chaine, dans l'ordre — un
    seul appel `Element1dForce` par critere (cf. `diagramme`)."""
    return " ".join(str(c["element"]) for c in critere["chaine"])


def diagramme(resultat, critere: dict, positions: int = 5
             ) -> tuple[np.ndarray, np.ndarray]:
    """(efforts_chaine, abscisses_m) pour UN critere bien forme.

    `efforts_chaine` : tableau (permutation, position_concatenee, 6) — CHAQUE
    element de la chaine echantillonne a `positions` points (0/25/50/75/100 %
    de SA propre longueur pour `positions=5`), mis bout a bout DANS L'ORDRE DE
    LA CHAINE ; un element `inverse` (cf. `_chainer`) est retourne (son
    dernier point devient le premier) pour que l'abscisse croisse toujours
    dans le sens de la chaine. A LA MEME FORME (permutation, position, 6)
    qu'un tableau d'UNE SEULE barre : `dimensionnant.permutation_dimensionnante`
    s'y applique sans modification pour trouver la case gouvernante.

    `abscisses_m` : abscisse GLOBALE (m depuis le debut de la chaine) de
    chaque colonne de position — sert a lire le diagramme de moment a une
    abscisse quelconque (ex. le milieu de la chaine) par interpolation
    lineaire (`np.interp`), meme quand elle ne tombe pas sur une position
    echantillonnee ni sur une frontiere entre deux elements.

    Leve `StabiliteGlobaleError` si un element de la chaine n'a aucun
    resultat exploitable, ou si le nombre de permutations differe d'un
    element a l'autre (ne devrait pas arriver : tous les elements du modele
    partagent la meme combinaison, donc le meme decoupage en permutations)."""
    sel = selecteur(critere)
    data = efforts_par_permutation(resultat, sel, positions)

    morceaux: list[np.ndarray] = []
    abscisses: list[np.ndarray] = []
    offset = 0.0
    nb_perm = None
    for maillon in critere["chaine"]:
        a = data.get(maillon["element"])
        if a is None or a.size == 0:
            raise StabiliteGlobaleError(
                f"aucun résultat exploitable sur l'élément {maillon['element']}.")
        if nb_perm is None:
            nb_perm = a.shape[0]
        elif a.shape[0] != nb_perm:
            raise StabiliteGlobaleError(
                f"l'élément {maillon['element']} a {a.shape[0]} permutation(s) "
                f"au lieu de {nb_perm} pour le reste de la chaîne.")
        if maillon["inverse"]:
            a = a[:, ::-1, :]
        morceaux.append(a)
        pct = np.array(positions_pct(a.shape[1]))
        abscisses.append(offset + pct / 100.0 * maillon["longueur_m"])
        offset += maillon["longueur_m"]

    efforts_chaine = np.concatenate(morceaux, axis=1)
    abscisses_m = np.concatenate(abscisses)
    return efforts_chaine, abscisses_m


def interpoler(valeurs: np.ndarray, abscisses_m: np.ndarray, x_m: float) -> float:
    """Valeur de `valeurs` (alignee sur `abscisses_m`, croissantes) a
    l'abscisse `x_m`, par interpolation lineaire — sert a lire My/Mz au
    milieu EXACT de la chaine (`longueur_totale_m / 2`), qui ne tombe pas
    forcement sur une position echantillonnee ni sur une frontiere
    d'element."""
    return float(np.interp(x_m, abscisses_m, valeurs))


__all__ = ["StabiliteGlobaleError", "criteres_du_modele", "appliquer_reglages",
           "exploitable", "selecteur", "diagramme", "interpoler"]
