# Optimisation sur catalogue de structures en acier — Oasys GSA × Eurocode 3

> **English summary.** Final-year engineering project (École des Ponts ParisTech,
> July–December 2026, at Elioth by Egis). A Python tool drives the structural
> analysis software **Oasys GSA** through its .NET API, checks every steel
> member against **Eurocode 3** (cross-section resistance, buckling and
> lateral-torsional buckling, serviceability), and **reduces the steel mass**
> by picking lighter catalogue sections. Each candidate design goes through a real
> GSA re-analysis. It includes a web interface, three optimisation algorithms
> (greedy descent, genetic algorithm, neural-network surrogate) and
> benchmark studies against published results.

Projet de fin d'études — **Maxence Morillot**, École nationale des ponts et
chaussées, réalisé chez **Elioth by Egis** (juillet – décembre 2026).

![Descente famille par famille sur une poutre à 10 sections](presentation_visuels/descente.gif)

## Le problème

Une charpente métallique déjà dimensionnée par un bureau d'études est presque
toujours **plus lourde que nécessaire** : on choisit une section par groupe de
barres, souvent la même partout, et on la garde tant qu'elle passe. Trouver
une combinaison de sections plus légère qui **vérifie encore tout l'Eurocode 3**
est un problème combinatoire. Par exemple, il y a 56¹⁰ combinaisons pour un
treillis à 10 familles, et chaque évaluation demande une analyse aux éléments
finis.

Ce dépôt contient l'outil qui automatise cette boucle, ainsi que les études
qui comparent les algorithmes sur des cas de la littérature.

## Ce que fait l'outil

1. **Pilote GSA directement** (API .NET `GsaAPI.dll` via `pythonnet`), toujours
   sur une copie du modèle : il lit la géométrie, les sections, les
   combinaisons et les efforts, change une section et relance l'analyse.
2. **Vérifie l'Eurocode 3** barre par barre, sur **chaque permutation** de
   l'enveloppe de combinaisons et à 5 positions le long de la barre. Le
   repli max/min de l'enveloppe n'est **pas une borne** : sur une barre d'un
   projet réel, il sous-estime la contrainte de 26 %.
   - résistance de section §6.2 : combiné, cisaillement, torsion, von Mises ;
   - classe de section §5.5, calculée ;
   - stabilité §6.3 : flambement, déversement (C1/C2 calculés depuis le
     diagramme de moment réel), interaction [6.61]/[6.62] ;
   - stabilité globale de chaînes d'éléments nommées dans le modèle ;
   - ELS déclarés par des nœuds nommés (`ELS_glob_X`, `ELS_3pts_X`) : drift,
     flèche relative à la corde.
3. **Optimise** : une famille seule, ou plusieurs familles avec trois
   algorithmes. Le critère est une fonction coût pénalisée
   `Φ = M (1 + a·K)^b (1 + a_ELS·K_ELS)^b_ELS`, qui vaut exactement la
   masse quand tout est vérifié.

Le moteur de stabilité EC3 est écrit **en Python pur**. Il a été validé
contre le classeur Excel de prédimensionnement : **écart de 0,0000 % sur
63 barres et 3 modèles**, pour un calcul environ **20 000 fois plus rapide**
(30 µs par barre au lieu de 0,6 s).

![Interface — onglet Optimisation](presentation_visuels/captures_outil/E_optimisation.png)

## Algorithmes

| Algorithme | Principe |
|---|---|
| **Descente « le plus sollicité »** | à chaque pas, réduit d'un cran la famille la plus proche de son seuil, puis réanalyse ; rapide mais gloutonne |
| **Descente de gradient discrète** | chaque famille essaie 1..p crans ; on suit la plus forte baisse de Φ par cran |
| **Algorithme génétique** | une section par famille et par individu ; tournoi, croisement uniforme, mutation ±1 cran ou tirage, élitisme |
| **Modèle de substitution** | réseau de neurones (PyTorch) appris sur des analyses GSA (LHS, Sobol, plan local), optimisé à la place de GSA puis vérifié dans GSA et enrichi |

![Algorithme génétique sur la même poutre](presentation_visuels/genetique.gif)

## Résultats marquants

| Cas | Résultat |
|---|---|
| Treillis 10 barres (benchmark publié) | génétique à **0,3 %** de la meilleure masse publiée (2 498 kg contre 2 491 kg, soit 5 490,74 lb) |
| Portique 10 étages (Pezeshk 2000) | sous l'EC3 complet, **les designs publiés ne sont pas admissibles** (déversement des poutres à 3,1 et 4,3) ; meilleur design admissible trouvé : 35,5 t |
| Treillis Pratt 48 m, 10 familles | réseau + génétique : **8 860 kg en 660 analyses**, contre 9 013 kg en 1 280 pour le génétique seul (−1,7 % de masse, 2 fois moins d'analyses) |
| Portique 24 étages, 168 barres | le génétique passe à l'échelle : de 171,4 t à 125,5 t (20 familles) et 127,4 t (60 familles) en médiane. Le réseau, lui, n'améliore jamais le départ à 60 familles, car seuls 7 des 77 824 designs tirés pour l'apprentissage sont admissibles |

![Comparaison des méthodes sur le treillis Pratt](Etude%20Pratt%20surrogate/resultats/figures/fig_comparaison.png)

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| [`appv2/`](appv2/) | l'interface web (serveur stdlib + JS, vue 3D) — sa doc détaillée : [`appv2/README.md`](appv2/README.md) |
| [`commun/`](commun/) | les modules de calcul partagés |
| ├ `gsa_bridge/` | pont GSA : lecture, efforts par permutation, changement de section, réanalyse |
| ├ `stabilite_ec3/` | stabilité EC3 §6.3 en Python pur, classe de section, C1/C2 — [README](commun/stabilite_ec3/README.md) |
| ├ `criteres.py`, `ec3.py`, `dimensionnant.py` | résistances de section §6.2, combinaison dimensionnante |
| ├ `els_noeuds.py`, `stabilite_globale.py` | critères de service et stabilité de chaînes nommées |
| ├ `opti/cout.py` | fonction coût pénalisée |
| └ `excel_bridge/` | pont vers le classeur Excel de vérification (xlwings) |
| [`catalogues/`](catalogues/) | catalogues de sections (IPE, HE, HD, IPN, CHS, RHS, W) |
| [`GSA_model/`](GSA_model/) | modèles GSA |
| [`Modeles FINAL/`](Modeles%20FINAL/) | scripts qui **construisent** les modèles de référence (portiques 10 et 24 étages, Pratt, Vierendeel) et les vérifient |
| `Etude */` | une étude par dossier, chacune avec son README : protocole, résultats, figures |
| [`FORMULATION_OPTIMISATION.md`](FORMULATION_OPTIMISATION.md) | formulation mathématique du problème |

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
