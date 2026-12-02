# Poutre bi-encastrée à 10 sous-sections symétriques — espace des solutions et algorithmes

Étude de la **forme du domaine admissible** (convexité, connexité) d'un problème
de dimensionnement discret, et du comportement des deux algorithmes de l'appli
(descente « escalier » et algorithme génétique) sur ce domaine. Tout est calculé
dans **GSA**. L'étude se fait sur une seule structure, assez petite pour que
l'**optimum global exact** soit connu : on peut donc juger les algorithmes par
rapport à la vraie réponse.

> Deux charges ont été étudiées : **15 kN/m** (cas principal, `resultats_q15kN/`)
> et 5 kN/m (charge de `GSA_model/Poutre_ENCASTR.gwb`, `resultats_q5kN/`).
> À 5 kN/m, 66 % de l'espace est admissible et presque tout passe. 15 kN/m (×3)
> a été retenu pour avoir une vraie frontière dans les graphiques : IPE200
> partout reste admissible (~70 % de fy), mais seules les ~5 sections uniformes
> les plus lourdes passent encore.

---

## 1. Le modèle

| | |
|---|---|
| Géométrie | Même géométrie que `Poutre_ENCASTR.gwb` : 5 m, **encastrée aux deux bouts**, plan XZ |
| Découpage | **10 éléments de 0,5 m** (au lieu de 20 × 0,25 m) |
| Symétrie | Imposée par construction : **une propriété de section GSA par famille**, portée par les deux éléments symétriques |
| Familles | F1 = él. 1 et 10 (**extrémités**), F2 = 2 et 9, F3 = 3 et 8, F4 = 4 et 7, F5 = 5 et 6 (**centre**) |
| Acier | S235, fy = 235 MPa, E = 210 GPa (valeurs GSA) |
| Charge | Uniforme descendante, **15 kN/m** (ou 5 kN/m), une seule combinaison C1 = A1, la même pour l'ELU et l'ELS |
| Fichier | `resultats_q15kN/poutre_10_sections_q15kN.gwb` (état d'origine, IPE200 partout, analysé) |

```
élément   1    2    3    4    5  |  6    7    8    9    10
famille  F1   F2   F3   F4   F5  | F5   F4   F3   F2   F1
         ▲ encastrement       centre x = 2,5 m     encastrement ▲
```

### Critères (Eurocode, simplifiés comme demandé)

- **ELU** : contrainte de von Mises maximale lue dans GSA
  (`Element1dDerivedStress`, 5 positions par élément) ≤ 235 MPa, sur **les 10
  éléments**. Le flambement et le déversement sont écartés, car ils sont
  difficiles à traiter pour une section variable.
- **ELS** : |Uz| au **nœud central** (nœud 6, x = 2,5 m) ≤ L/300 = **16,67 mm**.

Une configuration est **admissible** si la poutre entière vérifie les deux.

### Espace de recherche

Chaque famille prend une section du catalogue IPE du projet (`catalogues/IPE.csv` :
IPE, IPEA, IPEAA, IPEO), **de IPE200 (origine) jusqu'à la plus légère**, soit
**24 sections** : IPE200, IPEA220, IPEO180, IPEAA220, IPE180, …, IPE80, IPEA80,
IPEAA80. Elles sont triées par masse linéique décroissante (22,4 → 4,9 kg/m).

- Espace complet : 24⁵ = **7 962 624 configurations**.
- **Origine** = IPE200 sur les 5 familles (112,0 kg).
- À noter : **l'ordre des masses n'est pas celui des résistances**. Par exemple,
  IPE120 (10,4 kg/m) est plus lourd qu'IPEAA140 (10,1 kg/m) mais moins raide et
  moins résistant. Cette particularité du catalogue explique une bonne part des
  résultats plus bas.

---

## 2. La fonction coût

C'est **exactement** `commun/opti/cout.py::cout_configuration` (celle de l'appli),
avec ses **paramètres par défaut** (`ParametresCout()`) :

$$
\text{coût} = M \cdot (1 + a\,K)^{b} \cdot (1 + a_{ELS}\,K_{ELS})^{b_{ELS}}
$$

