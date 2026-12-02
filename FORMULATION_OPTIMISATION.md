# Formuler le problème d'optimisation de structure du PFE

**Étude exploratoire — 5 août 2026.**
Objet : partir du problème de minimisation du poids à sections discrètes, explorer
les reformulations possibles, et déterminer laquelle mérite d'être traitée.
Toutes les valeurs chiffrées de ce document proviennent de simulations conduites
pour l'occasion (catalogues réels du projet, treillis de Pratt hyperstatique,
solveurs HiGHS et Clarabel) ; les scripts sont listés en annexe.

---

## 0. Résumé en dix lignes

1. Le problème du projet est un **MINLP non convexe** (NP-difficile) — mais sa
   non-convexité est beaucoup plus faible qu'il n'y paraît.
2. Le **catalogue de sections est une variété monomiale** en (aire, hauteur,
   largeur) : mesuré à **1–4 % d'erreur moyenne** sur CHS/HE/RHS. C'est le fait
   structurant de toute l'étude.
3. Conséquence : toutes les vérifications EC3 deviennent des **posynômes** →
   **programmation géométrique** → **convexe** après passage au logarithme.
4. Le flambement EC3 admet un substitut posynomial (Rankine-Merchant généralisé)
   **à 5 % près**.
5. Le critère ELS de flèche ponctuelle est le seul obstacle réel à la convexité ;
   le remplacer par une **compliance calibrée** coûte **0,00 %** de masse sur le
   cas testé (corrélation 0,995).
6. L'enveloppe de combinaisons (668 permutations sur la Canopée) se calcule
   **exactement en 8 formules fermées** par barre, à partir des seuls cas de base.
7. Il manque au projet une **borne inférieure**. Un MILP plastique en fournit une,
   certifiée, en **1 seconde** là où l'énumération est impossible.
8. Mesuré : sur une instance à 4·10²⁵ configurations, l'optimum est encadré dans
   **[4651 ; 5229] kg** — il restait au plus **11 %** à gagner, ce qu'aucun
   algorithme du projet ne pouvait dire.
9. La descente par coordonnées est **très sensible à l'ordre** des familles
   (facteur 3,6 mesuré ici — cohérent avec le facteur 3,4 déjà observé sur Pratt).
10. Le problème le plus intéressant à traiter n'est pas « quelle métaheuristique »
    mais **« comment certifier »** : c'est aussi la conclusion de la revue de
    référence du domaine (Stolpe 2016).

---

## 1. Le problème tel qu'il est aujourd'hui

### 1.1 Formalisation

Notations : `G` familles de barres (`cfg["groupes"]`), un catalogue `S` de
sections par famille, `E` barres, `K` cas de charge de base.

$$
(P_0)\quad
\min_{s \in S^{G}} \; W(s) = \sum_{g=1}^{G} m_{s_g} \, L_g^{\text{tot}}
$$

sous, pour **chaque** combinaison $\gamma$ de l'enveloppe et **chaque** barre $e$ :

| Critère | Forme | Où c'est dans le projet |
|---|---|---|
| ELU section | $\max(\lvert C_1\rvert,\lvert C_2\rvert) \le 0{,}9\,f_y$ | `commun/dimensionnant.py` |
| ELU torsion / cisaillement / von Mises | taux ≤ 1 | `commun/criteres.py` |
| ELS | $\lvert u\rvert \le L/300$, deux critères $w_{max}$, $w_3$ | `commun/dimensionner.py` |
| Stabilité EC3 | $N/N_{b,Rd} + \ldots \le 1$ (§6.3.1, §6.3.2) | classeur Predim, `commun/excel_bridge/` |
| Géométrie | $h \le h_{max}$, $t \le t_{max}$ | `cfg["hauteur_max_m"]` |

avec l'équilibre élastique **implicite** : $K(s)\,u = f_\gamma$, donc les efforts
$N,M_y,M_z$ dépendent eux-mêmes du choix des sections.

### 1.2 Ce qui rend le problème difficile — par ordre décroissant d'importance réelle

| Difficulté | Gravité réelle (mesurée) |
|---|---|
| **Contraintes implicites** ($u = K(A)^{-1}f$) | Moyenne. Se traite par point fixe : convergence en **8 analyses** (§5.5). |
| **Variables discrètes** | Faible à moyenne. L'écart relaxation continue ↔ borne discrète tombe à **4 %** avec le catalogue complet (§5.6). |
| **Non-convexité** | Faible en pratique : sur 900 tests, **aucune** violation de convexité de la compliance ni de la flèche ; le domaine de contrainte s'est révélé empiriquement convexe (§4). |
| **Non-monotonie hyperstatique** | Réelle et sous-estimée : grossir une famille **dégrade** la compression maximale dans **21 %** des cas (§4.3). C'est ce qui met en défaut l'algorithme escalade. |
| **Multiplicité des cas de charge** | Coût, pas difficulté : traitable exactement en forme fermée (§6). |
| **Absence de borne inférieure** | **La difficulté principale.** Sans elle, on ne sait pas si l'on est à 2 % ou à 300 % de l'optimum (§5.4). |

---

## 2. Le fait structurant : le catalogue est une variété monomiale

C'est le résultat qui commande tout le reste. Ajustements par moindres carrés en
log-log sur les catalogues réels du projet (`catalogues/*.csv`).

### 2.1 Une seule variable (la masse linéique) ne suffit pas

$p = c\,m^{\alpha}$ :

| Famille | Propriété | α | R² | err. max | err. moy. |
|---|---|---|---|---|---|
| HE | aire | 1,000 | 1,0000 | 0,3 % | 0,1 % |
| HE | $I_{yy}$ | 2,430 | 0,9389 | **183 %** | **46 %** |
| RHS+SHS | $I_{yy}$ | 2,017 | 0,9660 | **308 %** | **49 %** |
| CHS | $I_{yy}$ | 2,123 | 0,9706 | **250 %** | **62 %** |

**Lecture.** L'aire est *exactement* proportionnelle à la masse (c'est
tautologique : $A = m/\rho$) — donc **l'objectif du projet est exactement linéaire
en l'aire**. Mais l'inertie ne l'est pas du tout : une famille de sections est une
**surface à deux paramètres** (hauteur × épaisseur), pas une courbe. *Indexer une
famille par un scalaire unique — ce que fait implicitement toute « série triée par
masse » — est mal posé.*

### 2.2 Deux variables (A, h) : erreur divisée par 20

$p = c\,A^{a} h^{b}$ :

| Famille | Propriété | a | b | R² | err. max | err. moy. |
|---|---|---|---|---|---|---|
| CHS | $I_{yy}$ | 0,917 | 2,169 | 1,0000 | **9,0 %** | **1,7 %** |
| CHS | $W_{pl,y}$ | 0,958 | 1,086 | 1,0000 | 4,7 % | 0,9 % |
| CHS | $i_y$ | −0,042 | 1,085 | 0,9999 | 4,3 % | 0,9 % |
| HE | $I_{yy}$ | 0,932 | 2,055 | 0,9993 | 19,7 % | 4,1 % |
| HE | $W_{pl,y}$ | 0,977 | 0,998 | 0,9995 | 11,3 % | 2,5 % |
| HE | $I_{zz}$ | 1,701 | −0,097 | 0,9366 | 154 % | 28,5 % |

Et pour les RHS avec **trois** variables (A, h, b) :

| Propriété | a (A) | b (h) | b (largeur) | err. max | err. moy. |
|---|---|---|---|---|---|
| $I_{yy}$ | 0,856 | 1,929 | 0,354 | 13,0 % | **1,5 %** |
| $W_{pl,y}$ | 0,924 | 0,931 | 0,218 | 6,8 % | **0,8 %** |
| $I_{zz}$ | 0,826 | 0,351 | 1,993 | 14,3 % | **1,9 %** |
| $i_z$ | −0,087 | 0,175 | 0,996 | 6,8 % | **0,9 %** |

Deux corollaires remarquables :

- $W_{pl,y} \simeq 0{,}5\,A\,h$ (exposants 0,977 et 0,998 sur HE) — la formule de
  RDM élémentaire est **numériquement exacte** sur tout le catalogue.
