# Étude FINAL — portique 10 étages, 5 cas de charge

Campagne lancée le 02/11/2026 au soir sur `GSA_model/FINAL_10_story_frame.gwb`
(voir `Modeles FINAL/README.md`) : descente de gradient et algorithme
génétique, depuis deux points de départ, toutes les analyses journalisées.

## Évaluation (`cas_final.py`)

Un design = une section W par famille (9 familles, 252 sections triées par
masse). Chaque design est analysé dans GSA, puis vérifié sur **les cinq
combinaisons C1..C5 séparément** ; chaque taux retenu est le maximum sur les
cinq.

| Critère | Hypothèse |
|---|---|
| ELU §6.2 | par élément |
| Stabilité §6.3, poteaux | par élément, Lcr = Ldév = hauteur d'étage |
| Stabilité §6.3, poutres | sur la travée entière (chaîne de 4 éléments), Lcr = Ldév = 9,144 m, diagramme de moment réel : aucun maintien latéral |
| Membres de poteaux | 2 étages, moment uniforme égal au pire \|M\| (C1 = Cm = 1) |
| ELS | drift h/300 par étage et par file, tête H/500, flèche relative des poutres L/250 |

Ce sont les hypothèses de l'étude benchmarks (`cas._mesurer_portique`), avec
la stabilité des poutres faite sur la chaîne puisque les poutres sont
maintenant coupées en 4. Toutes les positions et tous les cas sont vérifiés.

Coût : Φ = M (1 + 10 K)(1 + 10 K_ELS), la fonction calibrée de l'étude
benchmarks. Le résultat d'une exécution est le **meilleur design admissible
vu**, jamais le meilleur coût.

## Points de départ

| Départ | Design | Masse | Admissible |
|---|---|---|---|
| `pezeshk` | design publié de Pezeshk et al. (2000), celui du modèle | 29 557 kg | non : poutre de toiture à 5,89 en déversement (cas Ponctuelles), drift 1,11, tête 1,48 |
| `uniforme` | W920x420x368 partout : la plus légère section uniforme admissible | 61 243 kg | oui, gouverné par les membres de poteaux 1-2 (0,93) |

La section uniforme vient d'un balayage des 252 sections
(`resultats/scan_uniforme.jsonl`) : 50 sont admissibles.

## Algorithmes (`algos_final.py`)

- **Descente de gradient** (slide 22 de la v7) :
  - à chaque itération, chaque famille essaie les sections à 1..p crans, vers le haut et vers le bas ;
  - pente = baisse de Φ par cran ; on suit la plus grande pente positive, sinon on s'arrête ;
  - depuis un départ non admissible, la descente commence donc par réparer ;
  - profondeurs p = 1, 2, 3, plus 5 et 10 dans un second lancement.
- **Génétique** : réglages de l'étude benchmarks (population 50, croisement uniforme 0,9, mutation 1/n dont 70 % à ±1 cran, tournoi à 3, élitisme 2, 200 générations au plus, arrêt après 30 sans progrès). Population initiale = le départ + 49 individus au hasard. **30 graines par départ.**

Premier constat, avant la nuit : avec p = 1, les deux descentes s'arrêtent
en 8 à 10 itérations. Les crans du catalogue trié par masse sautent d'une
série à l'autre (W920x420x368 → W690x360x350). Depuis Pezeshk, la descente
reste bloquée dans la zone non admissible (Φ = 2,4·10⁷, déversement 4,2).

## Sorties (`resultats/`)

| Fichier | Contenu |
|---|---|
| `<départ>/<exécution>/evaluations.jsonl` | **toutes** les analyses GSA de l'exécution, une ligne chacune : design, masse, Φ, K, K_ELS, admissibilité, critère gouvernant, pires taux par famille (ELU, stabilité, membre), ELS par critère, pire taux et critère gouvernant de chaque cas |
| `<départ>/<exécution>/resultat.json` | bilan : meilleur admissible, design final, historique (itérations ou générations), trace, itinéraire complet |
| `scan_uniforme.jsonl`, `depart_uniforme.json` | balayage des sections uniformes |
| `synthese.csv` | une ligne par exécution terminée |
| `campagne.log`, `campagne_profondeurs.log`, `logs/` | sorties console |

Les temps sont mesurés avec 10 processus en parallèle : ils sont gonflés. La
mesure robuste est le nombre d'analyses GSA (`n_gsa`).

## Commandes

```
lancer_nuit.bat                                    (campagne principale, reprise automatique)
python lancer.py tout --workers 2 --graines 0 --profondeurs 5 10
python lancer.py synthese
```

Relancer reprend là où on s'est arrêté : une exécution terminée a son
`resultat.json` et est sautée ; une exécution interrompue est refaite.

Python : le venv du projet est cassé. `lancer_nuit.bat` utilise le venv
(Python 3.12 + pythonnet) du scratchpad d'une session précédente ; s'il
disparaît, recréer un venv avec pythonnet, numpy et scipy.
