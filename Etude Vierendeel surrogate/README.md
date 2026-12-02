# Étude Vierendeel surrogate — la même étude que le Pratt, sur une poutre Vierendeel

Même question que `Etude Pratt surrogate/` : on compare, avec exactement le
même jugement d'un design, la descente « plus sollicité », le génétique de
l'appli et le surrogate (réseau de neurones appris sur GSA, puis vérifié dans
GSA). Seule la structure change : les diagonales du Pratt sont supprimées et
tous les nœuds deviennent rigides.

## Le modèle

`GSA_model/Vierendeel_48m_encastre.gwb`, construit par `creer_modele.py` à
partir de `GSA_model/Pratt_30_bar_truss.gwb` (jamais modifié).

```
    q = 20 kN/m (cas « Litt », combinaison C1 = A1, coefficient 1,0)
  ▐18═══11═══12═══13═══14═══15═══16═══17═══19▌   z = 6 m   (F1)
  ▐     ║    ║    ║    ║    ║    ║    ║     ▌
  ▐ 1═══2════3════4════5════6════7════8═══9 ▌   z = 0     (F2)
    0   6   12   18   24   30   36   42   48 m        nœud 5 = ELS_glob_1
```

| Point | Pratt | Vierendeel |
|---|---|---|
| Nœuds, appuis (encastrement 6 ddl aux nœuds 1, 18, 9, 19 ; Y, XX, ZZ bloqués partout) | | identiques (contrôlé nœud par nœud) |
| Charge, cas, tâche, combinaison | | identiques (contrôlé) |
| Diagonales | 8 BAR (F7–F10) | supprimées |
| Montants F3–F6 | BAR (articulés) | BEAM (nœuds rigides) |
| Familles | 10 | 6 |
| Critères | 17 taux | 13 taux : 6 ELU, 6 stabilités EC3 §6.3 par élément, 1 flèche |

`creer_modele.py` contrôle qu'il ne reste que des BEAM et aucun relâchement
d'extrémité. Piège trouvé : le Pratt est enregistré **avec ses résultats** ;
supprimer des éléments sans effacer d'abord les résultats donne un `.gwb` que
GsaAPI ne rouvre plus (« Unable to open model »).

`verifier_modele.py` contrôle dans GSA :
- **Équilibre :** ΣFz = 960,000 kN pour q·L = 960 kN.
- **Orientation des montants :** le moment dans le plan est d'axe fort (Myy jusqu'à 876 kNm, Mzz = 0).
- **Symétrie :** les efforts sont symétriques.
- **Montant central (F6) :** moment nul, par symétrie.
- **Flèche au nœud 5 :** 126 mm en IPE600 partout, 45 mm en IPE750x220 partout (limite 160 mm).

## Réglages : ceux du Pratt, sans exception

Lfy = Lfz = Ldév = 6 m pour les membrures et les montants, stabilité EC3 §6.3
par élément avec le diagramme de moment de l'élément (les montants d'une
Vierendeel sont fléchis : c'est la même vérification), flèche au nœud 5
≤ L/300 = 160 mm, les mêmes 56 IPE, seuils = 1, `cout.py` avec ses 12
paramètres égaux à 1.

## Code partagé avec l'étude Pratt

`evaluation.py`, `descente.py`, `genetique.py`, `surrogate.py` et
`comparer.py` sont **ceux de l'étude Pratt**, inchangés. Ils font
`import modele as mo` ; lancés depuis ce dossier, c'est le `modele.py` du
Vierendeel qu'ils reçoivent. Toute la différence entre les deux études tient
dans `modele.py`. Seule modification de l'étude Pratt : `evaluation.py`
accepte une structure sans diagonale (le minimum des efforts dans les
diagonales vaut alors NaN) ; le Pratt n'en est pas affecté.

| Fichier | Rôle |
|---|---|
| `creer_modele.py` | construit le `.gwb` Vierendeel à partir du Pratt |
| `verifier_modele.py` | contrôles GSA du modèle |
| `modele.py` | modèle, familles, critères, catalogue |
| `etude.py` | point d'entrée : `essai` (quelques designs) et `comparer` (le `comparer.py` du Pratt) |
| `paysage_2d.py`, `gabarit_paysage_2d.html` | la page du paysage F1 × F2 |

