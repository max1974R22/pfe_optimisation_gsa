# Optimisation sur catalogue de structures en acier — Oasys GSA × Eurocode 3

> **English summary.** Final-year engineering project (École des Ponts ParisTech,
> July–December 2026, at Elioth by Egis). A Python tool drives the structural
> analysis software **Oasys GSA** through its .NET API, checks every steel
> member against **Eurocode 3** (cross-section resistance, buckling and
> lateral-torsional buckling, serviceability), and **reduces the steel mass**
> by picking lighter catalogue sections. Each candidate design goes through a real
> GSA re-analysis. On a real project, a gymnasium roof with 2,709 elements and
> 17 optimised families (~10⁴³ configurations), the tool removes **4.7 t of
> steel (−6.6 %)** from an already-designed structure that still satisfies every check.

Projet de fin d'études — **Maxence Morillot**, École nationale des ponts et
chaussées, réalisé chez **Elioth by Egis** (juillet – décembre 2026).

![Descente famille par famille sur une poutre à 10 sections](presentation_visuels/descente.gif)

## Le problème

Une charpente métallique déjà dimensionnée par un bureau d'études est presque
toujours **plus lourde que nécessaire** : on choisit une section par groupe de
barres, souvent la même partout, et on la garde tant qu'elle passe. Trouver
une combinaison de sections plus légère qui **vérifie encore tout l'Eurocode 3**
est un problème combinatoire. Chaque évaluation demande en effet une analyse
aux éléments finis, et l'espace compte environ 10⁴³ configurations sur le
gymnase étudié.

## Formulation : un problème d'optimisation sous contrainte

**Variables.** Chaque propriété de section du modèle GSA définit une
**famille** $g = 1, \dots, G$ : toutes ses barres changent de section
ensemble. La famille $g$ choisit sa section dans un catalogue $\mathcal S_g$,
trié par masse linéique croissante et restreint à la gamme choisie par
l'ingénieur (une famille en IPE ne devient pas un tube). Ce choix est repéré
par son rang $r_g$. Une configuration est le vecteur des rangs
$\mathbf r = (r_1, \dots, r_G)$, et le dimensionnement de départ est noté
$\mathbf r^0$.

**Problème.**

```math
\begin{aligned}
\min_{\mathbf r \in \mathcal S_1 \times \dots \times \mathcal S_G} \quad
  & M(\mathbf r) = \sum_{g=1}^{G} \mu_g(r_g)\, L_g \\
\text{s.c.} \quad
  & \mathbf K(\mathbf r)\, \mathbf u_c = \mathbf f_c, && c = 1, \dots, n_c \\
  & \tau^{\mathrm{sec}}_e(\mathbf r) \le 1, \quad \tau^{\mathrm{stab}}_e(\mathbf r) \le 1, && \forall e \\
  & \tau^{\mathrm{memb}}_j(\mathbf r) \le 1, && \forall j \\
  & \tau^{\mathrm{ELS}}_n(\mathbf r) \le 1, && \forall n
\end{aligned}
```

Notations :
- $\mu_g$ est la masse linéique et $L_g$ la longueur totale des barres de la
  famille $g$ ;
- $e$ parcourt les éléments, $j$ les chaînes d'éléments vérifiées en
  stabilité sur toute leur longueur, et $n$ les critères de service ;
- chaque taux est le **maximum sur les combinaisons et sur cinq positions**
  le long de l'élément. Les efforts de deux combinaisons ne sont jamais
  mélangés.

Les taux suivent l'EN 1993-1-1 :

```math
\tau^{\mathrm{sec}}_e = \max\left(
  \frac{1}{f_y}\left(\frac{|N_{Ed}|}{A} + \frac{|M_{y,Ed}|}{W_y} + \frac{|M_{z,Ed}|}{W_z}\right),\;
  \frac{|V_{z,Ed}|}{A_{vz} f_y/\sqrt3},\;
  \frac{|V_{y,Ed}|}{A_{vy} f_y/\sqrt3},\;
  \frac{|T_{Ed}|/W_t}{f_y/\sqrt3}\right)
```