$$
K = \sum_{e=1}^{10} c_{ELU}\,\max\!\left(0,\ \frac{\sigma_{VM,\max}(e)}{235} - 1\right)^{p_{ELU}}
\qquad
K_{ELS} = c_{ELS}\,\max\!\left(0,\ \frac{|U_z(\text{centre})|}{L/300} - 1\right)^{p_{ELS}}
$$

| Paramètre | Valeur | Rôle |
|---|---|---|
| a, b | 1, 2 | enveloppe de la pénalité ELU |
| c_ELU, p_ELU | 1, 1 | poids et exposant du dépassement de contrainte |
| a_ELS, b_ELS | 1, 2 | enveloppe (séparée) de la pénalité ELS |
| c_ELS, p_ELS | 1, 1 | poids et exposant du dépassement de flèche |
| (stabilité) | — | aucun terme : `taux_stab = []`, puisque la stabilité est écartée |

Soit, concrètement : **coût = M · (1 + K)² · (1 + K_ELS)²**, où :
- **M** est la masse d'acier en kg, M = Σ_familles 2 × 0,5 m × masse linéique du
  catalogue (la même valeur que sur les axes des graphiques) ;
- **K** somme les dépassements relatifs de contrainte des 10 éléments (un
  élément à 250 MPa ajoute 250/235 − 1 = 0,064) ;
- **K_ELS** est le dépassement relatif de flèche au centre.

Propriétés :
- une configuration **admissible** a K = K_ELS = 0, donc **coût = masse**
  exactement ;
- une configuration **non admissible** voit sa masse multipliée par un facteur
  qui croît comme le **carré** du dépassement cumulé. Exemple à 15 kN/m :
  IPEAA80 partout (1 919 MPa, 184 mm) coûte 3,6·10⁶ kg-éq. pour 24,5 kg d'acier ;
- **le minimum de la fonction coût n'est pas forcément admissible.** La pénalité
  est faible près de la frontière. À 5 kN/m, IPEA120 uniforme (243 MPa, soit 3,5 %
  de dépassement) coûte 49,8 kg-éq., **moins** qu'IPEAA140 uniforme admissible
  (50,5 kg). Le minimum global du coût a donc été cherché rigoureusement (§4).
  Aux deux charges, il **coïncide avec l'optimum admissible**. En revanche,
  l'algorithme génétique à 5 kN/m termine sur un individu **non admissible** (§6).

---

## 3. Garantie de cohérence : une seule évaluation, un seul cache

`evaluation.py` contient **la seule** fonction qui évalue une configuration
(F1..F5). Pour une configuration jamais vue, elle :
1. pose les 5 sections dans le modèle GSA ;
2. lance l'analyse GSA ;
3. lit le VM de chaque élément et Uz au centre ;
4. calcule le coût avec `cout.py`.

Le résultat est écrit dans `cache_evaluations.csv` : mesures brutes à pleine
précision, plus les taux et le coût.

**Projections, descente, génétique, optimum, connexité et 120 ordres** passent
tous par cette fonction et ce cache. Une même combinaison des 5 sections a donc
**le même coût partout**. `verifier_coherence.py` le contrôle :
- les essais des films comparés au cache : écart max 5·10⁻⁵ kg, soit l'arrondi
  d'écriture des CSV (1 083 essais à 15 kN/m, 786 à 5 kN/m) ;
- l'optimum : écart nul ;
- 22 configurations **ré-analysées de zéro dans GSA** : écart du coût **nul**
  (au bit près).

---

## 4. Processus (scripts, dans l'ordre)

```bash
venv\Scripts\python.exe "Etude poutre 10 sections\modele.py"            # 1. crée le .gwb
venv\Scripts\python.exe "Etude poutre 10 sections\projections.py"       # 2. 20 projections
venv\Scripts\python.exe "Etude poutre 10 sections\optimum.py"           # 3. optimum global + min du coût
venv\Scripts\python.exe "Etude poutre 10 sections\connexite.py"         # 4. connexité autour de l'optimum
venv\Scripts\python.exe "Etude poutre 10 sections\algorithmes.py"       # 5. descente + génétique (films)
venv\Scripts\python.exe "Etude poutre 10 sections\ordres_descente.py"   # 6. descente, 120 ordres
venv\Scripts\python.exe "Etude poutre 10 sections\verifier_coherence.py"  # 7. contrôle
```