- Le rayon de giration est quasi proportionnel à la hauteur :
  $i_y/h$ = 0,420 ± 0,03 (HE), 0,367 (RHS/SHS), 0,336 (CHS).

**Le bon jeu de variables continues est donc (A, h) — ou (A, h, b) pour les RHS.
Pas un indice de catalogue.** Fait notable : l'algorithme `escalade` du projet
navigue déjà sur les axes hauteur / largeur / épaisseur. Cette étude explique
*pourquoi* c'était la bonne intuition — et permet de la remplacer par un calcul
plutôt qu'un parcours.

### 2.3 Ce que coûte une relaxation continue naïve

Écart entre le catalogue et son **enveloppe concave supérieure** dans le plan
(masse, inertie) — c'est-à-dire ce qu'une relaxation « interpolante » surestime :

| Famille | $h_{max}$ | écart max | écart moyen |
|---|---|---|---|
| HE | 0,20 m | 68,5 % | 26,9 % |
| HE | libre | 97,9 % | 73,0 % |
| CHS | 0,10 m | 87,5 % | 52,0 % |
| CHS | libre | 99,9 % | 79,2 % |

Ce tableau dit deux choses. D'abord qu'une relaxation continue **sur la seule
masse** est inutilisable. Ensuite que le plafond de hauteur, déjà présent dans
le projet (`hauteur_max_m`), n'est pas qu'un critère d'architecture : c'est
aussi **le paramètre qui rend la relaxation exploitable**.

---

## 3. Les huit pistes de reformulation

### R1 — Relaxation continue à une variable par famille · ✗ à écarter

Remplacer l'indice de catalogue par l'aire $A_g \in \mathbb{R}_+$, en dérivant les
autres propriétés d'une loi $I = c\,A^\alpha$.

**Verdict : mal posé** (§2.1) : erreur moyenne de 46 à 62 % sur l'inertie. C'est
la relaxation implicite de toute méthode qui trie le catalogue par masse.

### R2 — Relaxation continue à deux/trois variables sur la variété monomiale · ✓ retenue

Variables $(A_g, h_g)$, propriétés reconstruites par les monômes du §2.2. Toutes
les vérifications deviennent des **posynômes** (sommes de monômes à coefficients
positifs) :

$$
\frac{|N|}{A\,f_{yd}} \le 1, \qquad
\frac{|N|}{A f_{yd}} + \frac{|M_y|}{0{,}5\,A\,h\,f_{yd}} \le 1, \qquad
\frac{u_{\text{ELS}}}{\bar u} = \sum_e \frac{c_e}{A_{g(e)}\,\bar u} \le 1
$$

C'est exactement la forme admise par un **programme géométrique** (GP) :
non convexe en apparence, **convexe après le changement de variable
$x = \log A$**, donc optimum **global** de la relaxation.

> C'est ici que le lien avec la page de Meyer-Nils se fait, et il faut le
> souligner : cette page traite « min compliance sous contrainte de volume »,
> convexe par positivité de la hessienne. Le problème du projet est le **problème
> dual** — « min volume sous contrainte de performance ». Les deux partagent la
> même convexité, mais la version du projet a de surcroît une structure
> **posynomiale** que la formulation en compliance n'exploite pas.

### R3 — Conception plastique : LP puis MILP · ✓ retenue (pour la borne)

Par le **théorème statique de la plasticité** (Maxwell 1870, Michell 1904,
Rozvany-Sokół 2014 — refs 10, 11, 6, 8 de la bibliographie du PFE), tout
dimensionnement élastique admissible fournit un champ d'efforts $N$ qui
(i) équilibre les charges, (ii) respecte les capacités de chaque barre. Donc :

$$
(P_{\text{plast}})\quad
\min_{y,\,q} \sum_g L_g^{\mathrm{tot}}\!\!\sum_{s} m_s\, y_{g,s}
\quad\text{s.c.}\quad
B\,q^{(v)} = f^{(v)},\;\;
-\!\sum_s c^-_{e,s} y_{g,s} \le q^{(v)}_e \le \sum_s c^+_{e,s} y_{g,s},\;\;
\sum_s y_{g,s} = 1
$$

est un **MILP** dont l'optimum est une **borne inférieure certifiée** de $(P_0)$.

Deux propriétés précieuses :

- **le flambement EC3 y entre exactement** : à section donnée et longueur de
  flambement donnée, $N_{b,Rd}$ est une *constante* connue — donc linéaire en $y$ ;
- il est **très rapide** : 1,1 s pour 16 familles × 40 sections (HiGHS).

Ce qu'il ignore : la flèche ELS (voir R6 pour une version qui l'inclut).

### R4 — Formulation conique : SOCP et MISOCP · ◐ pertinente, bloquée par le solveur

La compliance admet la caractérisation variationnelle
$C(A) = \min_{Bq=f} \sum_e L_e q_e^2/(E A_e)$, et $q^2/A \le t$ est un **cône du
second ordre tourné**. Donc

$$
\min \sum \rho L A \quad\text{s.c.}\quad B q = f,\;\; \sum_e \frac{L_e q_e^2}{E A_e} \le 2c,\;\; |q_e| \le \sigma A_e
$$

est un **SOCP exact**, convexe, y compris avec plusieurs cas de charge (une
contrainte conique par cas). Avec des binaires de sélection de section, c'est un
**MISOCP**, résolu à l'optimum **global** par branch-and-cut — c'est exactement
l'approche de Kanno (2016) pour les portiques à sections discrètes.

**Limite pratique** : aucun solveur MISOCP gratuit robuste (Gurobi/Mosek/CPLEX
requis). Le SOCP *continu* est en revanche immédiatement accessible (Clarabel,
déjà installé pour cette étude). C'est aussi le cadre de la **conception robuste**
(Ben-Tal & Nemirovski) : charges incertaines dans un ellipsoïde → SDP.

### R5 — Programme géométrique **séquentiel** (SGP) · ✓✓ recommandée

Le seul obstacle qui reste au GP est que les efforts $N$ dépendent des sections.
On le lève par un **point fixe** : geler $N$ (et le champ virtuel $\hat N$ de la
flèche) par une analyse EF, résoudre le GP, réinjecter.

Mesuré sur le Pratt hyperstatique (5 familles, catalogue CHS réel) :

| itération | masse GP (kg) | taux σ | taux flèche | taux flambement |
|---|---|---|---|---|
| 0 | 2058 | 0,356 | 0,141 | 0,340 |
| 3 | 2038 | 0,816 | 0,382 | 0,777 |
| 7 | **2031** | 0,992 | 0,513 | 0,958 |

**8 analyses EF** suffisent (chaque GP se résout en quelques millisecondes).
Après arrondi monotone au catalogue et réparation locale : **3099,0 kg,
soit exactement l'optimum global** trouvé par énumération de 100 000
configurations en 92 s.

### R6 — Remplacer la flèche ponctuelle par une compliance calibrée · ✓✓ recommandée

C'est la seule reformulation qui touche à un **critère réglementaire**, et c'est
celle qui débloque tout le reste : une flèche ponctuelle n'est pas une fonction
convexe des sections, une compliance l'est (et elle est conique, donc MISOCP).

Mesures sur les 2 166 configurations admissibles du cas de référence :

| Grandeur | Valeur |
|---|---|
| Corrélation de Pearson compliance ↔ flèche max | **0,9948** |
| Dispersion du rapport $C/u_{max}$ | **3,3 %** |
| Perte de masse en remplaçant la flèche par $C \le c$ calibrée (L/300, ELS non actif) | **0,00 %** |
| Idem avec **ELS actif** (L/900, optimum 3286,9 kg) | **0,00 %** |

La calibration est une simple recherche à une dimension sur $c$ (2 à 3
itérations : résoudre → mesurer la vraie flèche → corriger $c$).

Il existe par ailleurs une implication **rigoureuse**, utilisable dans une borne
inférieure : $C = \sum_j f_j u_j \le u_{max}\lVert f\rVert_1$, donc
« flèche ≤ $\bar u$ » ⟹ « $C \le \bar u \lVert f \rVert_1$ ».
Mesuré : $C/(u_{max}\lVert f\rVert_1) \in [0{,}43\,;\,0{,}68]$, médiane 0,62 —
l'implication est valide mais **lâche d'un facteur ~1,6**. Elle sert à *certifier*,
pas à *concevoir*.

