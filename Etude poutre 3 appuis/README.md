# Poutre continue sur 3 appuis : travée principale + travée d'ancrage

Le but est une structure **très simple** (2 familles, donc un plan qu'on peut
dessiner en entier) où la non-convexité et la non-connexité du domaine
admissible apparaissent pour une **raison mécanique**, et non à cause du
rangement du catalogue. Chaque point du plan est une analyse GSA réelle, et
c'est l'**appv2 elle-même** qui juge chaque configuration (import direct de
`appv2/server.py`).

## 1. Le modèle (`modele.py` → `resultats/poutre_3_appuis.gwb`)

```
    q = 30 kN/m (ELU = ELS)
    ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
    A══════════════════════════B═══════C
    △            8 m           △  2 m  △
           famille F1              F2
      (section GSA 1)        (section GSA 2)
```

- Les éléments font 0,5 m : 16 sur la travée principale, 4 sur la travée d'ancrage. Acier S235, pas de poids propre.
- Les appuis sont **en fourche** : Y, Z et la torsion XX sont bloqués (plus X en A), les rotations de flexion sont libres.
- La charge de 30 kN/m porte sur la **travée principale seulement**. Les combinaisons nommées `ELU` et `ELS` valent toutes deux ce cas.
- Le modèle porte ses propres critères, comme dans l'appli. Il s'ouvre donc tel quel dans l'appv2 :
  - **ELS** : nœuds `ELS_glob_1` (intérieur de la travée de 8 m, |Uz| ≤ L/200 = 40 mm) et `ELS_glob_2` (travée de 2 m, ≤ 10 mm) ;
  - **instabilité** : éléments `instab_bar_1` (chaîne de 8 m) et `instab_bar_2` (chaîne de 2 m). Le déversement est vérifié sur la **portée réelle**, avec le diagramme de moment de toute la travée (C1/C2 de l'Annexe MCR, k = kw = 1, charge en semelle supérieure). Il n'est pas vérifié élément par élément de 0,5 m.

## 2. Ce qui est vérifié (`evaluation.py`)

Pour chaque configuration (F1, F2) : on pose les sections, on lance l'analyse GSA, puis :

| Critère | Fonction de l'appv2 | Seuil |
|---|---|---|
| ELU de section (combiné, cisaillement, torsion), pire barre de chaque famille | `criteres_dimensionnants` + `_critere_retenu` | 1 |
| Instabilité EC3 §6.3 sur les 2 chaînes, **mode exhaustif** | `_verifier_critere_stab_globale` | 1 |
| ELS, nœuds nommés | `_bilan_els` | 1 |

Les seuils valent 1 : c'est la vérification EC3 pure, sans la marge de 0,9 de la configuration de l'appli.

**Différence voulue avec l'appli :** ici, la stabilité est calculée pour **toutes** les configurations. L'appli, elle, ne la calcule que si l'ELU et l'ELS passent déjà. Sans ce choix, le coût sauterait à la frontière ELU (voir §5).

## 3. La fonction coût, avec l'instabilité globale (modifiée le 12/10/2026)

`commun/opti/cout.py` a désormais un terme pour les critères `instab_bar_X` :

```
coût  = masse × (1 + a·K)^b × (1 + a_ELS·K_ELS)^b_ELS
K     = Σ_familles  c_ELU  · max(0, τ_ELU − 1)^p_ELU
      + Σ_barres    c_stab · max(0, τ_stab − 1)^p_stab                 (stabilité par barre)
      + Σ_instab_bar_X  c_stab_glob · max(0, τ_stab_glob − 1)^p_stab_glob   ← NOUVEAU
K_ELS = c_ELS · max(0, τ_ELS − 1)^p_ELS
```

- C'est un mode de ruine, il va donc dans **K**, pas dans K_ELS.
- Les deux nouveaux paramètres (`coef_stab_glob`, `exposant_stab_glob`) valent 1 par défaut.
- Le nouvel argument est **en dernière position** : les appels existants ne changent pas.
- Une configuration admissible coûte toujours exactement sa masse.

Le terme est branché dans l'appli, dans les deux onglets :
- `_CtxGlobal.cout` (Opt. globale) ;
- `_cout_candidat_optim` (Optimisation).

Les deux passent par `_taux_stab_globale_normalises`, qui divise chaque taux par le seuil de **son** critère. Il a été vérifié en lançant le génétique de l'onglet Opt. globale sur ce modèle : l'individu IPE400/IPE400 coûte 1 734,3 kg-éq. = 663,3 × (1 + 0,617)². Avant la modification, il aurait coûté 663,3.

## 4. Résultats, série IPE pure (IPE80 → IPE600, 18 × 18 = 324 analyses, 0,08 s chacune)

### 4.1 Cas demandé : déversement sur la portée entière (8 m, sans maintien latéral)

`resultats/carte_cout_IPE_depart_IPE550-IPE550.png`, `carte_criteres_IPE.png`, `bilan_IPE*.txt`

- **40 configurations admissibles sur 324.** Le **déversement gouverne 283 des 284 refus**. La travée principale doit être au moins en IPE500.
- **Un seul îlot.** La « bande interdite » de la travée d'ancrage (§4.2) ne se voit pas : avec une travée principale aussi raide, la travée d'ancrage n'attire plus assez de moment pour casser.
- **Deux minima locaux** (boîte ±1 cran), séparés par des configurations plus lourdes :
  - 858,2 kg : IPE500 / IPE400. Travée d'ancrage **raide** : M_B = 149 kNm, C1 plus favorable, taux de déversement 0,96 ;
  - 864,2 kg : IPE550 / IPE100. Travée d'ancrage **souple** : M_B ≈ 2 kNm, la travée principale travaille quasiment isostatique, taux de déversement 1,00.
- Départ IPE550 / IPE550 :

  | Algorithme | Résultat |
  |---|---|
  | Escalier F1 puis F2 | **858,2 kg** |
  | Escalier F2 puis F1 | 864,2 kg |
  | Descente un cran | 858,2 kg |

### 4.2 Variante : maintien latéral de la travée principale tous les 2 m (`--ldev1=2`)

`resultats/carte_cout_IPE_Ldev2m_depart_IPE400-IPE400.png`, `carte_criteres_IPE_Ldev2m.png`

Le déversement de la travée principale ne domine plus. Le mécanisme de la travée d'ancrage apparaît alors clairement :

- **Trou dans la colonne IPE400.** Quand on grossit F2, le taux de la travée d'ancrage vaut 0,74 (IPE80), puis **1,02 à 1,25** (IPE120 → IPE270), puis 0,97 (IPE300). Assez raide pour attirer le moment, pas assez résistante pour le porter : IPE120 à IPE270 sont refusés.
- **La colonne IPE360 n'est admissible que dans un intervalle fermé des deux côtés** (IPE330 → IPE450) :
  - en dessous, la travée d'ancrage est trop faible (flèche de la travée principale, déversement de la travée d'ancrage) ;
  - au-dessus, elle est trop raide : elle attire un moment sur appui qui fait déverser la travée principale.