La charge vaut 15 kN/m par défaut. Pour une autre charge : `set CHARGE_KN_M=5`
avant de lancer. Tous les résultats d'une charge vont dans
`resultats_q<charge>kN/`, avec leur propre cache, et rien ne se mélange.

1. **`modele.py`** : crée le modèle GSA de zéro via GsaAPI (mêmes helpers que
   `Etude poutre console/`). Il contient 11 nœuds, 10 membres, 5 sections (id =
   numéro de famille), la charge, une tâche statique et la combinaison C1.
2. **`projections.py`** : pour chacune des 10 paires de familles, les deux
   familles parcourent les 24 sections et **les 3 autres restent à l'origine
   (IPE200)**. Cela fait 24 × 24 = 576 analyses GSA par plan, soit 5 405 au
   total (~5 min). Le script produit :
   - 20 figures `projection_Fi_Fj.png` ;
   - la matrice 5 × 5 `matrice_projections.png` (diagonale : profil du coût de
     la famille seule) ;
   - `indicateurs_plans.csv`.
3. **`optimum.py`** : l'optimum global exact. 8 millions de configurations, c'est
   trop pour GSA (~6 jours). La recherche se fait donc en deux temps, **sans
   jamais conclure sur autre chose que GSA** :
   - **pré-filtre Python** : un solveur de poutre (éléments de Timoshenko, demi-
     poutre par symétrie, raideur à l'effort tranchant Kzz·A lue dans GSA, VM =
     √(σ² + 3τ²) avec σ = M/Zy et τ = V/(h·tw)). Il est **recalé sur toutes les
     évaluations GSA du cache** : erreur max sur le taux ELU de 1,7 % à 15 kN/m
     et 0,6 % à 5 kN/m, erreur sur la flèche < 10⁻⁶ ;
   - **confirmation GSA** : on garde toute configuration dont les taux Python
     sont ≤ 1 + 3 × l'erreur max. On les vérifie dans GSA par masse croissante,
     et la première admissible selon GSA est l'optimum ;
   - **minimum de la fonction coût** : on calcule une borne inférieure du coût
     (taux Python diminués de la même marge) sur les 8 millions de
     configurations, puis on vérifie dans GSA, par borne croissante, jusqu'à ce
     que la borne dépasse le meilleur coût GSA.
4. **`connexite.py`** : l'optimum est par nature sur la frontière (taux 0,997),
   à la limite de précision du solveur Python. Sa connexité est donc vérifiée
   **dans GSA** (détails §5.3).
5. **`algorithmes.py`** : les deux algorithmes de l'onglet *Opt. globale* de
   l'appli (`appv2/server.py`), recopiés à l'identique, partant de l'origine. Ils
   produisent les films, les courbes de coût et les CSV de tous les essais.
6. **`ordres_descente.py`** : la même descente, sur les 5! = 120 ordres de
   familles.

---

## 5. Convexité et connexité (15 kN/m)

### 5.1 Lecture des 20 graphiques (`resultats_q15kN/projections/`)

- **Origine en bas à gauche** : IPE200 sur les deux familles du plan. Les axes
  vont vers les sections **plus légères**, en **masse linéique (kg/m)**. Les
  sections de masses très voisines (IPEA80 / IPEAA80, IPEAA140 / IPE120 / IPEA140)
  apparaissent comme de petits paquets de points.
- **Noir** : la poutre entière vérifie l'ELU et l'ELS.
- **Couleur** : au moins un critère dépassé ; la couleur donne la valeur de la
  fonction coût en **échelle log**, la **même échelle pour les 20 graphiques**.
- **Étoile** : configuration admissible la plus légère du plan ; **cercle** :
  origine.
- Les 3 autres familles sont à IPE200 (rappelé dans le titre).
- 20 graphiques = les 5 × 4 couples **ordonnés**. Comme l'origine est commune,
  (Fj, Fi) est le même plan que (Fi, Fj) avec les axes échangés : il y a
  **10 plans distincts**. La matrice 5 × 5 les montre tous (triangle bas =
  triangle haut transposé).

### 5.2 Indicateurs par plan (`indicateurs_plans.csv`)

- **Composantes connexes** : voisinage « une famille change d'un cran de
  catalogue », c'est-à-dire un point voisin sur le graphique.
