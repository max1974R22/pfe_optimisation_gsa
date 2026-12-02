# Tipi à 3 barres : un cas où la fonction coût sépare deux zones

Le but est une structure **minimale** (2 familles, un plan qu'on peut dessiner en entier) où la fonction coût présente **deux zones de designs admissibles séparées par une crête**, pour une raison mécanique et non à cause du rangement du catalogue. Chaque point du plan est une analyse GSA réelle, jugée par les fonctions de l'**appv2** (import direct de `appv2/server.py`), comme dans `Etude poutre 3 appuis/`.

## 1. Le modèle (`modele.py` → `resultats/*.gwb`)

```
                 P = 400 kN
                     ↓
                     D
                   ╱ │ ╲
         F2 1,41 m╱  │F1 ╲ F2 1,41 m
                ╱ 45°│1 m 45°╲
               A     B      C          A (−1 ; 0)  B (0 ; 0)  C (1 ; 0)  D (0 ; 1)
               △     △      △
```

- Trois éléments **BAR** (articulés aux deux bouts), trois appuis articulés. Modèle plan XZ : Y bloqué partout, ce qui fait un maintien hors plan au sommet.
- **F1** = montant B–D (section GSA 1). **F2** = les deux diagonales A–D et C–D, avec la même section (section GSA 2).
- P = 400 kN vertical au sommet, combinaisons `ELU` = `ELS` = ce cas. S235, pas de poids propre.
- **Série IPE pure, IPE80 → IPE500** (16 sections). IPE550 et IPE600 sont retirées : elles sont de classe 4 en compression pure, et l'appli les refuse.
- **F1 a une option « montant absent »**, placée un cran sous IPE80. Elle s'évalue sur un second modèle, `tipi_sans_montant.gwb`, qui n'a que les deux diagonales.

## 2. Pourquoi l'option « absent » (et pas le tipi seul)

Dans une barre articulée, la contrainte vaut E × la déformation imposée par le déplacement du sommet. Par compatibilité :

```
σ_montant = P / (A_montant + A_diag/√2)        σ_diag = σ_montant / 2
```

La contrainte d'une barre **ne dépend pas de sa propre section**. Une barre plus petite reçoit moins d'effort, mais garde la même contrainte, et son flambement se dégrade.

- **Tipi seul** : grossir n'importe quelle barre améliore toutes les barres. Le domaine est monotone et convexe, avec une seule vallée. Le pré-test analytique le confirme : 1 minimum en série IPE. Le catalogue CHS donne 42 minima, mais c'est un artefact : trié par masse, il mélange diamètres et épaisseurs.
- **Variante écartée** : montant encastré en pied avec une charge horizontale (`pretest_variante_encastree.py`). Aucune bande interdite sur 15 des 16 cas de charge testés, et 1 colonne sur 18 au plus chargé. La contrainte du montant vaut environ 3h/L fois celle des diagonales, et avec L = 1 m le chemin axial reste toujours le plus raide.
- **Option « absent »**, c'est le mécanisme de Sved et Ginos (1968), sur le treillis à 3 barres de la littérature. Quand A_montant → 0, σ_montant tend vers 2 σ_diag, et non vers 0. Un petit montant casse donc là où « pas de montant du tout » passe. Cette pathologie vient des aires qui tendent vers 0 : elle disparaît avec un plancher de catalogue > 0, sauf si on autorise la suppression de la barre.

## 3. Ce qui est vérifié (`evaluation.py`)

| Critère | Fonction de l'appv2 | Seuil |
|---|---|---|
| Résistance de section §6.2 (combiné, cisaillement, torsion), par élément, 5 positions | `criteres_dimensionnants` + `_critere_retenu` | 1 |
| Stabilité §6.3 par élément, toutes les positions. Lcr,y = Lcr,z = Ldév = longueur, soit du flambement simple sous N seul | `_entrees_classeur` + `SessionStabilitePython` | 1 |

- Pas d'ELS.
- Coût : `commun/opti/cout.py` avec les paramètres de l'appli (`PARAMS_COUT`). Il y a un taux ELU et un taux de stabilité par élément, et chacune des deux diagonales compte.
- La stabilité est calculée **partout**, même quand l'ELU échoue déjà. Cela évite un saut de coût à la frontière ELU.
- Cache : `resultats/cache.csv`.

## 4. Résultats (272 configurations, 0,10 s par analyse)

`resultats/carte_cout.png`, `carte_criteres.png`, `profils_cout.png`, `bilan.txt`

- **253 admissibles sur 272.** Les 19 refus viennent du flambement : du montant (13) ou des diagonales (6).
- **Deux minima locaux de la masse**, et ce sont aussi les **deux seuls minima locaux du coût sur toute la grille** :

  | Zone | Design | Masse | N montant | N diagonale |
  |---|---|---|---|---|
  | avec montant (optimum) | IPE160 / IPE80 | **32,8 kg** | −315,6 kN | −59,7 kN |
  | sans montant | absent / IPE160 | 44,7 kg | 0 | −282,8 kN |

- **La crête** se voit en suivant une colonne (diagonales fixées) :

  ```
  diag IPE160  #..##############      absent ✓ · IPE80 ✗ · IPE100 ✗ · IPE120 → IPE500 ✓
  diag IPE180  #.###############
  diag IPE200  #.###############
  ```

  Le long de la colonne IPE160, le coût vaut 44,7 kg sans montant, puis 89,2 kg avec un montant IPE80 (flambement 1,33), puis environ 55 kg à partir d'IPE120.
- **Sous-niveaux** {admissible, masse ≤ c} : 2 morceaux dès c = 35,8 kg, et 3 à 61,3 kg. Le plan entier, lui, reste **d'un seul tenant**. Le raccord passe par les grosses diagonales (≥ IPE220), avec lesquelles un montant IPE80 passe. C'est la même situation que la poutre 3 appuis : séparés en coût, connexes dans le plan.
- Le minimum sans montant est un vrai minimum local, à +36 % de l'optimum : aucun voisin à un cran n'est à la fois admissible et plus léger. Pour rejoindre l'optimum, il faut traverser la crête ou faire un grand détour par les grosses diagonales.

## 5. Limites

- **La pénalité est faible près de la frontière.** Dans la colonne IPE160, le montant IPE100 est refusé mais coûte environ 54 kg, moins que l'IPE120 admissible. Un minimum du coût n'est donc pas forcément admissible (déjà vu dans l'étude poutre 10 sections).
- Les deux diagonales ont la même section. Le flambement hors plan utilise Lcr = L, ce qui suppose le sommet maintenu.
- **L'appli ne propose pas l'option « barre absente ».** Ses algorithmes ne peuvent donc pas aller dans la zone sans montant : il faudrait ajouter « supprimer la barre » au catalogue d'une famille.

## 6. Relancer

Environnement : `~/.venvs/pfe_v0` (le `venv` du projet est cassé).

```
python "Etude tipi 3 barres\modele.py"                       # recrée les deux .gwb
python "Etude tipi 3 barres\carte.py"                        # grille + figures + bilan
python "Etude tipi 3 barres\pretest_variante_encastree.py"   # variante écartée (sans GSA)
```