- Le plan entier reste d'un seul tenant, grâce à la colonne IPE450. En revanche, **depuis un design d'ingénieur IPE400 / IPE400, l'espace que l'appli explore réellement (sections plus légères uniquement) est coupé en 2 îlots** : 7 points d'un côté (travée d'ancrage raide), 2 de l'autre (souple). L'ensemble {admissible, masse ≤ 663 kg} est lui aussi coupé en 2.
- **Deux minima locaux** :
  - **542,4 kg** : IPE400 / IPE80 (optimum) ;
  - 555,0 kg : IPE360 / IPE330.
- Départ IPE400 / IPE400 :

  | Algorithme | Résultat |
  |---|---|
  | Escalier F1 puis F2 | 555,0 kg |
  | Escalier F2 puis F1 | **542,4 kg** |
  | Descente un cran | 555,0 kg, **coincée dans l'îlot raide** |

### 4.3 Catalogue IPE.csv complet (`--complet`, 68 × 68 = 4 624 analyses, déversement sur 8 m)

`resultats/carte_cout_catalogue_complet_depart_IPE550-IPE550.png`, `carte_criteres_catalogue_complet.png`

Le catalogue complet mélange les séries IPE, IPEA, IPEAA, IPEO, IPEV et IPE750.

- **1 087 configurations admissibles**, toujours **un seul îlot**. Le déversement gouverne 3 534 refus sur 3 537.
- **11 minima locaux au lieu de 2.** Le mélange des séries multiplie les « cuvettes » : une section plus légère d'une autre série peut être aussi bonne que sa voisine plus lourde. C'est l'artefact de catalogue, qui s'ajoute à la mécanique.
- **Optimum : 822,8 kg (IPEA550 / IPEA330)**, soit **4 % de moins** que l'optimum de la série pure (858,2 kg).
- Départ IPE550 / IPE550, l'appli ne voyant que les sections plus légères :

  | Algorithme | Résultat | Écart à l'optimum |
  |---|---|---|
  | Escalier F1 puis F2 | 840,4 kg (IPE500 / IPEA400) | +2,1 % |
  | Escalier F2 puis F1 | 861,4 kg (IPE550 / IPEAA100) | +4,7 % |
  | Descente un cran | 840,4 kg | +2,1 % |

  **Aucun n'atteint l'optimum**, bien que tout soit connexe : ils s'arrêtent dans un des autres minima locaux.

## 5. Limites et points d'attention

- **Maintien latéral (variante 2 m).** Le C1 est calculé sur le diagramme de **toute** la travée de 8 m (convention de l'appli pour les chaînes `instab_bar_X`). Un C1 calculé tronçon par tronçon serait plus exact.
- **Discontinuité du coût dans l'appli.** Elle ne vérifie la stabilité (par barre et globale) que si l'ELU et l'ELS passent. Une configuration qui échoue à l'ELU n'a donc **aucune** pénalité de déversement, et son coût est sous-estimé. Vu dans le test : `criteres_stab_globale = []` pour ces individus. L'étude, elle, calcule tout partout.
- Pas de poids propre ; une seule combinaison ; aucune marge (seuils = 1).

## 6. Relancer

```
python "Etude poutre 3 appuis\modele.py"                          # recrée le .gwb
python "Etude poutre 3 appuis\carte.py" --origine=IPE550/IPE550   # cas demandé
python "Etude poutre 3 appuis\carte.py" --ldev1=2 --origine=IPE400/IPE400
python "Etude poutre 3 appuis\carte.py" --complet --origine=IPE550/IPE550
```

Chaque configuration est mise en cache dans `resultats/cache_<série>.csv` : on peut relancer une carte (autre point de départ) sans refaire les analyses GSA.

**Attention, environnement :** le 12/10/2026, le `venv` du projet ne démarre plus. Il pointe vers `C:\Program Files\Python314\python.exe`, qui a disparu (le dossier Python314 existe, mais sans son exécutable). Ces calculs ont tourné avec un environnement Python 3.13 temporaire (numpy, pythonnet, matplotlib, xlwings, pywin32). Pour retrouver le `venv`, il faut réparer ou réinstaller Python 3.14.