```
python creer_modele.py
python verifier_modele.py
python etude.py comparer --graines 3 --graines-courbe 0
python paysage_2d.py
```

Le venv de travail est celui de l'étude Pratt (Python 3.12, torch, GsaAPI) :
le venv du projet est cassé.

## Résultats (28/10/2026, 3 graines par méthode, sans courbe d'apprentissage)

Une analyse GSA prend 0,086 s. Le design le plus lourd (IPE750x220 partout,
30 360 kg) est admissible ; IPEO600 partout échoue déjà (stabilité de la
membrure inférieure 1,09).

| Méthode | Masse admissible (kg) | Analyses GSA |
|---|---|---|
| Descente « plus sollicité » | 20 573 (déterministe) | 144 |
| Génétique (appli) | 20 278 / 21 258 / 21 574 | 625 à 733 |
| Génétique, budget long | identique au génétique court | 779 à 1 281 |
| Surrogate 2×64 + génétique | 20 443 / 20 550 / 20 589 | 660 |
| Surrogate 2×64 + gradient | **19 992** / 20 587 / 21 019 | 660 |
| Surrogate 1×64 + génétique | 20 841 / 20 966 / 21 538 | 660 |

**Meilleur design connu : 19 992 kg**, trouvé par le surrogate + gradient
(graine 2) :

| F1 membrure sup. | F2 membrure inf. | F3 | F4 | F5 | F6 |
|---|---|---|---|---|---|
| IPEO550 | IPEV600 | IPE750x220 | IPEO600 | IPEO300 | IPEO220 |

Il est gouverné par la stabilité de la membrure inférieure. Le génétique
de l'appli rapporte deux fois un « résultat » non admissible (graines 1
et 2) : c'est le même piège que sur le Pratt, la pénalité de `cout.py` est
trop faible près de la frontière.

Ce qui change par rapport au Pratt :
- **Aucun point LHS admissible** : 0 sur 560 dans chacune des 3 graines.
  Le Pratt en avait 1 sur 2 800. Les designs admissibles viennent tous de
  l'enrichissement.
- **Le réseau sert vraiment.** Son erreur moyenne en log sur le test est de
  0,115 à 0,130, contre 0,34 à 0,36 pour une régression ridge linéaire et
  0,21 à 0,25 pour une quadratique. Sur le Pratt, le réseau ne faisait
  guère mieux qu'une quadratique (0,053 contre 0,055) : la redistribution des
  moments d'une Vierendeel est bien moins proche d'une loi puissance.
- **σ est encore plus mal calibré** : 59 à 68 % des erreurs tiennent dans
  ±2σ (95 % attendus), il faudrait κ ≈ 5 à 7.
- **Les résultats sont plus dispersés** (19 992 à 21 574 kg). Deux familles
  de solutions coexistent : membrure supérieure légère et inférieure très
  lourde, ou l'inverse.

## Paysage F1 × F2 (`paysage_2d.py`)

Page : `resultats/paysage_2d/paysage_F1_F2.html`, autonome (5,6 Mo, plotly
embarqué). Pour l'ouvrir dans le volet navigateur, passer par la
configuration `paysage-vierendeel` (port 8792) de `.claude/launch.json`.

Les montants F3–F6 sont figés sur le meilleur design connu (19 992 kg) ; F1
et F2 parcourent les 56 sections.
- **Grille GSA** : 3 136 analyses en 300 s. **19 points admissibles
  seulement (0,6 %)**, tous dans le coin des membrures lourdes. Les autres
  sont gouvernés par la stabilité de F2 (1 675) ou de F1 (1 435), et 7 par
  la flèche. L'optimum du plan est le meilleur design connu lui-même
  (IPEO550 / IPEV600, 19 992 kg).
- **Réseaux globaux**, entraînés sur 5 491 designs distincts de la
  comparaison (dont 927 admissibles, et 2 points du plan retirés) :

  | Entrées | Erreur moyenne en log, validation | Erreur moyenne en log, plan | Admissibilité sur le plan |
  |---|---|---|---|
  | log A, log Iy, log Iz | 0,035 | 0,052 | 100 % bien classée |
  | rangs | 0,077 | 0,088 | 99,7 % (8 faux admissibles) |

