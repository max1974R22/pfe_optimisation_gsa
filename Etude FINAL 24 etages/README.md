# Étude FINAL — portique 24 étages, 168 barres

Question : sur un modèle plus gros, le réseau de neurones gagne-t-il là où la
descente et le génétique deviennent trop longs ?

## Modèle (`Modeles FINAL/creer_FINAL_24_story_frame.py`)

Portique 3 travées × 24 étages de Davison & Adams (1974), géométrie et charges
lues dans Baradaran & Madhkhan (2019, fig. 8) : travées 6,09 / 3,65 / 8,53 m,
étages de 3,65 m, 6 kN/m sur les poutres, 25 kN par niveau.

- 168 barres : 96 poteaux, 72 poutres coupées en 4 (384 éléments, 316 nœuds).
- Deux découpages du même bâtiment : 20 familles (16 groupes de poteaux par
  tranches de 3 étages, rive / intérieur, et 4 groupes de poutres, comme les
  publications) et 60 familles (tranches de 2 étages par file, 4 bandes de 6
  étages par travée).
- Cinq cas comme le 10 étages : A1 publié, A2 damier (une travée sur deux en
  quinconce), A3 vent triangulaire, A4 vent seul, A5 charges ponctuelles ;
  A2 à A5 calibrés au même pire taux (ELU §6.2 et drift) que A1 sur un design
  de référence équilibré sous les cinq cas (aucun design publié lisible).
- Mêmes critères que le 10 étages : ELU §6.2 par élément, stabilité §6.3 des
  poteaux par élément et des poutres sur la travée entière, poteaux en membres
  de 2 étages, drift h/300, tête H/500, flèche L/250 ; pas de poids propre.
- `verifier_FINAL_24_story_frame.py` : équilibre des 5 cas, familles,
  critères ELS et chaînes vus par l'outil, même réponse pour les deux
  découpages.

## Corrections issues de l'audit du 10/11/2026

| Point | Ici | Campagnes précédentes |
|---|---|---|
| Section de classe 4 : taux infini, donc Φ infini | taux plafonné à 20 (la valeur vue par les réseaux), design non admissible, Φ fini | inchangées : Φ infini est une pénalité valable mais aveugle (15 % des analyses du génétique portique) |
| E = 200 GPa dans GSA, 210 GPa dans la stabilité | 210 GPa partout | à E uniforme les efforts ne changent pas ; seuls drift et flèches baissent de 4,8 % : les designs publiés restent admissibles |
| fy non réduit au-delà de 40 mm dans l'ELU | 215 MPa au-delà de 40 mm (S235) | aucun meilleur design ne dépasse 1 à 215 MPa |
| Erreur du moteur de stabilité confondue avec un refus | comptée et journalisée | — |
| Copies de travail GSA dans OneDrive | `GSA_WORK_DIR` hors OneDrive | — |
| Descente bloquée depuis un coût infini | corrigé dans `algos_final.py` | sans effet : départs à coût fini |

## Protocole (`campagne_24.py`, figé avant lancement)

- **Règle commune** : toutes les méthodes connaissent le départ C0, la plus
  légère section uniforme admissible (252 analyses, communes à toutes). Le
  résultat est le meilleur design admissible au sens de GSA, C0 compris.
- **Indicateur** : masse à budget d'analyses égal, 356, 1 124 et 4 196
  (N + 100 du réseau), puis 10 000 à 30 000.
- **Descente** : meilleure pente sur toutes les familles, p = 1, 3 et 10, toutes
  présentées. Arrêt à 20 000 analyses ou 14 h.
- **Génétique** : réglages des campagnes FINAL (population 50, 200
  générations, 5 graines) et version dimensionnée pour chaque budget
  (population √B, arrêt à B analyses, 5 graines).
- **Réseau** : 3 × 128 fixé à l'avance, réglages de Mai et al. (2021) sans
  dropout. Plans Sobol et local (±10 % autour de C0), 10 plans indépendants
  pour N = 256 et 1 024, 3 pour N = 4 096. Boucle de 5 tours × 20
  vérifications, sans marge et avec une marge de 5 % sur les taux prédits.