- **Trous de convexité** : points **non admissibles** situés dans l'enveloppe
  convexe (en kg/m) des points admissibles. 0 signifie un domaine discrètement
  convexe dans ce plan.
- **Violations de monotonie** : points non admissibles alors qu'une
  configuration **plus légère sur les deux familles** est admissible.

| Plan | Admissibles | Composantes | Trous de convexité | Violations de monotonie | Plus légère admissible du plan |
|---|---|---|---|---|---|
| F1-F2 | 114/576 | **3** | 3 | **39** | IPEA180 / IPEA120 / – – – (91,3 kg) |
| F1-F3 | 144/576 | 1 | 2 | 3 | IPEAA200 / – / IPEAA100 (91,9 kg) |
| F1-F4 | 124/576 | **2** | 8 | 9 | IPEAA220 / – / – / IPE80 (94,4 kg) |
| F1-F5 | 122/576 | 1 | **12** | 13 | IPEAA220 / … / IPEAA80 (93,3 kg) |
| F2-F3 | 304/576 | **2** | 6 | 7 | IPEA160 / IPEA100 (86,8 kg) |
| F2-F4 | 288/576 | **2** | 7 | 10 | IPEA160 / IPEAA120 (88,3 kg) |
| F2-F5 | 295/576 | **2** | 9 | 8 | IPEAA180 / IPEAA100 (88,8 kg) |
| F3-F4 | 430/576 | 1 | 1 | 2 | IPE100 / IPE100 (83,4 kg) |
| F3-F5 | 451/576 | 1 | 1 | 2 | IPEAA140 / IPEAA100 (84,0 kg) |
| F4-F5 | 546/576 | 1 | 2 | 24 | IPE80 / IPEAA80 (78,1 kg) |

**Aucun des 10 plans n'est convexe, et 5 sur 10 ne sont pas connexes.** Deux
causes se superposent :

1. **Le catalogue n'est pas ordonné en résistance.** En masse décroissante, on
   rencontre des sections plus légères **et plus raides** que leur voisine
   (IPEAA140 < IPE120 en masse, mais Iy et Wel plus grands). Une ligne ou une
   colonne de points peut donc être « noire, rouge, noire ».