```math
\tau^{\mathrm{stab}}_e = \max\left(\tau_N,\ \tau_{LT},\ \tau_{6.61},\ \tau_{6.62}\right),
\qquad
\tau^{\mathrm{ELS}}_n = \frac{1}{\delta_n}\,\max_c \max_{i \in n} |u_{d,c}(i)|
```

Les termes de ces taux :
- **résistance des sections** (§6.2) : $W = W_{pl}$ en classes 1 et 2,
  $W_{el}$ en classe 3 ;
- **stabilité** : flambement §6.3.1, déversement §6.3.2 ($M_{cr}$ de
  l'annexe nationale, $C_1$ et $C_2$ calculés depuis le diagramme de moment
  réel) et interactions (6.61)/(6.62) ;
- **service** : $\delta_n$ est la limite du critère, déclarée en nommant des
  nœuds dans le modèle. La formule ci-dessus est celle d'un critère de
  déplacement ; la flèche relative à la corde et le drift suivent le même
  principe.

**Fonction coût pénalisée.** Les méthodes de recherche doivent comparer toutes
les configurations, admissibles ou non. Les contraintes sont donc intégrées
dans une fonction coût de la forme de Rajeev et Krishnamoorthy (1992), avec un
facteur de service séparé :

```math
\begin{gathered}
\Phi(\mathbf r) = M(\mathbf r)\,(1 + a D)^{b}\,(1 + a_{\mathrm{ELS}} D_{\mathrm{ELS}})^{b_{\mathrm{ELS}}} \\
D = \sum_{e} \left[(\tau^{\mathrm{sec}}_e - 1)^+ + (\tau^{\mathrm{stab}}_e - 1)^+\right] + \sum_{j} (\tau^{\mathrm{memb}}_j - 1)^+ \\
D_{\mathrm{ELS}} = \sum_{n} (\tau^{\mathrm{ELS}}_n - 1)^+
\end{gathered}
```

Ici $(x)^+ = \max(0, x)$, avec $a = a_{\mathrm{ELS}} = 10$ et
$b = b_{\mathrm{ELS}} = 1$. Une configuration admissible coûte exactement sa
masse ($\Phi = M$). Pour qu'une configuration non admissible mais bon marché
ne devienne jamais un résultat, chaque méthode rend **la configuration
admissible la plus légère évaluée**, et non celle de coût minimal.

**Évaluation d'une configuration.** Le cycle est le suivant :
1. affecter les sections dans une copie du modèle GSA ;
2. lancer une analyse élastique au premier ordre ;
3. lire par l'API les efforts de chaque élément, pour chaque cas de charge, à
   0, 25, 50, 75 et 100 % de sa longueur ;
4. faire toutes les vérifications EC3 en Python.

## Ce que fait l'outil

- **Pilote GSA directement** (API .NET `GsaAPI.dll` via `pythonnet`), toujours
  sur une copie du modèle.
- **Vérifie l'Eurocode 3** barre par barre sur **chaque permutation** de
  l'enveloppe de combinaisons. Le repli max/min de l'enveloppe n'est **pas
  une borne** : sur une barre d'un projet réel, il sous-estime la contrainte
  de 26 %.
- **Moteur de stabilité EC3 en Python pur**, validé contre le classeur Excel
  de prédimensionnement : **écart de 0,0000 % sur 63 barres et 3 modèles**,
  pour un calcul environ **20 000 fois plus rapide** (30 µs par barre au lieu
  de 0,6 s).
- **Optimise** une famille seule ou plusieurs familles, avec les méthodes
  ci-dessous. Il peut ensuite écrire la configuration retenue dans un nouveau
  `.gwb` et l'ouvrir dans GSA.

![Interface — onglet Optimisation](presentation_visuels/captures_outil/E_optimisation.png)

## Méthodes

