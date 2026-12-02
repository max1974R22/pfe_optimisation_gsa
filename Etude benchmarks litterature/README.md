# Étude benchmarks de la littérature — treillis 10 barres et portique 10 étages

Deux cas classiques de la littérature d'optimisation, traités avec la descente
« plus sollicité » et l'algorithme génétique, en appliquant le maximum de
contraintes (ELU, ELS, stabilité des barres et des membres). Les résultats
alimentent `Presentation_PFE_Elioth_v7.pptx`.

## Les trois cas (`cas.py`)

| Cas | Modèle GSA | Critères | Catalogue |
|---|---|---|---|
| `litt10` : 10 barres publié | `GSA_model/Treillis_10_barres_litterature.gwb` | \|σ\| ≤ 25 ksi par barre, \|u\| ≤ 2 in en x et z aux nœuds 1 à 4 | 42 aires AISC (aluminium) |
| `ec3_10` : 10 barres EC3 | `GSA_model/Treillis_10_barres_EC3.gwb` | EC3 §6.2 + flambement §6.3.1 (Lcr = longueur de la barre), \|u\| ≤ 50,8 mm | 273 CHS en S355 (classes 4 exclues) |
| `portique` : 1 travée × 10 étages | `GSA_model/10_story_frame_v2.gwb`, combinaison `ELU_litt` (C7) | EC3 §6.2 et §6.3 par élément, membres de 2 étages, h/300, H/500, L/250 | 252 profils W en S235 |

Le 10 barres publié est validé contre la littérature (`verifier_modeles.py`) :
le meilleur design publié pèse **5 490,74 lb** et est admissible, avec un taux
maximal de 0,9995 sur la flèche du nœud 2. Les diagonales se croisent sans être
liées : les éléments sont créés directement, sans le maillage automatique de
GSA, qui les coupait au croisement.

Hypothèses du portique :
- poteaux vérifiés par élément avec Lcr = hauteur d'étage ;
- membres de 2 étages avec Lcr = 2 étages et un moment uniforme égal au pire
  (C1 = Cm = 1), indépendant du sens des éléments, que le modèle ne garantit
  pas ;
- **poutres avec Lcr = Ldév = portée de 9,14 m, sans aucun maintien latéral.**
  C'est l'hypothèse la plus sévère.

`designs_publies.py` vérifie les designs de Pezeshk (2000) et de Camp (2005)
avec ces critères :
- leurs poids se retrouvent (29 559 et 28 401 kg, soit 289,9 et 278,6 kN) ;
- **ils ne sont pas admissibles** : le déversement des poutres est à 3,1 et 4,3.

## Réglages validés le 28/10/2026 d'après la littérature

- **Fonction coût** (`evaluation.py`) : Φ = M (1 + 10 K)(1 + 10 K_ELS).
  - K = un terme max(0, τ − 1) par barre et par critère de ruine ;
  - K_ELS = un terme par critère ELS ;
  - c'est la forme de Rajeev & Krishnamoorthy (1992).
  - Le résultat retenu est le meilleur design admissible vu, jamais le meilleur
    coût.
- **Génétique** (`algos.py`) :
  - population 50, croisement uniforme 0,9 ;
  - mutation 1/n par gène (70 % ±1 cran, 30 % au hasard) ;
  - tournoi à 3, élitisme 2 ;
  - 200 générations au plus, arrêt après 30 sans amélioration ;
  - mémoire des designs déjà calculés.
- **Descente** : le portage de `_algo_plus_sollicite` de l'appli, comme dans
  l'étude Pratt. Départ : la section la plus lourde partout.
- **Graines** : 10 par cas. Le plan prévoyait 30 pour le 10 barres, mais chaque
  génétique y fait 4 000 à 5 000 analyses (environ 9 à 15 min sous charge) au
  lieu des 2 000 estimées.

## Résultats (28/10/2026, 1 descente + 10 graines génétiques par cas)

| Cas | Descente | Génétique : médiane [min–max] | Analyses GSA (descente / génétique, médiane) | Temps (descente / génétique, médiane) |
|---|---|---|---|---|
| `litt10` | 5 627 kg | 2 522 kg [2 498–2 556] | 120 / 5 037 | 8 s / 600 s |
| `ec3_10` | 79 130 kg | 3 142 kg [2 916–3 807] | 1 107 / 7 350 | 134 s / 817 s |
| `portique` | 69 669 kg | 37 794 kg [35 522–39 222] | 927 / 5 422 | 173 s / 887 s |

- **10 barres publié :** le meilleur génétique (2 498,3 kg, soit 5 507,76 lb)
  est à 0,3 % de la meilleure masse publiée (2 490,6 kg, soit 5 490,74 lb).
  Toutes les masses de la v7 sont en kg (1 lb = 0,45359 kg ; poids publiés en
  kN du portique divisés par g = 9,80665 m/s²).
- **La descente bloque dès que le déplacement gouverne.** Sur les deux
  10 barres, elle choisit la famille à alléger sur les critères de section,
  jamais sur l'ELS.
- **Portique :** le meilleur design pèse 35 522 kg (graine 9), gouverné par la
  stabilité §6.3 des poutres des étages 4-6 (taux 0,999). C'est toujours
  au-dessus des designs publiés (26 400 à 29 500 kg), mais ceux-ci ne passent pas nos
  critères (voir plus haut).

Figures : `resultats/figures/` (convergence_*.png, temps.png, carte_*.png en 2D,
carte3d_*.png en 3D dans le style de la slide de la fonction coût, utilisées
par la v7).
Les courbes de convergence passent en échelle log quand l'écart haut/bas
dépasse ×8 (cas `ec3_10`).

## Fichiers

| Fichier | Rôle |
|---|---|
| `creer_modeles.py` | les deux modèles GSA du 10 barres |
| `cas.py` | cas, catalogues, mesure des taux |
| `evaluation.py` | évaluateur commun, fonction coût calibrée, mémoire |
| `algos.py` | descente et génétique |
| `lancer.py` | exécutions → `resultats/<cas>/executions.jsonl` (reprise possible) |
| `verifier_modeles.py`, `designs_publies.py` | contrôles |
| `figures.py`, `formules.py` | figures et formules du PPT |
| `construire_ppt.py` | v7 à partir d'une copie de la v6 |

```
python creer_modeles.py
python verifier_modeles.py
python lancer.py litt10 --graines 10
python lancer.py ec3_10 --graines 10
python lancer.py portique --graines 10
python designs_publies.py
python figures.py
python formules.py
python construire_ppt.py <copie de la v6> ../Presentation_PFE_Elioth_v7.pptx
```

Les trois cas ont tourné **en parallèle** (3 processus) : les temps en sont
gonflés. La mesure robuste reste le nombre d'analyses GSA distinctes.