2. **L'hyperstaticité redistribue les efforts.** Dans le plan F1 × F2, alléger
   F2 (la travée voisine de l'encastrement) rend **admissible** un F1 qui ne
   l'était pas. En diminuant la raideur près de l'appui, on diminue le moment
   d'encastrement que F1 doit reprendre. C'est la raison des 39 violations de
   monotonie : **ajouter de la matière peut faire échouer la poutre**. Même
   effet sur F4 × F5 (24 violations) : avec F4 en IPEA80, raidir F5 attire le
   moment vers le centre. Le VM de F4 passe alors de 205 MPa (F5 = IPEA100) à
   234 MPa (IPE140), puis 256 MPa (IPE200), et F4 échoue.

### 5.3 En 5 dimensions (`optimum.txt`, `connexite_optimum.json`)

Solveur Python sur les 8 millions de points (recalé sur GSA) : **523 716
admissibles (6,6 %)**, répartis en **66 composantes connexes** (voisinage d'un
cran). L'une d'elles est géante (523 244 points), les autres minuscules (307, 12,
9…).

Vérifié **dans GSA** par `connexite.py`, à partir de l'optimum :
- **Voisinage « un cran de catalogue »** : la composante de l'optimum a été
  **entièrement énumérée dans GSA**. Elle ne contient que **2 configurations**
  (l'optimum, et la même avec F3 en IPE100). **L'optimum global est isolé de
  l'origine** : aucun chemin admissible qui ne change qu'une famille d'un cran à
  la fois ne le rejoint.
- **Voisinage « une famille change librement de section »** (le mouvement que
  fait la descente) : il existe un chemin admissible de l'origine à l'optimum en
  **5 mouvements**, à masse toujours décroissante :

  | | F1 | F2 | F3 | F4 | F5 | Masse |
  |---|---|---|---|---|---|---|
  | origine | IPE200 | IPE200 | IPE200 | IPE200 | IPE200 | 112,0 |
  | F5 → | | | | | IPEAA140 | 99,7 |
  | F2 → | | IPEA160 | | | | 90,0 |
  | F3 → | | | IPEA100 | | | 74,5 |
  | F1 → | IPEA200 | | | | | 70,5 |
  | F4 → | | | | IPEAA140 | | **58,2** |

  Ce chemin existe, mais il demande de **choisir la bonne section** à chaque
  mouvement, et non la plus légère qui passe (voir §6).

**Conclusion.** Le domaine admissible n'est **ni convexe ni monotone**. Sa
connexité **dépend du voisinage** considéré : il est très fragmenté si l'on ne
change qu'un cran à la fois, et connexe si l'on autorise une famille à changer
librement. L'optimum est dans une poche de 2 points, au bord du domaine, à la
fois sur la frontière ELU (234,3 MPa) et ELS (16,36 mm / 16,67).

À 5 kN/m, la situation est plus simple : 66 % d'admissibles, **1 seule
composante**, optimum et origine connectés même un cran à la fois.

---

## 6. Algorithmes (15 kN/m, `resultats_q15kN/animations/`)

### Réglages (identiques à l'appli)

| Descente « escalier » (`_algo_escalier`) | Algorithme génétique (`_algo_genetique`) |
|---|---|
| **Ordre F1 → F5** (F1 = extrémités) | Population **24** |
| Départ : IPE200 partout | **60** générations max |
| Candidats d'une famille : les 23 sections plus légères que son origine, **de la plus lourde à la plus légère** | Arrêt après **10** générations sans amélioration |
| Essai retenu si la poutre entière vérifie ELU + ELS ; on garde la **dernière section qui passe** | Mutation **15 %** par gène (70 % : ±1 cran, 30 % : tirage complet) |
| Abandon d'une famille après **10 échecs consécutifs** (ou fin de catalogue) | Croisement uniforme **90 %**, tournoi de **3**, élitisme **1** |
| La section retenue reste pour les familles suivantes | Fitness = **fonction coût** ; gène −1 = IPE200, k = k-ième section plus légère |
| | Population initiale : l'origine + 23 individus aléatoires ; **graine 2026** (rejouable) |

Les deux algorithmes explorent **le même espace** que les projections (IPE200 +
23 sections plus légères par famille).

### Résultats

| | Masse finale | Écart à l'optimum | Essais (analyses) | Admissible |
|---|---|---|---|---|
| Origine IPE200 | 112,0 kg | +92 % | – | oui |
| Meilleure section uniforme (IPEAA200) | 90,0 kg | +55 % | – | oui |
| **Descente F1 → F5** | **76,4 kg** | **+31 %** | 98 | oui |
| Descente, meilleur des 120 ordres (F3F4F1F2F5…) | 59,8 kg | +2,7 % | 110 | oui |
| Descente, pire des 120 ordres (F5F1F2F4F3) | 83,9 kg | +44 % | 85 | oui |
| **Algorithme génétique** | **58,8 kg** | **+1,0 %** | 984 (392 configurations distinctes), 41 générations | oui |
| **Optimum global** | **58,2 kg** | – | – | oui |

- Descente F1→F5 : IPEAA200 / IPEAA140 / IPEAA160 / IPEAA200 / IPEAA200.
- Génétique : IPEA200 / IPEA160 / IPEAA100 / IPEA140 / IPEA140.
- Optimum : IPEA200 / IPEA160 / IPEA100 / IPEAA140 / IPEAA140.

**Pourquoi la descente s'arrête à 76,4 kg.** Elle est **gloutonne** : F1 est
descendue seule, les 4 autres familles étant encore à IPE200. Elle prend la plus
légère qui passe dans *ce* contexte (IPEAA200), puis n'y revient jamais. Ce
choix n'est pas celui de l'optimum (IPEA200), et il fige la suite. Sur les
**120 ordres**, la descente termine entre **59,8 et 83,9 kg**, et **aucun ordre
n'atteint l'optimum** (`ordres_descente.csv`, `ordres_descente.png`). L'ordre
compte donc beaucoup, ce qui confirme l'étude Pratt de `comparaison_modele/`. Même
l'ordre du chemin optimal du §5.3 (F5, F2, F3, F1, F4) ne donne que 67,1 kg en
descente gloutonne. F5, descendue en premier, va jusqu'à IPEAA80 au lieu de
s'arrêter à IPEAA140, ce qui oblige les familles suivantes à rester plus lourdes.

**Pourquoi le génétique fait mieux.** Il cherche les 5 familles **en
combinaison**, et la pénalité lui permet de **traverser des zones non
admissibles**. Il n'a donc pas besoin d'un chemin admissible : il atteint la
poche de l'optimum, isolée pour un voisinage d'un cran. Il s'arrête à +1 %, par
stagnation, sans trouver exactement l'optimum. Le prix est ~10 fois plus
d'analyses.

### Fichiers

- `descente_F1_F5.gif` : 1 image par essai (99 images). `genetique.gif` : 1 image
  par génération (meilleur individu), 41 images. Chaque image montre :
  - la poutre, avec les sections à l'échelle verticale, en bleu (VM ≤ fy) ou en
    rouge (VM > fy) ;
  - le taux de chaque élément et la flèche au centre ;
  - le coût de tous les essais jusque-là : échelle log, et zoom linéaire entre
    l'optimum et l'origine.
- `cout_descente_F1_F5.png`, `cout_genetique.png` : **évolution de la fonction
  coût à chaque essai**. Points noirs = admissibles (coût = masse), couleur =
  hors critère (même échelle log que les projections), escalier vert = plus
  légère admissible trouvée, tirets = optimum global.
- `cout_comparaison.png` : meilleure masse admissible trouvée au fil des essais,
  pour les deux algorithmes.
- `essais_descente_F1_F5.csv`, `essais_genetique.csv` : tous les essais
  (sections, masse, coût, VM max, Uz, admissible).

### À 5 kN/m (`resultats_q5kN/`), pour comparaison

| | Masse | |
|---|---|---|
| Optimum global | 36,7 kg | IPEAA140 / IPEAA120 / IPEAA80 / IPEAA80 / IPEAA120 |
| Descente F1 → F5 | **81,9 kg (+123 %)** | F1 part seule et descend jusqu'à **IPE80** : les extrémités deviennent quasi articulées et **toutes les autres familles doivent rester lourdes** |
| Descente, 120 ordres | 37,1 à 84,5 kg | aucun n'atteint l'optimum |
| Génétique | 38,4 kg admissible (+4,6 %) | **son meilleur individu en coût (37,99 kg-éq.) n'est pas admissible**. C'est l'effet de la pénalité faible près de la frontière (§2), et l'appli figerait ce même individu |

---

## 7. Limites

- **Stabilité non vérifiée** (flambement, déversement), comme demandé. L'optimum
  à 15 kN/m met des IPEAA en travée, qu'il faudrait vérifier au déversement.
- Une seule combinaison, **non pondérée** : la même charge sert à l'ELU et à
  l'ELS, comme demandé.
- La masse vient de la masse linéique du **catalogue** (celle des axes), pas de
  ρ·A de GSA. Les deux diffèrent de moins de 1 %.
- Les chiffres « 5D » (nombre d'admissibles, 66 composantes) sont ceux du
  **solveur Python recalé**, qui a jusqu'à 1,7 % d'erreur sur le taux ELU. Tout ce
  qui touche à l'optimum, au minimum du coût et à la connexité de l'optimum est
  **confirmé dans GSA**.
- Les indicateurs de convexité portent sur des **coupes 2D**. Une coupe non
  convexe prouve que le domaine 5D n'est pas convexe, mais une coupe convexe ne
  prouverait pas le contraire.

## 8. Arborescence

```
Etude poutre 10 sections/
  README.md
  modele.py  evaluation.py  projections.py  optimum.py  connexite.py
  algorithmes.py  ordres_descente.py  verifier_coherence.py
  resultats_q15kN/                        (cas principal)
    poutre_10_sections_q15kN.gwb
    cache_evaluations.csv                 toutes les analyses GSA (source unique)
    projections/  projection_Fi_Fj.png ×20, matrice_projections.png, indicateurs_plans.csv
    optimum.txt / optimum.json            optimum global, minimum du coût, espace 5D
    connexite_optimum.json                composante de l'optimum + chemin depuis l'origine
    animations/   descente_F1_F5.gif, genetique.gif, cout_*.png, essais_*.csv, bilan_algorithmes.json
    ordres_descente.csv / .png            descente sur les 120 ordres
  resultats_q5kN/                         (même contenu, charge de Poutre_ENCASTR)
```