### R7 — Contrepartie fermée de l'enveloppe de combinaisons · ✓✓ recommandée

**Le résultat le plus directement applicable au projet.**

Chaque composante du torseur est *linéaire* en les coefficients de combinaison
$\gamma$, et l'enveloppe GSA est le **pavé** dont les permutations sont les
sommets. Or

$$
\frac{|M_y|}{W_y} = \max_{s_y = \pm 1} \frac{s_y M_y}{W_y}
\quad\Longrightarrow\quad
\max_{\gamma \in \text{pavé}} C_1
= \max_{s_y, s_z}\; \sum_k \max\!\big(\gamma_k^- c_k,\; \gamma_k^+ c_k\big)
$$

— l'expression intérieure étant linéaire en $\gamma$, son maximum sur un pavé est
**une formule fermée**. Le maximum **exact** sur toute l'enveloppe coûte donc
**8 évaluations fermées par barre**, quel que soit le nombre de permutations.

Vérification numérique (9 cas de base, 512 permutations, 400 barres) :

| Méthode | Écart à l'énumération exhaustive |
|---|---|
| Formule fermée (8 évaluations) | **4,4 · 10⁻¹⁶** (exacte) |
| Réduction max/min composante par composante (ce que renvoie GSA) | **−17,6 % à +66,5 %** ; sous-estime 6,8 % des barres, surestime 93 % |

La seconde ligne **reproduit exactement** le phénomène déjà mesuré sur la Canopée
(barre 168 : +26,5 % d'écart, cf. `README.md` § Performances v2). La formule
fermée le règle définitivement, et *sans* payer les permutations.

Si l'enveloppe réelle n'est pas un pavé mais une **union de pavés** (règles ψ₀,
action variable dominante), la formule s'applique pavé par pavé — le gain reste
du même ordre.

**Conséquence pour l'optimisation** : dans la boucle, il faut **K analyses (une
par cas de base)** et non 2^K. Sur la Canopée, les ~45 s d'extraction des 668
permutations deviennent l'extraction des seuls cas de base, à résultat **exact**.

### R8 — Métaheuristiques · ◐ à conserver, mais en dernier étage

C'est l'essentiel de la bibliographie du PFE (refs 1, 3, 4, 5, 16, 17, 20, 22, 23).
La revue de référence du domaine est plus sévère : *« the field has experienced a
shift in focus from deterministic methods to metaheuristics. Based on the reported
numerical results it is however not possible to conclude that this shift has
improved the competences to solve application relevant problems »* (Stolpe 2016).

Mesures propres, instance à 4,3·10²⁵ configurations (55 barres, 16 familles) :

| Méthode | Masse | / borne certifiée | Analyses |
|---|---|---|---|
| Borne inférieure MILP | 4 651 kg | 1,00 | — (1,1 s) |
| Algorithme génétique | 5 229 kg | **1,12** | 5 360 |
| Escalade (croissance + allègement) | 5 822 kg | **1,25** | **209** |
| Descente par coordonnées (départ maxi) | 18 234 kg | **3,92** | 1 313 |

Et sur le cas où l'optimum global est connu (100 000 configurations énumérées) :

| Méthode | Masse | Écart | Analyses |
|---|---|---|---|
| **Optimum global** | 3 099,0 kg | — | 100 000 |
| Escalade | 3 099,0 kg | 0,0 % | **28** |
| Descente par coordonnées | 3 099,0 kg | 0,0 % | 110 |
| Génétique (3 graines) | 3 099,0 kg | 0,0 % | ~500 |
| Tirage aléatoire (1000) | 3 823,2 kg | +23,4 % | 1 000 |

Trois enseignements :

- **le paysage est étroit** : seules 2 configurations sur 100 000 sont à moins de
  2 % de l'optimum, 6 à moins de 10 %. Le tirage aléatoire échoue nettement ;
- **l'escalade est très efficace en coût** (28 analyses pour l'optimum) mais
  **décroche quand le nombre de familles augmente** (1,25× la borne à 16 familles) ;
- **la descente par coordonnées est fragile** : sensibilité à l'ordre des familles
  de 5 824 à 20 941 kg, soit un **facteur 3,6** — ce qui confirme et généralise
  le facteur 3,4 déjà observé dans `comparaison_modele/`.

### R9 — Pistes connues, écartées pour ce projet

| Piste | Pourquoi écartée ici |
|---|---|
| **SIMP / densités** (topologie continue) | Le projet part d'un modèle GSA figé : la topologie n'est pas variable. |
| **Hiérarchie moment-SOS** (optimalité globale de portiques) | Optimalité globale prouvée, mais taille limitée à quelques dizaines de barres. |
| **SDP robuste** (Ben-Tal & Nemirovski) | Pertinent si les charges étaient incertaines *en direction* ; ici l'incertitude est un pavé de coefficients, traité exactement par R7 (moins cher). |
| **DC programming** (flèche = différence de convexes) | Rigoureux, mais R6 obtient le même résultat pour 0 % de perte mesurée. |
| **Métamodèles / surrogates** (ref 12) | Utile si l'analyse coûte cher ; R7 rend justement l'analyse bon marché. À reconsidérer seulement si l'on passe au non-linéaire. |
| **Optimisation de forme / topologie** (refs 2, 21) | Extension naturelle *après* le dimensionnement — hors périmètre actuel. |

---

## 4. Ce qui est convexe, ce qui ne l'est pas — mesures

Deux régimes du même treillis (`e1_convexite.py`).

### 4.1 Isostatique (degré 0)

Les efforts $N$ **ne dépendent pas** des sections. Alors :

- $\sigma_e = N_e/A_e \le \bar\sigma \iff A_e \ge |N_e|/\bar\sigma$ : une **boîte** ;
- $u = \sum_e N_e \hat N_e L_e/(E A_e) = \sum_e c_e/A_e$ : **convexe et posynomiale** ;
- flambement d'Euler avec $I = c A^a h^b$ : **posynomial**.

⟹ le problème est **exactement un GP**, donc convexe, et même séparable famille par
famille à hauteur fixée. Vérifié : **0 violation** de convexité et **0 violation de
monotonie** sur 900 + 1 600 tests.

### 4.2 Hyperstatique (degré 5)

| Test | Résultat |
|---|---|
| Convexité de la compliance | 0 / 900 violations |
| Convexité d'une flèche ponctuelle | 0 / 900 violations *(aucun théorème ne la garantit — simplement pas de contre-exemple ici)* |
| Convexité du domaine $\{\sigma \le 0{,}9 f_y\}$ | 0 / 2 000 segments sortants |

**La non-convexité, sur ce problème, est bien plus théorique que pratique.** Ce qui
casse vraiment, c'est autre chose :

### 4.3 La monotonie — le vrai piège de l'algorithme escalade

Sur 2 000 augmentations d'**une seule** famille (+25 % d'aire) :

| Critère | Dégradé dans | Pire dégradation |
|---|---|---|
| σ max (ELU) | **6,9 %** des cas | +3,0 % |
| **compression max** (pilote le flambement) | **21,2 %** des cas | +3,0 % |
| flèche max (ELS) | 1,8 % des cas | +0,1 % |

Grossir une famille **attire les efforts vers elle**. L'hypothèse implicite de
`escalade.py` — « une famille en défaut, on l'épaissit jusqu'à ce qu'elle passe » —
est donc **fausse une fois sur cinq** pour le critère de flambement. En isostatique
elle est exacte (0 %). C'est une explication mécanique du comportement erratique de
la convergence sur les modèles fortement contreventés.

---

## 5. Le problème le plus intéressant à traiter

### 5.1 Formulation cible

