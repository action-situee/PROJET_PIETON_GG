# Registre d'hypothèses — indice de cyclabilité (Grand Genève)

*Version du 07.12.2026. Il décrit l'état du code dans `projet_pieton_gg` et de l'Excel `attributs_info_bike_WIP.xlsx` (variante GG). Les statistiques de distribution viennent du dernier `3_1` (`step-3/attributes_statistics.csv`, run du 26.11) : elles sont antérieures au passage d'`infra_cyclable` en `edge_join` et à la demi-largeur de 20 m pour `charge`.*

Pour chaque attribut de l'indice, ce registre précise :
- d'où vient la donnée ;
- comment elle est rattachée au réseau ;
- avec quels seuils et paramètres ;
- comment elle est normalisée ;
- ce qui arrive quand elle manque ;
- dans quel sens elle joue sur l'indice ;
- quelles sont ses limites.

Il complète la table attributaire (l'Excel), qui reste la référence des **paramètres**. Ce registre en donne la **justification** et les **hypothèses**. Les notes détaillées existantes sont citées quand elles existent :
- `attribut_infra_cyclable.md` ;
- `attribut_coupure.md` ;
- `attribut_vitesse_motorisee.md` ;
- `methode_indice_hierarchise.md` ;
- `attribute_method_WIP.md` (couches OSM).

---

## 1. Règles communes à tous les attributs

### 1.1 Chaîne de traitement
| Étape | Notebook | Ce qui est fait |
|---|---|---|
| Réseau | `0_1`, `1_0` | Graphe vélo OSM (orienté : une voie à double sens = deux arêtes), segmenté en tronçons de 50 m au plus (`step1_all_segments`) |
| Préparation | `2_1` (bike) | Lecture de la source, filtre (`filtered = 1`), calcul éventuel d'un score par entité |
| Spatialisation | `2_2` | Rattachement au segment selon `how_GG` et `buffer_size_GG` (voir 1.2) |
| Indice | `3_1` | Valeurs manquantes → clip → min-max → inversion si défavorable → somme pondérée → min-max de l'indice |
| Agrégation | `3_2` | Moyenne pondérée par la longueur, tronçons découpés aux limites (carreaux de 200 m, GIREC, communes) |

### 1.2 Méthodes de spatialisation (`how_GG`)
| Méthode | Principe |
|---|---|
| `count` | Nombre d'entités dans un buffer rond autour du segment |
| `sum` | Somme de `value_column` des entités dans le buffer |
| `max` | Valeur maximale de `value_column` dans le buffer |
| `presence` | 1 si au moins une entité touche le buffer, sinon 0 |
| `area_ratio` | Part de la surface du buffer couverte par des polygones (de 0 à 1) |
| `length_ratio` | Part de la longueur des lignes du buffer qui portent l'entité |
| `raster` | Moyenne des points-pixels situés dans le buffer |
| `rectangle_weighted_mean` | Rectangle à extrémités plates (demi-largeur = buffer), moyenne des lignes pondérée par leur longueur dans le rectangle ; les lignes à plus de 45° du segment sont écartées. **Garde les NaN** jusqu'en `3_1` |
| `edge_join` | Valeur de l'arête propre du segment (jointure sur `u`, `v`, `key`), sans buffer |
| `derived` | Calculé en `2_2` à partir d'autres colonnes (`derived_attributes.py`) |

### 1.3 Normalisation (`3_1`)
1. **Valeurs manquantes.** Avec `zero_if_missing`, un NaN devient 0. Avec `keep_nan`, le NaN est gardé et la politique `NAN_POLICY = "ignore"` s'applique : l'attribut est retiré de la somme pondérée de ce segment, et les poids restants sont ramenés à la somme complète.
2. **Clip.** Écrêtage par le haut à `clip_GG`, s'il est renseigné. Il n'y a pas d'écrêtage par le bas.
3. **Min-max.** Mise à l'échelle sur [0, 1], calculée sur **tous les segments gardés**, donc après le retrait des doublons parallèles. Le min-max dépend ainsi de l'étendue du territoire.
4. **Sens.** Un attribut `defavorable` est inversé (`1 − x`), si bien que 1 signifie toujours « favorable au vélo ».
5. **Agrégation.**
   - `bike_index` : somme pondérée par `initial_weight`, puis min-max ;
   - `Classe_*` : indices par classe (`class_weight`) ;
   - `bike_index_hierarchised` : socle F et bonus B (voir `methode_indice_hierarchise.md`).

Les **quantiles** de `attributes_statistics.csv` (Q25, médiane, Q75, Q95, max) et le **clip suggéré** servent **seulement de diagnostic** : aucun quantile n'est appliqué automatiquement, seul `clip_GG` l'est.

**Le clip suggéré** (cellule 13 de `3_1`) :
- **Formule :** Q3 + 2·IQR, avec IQR = Q3 − Q1.
- **Condition :** il n'est proposé que s'il existe des valeurs extrêmes au-delà de Q3 + 3·IQR.
- **Données :** les quartiles portent sur les valeurs brutes (avant clip et normalisation), **zéros compris**.
- **Limite :** pour un attribut majoritairement nul, Q1 = Q3 = 0, donc le clip suggéré vaut 0, ce qui n'a pas de sens. Pour ces attributs, il vaut mieux raisonner sur les valeurs non nulles (médiane ou Q95 des valeurs non nulles).

### 1.4 Hypothèses transverses
- **OSM est complet et exact là où il est tagué.** Un tag absent vaut « absent » (0), pas « inconnu ». C'est l'hypothèse la plus structurante du registre.
- **Buffers ronds.** Une entité derrière un bâtiment, ou de l'autre côté d'une voie infranchissable, compte quand même.
- **Comptages et graphe orienté.** Pour `sum` et `count` sur des lignes, les voies à double sens apparaissent deux fois dans les couches issues du graphe.
- **Attributs presque binaires.** Plusieurs attributs ont plus de 90 % de zéros (voir 2.2). Ils discriminent peu le réseau, mais pèsent localement.

---

## 2. Vue d'ensemble

### 2.1 Paramètres

**Classe infrastructure**

| Attribut | Socle | Sens | Poids | Source | Méthode | Buffer (m) | Clip | Manquant |
|---|---|---|---|---|---|---|---|---|
| `infra_cyclable` | oui | + | 1 | OSM + schéma cyclable d'agglomération | edge_join | — | — | 0 |
| `coupure` | oui | − | 1 | Hiérarchie routière GG | derived | 10 (+10) | — | NaN |
| `giratoire` | oui | − | 1 | OSM `junction=roundabout` | count | 20 | 2 | 0 |
| `revetement` | non | + | 1 | OSM `surface` > `tracktype` > `highway` (5 classes) | edge_join (segment) | — | — | NaN |

**Classe sécurité**

| Attribut | Socle | Sens | Poids | Source | Méthode | Buffer (m) | Clip | Manquant |
|---|---|---|---|---|---|---|---|---|
| `vitesse_motorisee` | oui | + (score) | 1 | OSM `maxspeed` + règles | rect. moyenne | 2 | — | NaN |
| `charge` | oui | − | 1 | Modèle TIM OFROU | rect. moyenne | 15 → 20 | 20 000 | 0 |
| `eclairage` | oui | + | 1 | Carte de pollution lumineuse GG (SITG, 2023) | edge_join (segment) | — | — | NaN |
| `accident` | oui | − | 1 | Accidents impliquant un vélo 2021–2025 (OFROU + BAAC) | count | 100 | 10 | 0 |
| `conflit_md` | non | − | 1 | Densités marche × vélo du Panel Lémanique, espaces partagés | edge_join (segment) | — | — | 0 (non partagé) |
| `interaction_tram` | non | − | 1 | Rails de tram GMO + site propre OTC (SITG) | edge_join (segment) | — (5 m) | — | 0 |

**Classe confort**

| Attribut | Socle | Sens | Poids | Source | Méthode | Buffer (m) | Clip | Manquant |
|---|---|---|---|---|---|---|---|---|
| `bruit` | non | − | 1 | sonBASE + OFAC (CH), ORHANE (FR) | raster | 100 | — | NaN |
| `temperature` | non | − | 1 | Landsat 8/9, LST été 2025 | raster | 250 | 40 | NaN |
| `air` | non | − | 0,5 | NO₂ 2025 | raster | 750 | — | NaN |
| `canopee` | non | + | 1 | Couverture du sol SIPV | area_ratio | 25 | — | 0 |
| `environnement_ouvert_naturel` | non | + | 1 | Couverture du sol SIPV | area_ratio | 30 | — | 0 |
| `eau` | non | + | 1 | OSM eau | presence | 50 | — | 0 |

**Classe attractivité**

| Attribut | Socle | Sens | Poids | Source | Méthode | Buffer (m) | Clip | Manquant |
|---|---|---|---|---|---|---|---|---|
| `pente` | non | − | 1 | MNT lidar fusionné (`mnt_gg_2m.tif`) + ponts/tunnels OSM | edge_join (segment) | — | ~15 (à fixer) | NaN |
| `amenite` | non | + | 1 | OSM commerces et services actifs | count | 75 | 4 | 0 |

**Classe équipement**

| Attribut | Socle | Sens | Poids | Source | Méthode | Buffer (m) | Clip | Manquant |
|---|---|---|---|---|---|---|---|---|
| `stationnement_velo` | non | + | 0,5 | OSM `bicycle_parking` | max | 30 | — | 0 |
| `location` | non | + | 1 | OSM `bicycle_rental` | count | 100 | — | 0 |
| `lieu_reparation` | non | + | 1 | OSM `shop=bicycle` + `bicycle_repair_station` | edge_join (segment) | — (portée 1 km) | — | 0 |
| ~~`service_velo`~~ | non | + | 0,5 | OSM `shop=bicycle` | count | 25 | 2 | 0 |
| ~~`borne_reparation`~~ | non | + | 0,5 | OSM `bicycle_repair_station` | count | 50 | — | 0 |

**Légende des colonnes :**
- **Socle :** l'attribut entre dans la classe socle F de l'indice hiérarchisé (« oui »).
- **Sens :** + favorable, − défavorable (inversé en `3_1`).
- **Poids :** `initial_weight`. `class_weight` a la même valeur pour chaque attribut.
- **Manquant :** valeur donnée quand la donnée manque. 0 correspond à `zero_if_missing` ; NaN à `keep_nan`, c'est-à-dire ignoré dans la somme.

### 2.2 Distribution brute avant clip (run du 26.11)

**Attributs presque binaires** (plus de 85 % de zéros) :

| Attribut | % de zéros | Q95 | Max |
|---|---|---|---|
| `borne_reparation` | 99,9 | 0 | 1 |
| `service_velo` | 99,9 | 0 | 2 |
| `location` | 99,6 | 0 | 2 |
| `stationnement_velo` | 98,6 | 0 | 1 |
| `giratoire` | 97,5 | 0 | 13 |
| `eau` | 96,7 | 0 | 1 |
| `amenite` | 94,6 | 2 | 108 |
| `accident` | 89,6 | 3 | 59 |
| `eclairage` | 88,5 | 1 | 1 |

**Autres attributs :**

| Attribut | % de zéros | Médiane | Q95 | Max |
|---|---|---|---|---|
| `charge` (véh./j) | 79,1 | 0 | 9 175 | 56 354 |
| `coupure` | 77,1 | 0 | 0,56 | 1 |
| `revetement` | 62,7 | 0 | 5 | 35 |
| `bruit` | 53,4 | 0 | 0,55 | 1 |
| `environnement_ouvert_naturel` | 47,0 | 0,03 | 0,93 | 1 |
| `infra_cyclable` | 42,0 | 0,3 | 0,7 | 1 |
| `conflit_md` (ancienne version, somme des gravités) | 25,9 | 20 | 110 | 531 |
| `canopee` | 15,6 | 0,37 | 0,97 | 1 |
| `temperature` (°C) | 0,6 | 33,9 | 39,7 | 47,4 |
| `vitesse_motorisee` (score) | 0,07 | 0,9 | 1 | 1 |
| `pente` (somme) | 0,04 | 31,4 | 108 | 1 961 |
| `air` (µmol/m²) | 0,01 | 31,1 | 37,9 | 40,5 |

---

## 3. Fiches par attribut

### Classe infrastructure

#### `infra_cyclable` — type d'aménagement cyclable *(socle, favorable)*
- **Source :**
  - tags OSM (`highway`, `cycleway*`, `bicycle`, `segregated`, `busway*`, `bus:lanes`…), réunis avec le schéma cyclable d'agglomération (`AGGLO_SCHEMA_CYCLABLE`, `amgt_exist`) ;
  - la classe de rang le plus haut l'emporte, avec des garde-fous (voir la note dédiée).
- **Préparation (`0_1`, `2_1`) :** 11 classes, chacune convertie en score.

  | Classe | Score |
  |---|---|
  | piste | 1 |
  | bande, voie mixte | 0,7 |
  | footway désigné | 0,6 |
  | contresens, voie bus, accotement | 0,5 |
  | zone piétonne autorisée | 0,4 |
  | partage | 0,3 |
  | chaussée partagée | 0,2 |
  | route sans aménagement | 0 |

- **Spatialisation :** `edge_join`, chaque segment prend le score de sa propre arête. Avant le 07.12, c'était une moyenne dans un rectangle de ±2 m, qui se diluait aux carrefours.
- **Normalisation :** pas de clip. Le min-max laisse le score inchangé (0 → 0, 1 → 1).
- **Manquant :** 0 (route sans aménagement).
- **Hypothèses :**
  - les scores traduisent une préférence (séparation physique > marquage > partage) ;
  - ils sont fixés à dire d'expert, pas calibrés ;
  - le schéma d'agglomération est plus fiable qu'OSM pour la présence d'un aménagement, OSM l'est davantage pour sa nature (voie mixte, footway).
- **Lié :** filtre des doublons parallèles en `3_1`. Un segment non dédié couvert à 80 % ou plus par un aménagement dédié dessiné à part est retiré de l'indice.
- **Limites :**
  - pas de largeur, pas d'état, pas de continuité d'itinéraire ;
  - `bike_road` regroupe des routes très différentes, différenciées seulement par la vitesse et la charge ;
  - le commentaire de l'Excel est à mettre à jour (il ne cite que 6 classes et la méthode par rectangle).
- **Note :** `attribut_infra_cyclable.md`.

#### `coupure` — intensité des coupures routières *(socle, défavorable)*
- **Source :** `AGGLO_HIERARCHIE_ROUTE.gpkg`, classes primaire = 1, secondaire = 2, tertiaire = 3. Les autoroutes, les bretelles et les routes sans classe sont ignorées.
- **Spatialisation (`derived`) :**
  - rectangle de ±10 m autour du segment, prolongé de 10 m à chaque bout ;
  - **classe du cycliste :** la route colinéaire (|cos| ≥ 0,8) la plus intense, ou 4 s'il n'y en a pas (chemin, piste séparée) ;
  - **branches croisées :** pondérées par la matrice `COUPURE_POIDS_BRANCHE`, qui donne n_eff ;
  - **écart de classe :** calculé avec les routes plus intenses que celle du cycliste.
- **Formule :** `coupure = 1 − (1 − écart/3) / (1 + n_eff/2)`.
- **Feux (10.12.2026) :** si un nœud OSM `highway=traffic_signals`, `crossing=traffic_signals` ou `crossing:signals=yes` est à moins de 10 m d'un point de croisement du segment, l'intensité est multipliée par 0,75 (une fois par segment).
- **Tunnels (10.12.2026) :** un segment vélo en tunnel (`tunnel=yes`, ≥ 50 % de sa longueur à moins de 1,5 m et même orientation) a une intensité de 0.
- **Seuils :** colinéarité 0,8 ; morceaux de route de moins de 2 m ignorés ; échelle n = 2.
- **Manquant :** NaN dans les giratoires (`giratoire_20 > 0`), soit environ 2,6 % des segments, qui sont ignorés dans l'indice.
- **Hypothèses :**
  - traverser une route plus importante que la sienne est d'autant plus pénalisant que l'écart de hiérarchie est grand et que les branches sont nombreuses ;
  - les gros carrefours entre routes de même classe sont pénalisés par la matrice.
- **Limites :**
  - ponts non traités, ni les routes de la hiérarchie en tunnel ou en viaduc : un passage dénivelé peut encore compter comme une coupure ;
  - feux : pris en compte par un facteur forfaitaire, sans distinguer leur type ni s'ils protègent vraiment le mouvement du cycliste. Dépend du tagage OSM ;
  - dépend de la complétude de la hiérarchie routière.
- **Note :** `attribut_coupure.md`.

#### `giratoire` — présence de giratoires *(socle, défavorable)*
- **Source :** OSM `junction=roundabout` (lignes).
- **Spatialisation :** `count` dans un buffer de 20 m, clip à 2.
- **Manquant :** 0.
- **Hypothèses :** un giratoire est un point dur pour le cycliste, quelle que soit sa taille ; 2 giratoires ou plus correspondent à la pénalité maximale.
- **Limites :**
  - on compte des arêtes de giratoire, pas des giratoires : un grand giratoire découpé en plusieurs ways compte plusieurs fois ;
  - pas de distinction entre mini-giratoire et giratoire à plusieurs voies ;
  - 97,5 % de zéros.

#### `revetement` — revêtement roulant *(favorable)*
- **Depuis le 10.12.2026 :** classification en 5 classes par segment (`2_1` vélo, `surface_classes.py`). Avant : `asphalt`/`concrete*` = 1, tout le reste et l'absence de tag = 0, puis `sum` dans un buffer de 10 m, clip à 10.
- **Règle**, par ordre de priorité : tag `surface` explicite > `tracktype` (lu dans `GG_network.osm`, rattaché au segment dont le milieu est à moins de 1,5 m) > type de voie `highway`.

  | Classe | Score | `surface` | `tracktype` | `highway` sans tag |
  |---|---|---|---|---|
  | 1 lisse | 1 | asphalt, concrete, paved, chipseal, metal… | grade1 | primary → residential, unclassified, living_street, cycleway, service |
  | 2 revêtu irrégulier | 0,8 | paving_stones, concrete:plates/lanes, bricks, wood | — | footway, pedestrian |
  | 3 stabilisé | 0,6 | compacted, fine_gravel | grade2 | — |
  | 4 meuble / cahoteux | 0,3 | gravel, pebblestone, unpaved, sett, cobblestone, grass_paver, woodchips | grade3 | path, track |
  | 5 naturel / difficile | 0 | ground, dirt, earth, grass, mud, sand, rock | grade4, grade5 | steps, bridleway |

- **Spatialisation :** `edge_join` sur `segment_id`, `value_column = revetement_score`, sans clip.
- **Manquant :** aucun en pratique (tous les segments ont une classe).
- **Ordres de grandeur** (24 560 km, un sens par voie) : classe 1 = 53 %, 2 = 0,4 %, 3 = 7 %, 4 = 27 %, 5 = 12 %. Origine de la classe : `surface` 42 %, `tracktype` 17 %, déduite de `highway` 41 %. `surface` est tagué sur 42 % des km seulement, mais `tracktype` sur 82 % des km de track.
- **Hypothèses :**
  - une route revêtue sans tag est asphaltée (vérifié : 97 à 100 % quand le tag existe) ;
  - un path sans tag est meuble (classe 4 : les paths tagués sont surtout meubles) ;
  - quand `surface` et `tracktype` divergent (220 km avec au moins 2 classes d'écart), `surface` l'emporte ;
  - les pavés taillés (`sett`, `cobblestone`) sont plus pénalisants que les dalles (`paving_stones`).
- **Limites :**
  - 41 % des km ont une classe déduite du type de voie, en particulier environ 3 400 km de path ;
  - la classe 2 pèse peu (104 km) ;
  - l'état de la chaussée (nids-de-poule, `smoothness`) n'est pas pris en compte.
- **Note :** `Notebook/Step 4/exploration_surface_osm.ipynb` (couverture des tags, répartitions, classes).

### Classe sécurité

#### `vitesse_motorisee` — vitesse du trafic motorisé *(socle, favorable car déjà exprimée en score)*
- **Source :** OSM, sur le graphe vélo (`1_1`, `compute_speed_bike`).
- **Règles de vitesse** (chaque règle écrase la précédente) :
  1. base : 50 km/h dans la tache urbaine dilatée de 200 m, 80 km/h ailleurs ;
  2. type de route : `living_street` 20, `residential` et `service` 30 ;
  3. tag de zone (`zone:maxspeed`, `maxspeed:type`…) ;
  4. `maxspeed` numérique, le plus élevé des sens ;
  5. `track` 10 ; voies sans voiture (cycleway, path, footway…) 0.
- **Score par palier (`2_1`) :**

  | Vitesse (km/h) | Score |
  |---|---|
  | 0 | 1 |
  | ≤ 20 | 0,9 |
  | ≤ 30 | 0,8 |
  | ≤ 50 | 0,4 |
  | ≤ 80 | 0,1 |
  | > 80 | 0 |

- **Spatialisation :** `rectangle_weighted_mean` de ±2 m.
- **Manquant :** NaN (123 segments), ignoré.
- **Hypothèses :**
  - la vitesse **réglementaire** représente le risque ;
  - le saut entre 30 et 50 km/h est le plus important.
- **Limites :**
  - vitesse réglementaire, pas vitesse pratiquée ;
  - même dilution aux carrefours qu'avait `infra_cyclable` : un passage en `edge_join` est à envisager ;
  - `unclassified` prend la vitesse de base.
- **Note :** `attribut_vitesse_motorisee.md`.

#### `charge` — trafic motorisé journalier *(socle, défavorable)*
- **Source :**
  - modèle de trafic de l'OFROU (PTV Visum), plan de charges TIM, jour moyen, état actuel ;
  - champ `VOLVEHPRT(AP)` (véhicules par jour et par sens), les deux sens étant additionnés par lien (`NO`) ;
  - le `.prj` est en Sphere_Mercator alors que les coordonnées sont des lat/lon WGS84. La couche est corrigée à la lecture en `2_1` (sinon décalage d'environ 100 m).
- **Spatialisation :**
  - `rectangle_weighted_mean`, demi-largeur 15 m (passée à 20 m dans le dernier run), lignes à plus de 45° écartées ;
  - **clip :** 20 000 véh./j, environ le P95 des liens (P99 vers 39 000).
- **Manquant :** `zero_if_missing` (environ 77 % des segments, décision du 07.12). Un segment sans lien du modèle est considéré à trafic négligeable.
- **Hypothèses :**
  - le modèle couvre tout le réseau où le trafic compte ;
  - ce qui est hors modèle (rues de quartier, routes rurales françaises) est peu circulé.
- **Limites :**
  - géométrie Visum simplifiée (environ 4 sommets par lien) : des axes réellement dans le modèle tombent hors du rectangle (environ 6 900 segments d'axes à 15–30 m d'un lien) et prennent le meilleur score. Couverture des primary : 87 % à 15 m, 95 % à 25 m ;
  - pas de distinction des poids lourds ;
  - les pistes séparées voisines d'une route chargée héritent de sa charge.

#### `eclairage` — éclairage *(socle, favorable)*
- **Depuis le 16.12.2026 :** carte de pollution lumineuse du Grand Genève (SITG, `AGGLO_VISIBILITE_ECLAIRAGE.tif`, 2023), raster de 1 m en EPSG:2056. Valeur = nombre de sources lumineuses artificielles visibles depuis chaque m², relief et obstacles compris (donnée produite pour la trame noire). Remplace complètement OSM `lit=yes` (`length_ratio` dans un buffer de 10 m, 88,5 % de zéros, l'absence de tag valant « non éclairé »).
- **Préparation (`2_1` vélo, `eclairage_visibilite.py`), par segment :**
  - un point tous les 2 m le long du segment, extrémités comprises ; chaque point prend le max du raster dans un carré de ±3 m (le raster est vu au sol, le cycliste passe à quelques mètres des façades) ;
  - `eclairage_n_moy` : nombre moyen de sources visibles ; `eclairage_part` : part des points avec au moins 1 source ; `eclairage_noir_max_m` : plus long tronçon continu dans le noir ;
  - `score_sat = min(1, log(1 + n_moy) / log(1 + 10))` : saturation à 10 sources en moyenne ;
  - **`eclairage_score = score_sat × (1 − noir_max_m / longueur)`** (score combiné).
- **Spatialisation (`2_2`) :** `edge_join` sur `segment_id`, `value_column = eclairage_score`, sans clip.
- **Manquant :** NaN pour les segments entièrement hors du raster, ignorés dans l'indice.
- **Ordres de grandeur** (zones de contrôle Plainpalais et campagne de Soral, 117 km) : 71 % des km avec une part éclairée ≥ 0,5 ; score moyen 0,60, médiane 0,71 ; score 0 sur 23 % des km, 1 sur 22 %. Calcul identique à l'exploration (écart ≤ 0,0005).
- **Hypothèses :**
  - l'éclairage améliore la sécurité et la sécurité ressentie, surtout l'hiver ;
  - le nombre de sources visibles est un bon proxy de l'éclairement de la voie ;
  - un trou noir le long du trajet pèse plus qu'un éclairage moyen faible : il est pénalisé en proportion de sa longueur.
- **Limites :**
  - point de vue de la faune (donnée trame noire), pas du cycliste ;
  - nombre de sources, sans intensité ni lux ;
  - éclairage privé inclus (vitrines, enseignes, jardins) ;
  - données de 2023 ; extinctions nocturnes non prises en compte ;
  - paramètres (±3 m, 1 source, saturation à 10) fixés à dire d'expert, voir `Notebook/Step 4/exploration_eclairage_visibilite.ipynb`.

#### `accident` — accidents impliquant un vélo *(socle, défavorable)*
- **Source (depuis le 14.12.2026) :** couche unifiée `attributs/GG/accident/accidents_velo_GG_2021_2025.gpkg`, produite par `Notebook/Step 0/0_3_accidents_velo_unifies.ipynb`. Une ligne par accident, avec seulement l'année et la position (EPSG:2056) :
  - **Suisse :** OFROU, accidents avec dommages corporels (`RoadTrafficAccidentLocations.json`), `AccidentInvolvingBicycle = true`, position LV95 ;
  - **France :** BAAC (`caract` + `vehicules`), accident gardé si au moins un véhicule a `catv = 01` (bicyclette ; les VAE, `catv = 80`, ne sont pas retenus) ;
  - **période :** 2021 à 2025 ; **emprise :** périmètre GG (`AGGLO_PERIMETRE_AVEC_LAC`) ;
  - **pas de gravité**, pour ne pas introduire de biais entre les deux sources (toutes deux ne recensent que les accidents corporels).

  Avant : `Merged_GG_2019_2023.shp`, assemblé à la main, une ligne par usager ou véhicule, tous les accidents (pas seulement vélo), très incomplet côté Ain et Nyon.
- **Volumes :** 2 178 accidents (CH 2 060, FR 118), de 390 à 482 par an.
- **Préparation (`2_1`) :** aucun filtre (`filtered = 1`).
- **Spatialisation :** `count` dans un buffer de 100 m, clip à 10 (à revoir).
- **Manquant :** 0.
- **Hypothèses :** la densité d'accidents vélo passés traduit le risque pour le cycliste.
- **Limites :**
  - le comptage n'est pas rapporté au trafic (vélo ou motorisé) ; à discuter ;
  - 100 m est large pour des segments de 50 m au plus : un accident compte pour tous les segments voisins, y compris les rues parallèles ;
  - environ 20 fois moins d'accidents côté France : en partie réel (densité de Genève), en partie lié au recensement ;
  - la catégorie vélo de l'OFROU inclut peut-être les vélos électriques, alors que les VAE français sont exclus ;
  - avec environ 2 200 accidents pour 610 000 segments, l'attribut pèse très peu (corrélation de 0,04 avec `classe_socle`).

#### `conflit_md` — conflit mode doux sur les espaces partagés *(défavorable, refonte du 17.12.2026)*
- **Source :** densités de passage du Panel Lémanique, `density_all.tif` (marche) et `density_all_bike.tif` (vélo + VAE, normalisée par usager), grille commune de 10 m, copiées dans `attributs/GG/conflit_md/`. L'ancienne version (points `pedestrian_bike_conflicts` de `0_2`, somme des gravités dans 25 m, clip à 2, saturée) est commentée dans `2_1`.
- **Classement des densités** (`conflit_md.py`, fonction `normalise`, partagée avec `Notebook/Step 4/conflits_mode_doux_bivariee.ipynb`) :
  - clip au P99 des pixels non nuls, échelle log sur 3 décades sous le P99, 3 classes égales (une décade par classe) ; en dessous, négligeable ;
  - classe bivariée `vXmY` (vélo X, marche Y, 1 faible à 3 fort).
- **Score par segment (`2_1` vélo) :**
  - segments **non partagés** avec les piétons : **0** (pas de conflit : vrai zéro, pas une donnée manquante) ;
  - segments **partagés** (`infra_cyclable` ∈ {`voie_mixte`, `bike_pedestrian_area`, `footway_designe`}) : moyenne, le long du segment (un point tous les 2 m), du score de la grille :

    | | marche faible | marche moyenne | marche forte |
    |---|---|---|---|
    | vélo fort | 0 | 0,5 | 1 |
    | vélo moyen | 0 | 0,35 | 0,7 |
    | vélo faible | 0 | 0,1 | 0,2 |

  - hors emprise des rasters : NaN (262 segments).
- **Spatialisation (`2_2`) :** `edge_join` sur `segment_id`, `value_column = conflit_md_score`, sans clip.
- **Ordres de grandeur :** 28 556 segments partagés (983 km) ; score > 0 sur 22 179 segments (738 km) ; score moyen 0,44 sur les partagés ; score ≥ 0,7 sur 214 km. Classe majoritaire : v3m3 pour 6 519 segments, non significatif pour 2 864.
- **Pourquoi 0 et pas NaN hors espaces partagés :** avec `NAN_POLICY = "ignore"`, un NaN revient à imputer la moyenne des autres attributs du segment ; un espace partagé calme passerait alors devant une route identique. Le 0 laisse les deux à égalité et ne fait que pénaliser.
- **Hypothèses :**
  - le conflit est proportionnel à la co-présence des deux modes, et la marche forte pèse le plus (le piéton est l'usager vulnérable) ;
  - hors espace partagé, piétons et cyclistes ne se gênent pas ;
  - logique proche des modèles de « rencontres » (Botma, FHWA 2006), sans la largeur ni la vitesse.
- **Limites :**
  - densités d'un panel (environ 800 cyclistes) : peu de traces hors des centres, biais de l'échantillon ;
  - à 10 m, le trottoir et la chaussée se mélangent : la classe d'un espace partagé peut venir du trafic voisin ;
  - largeur de l'espace partagé non prise en compte ;
  - seuils de classe liés au P99 : ils bougent si les rasters sont recalculés ;
  - environ 97 % des km valent 0 : l'attribut ne départage que les espaces partagés ;
  - double comptage avec `infra_cyclable`, qui pénalise déjà ces trois aménagements : poids modéré, hors socle.

#### `interaction_tram` — partage de la chaussée avec le tram *(défavorable, ajout du 14.12.2026)*
- **Source :** `GMO_GRAPHE_FERROVIAIRE_REGION.gpkg` (SITG), `type_voie` ∈ {`Tramway`, `Tram`}, `statut = Existant` : 79,5 km de rails, y compris le tronçon de Moillesulaz à Annemasse, côté France.
- **Préparation (`2_1` vélo, `tram_interaction.py`), par segment :**
  - **ratio** : part de la longueur à moins de 5 m d'un rail. Le rail est en médiane à 4,6 m de l'axe OSM de la route, d'où 5 m et pas moins. Mis à 0 pour les aménagements séparés (`piste_cyclable`, `voie_mixte`, `footway_designe`, highway `cycleway`/`footway`/`path`) ;
  - **croisement** : le segment coupe un rail au sol (`pos_sol = Au sol`) avec un angle d'au moins 30°, hors pont ou tunnel OSM du réseau vélo (cache des ouvrages de la pente) ;
  - **score** = max(ratio, 0,5 si croisement).
- **Site propre (16.12.2026) :** couche `OTC_AMENAG_TRANSPORT_COLLECTIF.gpkg` (SITG, Office cantonal des transports), lignes `TRAMS = OUI` tracées sur les rails. Depuis le 17.12.2026, `2_1` réunit à la lecture (`SITE_PROPRE_PATHS`, liste de couches passée à `load_site_propre`) la couche OTC et un complément saisi à la main dans QGIS sur les rails GMO, d'après Street View (`tram_site_propre_complement.gpkg`, 12 tronçons, 4,2 km de rails entre Moillesulaz et Annemasse, dont 4,1 km `infranchissable-physique` et 0,1 km `franchissable`). Les noms de champs sont normalisés (espaces, casse) et le champ `SOURCE` indique la couche d'origine ; une modification du complément est prise en compte au run suivant.
  - les rails sont découpés en morceaux de 2 m ; chacun prend la `DELIMITATION` de la ligne OTC la plus proche (à moins de 2 m, parallèle à 30° près) ;
  - un rail est **en site propre** si `DELIMITATION` ∈ {`infranchissable`, `infranchissable-marquage`, `infranchissable-physique`} **et** `VELOS = NON` (les voies TC ouvertes aux vélos restent pénalisées) ;
  - le **ratio** n'est calculé qu'avec les rails partagés : `franchissable`, NaN et rails non couverts par la couche ;
  - les **croisements** restent comptés sur tous les rails, site propre compris : le cycliste traverse les rails au carrefour.
  - Répartition des 79,5 km de rails (avec le complément) : site propre 61,9 km (physique 46,7, marquage 15,6), franchissable 14,0, non couverts 3,2 (trous aux carrefours et quelques tronçons du centre). Avec la couche OTC seule : site propre 58,0, non couverts 7,1.
- **Spatialisation (`2_2`) :** `edge_join` sur `segment_id`, `value_column = interaction_tram_score`.
- **Manquant :** 0 (hors des rues à tram).
- **Ordres de grandeur :** 1 255 segments avec un score > 0 (environ 30 km, un segment par sens), dont 613 croisements retenus ; score moyen parmi eux 0,64. Avec la couche OTC seule : 1 355 segments, environ 34 km ; sans site propre : 1 891 segments, environ 50 km, score moyen 0,70.
- **Sensibilité au buffer** (`Notebook/Step 4/sensibilite_interaction_tram.ipynb`, avec site propre) : segments avec un score > 0 de 1 065 (3 m) à 1 621 (7 m), soit 25 à 41 km ; le saut le plus fort est entre 3 et 4 m (axes dont la ligne OSM est à 3–4 m des rails) ; au-delà de 5 m entrent surtout des routes principales, mais aussi de plus en plus de `cycleway` et `footway`.
- **Hypothèses :**
  - rouler sur une chaussée avec des rails (et les traverser) est un risque pour le cycliste ; une piste séparée le long du tram ne l'est pas ;
  - un tram en site propre délimité par une bordure ou une ligne continue ne partage pas la chaussée avec le cycliste (vérifié sur Street View pour le marquage) ;
  - une traversée pèse la moitié d'un segment entièrement le long des rails.
- **Limites :**
  - la couche OTC ne couvre que le canton : le tronçon Moillesulaz–Annemasse est complété à la main (Street View, 17.12.2026), à mettre à jour si l'aménagement change ; le prolongement de la ligne 17 au-delà du Parc Montessuit (statut `Construction` dans la couche GMO de novembre 2025) n'est pas pris en compte ;
  - un site propre « marquage » laisse le cycliste à environ 1 m du rail et du tram, sans séparation physique ;
  - une traversée au carrefour compte pour les deux segments qui s'y rejoignent ;
  - pas de pondération par l'angle de traversée (un croisement en biais est plus dangereux) ;
  - pas de distinction des points durs (aiguillages, courbes, arrêts) ni de la fréquence des trams.

### Classe confort

#### `bruit` — exposition au bruit *(défavorable)*
- **Source :**
  - **Suisse :** multibruit reconstruit à partir de sonBASE (route et fer, jour et nuit) et des cadastres OFAC (aérien) : Lden par source, conversion du fer et de l'aérien en équivalent gêne routière (OMS 2018), somme énergétique ;
  - **France :** indicateur multibruit ORHANE ;
  - **fusion :** classes ORHANE de 1 à 7, max à la frontière (`0_1_bis_bruit_unifie`).
- **Préparation :** un point tous les 2 pixels (20 m), `bruit_norm = (classe − 1) / 6`.
- **Spatialisation :** `raster` dans un buffer de 100 m.
- **Manquant :** NaN, ignoré.
- **Hypothèses :**
  - la gêne ressentie suit les courbes OMS 2018 ;
  - un Lr suisse est assimilé à un Lden (approximation).
- **Limites :**
  - Lr ≠ Leq : la correction K1 sous-estime le fer suisse ;
  - pas de soirée dans les données suisses ;
  - en France, la classe 1 mélange « calme » et « pas de donnée » ;
  - l'aérien pèse lourd autour de l'aéroport.

  Équations et références dans l'en-tête du notebook bruit.

#### `temperature` — îlot de chaleur estival *(défavorable)*
- **Source :** température de surface (LST) Landsat 8/9, moyenne estivale 2025.
- **Préparation :** grille régulière, 1 pixel sur 3 en x et 1 sur 2 en y, soit environ 63 m × 60 m (≈ 1,2 million de points ; depuis le 08.12.2026). Avant : 1 pixel sur 10 en x seulement, soit environ 210 m × 30 m.
- **Spatialisation :** `raster` dans un buffer de 250 m, clip à 40 °C.
- **Manquant :** NaN, ignoré.
- **Hypothèses :** la chaleur de surface traduit l'inconfort thermique du cycliste en été.
- **Limites :**
  - température de **surface**, pas de l'air ;
  - une seule saison ;
  - un buffer de 250 m lisse fortement l'effet de l'ombre locale (déjà en partie dans `canopee`) ;
  - raster en degrés (EPSG:4326) : pixels rectangulaires, d'environ 21 m × 30 m ;
  - masque des pixels valides à vérifier : le fond hors Grand Genève (0 ou NaN) peut entrer dans les moyennes.

#### `air` — pollution au NO₂ *(défavorable, poids 0,5)*
- **Source :** `NO2_Extraction_2025.tif`, colonne de NO₂ en mol/m², convertie en µmol/m².
- **Spatialisation :** `raster` dans un buffer de 750 m, sans clip.
- **Manquant :** NaN, ignoré.
- **Hypothèses :** l'exposition au NO₂ dégrade le confort et la santé du cycliste.
- **Limites :**
  - colonne troposphérique (satellite) à résolution grossière, pas une concentration au sol ;
  - presque aucune variation locale (Q25–Q75 de 29 à 33) ;
  - un buffer de 750 m en fait un indicateur régional ;
  - redondant avec `charge` et `bruit`.

#### `canopee` — couvert arboré *(favorable)*
- **Source :** carte des milieux naturels du Grand Genève (`SIPV_MN_CARTO_GG`, colonne `vegetation`) :
  - forêts fermées de feuillus et de conifères ;
  - forêts ouvertes et humides ;
  - végétation urbaine ;
  - végétation arborée perturbée.
- **Spatialisation :** `area_ratio` dans un buffer de 25 m.
- **Manquant :** 0.
- **Hypothèses :** l'ombre et l'agrément des arbres sont favorables.
- **Limites :**
  - la chaussée fait partie du buffer, ce qui pénalise un peu les grands axes ;
  - la « végétation urbaine » peut inclure des pelouses.

#### `environnement_ouvert_naturel` — milieux ouverts *(favorable)*
- **Source :** même couche, avec les classes prairies (humides, sèches, extensives, d'altitude), cultures et prairies intensives, vigne et verger.
- **Spatialisation :** `area_ratio` dans un buffer de 30 m.
- **Manquant :** 0.
- **Hypothèses :** un paysage ouvert et naturel est agréable.
- **Limites :**
  - recouvre en partie `alentours` (OSM `meadow` / `grass`) ;
  - les classes ne recouvrent pas celles de `canopee`, mais un segment en lisière marque dans les deux ;
  - les cultures intensives sont-elles vraiment agréables ? À discuter.

#### `eau` — proximité de l'eau *(favorable)*
- **Source :** OSM `natural=water`, `water=river/lake`.
- **Spatialisation :** `presence` dans un buffer de 50 m (0 ou 1).
- **Manquant :** 0.
- **Hypothèses :** longer l'eau est agréable.
- **Limites :** indicateur binaire ; ne dit pas si l'eau est visible ou accessible.

### Classe attractivité

#### `pente` — pente *(défavorable)*
- **Source :** MNT `mnt_gg_2m.tif` (swissALTI3D 2 m côté CH + RGE ALTI 1 m rééchantillonné à 2 m côté FR, EPSG:2056, notebook `0_1_bis_mnt_dalles_assemblage`). Avant le 10.12 : `topographie_2056.tif` (pixels de 25 m, proche d'un MNS).
- **Ouvrages d'art (OSM `GG_network.osm`) :** ways `highway=*` avec `bridge=*` (sauf `no`, `boardwalk`, `low_water_crossing`) ou `tunnel=*` (sauf `no`, `building_passage`, `culvert`, `avalanche_protector`, `covered`, `colonnade`). Cache : `attributs/GG/topographie/osm_ouvrages_ponts_tunnels.parquet`.
- **Correction du 09.12.2026 :** jusque-là, l'Excel pointait sur `pente_2056.tif`, qui est déjà un raster de **pente**, mais le calcul le lisait comme des altitudes. Il obtenait donc la variation de la pente du terrain entre les deux bouts du segment, pas la pente de la voie (valeurs jusqu'à 1 248 %, « altitudes » de 0 à 76 m). Les Excel marche ont le même défaut.
- **Préparation (`1_1`, `compute_segment_slope`, `network_slope.py`) :**
  - altitude lue aux deux extrémités de chaque segment ;
  - **correction ponts et tunnels (10.12.2026, vélo seulement) :** un nœud est « sur un ouvrage » s'il est à moins de 1,5 m du way OSM **et** qu'un de ses segments part dans la direction de l'ouvrage (angle ≤ 15°, pour écarter les routes qui passent dessous). Son altitude MNT (eau, fond de vallon, sommet de colline) est remplacée par une interpolation harmonique entre les nœuds hors ouvrage voisins, pondérée par 1 / longueur : sur une chaîne simple, c'est une interpolation linéaire selon la longueur cumulée entre culées ou portails. Les groupes de nœuds sans ancre gardent l'altitude MNT. Colonnes : `ouvrage`, `elev_interpolee`, `elev_start_mnt_m`, `elev_end_mnt_m` ;
  - pente = |Δz| / longueur × 100 ;
  - lissage gaussien sur le graphe des segments (σ = 1, 2 sauts au plus), qui donne `pente` (= `slope_pct_abs_smoothed`) ;
  - la pente signée (`slope_pct_signed`) est aussi conservée.
- **Spatialisation (`2_2`) :** `edge_join` sur `segment_id`, chaque segment prenant sa propre pente. Avant : `sum` des pentes des segments dans un buffer de 10 m.
- **Normalisation :** clip conseillé vers 15 %.
- **Manquant :** NaN, ignoré.
- **Ordres de grandeur** (test sur 14 900 segments du centre de Genève) :
  - pente lissée : médiane 3,9 %, P95 12,6 %, P99 24 % ;
  - primary 4,8 % ; secondary 4,4 % ; residential 3,9 %.
- **Hypothèses :** la pente le long de la voie traduit l'effort à fournir.
- **Limites :**
  - segments très courts (quelques mètres) : une petite erreur d'altitude donne une forte pente. Le lissage atténue ce bruit (avec le MNT à 2 m, beaucoup moins qu'avec l'ancien MNT à 25 m) ;
  - ponts et tunnels : corrigés par interpolation (profil rectiligne entre culées, donc tablier bombé ou viaduc courbe simplifiés). Dépend du tag OSM : un pont non tagué reste faux. Les petits segments de raccord aux passerelles peuvent garder des pentes fortes. Test (centre de Genève, 52 800 segments) : 1 563 segments touchés, segments > 10 % parmi eux de 462 à 27 ; |Δz| corrigé médian 1,8 m, P90 7,5 m ;
  - montée et descente ne sont pas distinguées, alors que le graphe orienté et la pente signée le permettraient ;
  - vélo électrique non pris en compte.

#### `amenite` — animation des rez-de-chaussée *(favorable)*
- **Source :** OSM `amenity` dans un ensemble de rez-de-chaussée actifs : restauration, bars, banques, cinémas, marchés…
- **Spatialisation :** `count` dans un buffer de 75 m, clip à 4.
- **Manquant :** 0.
- **Hypothèses :** une rue animée est attractive pour le cycliste.
- **Limites :**
  - c'est plutôt un indicateur piéton ;
  - une rue commerçante est aussi plus conflictuelle (livraisons, stationnement).

### Classe équipement

#### `stationnement_velo` — stationnement *(favorable, poids 0,5)*
- **Source :** OSM `amenity=bicycle_parking`. Fusion de l'ancien `stationnement_velo` et de `parking_abris`.
- **Préparation :** `score = 0,8 × min(capacité, 20) / 20 + 0,2` si le stationnement est abrité (`covered=yes` ou `bicycle_parking=shed`). Une capacité manquante compte pour 1 place.
- **Spatialisation :** `max` dans un buffer de 30 m. Le segment prend le meilleur parking à proximité.
- **Manquant :** 0.
- **Hypothèses :**
  - un parking de 20 places ou plus est « plein » ;
  - un abri vaut environ 5 places.
- **Limites :**
  - `capacity` est souvent absent, ce qui sous-estime les gros parkings ;
  - 98,6 % de zéros.

#### `location` — location de vélos *(favorable)*
- **Source :** OSM `amenity=bicycle_rental`.
- **Spatialisation :** `count` dans un buffer de 100 m, sans clip (max 2).
- **Manquant :** 0.
- **Limites :** une station de vélopartage et un loueur commercial sont traités de la même façon ; 99,6 % de zéros.

#### `lieu_reparation` — lieux de réparation *(favorable, ajout du 15.12.2026)*
- **Remplace** `service_velo` et `borne_reparation` (à passer en `include_in_index_GG = False`), qui avaient chacun 99,9 % de zéros.
- **Source :** `osm_attributes.gpkg`, couches `service_velo` (`shop=bicycle`, 99 magasins, sauf `service:bicycle:repair=no`) et `borne_reparation` (`amenity=bicycle_repair_station`, 44 bornes).
- **Préparation (`2_1` vélo, `lieu_reparation.py`), par segment :** pour chaque type de lieu, distance euclidienne entre le segment et le lieu le plus proche ; score = max sur les types de `poids × f(d)` :
  - poids : magasin 1, borne 1 (une borne est moins complète, mais ouverte 24 h/24) ;
  - `f` linéaire (par défaut) : `1 − d / 1000 m`, 0 au-delà de 1 km ;
  - option exponentielle dans `2_1` : `exp(−d / TAU_M)`, `TAU_M = 333 m`, 0 au-delà de 1 km.
- **Spatialisation (`2_2`) :** `edge_join` sur `segment_id`, `value_column = lieu_reparation_score`, sans clip.
- **Manquant :** 0.
- **Ordres de grandeur :** score > 0 sur 14,2 % des km (moyenne parmi eux 0,48 en linéaire, 0,29 en exponentiel). Avec l'ancien comptage, 0,1 % des km étaient à moins de 25 m d'un lieu, 0,5 % à moins de 100 m.
- **Hypothèses :**
  - la proximité d'un lieu de réparation rend un itinéraire plus attractif, jusqu'à un détour d'environ 1 km ;
  - seul le lieu le plus proche compte (pas d'addition) ;
  - un magasin et une borne se valent.
- **Limites :**
  - distance à vol d'oiseau, pas sur le réseau ;
  - pas d'horaires d'ouverture ;
  - dépend de la complétude d'OSM (bornes surtout) ;
  - portée et décroissance fixées à dire d'expert.

#### ~~`service_velo`~~ — magasins et ateliers vélo *(remplacé par `lieu_reparation` le 15.12.2026)*
- **Source :** OSM `shop=bicycle`.
- **Spatialisation :** `count` dans un buffer de 25 m, clip à 2.
- **Manquant :** 0.
- **Limites :** un buffer de 25 m est très local ; 99,9 % de zéros.

#### ~~`borne_reparation`~~ — bornes de réparation *(remplacé par `lieu_reparation` le 15.12.2026)*
- **Source :** OSM `amenity=bicycle_repair_station`.
- **Spatialisation :** `count` dans un buffer de 50 m.
- **Manquant :** 0.
- **Limites :** 99,9 % de zéros ; effet anecdotique sur l'indice.

---

## 4. Points d'attention qui ressortent du registre
1. **Les tags OSM peu renseignés pèsent dans le socle.** Corrigé pour `revetement` (imputation selon `tracktype` et `highway`, 10.12) et pour `eclairage` (carte de pollution lumineuse à la place d'OSM, 16.12).
2. **Sommes de lignes sensibles au nombre de voies.** Corrigé pour `conflit_md` (passé en `edge_join` le 17.12).
3. **Clips à revoir :**
   - `pente` : à fixer vers 15 % (pente recalculée sur le MNT le 09.12) ;
   - `amenite` (4) est à confronter à son Q95 (2) ; `accident` (10) est à revoir avec la nouvelle couche vélo 2021–2025.
4. **Double comptage possible :**
   - `charge` et `accident` (axes chargés, comptage non rapporté au trafic) ;
   - `charge`, `bruit` et `air` (trafic) ;
   - `conflit_md` et `infra_cyclable` (espaces partagés) ;
   - `environnement_ouvert_naturel` et `alentours`.
5. **Dilution aux carrefours.** `vitesse_motorisee` utilise encore un rectangle de ±2 m : à passer en `edge_join` comme `infra_cyclable`.
6. **Min-max dépendant du territoire.** Un même segment n'a pas la même valeur normalisée en GG et en GE.
7. **Excel.** Le commentaire d'`infra_cyclable` est obsolète. `geometry_type_GG` de `bruit` vaut `polygon` alors que c'est un raster de points (sans effet sur le calcul).