- **Durée** : environ 2 s par analyse avec 12 processus en parallèle (0,2 s
  de GSA, le reste en vérifications EC3, dont 60 % de stabilité) ; la grille
  est dimensionnée pour environ 17 h (mesuré ensuite : 1,6 s, 13 h). Les lectures de caractéristiques de
  section sont mises en cache (fonctions pures, résultats vérifiés identiques).
- **Précision** : test uniforme (1 000 designs) et zone utile (designs visités
  par descente et génétiques dans une bande de masse autour du meilleur
  connu, sans filtre sur le taux vrai).

## Résultats (campagne du 10/11/2026 19 h 27 au 11/11/2026 8 h 40)

13 h 13 min, 128 tâches, aucun échec GSA (12 analyses reprises après une erreur
passagère) ; le moteur de stabilité n'a rendu que des refus de classe 4 (taux
plafonné à 20), aucune autre erreur. Environ 1,6 s par analyse et par processus
à 12 processus. Départ commun C0 : W610x325x217 partout,
171,4 t. Masses médianes (t), départ compris :

| Budget | 20 fam. 356 | 1 124 | 4 196 | 60 fam. 356 | 1 124 | 4 196 |
|---|---|---|---|---|---|---|
| Descente, meilleure des p = 1, 3, 10 | 166,7 | 161,9 | 141,8 | 171,1 | 170,0 | 165,8 |
| Génétique pop. 50 (5 graines) | 168,8 | 147,1 | 125,5 | 169,1 | 151,9 | 134,8 |
| Génétique dimensionné (5 graines) | 155,0 | 141,3 | 128,8 | 158,1 | 152,0 | 134,9 |
| Réseau, Sobol (10 plans, 3 à 4 096) | 171,4 | 171,4 | 129,6 | 171,4 | 171,4 | 171,4 |
| Réseau, local | 151,7 | 138,7 | 171,4 | 171,1 | 164,3 | 171,4 |

- **Génétique** (sans limite) : 125,5 t puis 127,4 t en médiane sur 20 puis 60
  familles (121,4 à 131,6 t), en 7 200 puis 8 800 analyses (3,3 puis 3,9 h
  sur un processus). Meilleurs designs connus : 121,4 t et 121,8 t.
- **Descente** : 20 familles, p = 10 atteint 121,7 t mais à 20 000 analyses
  (9 h), p = 1 s'arrête à 168,3 t ; 60 familles, un pas coûte jusqu'à 1 200
  analyses, 157,4 à 161,5 t à 20 000 analyses.
- **Réseau** : sur 20 familles, le plan local mène à 356 et 1 124 analyses (il
  faut 800 et 1 742 analyses au génétique pour égaler) ; à 4 196 le génétique
  le dépasse. Sur 60 familles, il ne mène jamais et n'améliore plus le départ
  à 4 096 points (0/6). Cause mesurée : 7 designs admissibles sur 77 824 tirés
  dans les plans (tous 20 familles, plan local), 98 à 100 % des designs des
  plans ont un taux saturé ; ses propositions, jugées admissibles, ont en vrai
  un pire taux médian de 2,1 (Sobol) à 20 (local) à 4 096 points sur 60
  familles. Marge de 5 % : meilleur cas 127,8 t (20 familles, Sobol 4 096).
- Réponse à la question : non, le réseau tel que construit ne gagne pas quand
  c'est long ; le génétique est la méthode qui passe à l'échelle.
- À essayer, non testé : apprendre sur les designs visités par le génétique,
  ou centrer le plan local sur un design déjà optimisé.

Slides : 53 à 56 de `Presentation_PFE_Elioth_v9.pptx` (`slides_24.py`,
`slides_24_resultats.py`, figures par `figures_24.py`).

## Lancer

```
lancer_campagne.bat
python campagne_24.py synthese
python campagne_24.py exporter
```

Résultats dans `%USERPROFILE%\PFE_calculs\final24` (hors OneDrive),
`exporter` copie les synthèses et les journaux compressés dans `resultats/`.
Un fichier `STOP` dans ce dossier arrête de lancer de nouvelles tâches ;
relancer reprend, les exécutions interrompues rejouent leur journal.