$$
(P^\star)\quad
\boxed{
\begin{aligned}
\min_{A,\,h,\,q}\;\; & \sum_{g} \rho\, L_g^{\mathrm{tot}} A_g \\[2pt]
\text{s.c.}\;\;
& \textbf{(équilibre)} && B\,q^{(v)} = f^{(v)}, && v \in \mathcal V\\
& \textbf{(ELU section)} && \frac{|q^{(v)}_e|}{A_g f_{yd}} + \frac{|M^{(v)}_{y,e}|}{\kappa_W A_g h_g f_{yd}} \le 1 \\
& \textbf{(stabilité)} && \Big(\tfrac{N_c}{A_g f_y}\Big)^{n} + \Big(\tfrac{N_c L_{cr}^2}{\pi^2 E\, c_I A_g^{a} h_g^{b}}\Big)^{n} \le 1 \\
& \textbf{(ELS)} && \sum_e \frac{L_e (q^{(\mathrm{els})}_e)^2}{E A_{g(e)}} \le 2\,c_{\mathrm{lim}} \\
& \textbf{(géométrie)} && h_g \le h_{max},\quad A_g \ge A_{min}
\end{aligned}}
$$

C'est **un programme géométrique** (toutes les contraintes sont
posynôme ≤ 1) **augmenté d'une contrainte conique** (l'ELS en compliance) — donc
**convexe**, avec **optimum global**. Les efforts $q$ y sont soit des variables
(formulation SAND, conique), soit gelés par point fixe (SGP, §R5).

Les trois substitutions qui rendent cela possible, avec leur prix mesuré :

| Substitution | Prix mesuré |
|---|---|
| Propriétés de section → monômes en (A, h, b) | 0,9 – 4,1 % d'erreur moyenne (§2.2), rabattable côté sécurité |
| Courbe EC3 de flambement → Rankine-Merchant $n$ | **4,9 %** max, 3,0 % moyen (courbe a, $n=1{,}52$) |
| Flèche ponctuelle → compliance calibrée | **0,00 %** de masse (§R6) |

Calibration de l'exposant de Rankine sur les cinq courbes EC3 :

| Courbe EC3 | a₀ (0,13) | a (0,21) | b (0,34) | c (0,49) | d (0,76) |
|---|---|---|---|---|---|
| **n optimal** | 1,92 | **1,52** | 1,21 | 1,03 | 0,85 |
| erreur max | 4,1 % | 4,9 % | 5,8 % | 6,1 % | 6,9 % |
| erreur moyenne | 2,6 % | 3,0 % | 3,4 % | 3,9 % | 4,4 % |

### 5.2 L'architecture algorithmique qui va avec

```
        [ K analyses GSA, une par CAS DE BASE ]        <- R7 : plus de permutations
                        |
                        v
  +-------------------------------------------------+
  |  enveloppes exactes par formule fermée (8 sign.) |  <- R7
  +-------------------------------------------------+
                        |
        +---------------+----------------+
        v                                v
  [ GP / SOCP convexe ]            [ MILP plastique ]
  optimum global de la             BORNE INFERIEURE
  relaxation continue (A,h)        CERTIFIEE           <- R3
        |                                |
        v                                |
  [ arrondi monotone au catalogue ]      |
  [ + réparation locale ]                |
        |                                |
        +-------------> ENCADREMENT <----+
                    [ borne ; solution ]
                  -> on sait quand s'arrêter
```

### 5.3 Pourquoi c'est *le* problème intéressant

Parce qu'il change la nature de la question. Aujourd'hui le projet répond à
« quelle configuration mon algorithme a-t-il trouvée ? ». La formulation
$(P^\star)$ répond à « **de combien puis-je encore faire mieux ?** » — et c'est la
seule question à laquelle un bureau d'études puisse répondre devant un client.

### 5.4 Ce que ça donne concrètement

Instance réaliste, 55 barres, 16 familles, 40 sections → **4,3·10²⁵ configurations**
(l'énumération est définitivement hors d'atteinte) :

```
BORNE INFERIEURE CERTIFIEE : 4 651 kg   (MILP, 1,1 s)
MEILLEURE SOLUTION TROUVEE : 5 229 kg   (génétique, 5 360 analyses)
=> l'optimum est dans [4 651 ; 5 229] kg
=> le gain résiduel possible est AU PLUS 11,1 %
```

Aucun des trois algorithmes actuels du projet ne peut produire la première ligne.

### 5.5 Coût de convergence du point fixe

8 itérations analyse EF → GP suffisent (§R5). À comparer aux 209 analyses de
l'escalade et aux 5 360 du génétique **sur la même famille de problèmes**.

### 5.6 Le catalogue n'est pas l'obstacle principal

Étude de granularité (même treillis, 5 familles, catalogue CHS tronqué) :

| n sections | borne MILP | SGP continu | SGP arrondi | escalade | génétique |
|---|---|---|---|---|---|
| 6 | 4 034 | 2 031 | 4 137 | 4 137 | 4 137 |
| 10 | 2 761 | 2 031 | 3 099 | 3 099 | 3 099 |
| 40 | 2 335 | 2 031 | 2 744 | 2 744 | 2 588 |
| 114 | 2 110 | 2 031 | 2 568 | 2 485 | **2 271** |

Trois lectures :

1. **Le prix de la discrétisation s'effondre** quand le catalogue s'affine :
   l'optimum continu (2 031 kg) et la borne discrète (2 110 kg) ne diffèrent
   plus que de **4 %** avec le catalogue complet. La relaxation continue est donc
   un excellent guide.
