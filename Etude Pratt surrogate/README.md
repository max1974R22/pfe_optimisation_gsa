# Étude Pratt surrogate — descente, génétique et surrogate sur le treillis Pratt

Comparer, sur le même modèle et avec exactement le même jugement d'un design,
le **temps de calcul** (s) et le **résultat** (masse du meilleur design
admissible, vérifié dans GSA) de trois méthodes :

1. la **descente « le plus sollicité d'abord »** de l'appli (`descente.py`) ;
2. l'**algorithme génétique** de l'appli (`genetique.py`) ;
3. un **surrogate** : petit réseau de neurones PyTorch appris sur des points
   GSA répartis par LHS, optimisé à la place de GSA puis vérifié dans GSA
   (`surrogate.py`), en deux variantes d'optimiseur : génétique sur le réseau,
   ou vraie descente de gradient sur le réseau.

## Modèle et critères

`GSA_model/Pratt_30_bar_truss.gwb`, utilisé tel quel (cf. `modele.py`) :
treillis Pratt plan de 48 m (8 panneaux de 6 m, hauteur 6 m), encastré sur
6 ddl aux 4 nœuds d'extrémité (1, 18, 9, 19), 20 kN/m sur la membrure
supérieure (cas « Litt », combinaison C1 = A1, coefficient 1,0, pas de poids
propre), S235. 10 familles = 10 sections GSA : F1 membrure sup., F2 membrure
inf., F3–F6 montants, F7–F10 diagonales.

Réglages validés le 27/10/2026 :

| Point | Choix |
|---|---|
| Modèle | gardé tel quel (appuis encastrés aux 4 coins) |
| Flambement | Lfy = Lfz = Ldév = 6 m (membrures et montants) |
| Flèche | nœud 5 (`ELS_glob_1`) ≤ L/300 = 160 mm suivant z, sous C1 |
| Catalogue | 56 IPE : les 12 sections de classe 4 en compression pure sont retirées |
| Montants | flambement EC3 §6.3.1 par barre ajouté (F3–F6) |
| « Descente de gradient » | descente « plus sollicité » de l'appli + variante gradient sur le réseau |
| Seuils | 1,0 partout |
| Enrichissement | 5 tours de 20 points vérifiés dans GSA |
| Coût | `commun/opti/cout.py`, 12 paramètres égaux à 1 : coût = masse × (1+K) × (1+K_ELS) |

17 critères, tous ≤ 1 pour être admissible : ELU par famille (10),
stabilité EC3 §6.3 par élément des membrures F1/F2 et des montants F3–F6
(6), flèche (1).

**Membrures vérifiées élément par élément.** Avec Lcr = 6 m = longueur d'un
élément, chaque élément de membrure est vérifié à ses 5 positions avec son
propre diagramme de moment, comme la stabilité par barre « approfondie » de
l'appli. Le critère de chaîne `instab_bar_X` de l'appli n'est pas utilisé.
La relecture du 27/10/2026 a montré qu'il lit le moment de la chaîne de 48 m
seulement à 0, 24 et 48 m. Sur 107 designs, il s'écarte du calcul par élément
de −36 % à +266 %, et il n'est pas conservatif pour la membrure inférieure
dans 11 cas. Le verdict utilise le taux de stabilité **non arrondi**
(`taux_stabilite_brut`) : l'arrondi à 3 décimales faisait passer 1,0004 pour
1,000.