| Méthode | Principe |
|---|---|
| **Descente de gradient discrète** (profondeur $p$) | à chaque itération, chaque famille essaie les sections à 1..$p$ crans ; on suit la plus forte baisse de $\Phi$ par cran |
| **Algorithme génétique** | une section par famille et par individu ; tournoi, croisement uniforme, mutation ±1 cran ou tirage, élitisme |
| **Modèle de substitution** | réseau de neurones (PyTorch) appris sur des analyses GSA (plan de Sobol), optimisé à la place de GSA, puis vérifié dans GSA et enrichi à chaque tour |

![Algorithme génétique sur la même poutre](presentation_visuels/genetique.gif)

## Résultats : application à un projet réel, le gymnase

![Modèle filaire du gymnase](presentation_visuels/gymnase_filaire.png)

**Le projet.** C'est la rénovation de la toiture d'un gymnase, avec un renfort
de la panne P3.
- **Modèle** : 2 709 éléments, dont 2 201 répartis en **17 familles
  optimisées**. Chaque famille garde sa forme de profil (tube rond, carré ou
  rectangulaire, HEA, IPE) et parcourt un catalogue de 24 à 331 sections :
  **environ 10⁴³ configurations**.
- **Vérifications** : celles de la note de calcul du projet.
  - résistance de toutes les barres sous l'enveloppe ELU de 26 combinaisons ;
  - flèche sous l'enveloppe ELS, limitée à L/300, sur 120 groupes de nœuds
    (fermes, pannes, chevrons) ;
  - stabilité de la chaîne la plus sollicitée de chaque famille.
- **Départ** : le design du projet, chaque section remplacée par une section
  du catalogue de même forme. Il est admissible et pèse **71,64 t**.

| Méthode | Masse (t) | Gain | Analyses GSA | Durée (4 processus) |
|---|---|---|---|---|
| Départ | 71,64 | — | — | — |
| Descente $p = 1$ | 70,05 | −2,2 % | 1 312 | 2,0 h |
| **Descente $p = 3$** | **66,98** | **−6,5 %** | 3 170 | 4,1 h |
| Génétique, graine 0 | 68,69 | −4,1 % | 4 446 | 6,3 h (*) |
| **Génétique, graine 1** | **66,91** | **−6,6 %** | 4 467 | 6,4 h (*) |
| Réseau (plan ±2 crans) + génétique | 71,64 | aucun gain | 2 348 | — |

(*) arrêté en cours, encore en progression.

![Gymnase : convergence et masse retirée par famille](presentation_visuels/gymnase_renfort_optim.png)

**Ce qu'on en retient**
- **La descente profonde ($p = 3$) est le meilleur outil sur un projet déjà
  dimensionné.**
  - Elle retire 4,7 t (−6,5 %), soit −3,5 % par rapport au design réel du
    projet.
  - Le gain vient surtout des membrures des fermes P1 : −2,1 t en partie
    supérieure (CHS 324×5,6 → 245×6,3) et −1,2 t en partie inférieure.
  - Le résultat est saturé : sept familles dépassent un taux de 0,97.
  - Avec $p = 1$, elle s'arrête à 70,05 t. Dans un catalogue trié par masse,
    le cran voisin change souvent de diamètre, et un pas d'un seul cran ne
    trouve plus rien.
- **Le génétique égale la descente, avec plus d'analyses.**
  - Il atteint 66,91 t avec 37 % d'analyses en plus.
  - Il part d'une population tirée au hasard (250 à 1 200 t), donc il est
    plus lent au début.
  - Il trouve en revanche un gain que la descente ne voit pas : −1,1 t sur
    le contreventement.
- **Le modèle de substitution est précis, mais pas là où l'optimiseur
  cherche.**
  - Appris sur ±2 crans autour du départ, le réseau prédit les taux de test à
    1,0 / 3,4 / 1,3 % près (résistance / stabilité / flèche, R² ≥ 0,98).
  - Près du seuil, il surestime pourtant la stabilité de 24 % et ne reconnaît
    aucune configuration admissible.
  - Après 2 348 analyses, le départ reste la meilleure configuration connue.
    La précision doit être mesurée là où l'optimiseur va, près du seuil, et
    pas seulement sur un jeu de test tiré comme les données d'apprentissage.
