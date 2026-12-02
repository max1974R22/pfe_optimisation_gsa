# -*- coding: utf-8 -*-
"""
Fonction cout « lissee » d'une configuration (une section par element/famille) :

    cout = masse_reelle * (1 + a*K)^b

au lieu du filtre dur faisable/infaisable de `commun/algo_opti/` — cf.
`cout.py` pour la formule complete et `extraction.py` pour le calcul, depuis
un modele GSA reellement analyse, des deux listes de taux (ELU et stabilite)
qui alimentent K.

Ce dossier ne contient pas d'algorithme de recherche : seulement la fonction
cout elle-meme et de quoi l'EVALUER / la VISUALISER sur un modele reel.
L'algorithme qui s'en sert existe desormais, mais il vit dans l'application :
`appv2/server.py::_algo_genetique` (Opt. globale), qui utilise cette formule
comme fitness. L'onglet Optimisation s'en sert aussi comme ordonnee de son
graphique (`_cout_candidat_optim`).

Les scripts de ce dossier :
  - `test_10_story_frame.py`     evaluation de la formule sur un modele reel ;
  - `test_cout_descente_famille.py`  le cout le long de la descente d'UNE
                                 famille (courbe 2D, echelle log) ;
  - `test_cout_3d_familles.py`   le cout sur la grille croisee de DEUX
                                 familles (paysage 3D + page d'exploration :
                                 plafond reglable, coupes, lineaire/log) ;
  - `film/`                      l'evolution de la masse au fil d'une
                                 optimisation, en images puis en GIF.
"""
