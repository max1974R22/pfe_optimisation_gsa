# Étude FINAL — Pratt et Vierendeel, 5 cas de charge

Campagne lancée le 03/11/2026 au soir sur `GSA_model/FINAL_Pratt.gwb` et
`GSA_model/FINAL_Vierendeel.gwb` (voir `Modeles FINAL/README.md`) :
descente de gradient et algorithme génétique, toutes les analyses
journalisées. Mêmes algorithmes, mêmes réglages et même fonction coût que la
campagne du portique 10 étages (`Etude FINAL 10 etages/`).

## Ce qui est identique entre les deux modèles

| | Pratt | Vierendeel |
|---|---|---|
| Géométrie | 48 m, 8 panneaux de 6 m, h = 6 m, mêmes 18 nœuds | idem |
| Appuis | encastrement total aux nœuds 1, 9, 18, 19 ; modèle plan | idem |
| Nœuds | rigides entre membrures et montants ; diagonales en BAR (articulées) | tous rigides (BEAM), pas de diagonale |
| Familles | 10 : 2 membrures, 4 groupes de montants, 4 groupes de diagonales | 6 : 2 membrures, 4 groupes de montants |
| Cas de charge | les 5 cas ci-dessous, mêmes valeurs | idem |

Contrôlé par `Modeles FINAL/verifier_FINAL_pratt_vierendeel.py` : réactions
identiques cas par cas dans les deux modèles, mêmes nœuds, appuis et noms.

| Cas | Charge |
|---|---|
| C1 Litt | 20 kN/m sur la membrure supérieure |
| C2 Ponctuelle | 204,2 kN au nœud sup. x = 24 m |
| C3 Demi-travée | 31,8 kN/m sur la membrure sup., x de 0 à 24 m |
| C4 Suspendues | 2 × 505,4 kN aux nœuds inf. x = 12 et 36 m |
| C5 Oblique | 581,5 kN vers le bas + 290,7 kN vers +x au nœud sup. x = 12 m |

Les valeurs sont celles de la Vierendeel 5 cas (calibrées sur la Vierendeel),
appliquées telles quelles au Pratt. Pas de poids propre.

## Critères (`cas_treillis.py`), les mêmes pour les deux modèles

Chaque design est vérifié sur les cinq combinaisons séparément ; chaque taux
retenu est le maximum sur les cinq.

| Critère | Règle |
|---|---|
| ELU §6.2 | chaque élément |
| Stabilité §6.3 | chaque élément, Lcr y = Lcr z = Ldév = longueur de l'élément : 6 m pour les membrures et les montants, 8,49 m pour les diagonales (flambement si comprimées) |
| ELS | flèche du nœud `ELS_glob_1` (nœud 5, mi-portée inf.) suivant z ≤ L/300 = 160 mm |

Catalogue : les 56 IPE des études Pratt et Vierendeel (classes 4 en
compression pure exclues). Coût : Φ = M (1 + 10 K)(1 + 10 K_ELS).

**Différence avec les études d'octobre** : les diagonales du Pratt sont
maintenant vérifiées en flambement, parce que les cas Suspendues et Oblique
peuvent les comprimer. Avec le seul cas C1, elles restaient tendues.

## Points de départ

La même IPE pour toutes les familles, la plus légère qui soit admissible
(balayage des 56 sections, `resultats/<modèle>/scan_uniforme.jsonl`) :

| Modèle | Départ | Masse | Sections uniformes admissibles |
|---|---|---|---|
| Pratt | IPEO400 partout | 15 585 kg | 13 sur 56 |
| Vierendeel | IPE750x220 partout (la plus lourde) | 30 360 kg | 1 sur 56 |

## Algorithmes

`Etude FINAL 10 etages/algos_final.py`, sans changement :
- descente de gradient, profondeurs 1, 2, 3, 5, 10 ;
- génétique, 30 graines par modèle.

## Sorties (`resultats/`)

| Fichier | Contenu |
|---|---|
| `<modèle>/<exécution>/evaluations.jsonl` | toutes les analyses GSA : design, masse, Φ, K, K_ELS, admissibilité, critère gouvernant, pires taux par famille, flèche, pire taux et critère de chaque cas |
| `<modèle>/<exécution>/resultat.json` | bilan, historique, trace, itinéraire |
| `synthese.csv` | une ligne par exécution terminée |
| `campagne.log`, `logs/` | sorties console |

## Commandes

```
lancer_nuit.bat
python lancer.py synthese
```

Relancer reprend là où on s'est arrêté. Python : même venv que la campagne
10 étages (le venv du projet est cassé).