- **Où va le temps de calcul.**
  - Une analyse prend 18,4 s : 3,7 s pour GSA, 7,0 s pour la résistance des
    2 201 éléments, 0,5 s pour la stabilité et 7,2 s pour lire les flèches.
    La lecture des résultats domine, pas l'analyse elle-même.
  - Le réseau évalue une configuration en 0,17 ms, soit 10⁵ fois plus vite.

**Pourquoi une descente suffit ici.** Fermes, pannes et chevrons sont peu
hyperstatiques : chaque taux dépend surtout de la section de sa propre famille.
Le domaine admissible se rapproche donc d'un produit d'intervalles, d'un seul
tenant, sans vallée cachée. Les accidents qui restent viennent du catalogue,
pas de la mécanique.

### Validation sur des cas de la littérature

| Cas | Résultat |
|---|---|
| Treillis 10 barres (benchmark publié) | génétique à **0,3 %** de la meilleure masse publiée (2 498 kg contre 2 491 kg, soit 5 490,74 lb) |
| Portique 10 étages (Pezeshk 2000) | sous l'EC3 complet, sans maintien latéral des poutres, **les designs publiés ne sont pas admissibles** (déversement à 3,1 et 4,3) |
| Portique 24 étages, 168 barres | le génétique passe à l'échelle (171,4 t → 125,5 t en médiane) ; un pas de descente coûte jusqu'à $2pG$ analyses |

Depuis un départ admissible simple, les méthodes retirent **24 à 37 %** de la
masse des poutres et des portiques étudiés.

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| [`appv2/`](appv2/) | l'interface web (serveur stdlib + JS, vue 3D) — sa doc détaillée : [`appv2/README.md`](appv2/README.md) |
| [`commun/`](commun/) | les modules de calcul partagés |
| ├ `gsa_bridge/` | pont GSA : lecture, efforts par permutation, changement de section, réanalyse |
| ├ `stabilite_ec3/` | stabilité EC3 §6.3 en Python pur, classe de section, C1/C2 — [README](commun/stabilite_ec3/README.md) |
| ├ `criteres.py`, `ec3.py`, `dimensionnant.py` | résistances de section §6.2, combinaison dimensionnante |
| ├ `els_noeuds.py`, `stabilite_globale.py` | critères de service et stabilité de chaînes nommées |
| ├ `opti/cout.py` | fonction coût pénalisée $\Phi$ |
| └ `excel_bridge/` | pont vers le classeur Excel de vérification (xlwings) |
| [`catalogues/`](catalogues/) | catalogues de sections (IPE, HE, HD, IPN, CHS, RHS, W) |
| [`GSA_model/`](GSA_model/) | modèles GSA, dont le gymnase |
| [`Modeles FINAL/`](Modeles%20FINAL/) | scripts qui **construisent** les modèles de référence (portiques 10 et 24 étages, Pratt, Vierendeel) et les vérifient |
| `Etude */` | une étude par dossier, chacune avec son README : protocole, résultats, figures |
| [`FORMULATION_OPTIMISATION.md`](FORMULATION_OPTIMISATION.md) | notes de travail sur la formulation |

Les études publiées ici gardent leur code, leur README, leurs synthèses CSV
et leurs figures. Les journaux bruts des campagnes (plusieurs Go) restent en
local.

## Lancer l'application

Prérequis : **Windows**, **Oasys GSA 10.2** installé avec sa licence (le
moteur est chargé en processus), Python 3.12.

```powershell
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python appv2\server.py
```

L'interface s'ouvre sur http://localhost:8767. Choisir un modèle de
`GSA_model/` dans le bandeau, puis suivre les onglets : Résumé → Critères →
Performances → Optimisation → Opt. globale.

## Stack

Python · pythonnet (.NET) · NumPy · SciPy · PyTorch · Matplotlib · Plotly ·
xlwings · JavaScript (sans framework, vue 3D canvas) · Oasys GSA 10.2 · Eurocode 3
(NF EN 1993-1-1)