**Mise en garde.** Le modèle GSA porte E = 200 GPa, alors que le moteur EC3
de stabilité prend E = 210 GPa (valeur de l'Eurocode). Avec E = 200 GPa
partout, les taux de flambement augmenteraient d'environ 4 à 5 %. La flèche,
calculée par GSA, est du côté de la sécurité.

## Fichiers

| Fichier | Rôle |
|---|---|
| `modele.py` | modèle, catalogue de 56 sections, familles, réglages |
| `evaluation.py` | l'unique évaluation GSA d'un design (fonctions de l'appv2), coût, memo par exécution |
| `descente.py` | portage de `_algo_plus_sollicite` |
| `genetique.py` | portage de `_algo_genetique` (réglages par défaut de l'appli) |
| `surrogate.py` | LHS, réseau, entraînement, optimisation sur le réseau, enrichissement |
| `comparer.py` | lance toutes les exécutions, écrit `resultats/` |
| `figures.py` | figures et tableau à partir de `resultats/executions.json` |

```
python comparer.py --rapide     # vérification de bout en bout
python comparer.py              # étude complète
python figures.py
```

Dépendances en plus de celles du projet : `requirements.txt` (torch, scipy,
matplotlib).

## Protocole

- **Un évaluateur unique** (`evaluation.py`) pour toutes les méthodes : mêmes
  critères, mêmes seuils, même coût. Chaque exécution part d'un évaluateur
  neuf : aucune ne profite des analyses d'une autre. Un memo par exécution
  évite de réanalyser un design déjà vu.
- **Chrono** : de la création de l'évaluateur à la fin de la méthode,
  ouverture du modèle comprise. Une évaluation de chauffe non chronométrée
  charge d'abord le runtime .NET et GsaAPI.
- **Ordre des exécutions** : les méthodes sont alternées graine par graine.
- **Répétitions** :

  | Méthode | Exécutions |
  |---|---|
  | Descente (déterministe) | 3 répétitions, pour le temps |
  | Génétique (réglages de l'appli) | 5 graines |
  | Génétique, budget long (250 générations, stagnation 30) | 3 graines |
  | Surrogate, variante génétique et variante gradient | 5 graines chacune |
  | Courbe d'apprentissage (N = 112 à 2 240) | 3 graines |

- **Le résultat d'une méthode** est toujours un design **évalué dans GSA**,
  jamais une prédiction du réseau.
- **La mesure robuste est le nombre d'analyses GSA.** Le temps d'une même
  exécution déterministe varie de 25 à 43 % selon la charge de la machine. Il
  est surtout du temps GSA : 99,8 % pour la descente et le génétique.
- **La comparaison se fait aussi à budget égal** : meilleure masse admissible
  après 250, 500, 1 000 et 2 000 analyses (`tableau_synthese.md`, figure de
  convergence en analyses GSA).

## Vérifications (trois relectures indépendantes, 27/10/2026)

**Évaluateur et mécanique.**
- Recalculés à la main sur un chemin indépendant, et conformes à 5 chiffres
  significatifs :
  - l'ELU, y compris le passage au module élastique en classe 3 ;
  - le flambement EC3 §6.3.1 des montants (λ̄, χ, courbe b en z, Lcr = 6 m) ;
  - la flèche (|Uz| GSA du nœud 5) ;
  - le coût.
- Changer l'ordre des évaluations ne laisse aucun état périmé dans GSA.
- Sur 107 designs aléatoires et 1 914 designs du journal :
  - aucune section rejetée ;
  - les diagonales sont **toujours tendues** (au moins 21,8 kN), donc ne pas
    vérifier leur flambement est justifié ;
  - les montants sont toujours comprimés.
- Deux défauts ont été corrigés : la stabilité des membrures, désormais
  vérifiée par élément, et l'arrondi du taux de stabilité.

**Surrogate.**
- Aucune fuite de données :
  - normalisation sur l'entraînement seul ;
  - test jamais utilisé pour décider ;
  - points enrichis seulement dans l'entraînement.
- Le LHS place exactement N/56 fois chaque section dans chaque famille.
- L'ensemble « batché » est identique à 5 réseaux séparés (écart de poids
  inférieur à 1e-16 après 200 pas d'Adam).
- Le coût vectorisé est égal à `cout.py` (6,7e-16 près).
- Les opérateurs du génétique sur le réseau sont conformes à l'appli.
- Le gradient de la variante continue est vérifié par différences finies.

**Équité.**
- Descente et génétique sont des portages fidèles de l'appli. Le rejeu du
  journal donne les mêmes designs, dans le même ordre.
- La descente bloquée de la première version, à 19,3 t, est **le
  comportement de l'algorithme de l'appli** : une famille sortie après 10
  échecs n'est jamais réessayée.

## Mises en garde (à lire avant les résultats)

1. **Le génétique utilise la fonction coût de l'étude**, avec ses 12
   paramètres égaux à 1 et la stabilité toujours pénalisée. Il ne prend pas
   celle de l'appli (b = 2, stabilité comptée seulement si l'ELU et l'ELS
   passent). Avec le coût de l'appli, il converge vers un design non
   admissible de 4 000 kg : les montants, à 15–39 en flambement, sont
   ignorés parce que l'ELU échoue de 0,2 %.
2. **Écarts à l'appli assumés :**
   - départ des descentes en IPE750x220 (l'IPE600 du modèle est de classe 4) ;
   - stabilité toujours calculée ;
   - membrures vérifiées par élément ;
   - verdict sur les taux non arrondis : une décision de la descente diffère
     de l'appli (taux de 1,00047).
3. **Le memo rend les temps plus courts que ceux de l'appli.** Celle-ci
   réanalyse après chaque échec de la descente et rejoue l'élite du
   génétique : les temps de l'étude sont donc des bornes basses. Le
   surrogate n'en profite pas : ce biais ne joue pas en sa faveur.
4. **Le génétique de l'appli s'arrête sur son plafond de 60 générations**
   sans avoir convergé. D'où la variante « budget long » et la comparaison à
   budget égal.
5. **La descente ne réessaie jamais une famille sortie.** Relancée depuis
   son résultat, elle gagne encore environ 4 %.
6. **Les variantes génétique et gradient du surrogate sont appariées** : à
   graine égale, elles ont les mêmes points LHS et le même réseau au tour 0.
7. **Le R² n'est pas une bonne mesure ici.** Les log-taux suivent presque une
   loi puissance des entrées : une simple régression ridge atteint déjà un R²
   de 0,994 (linéaire) ou 0,997 (quadratique), contre 0,998 pour le réseau.
   La comparaison utile est l'erreur moyenne en log, rapportée face à ces
   références (`references_regression` dans chaque exécution).
8. **σ (l'écart-type entre les 5 réseaux) sous-estime l'erreur.**
   - Seules 80 % des erreurs du test tiennent dans ±2σ (95 % attendus) ; il
     faudrait κ ≈ 3,8. La marge exp(μ + 2σ) n'est donc **pas** une borne à
     95 %.
   - Près de l'optimum, l'optimiseur va de plus chercher les erreurs
     optimistes du réseau : biais −0,06 en log sur les points choisis, contre
     −0,01 sur des voisins pris au hasard.
   - **C'est l'enrichissement qui corrige** : il divise l'erreur près de
     l'optimum par environ 4.
   - Le prix est que certains lots de 20 vérifications sont entièrement non
     admissibles. Le résultat final, lui, est toujours vérifié dans GSA.
9. **Architecture** : sur la même relecture (ancienne version de
   l'évaluateur, 2 graines), un réseau à **une** couche cachée de 64 neurones
   est meilleur que le 2 × 64 retenu. Son erreur moyenne en log est 0,037
   contre 0,046 sur le test, et 0,026 contre 0,047 sur le critère qui
   gouverne près de l'optimum. Les réseaux plus profonds sur-apprennent
   davantage. Le 2 × 64 validé au départ est conservé ici.
10. **E = 200 GPa dans GSA, 210 GPa dans le moteur EC3** (voir plus haut).

## Résultats (exécution complète du 27/10/2026)

38 exécutions, environ 1 h 50 de calcul. Les fichiers sont dans
`resultats/` :
- `synthese.csv` et `executions.json` : le détail de chaque exécution ;
- `journal_evaluations.csv` : toutes les analyses GSA réelles ;
- `figures/` : les figures, avec `tableau_synthese.md`.

Une analyse GSA complète prend 0,11 à 0,13 s sur ce modèle.

### Comparaison principale

| Méthode | Exécutions | Masse admissible (kg) méd. [min – max] | Temps (s) méd. [min – max] | Analyses GSA méd. |
|---|---|---|---|---|
| Descente (plus sollicité) | 3 | 10 230 [10 230 – 10 230] | 42 [32 – 43] | 331 |
| Génétique (appli) | 5 | 9 013 [8 985 – 9 207] | 145 [103 – 187] | 1 280 |
| Génétique, budget long | 3 | 8 853 [8 805 – 8 912] | 350 [269 – 370] | 3 130 |
| **Surrogate 2×64 + génétique** | 5 | **8 860** [8 841 – 8 998] | **113** [100 – 115] | **660** |
| Surrogate 2×64 + gradient | 5 | 9 007 [8 859 – 9 023] | 112 [105 – 119] | 660 |
| Surrogate 1×64 + génétique | 5 | 8 860 [8 805 – 8 898] | 112 [103 – 115] | 660 |

**À budget égal** (meilleure masse admissible après N analyses GSA, médiane) :

| Méthode | ≤ 331 | ≤ 660 | ≤ 1 280 | ≤ 2 500 |
|---|---|---|---|---|
| Descente | 10 230 | fin (10 230) | fin | fin |
| Génétique (appli) | 12 556 | 9 792 | 9 013 | fin (9 013) |
| Génétique, budget long | 13 800 | 10 269 | 9 013 | 8 853 |
| Surrogate 2×64 + génétique | aucun admissible | **8 860** | fin | fin |

![Comparaison](resultats/figures/fig_comparaison.png)
![Convergence en analyses GSA](resultats/figures/fig_convergence_gsa.png)

### Ce qu'on en retient

1. **Le surrogate avec le génétique sur le réseau est le meilleur
   compromis.** Face au génétique de l'appli, il fait −1,7 % de masse
   (8 860 contre 9 013 kg) avec deux fois moins d'analyses GSA (660 contre
   1 280) et 22 % de temps en moins. À budget égal de 660 analyses, le
   génétique en est encore à 9 792 kg, soit 10,5 % plus lourd.
2. **Le génétique finit par rattraper le surrogate, mais il coûte bien plus
   cher.** Avec un budget long (arrêt par stagnation après 127 à 159
   générations), il atteint 8 853 kg : le même niveau, pour 4,7 fois plus
   d'analyses et 3,1 fois plus de temps.
3. **Le surrogate ne trouve rien avant d'avoir lu tous ses points LHS.** Un
   seul des 2 800 points LHS (5 × 560) était admissible : la zone admissible
   est minuscule dans l'espace des 56¹⁰ combinaisons. Ce sont les tours
   d'enrichissement qui trouvent les designs. Le surrogate est un pari à
   coût fixe : rien en dessous de N analyses, puis un saut directement au
   niveau final.
4. **La descente de gradient sur le réseau fait moins bien que le génétique
   sur le même réseau** : 9 007 contre 8 860 kg. La comparaison est
   appariée (mêmes points, même réseau initial) et le génétique gagne sur
   les 5 graines. Le catalogue est discret et irrégulier : la relaxation
   continue (Iy et Iz liés à A par une loi puissance) puis l'arrondi
   perdent l'avantage du gradient.
5. **La descente « plus sollicité » est la plus rapide (32 à 43 s, 331
   analyses) mais reste 15 % plus lourde** (10 230 kg). Elle est gloutonne :
   une famille bloquée par une autre n'est jamais reprise.
6. **Le réseau à une couche (1×64) donne la même médiane que le 2×64**
   (8 860 kg), mais une dispersion plus faible (8 805 à 8 898 kg). Son
   erreur est plus faible (0,048 contre 0,053 en log), mais son σ est encore
   moins bien calibré (voir plus bas).

### Le meilleur design connu : 8 804,8 kg

Ce design a été trouvé 4 fois :
- génétique budget long, graine 2 ;
- surrogate 1×64, graine 0 ;
- surrogate N = 1 120, graines 0 et 1.

| F1 membrure sup. | F2 membrure inf. | F3 | F4 | F5 | F6 | F7 | F8 | F9 | F10 |
|---|---|---|---|---|---|---|---|---|---|
| IPE360 | IPE400 | IPEO330 | IPEA330 | IPE270 | IPEA240 | IPE270 | IPEAA180 | IPEAA120 | IPEAA80 |

Ce qui le dimensionne :
- **Stabilité de la membrure inférieure : 0,999.** Ses extrémités sont
  comprimées à environ −500 kN par l'encastrement.
- **ELU de la diagonale F9 : 0,996.**
- **Flambement des montants : 0,86 à 0,97.**
- **La flèche ne joue pas** : 56 mm pour une limite de 160 mm (taux 0,35),
  ce qui était attendu.

### Le réseau (surrogate 2×64, 560 points LHS, 5 graines)

| Mesure | Valeur |
|---|---|
| Erreur moyenne en log sur le test LHS (≈ erreur relative) | 0,053 |
| Même chose, régression ridge linéaire / quadratique | 0,074 / 0,055 |
| Erreur médiane près de l'optimum (candidats vérifiés, `fig_parite.png`) | 1,3 % |
| Part des erreurs du test dans ±2σ (95 % attendus) | 0,79 à 0,82 |
| κ qu'il faudrait pour couvrir 95 % | 3,7 à 4,1 |
| Variante 1×64 : erreur en log / part dans ±2σ / κ | 0,048 / 0,67 à 0,77 / 4,5 à 6,0 |

- **Ce que le réseau apporte face à une régression quadratique, c'est
  surtout la précision près de l'optimum.** En moyenne sur tout l'espace,
  il ne fait guère mieux : 0,053 contre 0,055.
- **L'enrichissement fait la méthode.** Sur les candidats vérifiés, l'erreur
  sur le critère qui gouverne vaut 0,009 à 0,25 en log au tour 0, et 0,002 à
  0,022 au tour 4.
- **Le biais reste optimiste** : −0,25 à −0,006 au tour 0, puis −0,05 à
  +0,002 aux tours suivants. L'optimiseur va chercher les erreurs favorables
  du réseau.

![Précision du réseau](resultats/figures/fig_parite.png)

**Décomposition du temps** (médianes, surrogate 2×64 + génétique, 113 s au
total) :

| Poste | Temps |
|---|---|
| GSA sur les 560 points LHS | 70 s |
| Entraînement (5 tours, démarrage à chaud) | 22 s |
| GSA sur les 100 vérifications | 11 s |
| Tirage LHS | 2 s |
| Optimisation sur le réseau (génétique) | 1 s |
| Optimisation sur le réseau (variante gradient) | 7 s |

Sur ce modèle très rapide, l'entraînement représente environ 20 % du temps.
Sur un modèle lourd (une analyse de plusieurs secondes ou minutes), le temps
d'entraînement ne change pas, alors que celui de GSA grandit avec la durée
d'une analyse. L'écart avec le génétique tend alors vers le rapport du
nombre d'analyses : 660 contre 1 280 à 3 130.

### Courbe d'apprentissage (surrogate 2×64 + génétique, 3 graines)

| Points LHS | Masse admissible méd. [min – max] | Temps méd. | Analyses GSA |
|---|---|---|---|
| 112 | 9 130 [8 964 – 9 506] | 32 s | 212 |
| 280 | 8 846 [8 830 – 9 026] | 59 s | 380 |
| 560 | 8 842 [8 842 – 8 903] | 101 s | 660 |
| 1 120 | 8 805 [8 805 – 8 812] | 241 s | 1 220 |
| 2 240 | 8 834 [8 827 – 8 847] | 468 s | 2 340 |

- **112 points ne suffisent pas** : le résultat est moins bon et varie
  beaucoup d'une graine à l'autre.
- **Dès 280 points, le résultat est bon.**
- **1 120 points retrouvent le meilleur design connu** sur les 3 graines,
  à 7 kg près.
- **Au-delà, rien ne s'améliore** : à 2 240 points, le temps double et les
  5 tours de 20 vérifications ne suffisent plus à exploiter le réseau.

![Courbe d'apprentissage](resultats/figures/fig_courbe_apprentissage.png)

## Paysage F1 × F2 et trajets des algorithmes (`paysage_2d.py`)

Interface : `resultats/paysage_2d/paysage_F1_F2.html`. C'est une page
autonome, avec plotly embarqué, qui s'ouvre dans un navigateur sans accès
réseau.

**Espace.** C'est celui des vues 3D précédentes
(`commun/opti/test_cout_3d_familles.py`). Chaque axe est le **rang** de la
section dans le catalogue de sa famille, trié par **masse linéique**
(0 = IPEAA80, 55 = IPE750x220) : F1, la membrure supérieure, en x, et F2, la
membrure inférieure, en y. Les 8 autres familles sont figées sur le meilleur
design connu (IPEO330, IPEA330, IPE270, IPEA240, IPE270, IPEAA180,
IPEAA120, IPEAA80).

```
python paysage_2d.py              # grille GSA (~5 min), réseaux (~10 min), algos, page
python paysage_2d.py --etape page # page seule
```

**Ce que contient la page :**
- **Coût GSA réel** sur les 56 × 56 = 3 136 points (263 s de GSA).
  - 251 points admissibles (8 %).
  - Les points non admissibles sont gouvernés par la stabilité de F2 (1 652)
    ou de F1 (1 233).
  - Le minimum admissible est **8 804,8 kg (IPE360 / IPE400)**, le meilleur
    design connu de toute l'étude.
- **Deux réseaux « globaux »** (ensemble de 5 MLP 2 × 64, même pipeline que
  l'étude), entraînés sur **les 28 205 designs à 10 familles** analysés dans
  GSA pendant l'étude. Les 8 points de ce plan qui figuraient dans le journal
  en ont été retirés : le plan est un test indépendant.

  | Entrées du réseau | Erreur moyenne en log, validation | Erreur moyenne en log, sur le plan | Admissibilité bien classée sur le plan |
  |---|---|---|---|
  | log A, log Iy, log Iz de chaque famille | 0,006 | **0,005** (0,5 %) | 99,9 % (3 faux admissibles) |
  | rang par masse linéique de chaque famille | 0,042 | 0,030 (3 %) | 98,5 % (48 admissibles manqués) |

  Donner au réseau les **propriétés des sections** plutôt que leur rang
  divise l'erreur par 6. Dans le rang, le catalogue est irrégulier : les
  séries IPEAA, IPEA, IPE et IPEO s'intercalent, et deux sections voisines
  en masse n'ont pas forcément la même raideur. Le réseau doit alors
  apprendre ce catalogue par cœur.
- **Trajets des algorithmes**, restreints à F1 et F2, sur les graines 0 à 2.
  Leurs mesures sont lues dans la grille : ce sont les mêmes nombres que GSA,
  sans nouvelle analyse.

  | Algorithme | Analyses GSA | Meilleur admissible |
  |---|---|---|
  | Descente « plus sollicité » | 48 | 9 232 kg (IPE400 / IPEO360), +4,9 % |
  | Génétique (appli) | 88 à 107 | 8 804,8 kg |
  | Surrogate + génétique | 81 (56 LHS + 5 × 5) | 8 804,8 kg |
  | Surrogate + gradient | 81 | 8 804,8 kg |

  Le LHS en 2 dimensions place **exactement un point par ligne et par
  colonne** de la grille : c'est la propriété du LHS, visible ici telle
  quelle.

  L'individu que le génétique **retient** (meilleur coût) est IPEO330 /
  IPE400, à 8 802,5 kg de coût. Il est **non admissible** : la stabilité de
  F2 est à peine dépassée. Le minimum de `cout.py` avec ses paramètres à 1
  n'est donc pas admissible sur ce plan. La pénalité y est trop faible pour
  compenser 2,3 kg de masse gagnée. Les surrogates ne tombent pas dans ce
  piège, parce que leur résultat est le meilleur design admissible au sens
  de GSA.

**Commandes de la page :**
- algorithme et graine ;
- surfaces superposables : coût GSA, réseau global (A, Iy, Iz), réseau
  global (rangs), réseau propre au surrogate 2D choisi, points admissibles ;
- vue 3D ou **vue de dessus** : une carte du coût, avec la frontière
  admissible selon GSA en blanc et celle de chaque réseau en pointillés ;
- échelle log10 ou linéaire, et plafond d'affichage ;
- curseur d'étape et lecture animée.

À chaque étape, la page détaille :
- la phase (génération, essai, LHS, tour) ;
- les sections, le coût, la masse et le verdict GSA ;
- le coût prédit par chaque réseau ;
- le nombre d'analyses faites jusqu'ici et le meilleur admissible.

## Projections à 10 familles (`paysage_familles.py`)

Interface : `resultats/paysage_familles/paysage_projections.html` (page
autonome, 10,6 Mo, plotly embarqué). C'est la même étude, cette fois avec
les **10 familles** qui bougent. On choisit la **projection**, c'est-à-dire
les deux familles en X et en Y (45 paires possibles), ainsi que le design
qui fixe les 8 autres :
- le meilleur design connu ;
- le meilleur admissible de l'exécution affichée ;
- le design **courant** de l'exécution : la coupe suit alors l'algorithme.

```
python paysage_familles.py --etape reseaux   # ~11 min
python paysage_familles.py --etape rejeux    # ~15 min (réentraîne chaque surrogate)
python paysage_familles.py --etape page
```

**Pas d'analyse GSA globale** : 45 paires × 3 136 points coûteraient environ
140 000 analyses. La page montre à la place :

- **Les surfaces des réseaux.** Elles sont calculées **dans le navigateur** :
  les poids sont embarqués et l'inférence est refaite en JavaScript, si bien
  que n'importe quelle paire et n'importe quelle coupe s'affiche sans rien
  précalculer. Trois réseaux sont disponibles :
  - le réseau global (A, Iy, Iz) ;
  - le réseau global (rangs) ;
  - le **réseau final de chaque exécution surrogate**.

  L'inférence JavaScript reproduit Python à environ 10⁻⁶ près en relatif
  (vérifié sur le plan F1 × F2 : mêmes coûts, mêmes 254 et 203 points
  prédits admissibles).
- **La surface GSA réelle**, seulement pour F1 × F2 avec la base « meilleur
  design connu » : c'est la grille de `paysage_2d.py`, qui sert de référence.
- **Les trajets** des exécutions de l'étude principale, projetés sur la
  paire choisie : descente, génétique (5 graines), génétique long
  (3 graines), et surrogates génétique, gradient et 1×64 (5 graines chacun,
  N = 560). Ils sont **rejoués** depuis `resultats/journal_evaluations.csv`,
  sans GSA. Les 26 rejeux redonnent exactement le même nombre d'analyses et
  le même meilleur design admissible que l'exécution GSA d'origine (contrôlé
  à chaque rejeu), avec en plus la phase de chaque demande.

Les réseaux globaux ont été réentraînés à l'identique de `paysage_2d.py` :
écart de 0 sur la surface F1 × F2. Cette fois, leurs poids sont sauvegardés
dans `reseaux_globaux.json`.

**Lecture d'une projection.** Chaque design visité, à 10 familles, est placé
à ses rangs sur les deux familles choisies, à la hauteur de son coût GSA
réel. Ses 8 autres familles diffèrent en général de la coupe affichée : un
point n'est donc pas forcément sur la surface.

**Coupe sur le design courant.** Chaque étape coûte 0,5 à 0,8 s de calcul de
surfaces. Pendant la lecture animée, la coupe n'est recalculée qu'une fois
par seconde, et elle redevient exacte à la pause.

## Classeur de vérification Excel (`verification_excel/`)

Pour contrôler à la main ce que l'évaluateur lit dans GSA et calcule : un
classeur par configuration (un même profil IPE sur les 10 familles).

```
python verification_excel/extraire.py --profil IPE600    # lit GSA -> donnees_IPE600.json
python verification_excel/construire.py --profil IPE600  # JSON -> verification_IPE600.xlsx
python verification_excel/recalculer.py verification_excel/verification_IPE600.xlsx  # recalcul par Excel (COM)
```

- `verification_IPE600.xlsx` : l'état du modèle (IPE600 partout).
- `verification_IPE300.xlsx` : compagnon avec des pénalités non nulles (coût
  23 965,395 kg, identique à l'évaluateur GSA de l'étude).
- `verification_optimum.xlsx` : le meilleur design de l'étude (IPE360, IPE400,
  IPEO330, IPEA330, IPE270, IPEA240, IPE270, IPEAA180, IPEAA120, IPEAA80),
  sans classe 4 et avec des éléments en classe 3 (F2 et F4) : coût = masse =
  8 804,807 kg, K = 0. Généré par `extraire.py --profils … --tag optimum`.

Onglets : Éléments (efforts GSA + toutes les étapes ELU), Coût, ELU synthèse,
Stabilité (EC3 §6.3 par élément, une colonne par étape), ELS, Sections,
Paramètres, Stab chaîne (info), Lisez-moi. Les formules sont vivantes ; les
valeurs du pipeline non reformulées (classe, C1/C2, Cm, k) sont en orange.
Recalculé par Excel : 0 erreur ; écart Excel ↔ pipeline ≤ 5·10⁻¹⁶ sur l'ELU et
la stabilité.

**IPE600 partout n'est pas évaluable par l'étude** : l'IPE600 est de classe 4
en compression (c/tw = 42,83 > 42). Les 7 montants (F3–F6) voient leur ELU
rejeté et leur stabilité refusée : le coût vaut ∞. Les membrures et diagonales
sont, elles, calculées.
