# Étude FINAL — réseaux de neurones sur les trois modèles

Peut-on remplacer une partie des analyses GSA par un réseau dense simple ?
L'étude mesure, sur `FINAL_10_story_frame`, `FINAL_Pratt` et
`FINAL_Vierendeel` (mêmes critères que les campagnes de novembre) :

1. la **précision** de réseaux à 3, 4 ou 5 couches cachées, selon la façon de
   choisir les points d'apprentissage et leur nombre ;
2. leur **utilité pour optimiser** : génétique sur le réseau, puis
   vérification GSA et enrichissement ;
3. tous les **temps** : génération des points, entraînement, inférence,
   génétique, vérifications.

## Réseau et entraînement (`reseau.py`)

Réglages repris de Mai, Kang & Lee (2021), *Finite Elem. Anal. Des.* 196,
103572 (surrogate dense de treillis, Table 2 et §5.2).

| Paramètre | Valeur | Origine |
|---|---|---|
| Couches cachées | 3, 4, 5 | leurs architectures : 3 × 126, 4 × 335, 5 × 71 |
| Architectures testées | 3×128, 4×128, 5×128 (seule la profondeur change) ; 4×335 et 5×71 (les leurs) | |
| Activation | ReLU, sortie linéaire | la leur (5×71 était en sigmoïde chez eux) |
| Optimiseur | Adam, lr 1e-3, β = (0,9 ; 0,999), ε = 1e-8 | la leur |
| Lots / époques | 32 / 1 000, sans arrêt précoce | la leur |
| Perte | MSE | la leur |
| Dropout | 0,2 (profil `mai2021`) ; 0 (profil `sans_dropout`) | 0,2 chez eux ; le 0 isole son effet sur une régression |
| Normalisation | min-max vers [0,1 ; 0,9], calée sur l'apprentissage | la leur |
| Initialisation | Glorot uniforme | défaut de Keras, leur outil |
| Fils de calcul | 1 par processus, CPU | |

**Écarts à l'article, assumés**
- Validation : un découpage 90/10 au lieu de 10 plis. La précision est mesurée
  sur deux jeux de test indépendants des plans comparés, ce que la validation
  croisée ne permettrait pas.
- Entrées : (log A, log Iy, log Iz) de chaque famille, pas l'aire seule. Une
  section en I fléchie ne se résume pas à son aire, et l'étude Pratt d'octobre
  a montré un facteur 6 sur l'erreur par rapport à l'indice de catalogue.
- Sorties : log des taux par famille et par critère, pas des déplacements. Le
  seuil d'admissibilité vaut 0 et l'erreur est relative. Taux bornés à
  [1e-3 ; 20] : un taux infini (section de classe 4 refusée) devient 20.

## Choix des points d'apprentissage (`etude.py`)

| Méthode | Description |
|---|---|
| `aleatoire` | tirage uniforme, référence |
| `lhs` | hypercube latin (McKay et al., 1979), la méthode de Mai et al. et la plus utilisée selon la revue de Negrin et al. (2023) |
| `lhs_cd` | hypercube latin à discrépance optimisée (`random-cd`), celui de l'étude Pratt |
| `sobol` | suite de Sobol brouillée |
| `halton` | suite de Halton brouillée |
| `local` | Sobol dans une boîte de ±10 % du catalogue autour du départ uniforme admissible |
| `journaux` | designs déjà visités par les génétiques des campagnes (graines 0 à 19), sans nouvelle analyse |