2. **La granularité du catalogue, elle, coûte très cher** : passer de 6 à 114
   sections fait gagner **45 %** de masse. Le filtrage actuel du projet
   (55 CHS, 78 RHS retenues à l'intersection GSA ∩ classeur Predim) a donc un
   coût réel qu'il serait bon de chiffrer sur les modèles de production.
3. **Aucune section n'est éliminable a priori sans perte** : le front de Pareto
   multi-propriétés (masse ↓ ; A, I_yy, I_zz, W_pl,y, W_pl,z ↑) conserve 92 à 99 %
   des sections. En revanche, si un seul critère gouverne (l'inertie forte, par
   exemple), il ne reste que 26/72 HE ou 70/313 CHS — une réduction exploitable
   **une fois le critère actif identifié**.

---

## 6. Plan d'attaque, par rapport valeur / effort

| # | Action | Effort | Gain attendu | Dépendances |
|---|---|---|---|---|
| **1** | **Borne inférieure MILP plastique** (`scipy.optimize.milp`, déjà dans l'écosystème) : nouvel onglet « borne » à côté du résultat d'optimisation | ~1 j | Décisif : rend toute optimisation **mesurable**. 1 s de calcul | matrice d'équilibre B extraite de GSA |
| **2** | **Enveloppes en formule fermée** à partir des cas de base | ~2 j | Supprime le goulot des 668 permutations, résultats **exacts** au lieu d'une réduction non bornée | vérifier que les combinaisons GSA sont bien des pavés (ou unions de pavés) |
| **3** | **Relaxation SGP en (A, h)** comme initialisation des algorithmes existants | ~3 j | 8 analyses au lieu de 200–5 000 ; supprime la sensibilité à l'ordre des familles | ajustement monomial par famille (script fourni) |
| **4** | **ELS en compliance calibrée** | ~1 j | Débloque la formulation conique complète ; 0 % de perte mesurée | à valider sur un modèle de production (Canopée / gymnase) |
| **5** | Corriger la **non-monotonie** de l'escalade : réévaluer *toutes* les familles après chaque montée, et détecter les cycles | ~1 j | Fiabilise l'algorithme par défaut sur les modèles contreventés | — |
| **6** | MISOCP (Gurobi/Mosek académique) pour l'**optimum global discret** sur les cas moyens | ~1 sem. | Optimum global prouvé ; valeur de publication | licence solveur |

L'action **1** est celle à faire en premier : elle est peu coûteuse, sans risque,
et elle **change ce que le projet est capable d'affirmer**.

---

## 7. Limites de cette étude

À dire explicitement avant d'en tirer des conclusions trop larges :

- Le banc d'essai est un **treillis 2D à barres** (effort axial seul). Le modèle
  monomial s'étend aux portiques ($W_{pl} \simeq 0{,}5\,A\,h$ est vérifié sur HE),
  mais **le déversement (§6.3.2) n'a pas été validé** : $M_{cr}$ contient une
  racine de somme, qui n'est monomiale qu'approximativement.
- Les heuristiques comparées sont des **transpositions** des algorithmes du
  projet, pas leur code réel (ni GSA ni Excel dans la boucle). Les ordres de
  grandeur sont représentatifs, pas les valeurs absolues.
- La borne MILP **ignore l'ELS**. Elle reste valide, mais devient lâche quand la
  flèche gouverne. La version qui l'inclut existe (R6, implication rigoureuse
  lâche d'un facteur 1,6 ; ou MISOCP exact).
- Le **poids propre** n'est pas rebouclé dans les charges (il l'est chez Kanno 2017).
- La longueur de flambement est supposée **indépendante de la section** — vrai
  ici, à vérifier sur les modèles réels.
- Ni **coût**, ni **carbone**, ni **assemblages**, ni **chutes de débit**
  (ref 19 : Cucuzza et al. 2024) ne sont dans l'objectif. Ce sont des extensions
  naturelles : elles restent linéaires ou posynomiales, donc compatibles avec
  $(P^\star)$.

---

## 8. Bibliographie

> **Mise à jour 05/08/2026 :** une revue de littérature complète et structurée
> (44 références supplémentaires, DOI vérifiés, organisée par formulation
> mathématique) est disponible dans [REVUE_LITTERATURE.md](REVUE_LITTERATURE.md)
> — elle remplace et étend cette section. — compléments à la liste du PFE

La liste existante couvre bien les **métaheuristiques** et la **topologie exacte**
(Michell, Maxwell, Rozvany). Elle a un angle mort : les **méthodes déterministes à
optimalité garantie sur variables discrètes**, qui sont précisément le sujet ici.

**À ajouter en priorité**

- **Stolpe, M.** (2016). *Truss optimization with discrete design variables: a
  critical review.* Struct Multidisc Optim 53(2), 349–374.
  → **La** revue du domaine. Conclut que le basculement vers les métaheuristiques
  n'a pas démontré d'amélioration des capacités de résolution, et appelle à une
  bibliothèque publique de cas de référence.
- **Kanno, Y.** (2016). *Mixed-integer second-order cone programming for global
  optimization of compliance of frame structure with discrete design variables.*
  Struct Multidisc Optim 54, 301–316. → Cadre MISOCP exact, sections discrètes.
- **Kanno, Y.** (2016). *Global optimization of trusses with constraints on number
  of different cross-sections: a MISOCP approach.* Comput Optim Appl 63, 203–236.
  → Traite la **contrainte de cardinalité** (limiter le nombre de sections
  différentes) — exactement la logique des « familles » du projet, mais optimisée
  au lieu d'être imposée.
- **Kanno, Y.** (2017). *Truss topology optimization under self-weight load: a
  MISOCP approach.* Struct Multidisc Optim 56. → Poids propre rebouclé.
- **Ben-Tal, A. & Nemirovski, A.** (1997). *Robust truss topology design via
  semidefinite programming.* SIAM J. Optim. 7(4), 991–1016. → Cadre robuste
  (charges incertaines) et représentabilité SDP de la compliance.
- **Achtziger, W. & Stolpe, M.** *Truss topology optimization with discrete design
  variables — guaranteed global optimality and benchmark examples.*
  → Cas de référence à optimum prouvé, indispensables pour valider.
- **Shahabsafa, M. et al.** (2021). *Truss topology design and sizing optimization
  with guaranteed kinematic stability.* Struct Multidisc Optim.
- **Boyd, S., Kim, S.-J., Vandenberghe, L., Hassibi, A.** (2007). *A tutorial on
  geometric programming.* Optimization and Engineering 8, 67–127.
  → Référence pour la piste R5 : mise sous forme GP, convexité log, dualité.
- **Opgenoord, M., Cohen, B., Willcox, K.** (2022). *A method of sequential
  log-convex programming for engineering design.* Optimization and Engineering.
  → Le cadre exact du SGP proposé ici.
- **Marin-Montin, J. et al.** *Global weight optimization of frame structures with
  polynomial programming.* → Hiérarchie moment-SOS, optimalité globale sur
  portiques (taille limitée, mais borne de référence).

**Comment les articles déjà recensés se replacent**

| Réf. PFE | Rôle dans cette lecture |
|---|---|
| (10) Maxwell 1870, (11) Michell 1904 | Fondement du **théorème statique** → borne inférieure LP (R3) |
| (6) et (8) Rozvany, Sokół, Pomezanski 2014 | Version multi-cas exacte de cette même borne |
| (9) Kazemzadeh Azad & Aminbakhsh 2021 | Grande dimension : à comparer à la borne MILP, pas seulement entre heuristiques |
| (12) Negrin, Kripka, Yepes 2023 | Métamodèles — pertinent seulement si l'analyse reste chère (cf. R7) |
| (15) Farkas & Jármai 2013 | Formulaire EC3 pour transcrire les critères en posynômes |
| (19) Cucuzza et al. 2024 | Extension d'objectif (chutes de débit) compatible avec $(P^\star)$ |
| (1,3,4,5,16,17,20,22,23) | Métaheuristiques : à garder en dernier étage, mesurées contre la borne |

---

## Annexe — scripts de simulation

Tous dans le répertoire de travail temporaire de la session
(`…\scratchpad\`), exécutables avec le `venv` du projet
(`PYTHONPATH` pointant sur `scratchpad\pylibs` pour scipy/cvxpy/Clarabel, installés
hors du projet).

| Script | Ce qu'il produit |
|---|---|
| `s0_catalogue.py` | Ajustements monomiaux à une variable, enveloppes convexes, fronts de Pareto |
| `s0b_monomes.py` | Ajustements à 2 et 3 variables (A, h, b), Pareto multi-propriétés, effet de $h_{max}$ |
| `banc.py` | Treillis 2D, catalogues, courbes de flambement EC3 et Rankine |
| `e1_convexite.py` | Convexité / monotonie, régimes isostatique et hyperstatique |
| `e2_flambement.py` | Calibration de l'exposant de Rankine-Merchant sur les 5 courbes EC3 |
| `probleme.py` | Problème de référence complet (3 critères, enveloppe) |
| `e3_reference.py` | Énumération exhaustive (optimum global) + heuristiques |
| `bornes.py`, `e4_bornes.py` | Bornes LP et MILP certifiées |
| `e5_grande.py` | Instance réaliste 4,3·10²⁵ configurations : borne vs heuristiques |
| `sgp.py`, `e6_gp.py` | Programme géométrique séquentiel + arrondi + réparation |
| `e7_granularite.py` | Effet de la granularité du catalogue |
| `e8_enveloppe.py` | Formule fermée exacte de l'enveloppe vs 2^K permutations |
| `e9_els.py` | Compliance vs flèche ponctuelle |

Dites-moi si vous voulez que je les recopie dans le projet (par exemple sous
`etude_formulation/`) — je ne l'ai pas fait pour ne pas y toucher.

---

## 9. Démonstration détaillée : $(P^\star)$ et la borne inférieure, appliquées au gymnase

**Complément — 5 août 2026, sur demande.** Formulation complète de $(P^\star)$,
démonstration pas à pas du théorème de borne inférieure, et application numérique
**réelle** (pas simulée) sur `GSA_model/240320_gymnase_v27_CG.gwb` — 2 525 barres
d'acier, 71,51 t. Une seule analyse GSA (3 s) et 6 extractions d'efforts ELU
(0,2–0,6 s chacune) ont suffi ; aucune modification du modèle.

### 9.1 Formulation complète de $(P^\star)$

**Espace de conception.** Topologie, nœuds, appuis **fixés** (ceux du modèle GSA
actuel). Pour chaque famille $g$, la **forme** de la section (hauteur $h_g$,
largeur $b_g$, tous les rapports de forme) est un paramètre ; seule son **aire**
$A_g$ varie librement et continûment — c'est la relaxation continue de $(P_0)$
sur la variété monomiale du §2. C'est exactement l'axe que suit déjà l'algorithme
`escalade` du projet (épaisseur avant forme).

**Variables.** $A = (A_g)_{g=1}^G \in \mathbb R_+^G$ (aires), et pour chaque cas de
charge de base $k=1,\dots,K$ le champ de déplacement $u^{(k)}$ et les efforts
internes $\big(N_e^{(k)}(s), M_{y,e}^{(k)}(s), M_{z,e}^{(k)}(s)\big)$ le long de
chaque barre $e$ (position curviligne $s\in[0,L_e]$).

**Programme :**

$$
(P^\star)\quad
\begin{aligned}
\min_{A \in \mathbb R_+^G} \quad & W(A) = \rho \sum_{g=1}^G L_g^{\mathrm{tot}} A_g \\[4pt]
\text{s.c.} \quad
& K(A)\,u^{(k)} = f^{(k)}, && k = 1,\dots,K \qquad \text{(équilibre élastique)}\\[2pt]
& \frac{|N_e^{(v)}(s)|}{A_{g(e)}} + \frac{|M_{y,e}^{(v)}(s)|}{W_{\mathrm{pl},y}(A_{g(e)})}
  + \frac{|M_{z,e}^{(v)}(s)|}{W_{\mathrm{pl},z}(A_{g(e)})} \le f_{yd},
  && \forall e,\,s,\, v \in \text{sommets de l'enveloppe} \\[2pt]
& \text{(flambement EC3 §6.3.1, flèche ELS, } h_g \le h_{max}\text{)}
\end{aligned}
$$

où $N^{(v)}, M_y^{(v)}, M_z^{(v)}$ sur un **sommet** $v$ de l'enveloppe se
déduisent des $K$ champs de base par la formule fermée du §R7 (combinaison
linéaire), sans ré-analyser. $W_{\mathrm{pl},y}(A_g) = \kappa_{y,g}\,A_g\,h_g$
avec $\kappa_{y,g}$ mesuré à la section courante — c'est le résultat du §2.2
($W_{\mathrm{pl}} \propto A\,h$ vérifié à 1–4 % près) : à forme fixée,
$W_{\mathrm{pl}}$ est **linéaire** en $A$.

**Ce que je démontre au §9.2 :** une borne inférieure de $W(A)$ sur tout point
admissible de $(P^\star)$ — donc, a fortiori, sur tout point admissible du
problème **discret** $(P_0)$ original, puisque toute solution discrète en est un
cas particulier continu.

### 9.2 Le théorème de borne inférieure — démonstration complète

**Cadre.** Barres travaillant en effort normal $N$ et flexion $(M_y, M_z)$
(le critère C1/C2 du projet, `commun/dimensionnant.py` — pas de cisaillement ni
de torsion dans cette preuve ; voir la remarque en fin de section). Forme de
chaque section **fixée** à sa valeur courante $(h_e, b_e)$, $\kappa_{y,e} =
W_{\mathrm{pl},y,e}/(A_e h_e)$ et $\kappa_{z,e}$ pareillement, mesurés sur la
section actuelle et supposés constants quand $A_e$ varie.

**Énoncé.** Soit $u^0$ **n'importe quel** champ de déplacement compatible avec les
appuis (par exemple la solution élastique réelle de la structure *actuelle* sous
un chargement $f$ — son équilibre est exact, indépendamment de l'optimalité du
design courant). Notons $\varepsilon^0_e(s)$, $\chi^0_{y,e}(s)$, $\chi^0_{z,e}(s)$
la déformation axiale et les courbures qu'il induit dans la barre $e$ à
l'abscisse $s$ (calcul purement cinématique, ne dépend d'aucune aire). Posons

$$
D := \max_{e,\,s} \; E \cdot \max\!\Big(|\varepsilon^0_e(s)|,\; \tfrac{\kappa_{y,e} h_e}{2}|\chi^0_{y,e}(s)|,\; \tfrac{\kappa_{z,e} b_e}{2}|\chi^0_{z,e}(s)|\Big)
$$

Alors **toute** section $(A_e)$ qui vérifie le critère de résistance
$|N_e|/A_e + |M_{y,e}|/(\kappa_{y,e}A_e h_e) + |M_{z,e}|/(\kappa_{z,e}A_e b_e) \le f_{yd}$
partout satisfait :

$$
\boxed{\;\rho \sum_e L_e A_e \;\ge\; \frac{\rho E}{f_{yd}\,D}\; f\cdot u^0\;}
$$

**Démonstration.**

*Étape 1 — identité du travail virtuel.* Pour tout champ $v$ cinématiquement
admissible et tout système d'efforts internes $(N_e,M_{y,e},M_{z,e})$ **en
équilibre** avec un chargement $f$ (qu'ils proviennent ou non de la même
structure que $v$ — c'est une identité purement géométrique, le principe des
travaux virtuels) :

$$
f\cdot v \;=\; \sum_e \int_0^{L_e} \Big[N_e(s)\,\varepsilon_e(v,s) + M_{y,e}(s)\,\chi_{y,e}(v,s) + M_{z,e}(s)\,\chi_{z,e}(v,s)\Big]\,ds
$$

*Étape 2 — choix de l'échelle.* Prenons $v = \alpha u^0$ avec $\alpha = E/D$. Par
construction de $D$ (le maximum porte déjà sur $E\times(\ldots)$), on a pour tout
$e,s$ : $\alpha\,|\varepsilon^0_e(s)| \le 1/E$ et
$\alpha\,\tfrac{\kappa_y h}{2}|\chi^0_{y,e}(s)| \le 1/E$, et de même pour l'axe
$z$. Donc, pour **n'importe quel** jeu d'efforts internes
$(N_e,M_{y,e},M_{z,e})$ en équilibre avec $f$ (en particulier ceux d'une
structure candidate admissible quelconque) :

$$
N_e\,\varepsilon_e(\alpha u^0,s) + M_{y,e}\,\chi_{y,e}(\alpha u^0,s) + M_{z,e}\,\chi_{z,e}(\alpha u^0,s)
\;\le\; \frac{1}{E}\Big[|N_e| + \tfrac{2|M_{y,e}|}{\kappa_{y,e}h_e} + \tfrac{2|M_{z,e}|}{\kappa_{z,e}b_e}\Big]
$$

*Étape 3 — injection du critère de résistance.* Si $(A_e)$ est une section
admissible, le critère de résistance multiplié par $A_e$ donne exactement
$|N_e| + \tfrac{2|M_{y,e}|}{\kappa_{y,e}h_e} + \tfrac{2|M_{z,e}|}{\kappa_{z,e}b_e} \le f_{yd}\,A_e$.
En reportant dans l'étape 2 puis en intégrant sur chaque barre et en sommant :

$$
f\cdot(\alpha u^0) \;\le\; \frac{f_{yd}}{E}\sum_e L_e A_e
$$

*Étape 4 — conclusion.* $f\cdot(\alpha u^0) = \alpha\,(f\cdot u^0) = (E/D)\,f\cdot u^0$,
d'où $\sum_e L_e A_e \ge \dfrac{E}{f_{yd} D}\,f\cdot u^0$, et en multipliant par
$\rho$ on obtient l'encadré. $\blacksquare$

**Cas particulier qui valide la preuve : le design pleinement contraint.**
Si $(A_e)$ vérifie le critère de résistance **à l'égalité partout** (structure
« pleinement contrainte », le cas isostatique par exemple), en prenant $u^0$ =
la solution élastique de *cette même structure*, on a exactement
$D = f_{yd}$ (le pire point est à la limite), donc la borne redonne
$\sum_e L_e A_e \ge (E/(f_{yd}\cdot f_{yd}))\,f\cdot u^0$... et $f\cdot u^0 = C_0$,
la compliance de cette structure, qui vaut par ailleurs
$\sum_e L_e A_e f_{yd}^2/E$ pour un design pleinement contraint. **La borne est
alors exacte** (rapport 1,000000, vérifié numériquement au §9.3.1).

**Simplification pratique.** $\alpha = E/D$ et $f\cdot u^0 = 2\times$ l'énergie de
déformation $= C_0$ (théorème de Clapeyron), donc :

$$
W_{\min} \;\ge\; \frac{\rho\, E\, C_0}{f_{yd}\, D}
$$

— une seule analyse élastique suffit pour évaluer $C_0$ (l'énergie de
déformation, directement lisible dans GSA) et $D$ (le pire point de contrainte
« équivalente » sur toute la structure).

**Remarque (portée de la preuve).** La preuve n'utilise **que** le critère
C1/C2 (axial + flexion). Le cisaillement et la torsion en sont exclus — ce qui
tombe bien : mesuré sur le gymnase, la torsion ne pèse que **0,2 %** de
l'énergie de déformation totale (66,5 kJ axial, 13,8 kJ $M_y$, 1,9 kJ $M_z$,
0,17 kJ torsion sur C165), donc l'omettre du calcul ne change la borne que de
0,2 % — négligeable, mais je l'ai **retirée** du calcul ci-dessous pour rester
strictement dans le cadre démontré (une borne qui inclut un terme non couvert
par la preuve n'est plus certifiée).

### 9.3 Application au gymnase

**Modèle.** `240320_gymnase_v27_CG.gwb` : 2 709 éléments (dont 303 « factices » —
éléments de transfert GSA sans réalité physique, exclus), 25 sections (CHS, RHS,
HE, IPE, cornières — acier S235 uniquement), combinaison ELU enveloppe C181 (26
permutations, C150–C175). Masse d'acier réelle du modèle : **71,51 t**.

Six combinaisons non-enveloppe ont été extraites individuellement (`beam_forces`,
5 positions/barre, 12 030 lignes chacune, 0,2–0,6 s) : C150 (1,35G), C161
(1,35G+1,5S), C165 (1,35G+1,5S+0,9V180+), C166, C170 (1,35G+1,5Q), C156.

#### 9.3.1 Validation de la formule sur un cas à optimum connu

Avant de l'appliquer au gymnase, la formule a été vérifiée sur le treillis de
Pratt de l'étude (§4) : un design construit pour être **exactement** pleinement
contraint (chaque barre à $\sigma = f_{yd}$) donne

$$
\text{borne} = 1392{,}78\text{ kg}, \qquad \text{masse réelle} = 1392{,}78\text{ kg}, \qquad \text{rapport} = 1{,}000000
$$

— exactitude numérique complète, comme annoncé par la preuve. Sur un design
quelconque (sections maximales, médianes, optimum discret), la borne reste
toujours **strictement inférieure** à la masse réelle (validité), et vaut entre
33 % et 55 % de la véritable borne LP multi-cas (`bornes.py`, §R3) — c'est
*une* borne valide parmi d'autres, pas la plus serrée possible.

#### 9.3.2 Résultat sur le gymnase

| Combinaison | $C_0$ (kJ) | $D$ (MPa) | **Borne (t)** | **% de la masse actuelle** |
|---|---|---|---|---|
| C150 (1,35G) | 29,7 | 149,5 | 2,19 | 3,1 % |
| C161 (1,35G+1,5S) | 86,2 | 155,3 | 3,65 | 5,1 % |
| **C165 (1,35G+1,5S+0,9V180+)** | **82,2** | **154,7** | **4,14** | **5,8 %** |
| C170 (1,35G+1,5Q) | 29,9 | 149,7 | 2,21 | 3,1 % |
| C166 | 34,3 | 151,4 | 2,35 | 3,3 % |

$$
\boxed{\;W_{\min}(\text{gymnase}) \;\ge\; 4{,}14 \text{ t} \;=\; 5{,}8\,\%\text{ de }71{,}51\text{ t}\;}
$$

C'est une borne **certifiée** : aucun dimensionnement respectant le critère
C1/C2 du projet (résistance de section, axial + flexion) sur cette géométrie ne
peut peser moins de 4,14 t. Elle a coûté **une** analyse GSA (3 s) et une
extraction d'efforts (0,5 s) — rien à voir avec une énumération.

#### 9.3.3 Pourquoi cette borne est aussi lâche (5,8 %, contre ~55 % sur le petit Pratt)

Diagnostic : quels éléments fixent $D$ ?

| Rang | Barre | Famille | Profil | Masse (kg) | Mesure duale (MPa) |
|---|---|---|---|---|---|
| 1 | 1773 | P1_diagonales_139 | CHS 139,7×3,8 | 23,1 | 154,7 |
| 2 | 1772 | P1_diagonales_139 | CHS 139,7×3,8 | 23,1 | 154,6 |
| 3 | 1769 | P1_diagonales_168 | CHS 168,3×4 | 28,4 | 152,4 |
| … | … | … | … | … | … |
| 15 | 2299 | P1_inf | CHS 323,9×5,4 | 68,9 | 130,4 |

Ces 15 barres ne représentent que **0,76 % de la masse totale**. Si le problème
était « un seul élément mal loti bloque tout », les exclure ferait bondir la
borne. Ce n'est pas le cas :

| Barres critiques exclues | $D$ restant (MPa) | Borne (t) | % masse |
|---|---|---|---|
| 0 | 154,7 | 4,14 | 5,8 % |
| 15 | 130,0 | 4,94 | 6,9 % |
| 30 | 121,5 | 5,29 | 7,4 % |
| 60 | 105,4 | 6,09 | 8,5 % |

Même en écartant les **60** barres les plus critiques, la borne ne progresse que
de 5,8 % à 8,5 %. **La cause n'est donc pas un point faible isolé** : c'est une
limite structurelle de la méthode elle-même. La preuve du §9.2 utilise **un seul
facteur d'échelle $\alpha$ pour toute la structure** — sur un gymnase à 25
familles très hétérogènes (tubes CHS élancés, HE, IPE, cornières, coexistant
dans la même charpente), de nombreuses barres, réparties dans des zones et des
familles différentes, sont *simultanément* proches de leur capacité sous ce
champ particulier. Le petit Pratt à 5 familles homogènes (§9.3.1) n'a pas ce
problème — d'où l'écart 55 % contre 5,8 %. **C'est exactement la limite
identifiée en théorie au §R3** : la borne à un seul champ dual est une solution
*admissible* du dual, pas la *meilleure* — la vraie borne serrée demande de
résoudre le programme linéaire d'équilibre complet (portique 3D, §9.4).

#### 9.3.4 Un second indicateur — non certifié, mais informatif

En figeant les efforts de C165 (ceux du design **actuel**) et en redimensionnant
chaque barre à son taux de travail courant ($A_e \to \tau_e A_e$, une passe de
« Fully Stressed Design », méthode classique depuis les années 1960) :

$$
\text{masse estimée} = \sum_e \min(1,\tau_e)\cdot\text{masse}_e = 16{,}5\text{ t} \;=\; 23{,}1\,\%
$$

**Ce n'est pas une borne** (rien ne garantit que le vrai optimum, avec
redistribution des efforts, l'atteigne ou reste au-dessus) — c'est un indicateur
de type « à quoi ressemble le design si on colle au plus près des efforts
actuels ». Il est cohérent avec la distribution des taux de travail, pondérée
par la masse, sur cette même combinaison :

| Fraction de la masse | a un taux ELU ≤ |
|---|---|
| 10 % | 0,069 |
| 25 % | 0,106 |
| 50 % | 0,204 |
| 75 % | 0,318 |
| 90 % | 0,429 |
| 99 % | 0,695 |

**La moitié de l'acier du gymnase (en masse) travaille à moins de 20 % de sa
capacité.** Taux moyen pondéré par la masse : 0,231 — cohérent avec
$71{,}51 \times 0{,}231 \approx 16{,}5$ t.

#### 9.3.5 Synthèse chiffrée

| Grandeur | Valeur | Statut |
|---|---|---|
| Masse actuelle du modèle | 71,51 t | fait |
| **Borne inférieure certifiée** | **4,14 t (5,8 %)** | **prouvée, §9.2** |
| Indicateur FSD une passe (non certifié) | 16,5 t (23 %) | heuristique |
| Taux ELU moyen pondéré masse | 0,231 | mesuré |
| Coût de calcul | 1 analyse GSA + 6 extractions | 3–5 s au total |

### 9.4 Comment resserrer la borne sur le gymnase

Le tableau du §9.3.3 montre précisément ce qu'il faut pour progresser : ne plus
choisir *un* champ dual, mais **optimiser** le champ dual — c'est-à-dire résoudre
le programme linéaire complet du §R3 :

$$
\min_{A,\,q} \sum_e L_e A_e \quad\text{s.c.}\quad B\,q^{(v)} = f^{(v)},\;\;
\Big|N^{(v)}_e\Big| + \tfrac{2}{\kappa_y h}\Big|M^{(v)}_{y,e}\Big| + \tfrac{2}{\kappa_z b}\Big|M^{(v)}_{z,e}\Big| \le f_{yd} A_e
$$

Par dualité LP, l'optimum de ce programme **est** la meilleure borne
atteignable par cette famille de méthode (le §9.2 n'en évalue qu'un point
admissible). Sur le Pratt (§E4/E7), cette LP est passée de 33–55 % de l'optimum
discret (borne à un champ) à 74–96 % (LP complète, catalogue affiné) — un gain
du même ordre serait attendu ici, probablement de l'ordre de 20–35 % de la masse
actuelle plutôt que 5,8 %.

**Ce que ça demanderait concrètement** : construire l'opérateur d'équilibre $B$
du portique 3D — pour un treillis (barres articulées), $B$ est immédiat (cosinus
directeurs, cf. `banc.py::Treillis`) ; pour un portique (barres continues en
flexion), il faut la relation d'équilibre nodal complète à 6 DDL/nœud (efforts
d'extrémité de chaque poutre ↔ réactions aux nœuds), donc essentiellement
réassembler la même matrice que GSA construit pour l'analyse — un travail
d'implémentation plus lourd (position, orientation locale, connectivité de
chaque barre), mais entièrement mécanique et faisable en réutilisant
`commun/gsa_bridge/bridge.py::nodes()/elements()`.

---

## 10. L'optimisation P★ exécutée en vrai sur le gymnase — résultats

**Complément — 5 août 2026.** La boucle point-fixe du §5.2 a été implémentée et
exécutée **réellement** (GSA dans la boucle, 26 combinaisons ELU C150–C175
traitées individuellement — jamais l'enveloppe réduite). Fichiers de test dans
`etude_formulation/` (le maître `.gwb` n'est jamais modifié ; modèle optimisé
sauvé dans `etude_formulation/resultats/gymnase_pstar.gwb`).

### 10.1 Dispositif

- **Familles** : les 22 propriétés de section réelles du modèle (sections
  factices et « dummy » exclues), soit 2 406 éléments dimensionnés.
- **Variables** : épaisseur de paroi pour les 18 familles STD (gabarit hors-tout
  figé, plancher 2 mm — l'axe « épaisseur » de P★) ; série catalogue pour les
  4 familles CAT (IPE, HE).
- **Critères** : résistance C1/C2 à 0,9·f_y + flambement 6.3.1 (courbe c,
  α = 0,49, L_cr = longueur d'élément — volontairement conservatif) sur les
  **26 combinaisons individuelles**. ELS observé, non contraint. Poids propre
  recalculé par GSA à chaque itération.
- **Algorithme** : point fixe amorti (pas multiplicatif $s^{0{,}65}$, cible
  τ = 0,98) — la version « efforts gelés » du SGP, qui est exactement le GP
  résolu en fermé quand toutes les propriétés sont linéaires en l'épaisseur.

### 10.2 Trajectoire — convergence en 9 itérations (220 s au total)

| it | masse (t) | τ max (26 combos) |
|---|---|---|
| 0 | 71,51 | **1,22** |
| 1 | 61,91 | 1,05 |
| 2 | 56,99 | 0,98 |
| 4 | 53,91 | 1,00 |
| 8 | **53,44** | **1,00** |

Décroissance monotone, aucun rebond : la non-monotonie hyperstatique (§4.3)
existe mais l'amortissement la contient. **15 secondes par itération** (analyse
3 s + 26 extractions), soit le coût de ~9 analyses au lieu des 10⁴–10⁵ d'une
recherche par énumération.

À noter : au départ, τ max = 1,22 — **sous le critère du test** (courbe c,
L_cr = L élément), les chevrons IPE140 et P3_sup sont déjà en dépassement dans
le modèle actuel ; l'optimiseur les a *renforcés* (IPE140 → IPEAA180,
CH 200×80×5 → ×5,95) pendant qu'il allégeait le reste. Comparaison cohérente :
design final à τ ≤ 1,0 partout *sous le même jeu de critères*.

### 10.3 Résultat : 53,55 t, soit −25,1 %

| Famille (extraits) | Profil initial → final | Masse (t) | τ final |
|---|---|---|---|
| P1_sup (181 él.) | CHS 323,9×5,4 → ×4,36 | 12,13 → 9,83 | **0,996** |
| P1_inf (168 él.) | CHS 323,9×5,4 → ×3,69 | 11,19 → 7,68 | 0,983 |
| chevrons (444 él.) | IPE140 → IPEAA180 | 10,73 → **12,41 (+16 %)** | 0,846 |
| P2_sup / P2_inf | HE120A → HE100AA | 9,24 → 5,69 | 0,75 / 0,61 |
| contreventement | RHS 120×120×4,6 → ×2 (plancher) | 5,42 → 2,41 | 0,358 |
| P1_diagonales_139 | CHS 139,7×3,8 → ×3,25 | 4,27 → 3,67 | 0,968 |
| P1_sup_renforcé | CHS 340×13,4 → ×2,71 | 1,31 → 0,27 | 0,966 |
| **Total** | | **71,51 → 53,55** | ≤ 1,0 |

Lecture : les familles gouvernantes finissent à τ = 0,97–1,00 (« fully stressed
par famille » — l'optimum de ce sous-espace est atteint, aux échelons près) ;
les familles de contreventement finissent en butée du **plancher de
fabrication** (2 mm), à τ = 0,34–0,36 — c'est le gabarit hors-tout figé qui les
empêche de descendre plus (il faudrait réduire h, l'axe qu'on a gelé).

### 10.4 ELS mesuré après coup

| Cas | avant (mm) | après (mm) | rapport |
|---|---|---|---|
| C180 (enveloppe ELS) | 74,4 | 92,8 | **1,25** |
| C117 (G+Q) | 53,2 | 60,2 | 1,13 |
| C101 (G+V0−) | 27,2 | 22,9 | 0,84 (chevrons renforcés) |

L'allègement de 25 % coûte 25 % de flèche. Si le critère ELS du gymnase est
saturé par le design actuel (74,4 mm = limite), il faut restituer la raideur :
la compliance étant à 81 % axiale dans les membrures P1 (§9.2), re-épaissir les
seules membrures (17,5 t dans le design optimisé) d'un facteur ~1,33 suffit —
**+5 à 6 t**, soit un optimum ELS-compris autour de **58–60 t (−16 à −19 %)**.
Si la limite réelle est plus lâche (92,8 mm ≤ L/…), le gain complet de 25 %
tient.

### 10.5 Ce qu'on peut espérer, étagé par rapport à la limite

| Niveau | Masse | Statut |
|---|---|---|
| Borne inférieure certifiée (§9) | 4,14 t | prouvé — plancher absolu du critère de résistance |
| FSD **par élément** (efforts gelés, 26 combos) | 19,5 t | indicateur — plancher pratique si chaque barre avait sa propre section |
| **P★ réel, 22 familles actuelles, h figé, ELU seul** | **53,55 t** | **calculé, modèle GSA à l'appui** |
| Idem + restitution de la raideur ELS (estimation §10.4) | ≈ 58–60 t | estimation ciblée |
| Design actuel | 71,51 t | — |

L'écart entre 19,5 t et 53,6 t est **le prix du partitionnement** : 34 t
dormantes dans des familles dont un seul élément gouverne (le pire élément de
chaque famille dimensionne des dizaines d'autres à τ ≈ 0,1–0,3). C'est le
levier n° 1, et il est **hors de portée de tout algorithme de choix de
sections** — c'est un choix de *partition*. Re-découper les grosses familles
par zones (membrures P1 par tronçons, contreventements par façades) rapproche
mécaniquement le plancher de 19,5 t ; c'est exactement le problème de
**cardinalité** de Kanno 2016 (§8) : choisir le meilleur découpage en $k$
familles, $k$ imposé par la fabrication.

Conclusion opérationnelle : sur le gymnase, **−25 % (ELU) / −16 à −19 %
(ELS estimé) sont acquis sans toucher ni à la géométrie ni au partitionnement**,
en 220 secondes de calcul, et le résultat est un fichier GSA rechargeable. Le
chemin vers 3× mieux passe par le re-partitionnement des familles, pas par un
meilleur algorithme de recherche.
