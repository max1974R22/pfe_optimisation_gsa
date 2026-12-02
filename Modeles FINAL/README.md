# Modèles FINAL

Modèles GSA de référence pour la suite du PFE, construits par script dans
`GSA_model/`. Chaque modèle a son script de création et son script de
contrôle ; les fichiers `.gwb` ne sont jamais modifiés à la main par les
scripts d'étude (l'outil travaille toujours sur une copie).

## FINAL_10_story_frame — portique 1 travée × 10 étages

Le benchmark de Pezeshk, Camp & Chen (2000), repris par Camp et al. (2005),
Degertekin (2008), Kaveh & Talatahari (2010), Baradaran & Madhkhan (2019).

| | |
|---|---|
| Géométrie | travée 9,144 m ; étage 1 : 4,572 m ; étages 2-10 : 3,6576 m ; H = 37,49 m ; pieds encastrés, portique plan XZ |
| Maillage | 60 éléments, 52 nœuds ; chaque poutre coupée en 4 (nœuds à L/4, L/2, 3L/4) |
| Familles | 9 sections, ordre de la littérature : poteaux 1-2, 3-4, 5-6, 7-8, 9-10 ; poutres 1-3, 4-6, 7-9, toiture |
| Départ | design publié de Pezeshk (2000) converti au catalogue W : 29 566 kg |
| Matériau | S235, E = 200 GPa (valeur du benchmark) |

### Cas de charge (sans poids propre, comme le cas publié)

Chaque cas est dans sa combinaison à 1,0 (C1..C5). `ELU` (C6) et `ELS` (C7)
valent tous deux `C1 to C5` : l'outil les détecte par leur nom.

| Cas | Contenu après calibrage | Échelle |
|---|---|---|
| A1 Litt | 87,56 kN/m planchers, 43,78 kN/m toiture, 44,48 kN par étage (22,24 en toiture) suivant +x | 1 |
| A2 Damier | 174,7 kN/m sur les planchers 1, 3, 5, 7, 9 seulement | 1,995 |
| A3 Vent triangulaire | charges verticales de A1 × 0,70 + 296,6 kN à la base, répartis ∝ hauteur (6,4 à 52,9 kN) | 0,702 |
| A4 Vent seul | charges horizontales de A1, sans charge verticale | 1,002 |
| A5 Ponctuelles | 723,2 kN à mi-portée de chaque poutre (361,6 en toiture) | 1,806 |

**Calibrage** : chaque cas est mis à l'échelle pour que, sur le design de
Pezeshk, son pire taux égale celui de A1 (1,111). On retient les critères de
la littérature transposés : résistance de section EC3 §6.2 et drift h/300. La
stabilité §6.3, le déplacement en tête H/500 et la flèche L/250 n'entrent pas
dans le calibrage ; leurs valeurs sont dans `FINAL_10_story_frame.json`.

Sur le design de Pezeshk, avec nos critères, A1 donne : drift 1,11, tête
H/500 1,48, §6.2 0,92, stabilité 2,22 (poutres sans maintien latéral). **Le
design de départ n'est donc pas admissible** : drift, tête et déversement
dépassent.

### Nœuds ELS (limites à saisir dans l'outil)

| Nom | Nœuds | Direction | Limite |
|---|---|---|---|
| `ELS_drift_1` à `_10` | étage impair : nœuds à L/4 ; étage pair : nœuds à 3L/4 ; étage 1 : pied gauche | x | h/300 : 15,24 mm (étage 1), 12,19 mm (étages 2-10) |
| `ELS_3pts_1` à `_10` | extrémités + mi-portée de la poutre de l'étage | z | L/250 : 36,58 mm |
| `ELS_glob_1` | nœud de toiture à L/4 | x | H/500 : 74,98 mm |

Un nœud ne porte qu'un nom : les nœuds de poteau servent aux critères 3
points, le drift est donc lu sur des nœuds de poutre, alternés d'un étage à
l'autre. Leur déplacement horizontal est celui du plancher (le
raccourcissement de la poutre est négligeable).

### Stabilité

Les 4 éléments de chaque poutre forment la chaîne `instab_bar_<étage>`
(9,144 m) : la vérification de la poutre entière se fait sur la chaîne. Les
longueurs de flambement et de déversement des éléments (2,286 m par défaut)
restent à régler par famille dans l'outil. Les poteaux ne sont pas coupés
(un élément par étage).

### Commandes

```
python creer_FINAL_10_story_frame.py
python verifier_FINAL_10_story_frame.py
```

Le contrôle vérifie la masse de départ, l'équilibre de chaque cas, les
critères ELS et les chaînes tels que l'outil les découvre, les 5
permutations de `ELU` et `ELS`, et la flexion des poteaux dans le plan.