- **Algorithmes restreints à F1 et F2** (mesures lues dans la grille) :

  | Algorithme | Analyses | Meilleur admissible (kg) |
  |---|---|---|
  | Descente | 26 | 21 720 (+8,6 %) |
  | Génétique (3 graines) | 72 à 84 | 21 480 à 22 008 |
  | Surrogate + génétique (3 graines) | 81 | 19 992 (×2), 20 952 |
  | Surrogate + gradient (3 graines) | 81 | 19 992 (×2), 20 952 |

### Ce que trace la page

| Surface | Origine | Ce que c'est |
|---|---|---|
| Coût GSA (Viridis) | **GSA** | chaque point est un vrai calcul GSA, puis l'évaluateur (13 taux) et `cout.py` |
| Points admissibles, frontière blanche | **GSA** | les 13 taux GSA ≤ 1, donc coût = masse |
| Réseau global (A, Iy, Iz), orange | **modèle entraîné** | 5 MLP 2×64 appris sur les 5 491 designs de la comparaison ; prédit les 13 log-taux ; surface = `cout.py` sur la masse exacte et les taux prédits (moyenne μ) |
| Réseau global (rangs), rose | **modèle entraîné** | le même, avec le rang de chaque famille en entrée |
| Réseau de l'algorithme, vert | **modèle entraîné** | le réseau final d'une exécution surrogate 2D, appris sur ses 81 points ; surface sur μ, alors que l'algorithme optimisait exp(μ + 2σ) |
| Points du trajet | **GSA** | les designs demandés par l'algorithme, à la hauteur de leur coût GSA |

La masse n'est jamais apprise : un réseau qui prédit tous les taux ≤ 1
redonne exactement la masse, d'où des surfaces confondues avec la surface GSA
dans la zone admissible.

## Variantes du plan F1 × F2 (29/10/2026, `variantes.py`)

Même plan que `paysage_2d.py` (montants figés sur `base.json`, 56 IPE,
`cout.py` à paramètres égaux à 1), surfaces seules, sans algorithme.

**A. Cinq cas de charge.** Une copie du modèle,
`GSA_model/Vierendeel_48m_encastre_5cas.gwb`, reçoit quatre cas en plus du
cas d'origine, chacun dans sa combinaison à coefficient 1,0 :

| Cas | Charge |
|---|---|
| C1 | q = 20 kN/m sur la membrure sup. (origine) |
| C2 | 204,2 kN au nœud sup. x = 24 m |
| C3 | 31,8 kN/m sur la membrure sup., x de 0 à 24 m |
| C4 | 2 × 505,4 kN aux nœuds inf. x = 12 et 36 m |
| C5 | 581,5 kN vers le bas + 290,8 kN vers +x au nœud sup. x = 12 m |

- **Calibrage :** chaque cas est mis à l'échelle pour que son pire taux, au départ (F1 = F2 = IPE750x220), égale celui de C1 (0,756). Deux passes suffisent.
- **Contrôle :** la somme des réactions égale la charge de chaque cas.
- **Règle d'admissibilité :** chaque taux est le maximum sur les cinq combinaisons, et un design doit passer les cinq.
- **Durée :** 346 s pour les 3 136 points.
- **Résultat :** 2 configurations admissibles au lieu de 19. L'optimum passe de 19 992 à 24 648 kg (IPE750x220 / IPEV600).
  - À l'optimum, le pire taux est celui de C3 (stabilité de la membrure inférieure).
  - C1 ne gouverne nulle part dans le plan : C3 gouverne sur 1 978 points, C4 sur 648, C5 sur 500, C2 sur 10.

**B. Résistance seule.** Même grille que `paysage_2d`, sans nouvelle analyse :
- on garde seulement les 6 taux ELU de section (EC3 §6.2), sans la stabilité §6.3 ni la flèche ;
- 53 configurations sont admissibles au lieu de 19 ;
- l'optimum passe à 18 441,6 kg (IPEV600 / IPE500), soit −7,8 % ;
- les configurations admissibles forment un L le long des deux bords.

```
python variantes.py creer
python variantes.py grille
python variantes.py resistance
```

Les surfaces sont tracées par `Etude benchmarks litterature/figures.py`, dans
`surfaces_variante()` et `schema_cas()`.