Tailles : 256, 512, 1 024, 2 048 points (encadrent les 700 à 1 320 de Mai et
al. ; puissances de 2 pour l'équilibre de Sobol). Trois réplicats par méthode.

Indice de section = `floor(u × nombre de sections)` dans le catalogue trié par
masse.

## Jeux de test

| Jeu | Contenu |
|---|---|
| `uniforme` | 2 000 designs tirés uniformément, analysés dans GSA |
| `journaux` | 2 000 designs des génétiques de graines ≥ 20, de taux maximal entre 0,5 et 2 : la zone qui compte pour optimiser. Jamais utilisés en apprentissage |

Mesures : erreur moyenne et quadratique en log, R² moyen, erreur près du seuil
(|log taux| < 0,5), erreur sur le taux maximal, classement admissible / non
admissible (vrais et faux positifs, précision, rappel, F1), détail par sortie.

## Optimisation sur le réseau (`lancer.py`)

Pour N = 256 et 1 024, les architectures 3×128, 4×128 et 5×128, le profil
`sans_dropout`, chaque méthode et chaque réplicat (grille réduite, voir plus
bas) :
1. entraînement sur le plan ;
2. génétique sur le réseau (mêmes opérateurs que la campagne, population 200),
   coût Φ̂ = M (1 + 10 K̂)(1 + 10 K̂_ELS) calculé sur les taux prédits ;
3. vérification GSA des 20 meilleurs designs jamais analysés ;
4. ajout de ces points, réentraînement à chaud (200 époques, lr 3e-4) ;
5. 5 tours en tout, soit 100 vérifications.

Le résultat est le meilleur design **admissible au sens de GSA**, jamais une
prédiction.

## Grille réduite (10/11/2026)

La campagne de la nuit du 09/11 s'est arrêtée vers 21 h 41, à 19 % (487 réseaux
sur 2 520), sans erreur au journal et sans redémarrage du poste. Pour finir dans
la journée, `lancer.py` a été réduit :

| Partie | Grille complète prévue | Grille exécutée |
|---|---|---|
| Précision | 5 architectures, 2 profils | 3×128, 4×128, 5×128, `sans_dropout` pour tous les réplicats |
| Optimisation | N = 512, 1 024, 2 048, 2 profils | N = 256 et 1 024, `sans_dropout` |

Le dropout 0,2 et les architectures 4×335 et 5×71 n'existent donc que pour les
réseaux déjà entraînés avant l'arrêt (réplicat 0, en partie) : 249 réseaux
`mai2021` sur les 1 089 de la synthèse.

## Robustesse des analyses GSA

Le 09/11/2026, un premier lancement a montré qu'une analyse GSA ratée (panne
passagère, les mêmes designs passent ensuite) laisse le modèle inutilisable :
tous les designs suivants du processus sortaient en échec, sans erreur visible.
Désormais, une analyse ratée est refaite sur une copie neuve du modèle (3
reprises, attentes de 2 à 30 s), et un plan avec plus de 1 % d'échecs n'est pas
marqué comme terminé. `n_echecs` et `n_reprises` sont dans chaque `bilan.json`.

## Sorties (`resultats/`)

| Fichier | Contenu |
|---|---|
| `reglages.json` | tous les paramètres de la campagne |
| `donnees/<modèle>/<méthode>_r<i>/evaluations.jsonl` | toutes les analyses GSA des plans |
| `donnees/<modèle>/<méthode>_r<i>/bilan.json` | nombre d'analyses, durée, temps moyen, temps de génération du plan |
| `precision/<modèle>_<méthode>_r<i>.jsonl` | une ligne par réseau entraîné : temps, courbes d'apprentissage, mesures sur les deux tests |
| `optim/<modèle>_<méthode>_r<i>.jsonl` | une ligne par optimisation, détail par tour |
| `optim/<modèle>/<méthode>_r<i>/*.jsonl` | les vérifications GSA de chaque optimisation |
| `synthese_precision.csv`, `synthese_optim.csv`, `synthese_donnees.csv` | tableaux pour l'analyse |
| `campagne.log`, `logs/` | sorties console |

Les temps sont mesurés avec plusieurs processus en parallèle (1 fil chacun) :
les durées absolues sont gonflées, les rapports restent comparables.

## Commandes

```
lancer_nuit.bat
python lancer.py synthese
```

Relancer reprend là où on s'est arrêté. Python : un environnement virtuel
(numpy, scipy, torch, pythonnet, xlwings) placé hors de OneDrive et des
dossiers temporaires.
