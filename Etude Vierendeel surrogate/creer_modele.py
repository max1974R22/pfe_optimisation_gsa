# -*- coding: utf-8 -*-
"""
Construit GSA_model/Vierendeel_48m_encastre.gwb a partir du treillis Pratt de
l'etude precedente (GSA_model/Pratt_30_bar_truss.gwb, jamais modifie) : MEMES
noeuds, appuis, charge, combinaison et noms — seule la triangulation change.

    q = 20 kN/m sur toute la membrure superieure (cas « Litt », combinaison
    « ELU » = A1, coefficient 1,0, pas de poids propre)
    ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
  ▐18═══11═══12═══13═══14═══15═══16═══17═══19▌   z = 6 m   (F1)
  ▐     ║    ║    ║    ║    ║    ║    ║     ▌
  ▐     ║    ║    ║    ║    ║    ║    ║     ▌
  ▐ 1═══2════3════4════5════6════7════8═══9 ▌   z = 0     (F2)
    0   6   12   18   24   30   36   42   48 m        noeud 5 = ELS_glob_1

Modifications, et rien d'autre :
  1. les 8 diagonales (sections 7 a 10) sont supprimees — elements ET
     membres —, puis leurs 4 sections ;
  2. les 7 montants (sections 3 a 6) passent de BAR (articules, effort normal
     seul) a BEAM : noeuds rigides partout (« tout encastre »), c'est ce qui
     fait travailler une poutre Vierendeel ;
  3. aucun relachement d'extremite nulle part (controle).
Inchanges : encastrement 6 ddl aux noeuds 1, 18, 9, 19 ; Y, XX, ZZ bloques a
tous les noeuds (modele plan, maintien hors plan a chaque noeud) ; charge sur
les membres de la membrure superieure ; noeud 5 nomme ELS_glob_1.

L'orientation des montants est controlee par `verifier_modele.py` (le moment
dans le plan doit etre un moment d'axe FORT, Myy).

    python creer_modele.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT))

from commun.gsa_bridge.bridge import GsaModel  # noqa: E402

SOURCE = ROOT / "GSA_model" / "Pratt_30_bar_truss.gwb"
CIBLE = ROOT / "GSA_model" / "Vierendeel_48m_encastre.gwb"
SECTIONS_MONTANTS = (3, 4, 5, 6)
SECTIONS_DIAGONALES = (7, 8, 9, 10)


def _sans_relachement(objet) -> bool:
    """Vrai si aucune des deux extremites n'a de ddl relache."""
    for extremite in (0, 1):
        r = objet.GetEndRelease(extremite).Releases
        if any((r.X, r.Y, r.Z, r.XX, r.YY, r.ZZ)):
            return False
    return True


def main() -> None:
    m = GsaModel(SOURCE)              # charge aussi le runtime .NET et GsaAPI
    try:
        from GsaAPI import ElementType
        api = m.model
        elements, membres = api.Elements(), api.Members()
        e_diag = [e for e in elements.Keys if elements[e].Property in SECTIONS_DIAGONALES]
        m_diag = [k for k in membres.Keys if membres[k].Property in SECTIONS_DIAGONALES]
        if len(e_diag) != 8 or len(m_diag) != 8:
            raise RuntimeError(f"{len(e_diag)} elements et {len(m_diag)} membres diagonaux")
        # le Pratt est enregistre AVEC ses resultats : supprimer des elements
        # sans les effacer d'abord donne un .gwb que GsaAPI ne rouvre plus
        # (« Unable to open model », verifie le 28/10/2026)
        for t in api.AnalysisTasks().Keys:
            api.DeleteResults(t)
        for e in e_diag:
            api.DeleteElement(e)
        for k in m_diag:
            api.DeleteMember(k)
        for s in SECTIONS_DIAGONALES:
            api.DeleteSection(s)

        elements, membres = api.Elements(), api.Members()
        n_montants = 0
        for e in elements.Keys:
            el = elements[e]
            if el.Property in SECTIONS_MONTANTS:
                el.Type = ElementType.BEAM
                api.SetElement(e, el)
                n_montants += 1
        for k in membres.Keys:
            mb = membres[k]
            if mb.Property in SECTIONS_MONTANTS:
                mb.Type1D = ElementType.BEAM
                api.SetMember(k, mb)
        if n_montants != 7:
            raise RuntimeError(f"{n_montants} montants au lieu de 7")

        elements, membres = api.Elements(), api.Members()
        types = {elements[e].TypeAsString() for e in elements.Keys}
        if types != {"BEAM"}:
            raise RuntimeError(f"types d'elements restants : {types}")
        for e in elements.Keys:
            if not _sans_relachement(elements[e]):
                raise RuntimeError(f"relachement sur l'element {e}")
        for k in membres.Keys:
            if not _sans_relachement(membres[k]):
                raise RuntimeError(f"relachement sur le membre {k}")
        print(f"{len(list(elements.Keys))} elements BEAM, {len(list(membres.Keys))} membres, "
              f"sections {sorted(api.Sections().Keys)}")
        m.save_to(CIBLE)
        print(f"ecrit : {CIBLE}")
    finally:
        m.close()


if __name__ == "__main__":
    main()
