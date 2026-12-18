# Problèmes connus dans les données

Ce document liste, pour chaque problème de la base WebTrees : ce que c'est, combien de cas il y a,
quelle vérification de `genealogie-erreurs` le trouve, et où il est corrigé dans la bibliothèque (ou
pourquoi il ne l'est pas). Les notes en anglais sur le jeu de données
(`acadian-entity-resolution/docs/DATASET_NOTES.md`) racontent le contexte ; ici on garde le
catalogue, les chiffres et les renvois.

**D'où viennent les chiffres.** Ils ont été mesurés avec `genealogie-erreurs --parquet DOSSIER`
sur l'export Parquet du dump `webtree-testing.sql` (sha256 `e050c18a6d4b8a90…`, décembre 2026), sur les
**arbres gardés** : 65 arbres, 140 045 personnes, 58 051 familles (sans `ARBRES_IGNORES`). Pour
refaire les mesures :

```bash
genealogie-erreurs --parquet data/parquet                  # arbres gardés
genealogie-erreurs --parquet data/parquet --inclure-ignores # tous les arbres
```

L'export Parquet doit contenir aussi les tables `wt_sources`, `wt_other` (notes) et `wt_place_location` (coordonnées) ;
sans elles, les vérifications qui les lisent affichent une erreur et ne trouvent rien.

Le fichier `erreurs_a_corriger.txt` donne le résumé, puis les cas (les 2 000 premiers de chaque
vérification ; le résumé donne le total). Les lignes marquées « (information) » ne sont pas des
erreurs de saisie mais des particularités à connaître. La colonne `detail` du résumé donne, pour les
vérifications qui comptent des paires parent–enfant, le nombre de parents et d'enfants distincts. Si une vérification
plante, le résumé affiche `ERREUR` (et non 0) et le script se termine avec le code 1.

**Les comptes** décrivent la base brute, avant correction : la vérification trouve le problème
même quand le chargeur le corrige.

## Résumé

| Problème | Nombre | Vérification | Correction |
| --- | ---: | --- | --- |
| Arbres copiés ou écrasés | 6 paires d'arbres | Arbres copiés | `ARBRES_IGNORES` (`donnees/noms.py`) |
| `_UID`, `REFN`, soundex trompeurs | — | — | non corrigé : à ne pas utiliser |
| Nom de famille `@N.N.` | 440 | Noms de famille @N.N. | `NOMS_INCONNUS` |
| Prénom `@P.N.` | 351 | Prénoms @P.N. | `NOMS_INCONNUS` |
| Prénom de remplacement (« anonyme »…) | 689 | Prénoms de remplacement | `PRENOMS_INCONNUS` |
| Nom de famille tronqué par un point (« PROV. ») | 44 | Noms de famille tronqués | non corrigé : erreur à signaler |
| Barre oblique inverse dans le nom (`WHITE\RAMEY`) | 27 | Noms avec \ | non corrigé : seulement dans le GEDCOM |
| Nom de famille répété comme dernier prénom / prénom répété | 22 / 2 | Nom de famille dans prénoms, Prénoms répétés | non corrigé : erreur à signaler |
| Nom de famille à une lettre d'un nom courant (information) | 38 | Noms de famille proches | non corrigé : parfois un vrai nom |
| Sexe contraire au prénom (information) | 41 | Sexe contraire au prénom | non corrigé : à vérifier à la main (information) |
| Noms avec chiffres (hors numéros de génération) | 6 | Noms ~ chiffres | non corrigé : erreur à signaler |
| Numéro de génération dans le nom (« 1er », « 2ième », « 1st ») (information) | 10 | Noms avec numéro de génération | `RE_NUMERAUX` (`commun/noms.py`) |
| Doublon possible : même nom et même naissance dans un arbre, mêmes parents ou parents inconnus | 23 groupes (49 fiches) | Même nom + naissance | non corrigé : à vérifier, puis à signaler |
| Homonymes : même nom et même naissance, parents connus différents (information) | 803 groupes (1 672 fiches) | Homonymes, parents différents | non corrigé : ce sont des cousins, pas des doublons |
| Date « A OR B » | 309 | Dates A OR B | `analyser_date` |
| Date julienne | 7 | Dates juliennes | non corrigé : trop rare |
| Jour et mois sans année | 73 | Dates sans année | non corrigé : pas de date utilisable |
| Date illisible (faute de frappe, année à 2 chiffres ou « ?? ») | 21 | Dates illisibles | non corrigé : erreur à signaler |
| Année impossible | 14 (13 années différentes) | Années impossibles | `analyser_date` |
| Naissance en `EVEN` seulement | 264 | Naissance en EVEN | `EVEN_NAISSANCE` |
| `EVEN` sans signification | 122 009 | EVEN sans sens | non corrigé : ignoré par le chargeur |
| `EVEN` de type Note avec date ou lieu | 2 016 | EVEN Note | non corrigé : texte libre |
| `DEAT` sans date | 120 839 | DEAT sans date | non corrigé : voulu (sens « décédé ») |
| Lieu commençant par « ?, , , » | 21 702 | Lieux '?, , ,' | `nettoyer_lieu` |
| Lieu avec composantes vides au milieu | 4 629 | Lieux vides au milieu | `nettoyer_lieu` |
| Lieu avec annotation | 3 381 | Lieux annotés | `nettoyer_lieu` (`commun/lieux.py`) |
| Date de baptême dans le lieu de naissance | 2 428 (1 760 récupérables) | Baptême dans lieu naissance | `date_bapteme` / `analyser_lieu` (`commun/lieux.py`), appliqué dans `donnees/personnes.py` |
| Lieu qui ressemble à une date / contient des chiffres | 2 330 / 1 240 | Lieux ~ dates, Lieux ~ chiffres | non corrigé : table `places`, sans effet sur le chargeur |
| Lieu écrit du grand au petit (« Acadie, Port-Royal ») | 435 lieux (16 284 événements) | Lieux ordre inverse | non corrigé : pas de table de lieux |
| Même lieu écrit de plusieurs façons (information) | 991 groupes | Lieux plusieurs écritures | non corrigé : pas de table d'alias |
| Lieu anglais et français (information) | 9 paires | Lieux anglais/français | non corrigé : pas de table d'alias |
| Élément de `places` qui n'est pas un lieu | 4 968 | Places non lieux | non corrigé : le chargeur lit les `PLAC` |
| Cimetière, hôpital, église comme lieu (information) | 2 128 | Places institutions | non corrigé : voulu |
| Coordonnées douteuses (`place_location`) | 21 | Coordonnées douteuses | non corrigé : à signaler |
| Événement avec un bloc `ADDR` (information) | 12 327 (0 sans `PLAC`) | Événements avec ADDR, ADDR sans PLAC | non corrigé : toujours accompagné d'un `PLAC` |
| Même événement deux fois avec deux dates | 28 | Événement en double | non corrigé : le chargeur garde le premier |
| Année seulement dans la note d'un événement sans date (information) | 797 | Année dans une note | non corrigé : texte libre |
| `CAUS Y` (information) | 44 070 | CAUS = Y | non corrigé : pas une cause |
| Personne parente d'elle-même | 1 | Son propre parent | non corrigé : erreur à signaler |
| Mari = épouse, couple en double | 0, 0 | Mari = épouse, Couple en double | — (rien à corriger) |
| Conjoint de sexe inattendu ou inconnu | 37 | Sexe du conjoint | non corrigé : erreur à signaler |
| Couple de même sexe | 8 | Couple même sexe | non corrigé : erreur à signaler |
| Famille sans mari / sans épouse | 401 / 1 854 | Famille sans mari / sans épouse | non corrigé : normal (information) |
| Famille de plus de 15 enfants | 86 | Famille > 15 enfants | non corrigé : à vérifier |
| Enfant né avant un parent | 25 paires (15 parents, 23 enfants) | Enfant avant parent | non corrigé : erreur à signaler |
| Parent de moins de 15 ans à la naissance | 101 paires (63 parents, 94 enfants) | Parent < 15 ans | non corrigé : erreur à signaler |
| Mère de plus de 50 ans / père de plus de 70 ans | 149 paires (80 mères, 149 enfants) / 53 paires (26 pères, 53 enfants) | Mère > 50 ans, Père > 70 ans | non corrigé : erreur à signaler |
| Enfant né plus d'un an après le décès d'un parent | 117 paires (52 parents, 115 enfants) | Enfant après décès parent | non corrigé : erreur à signaler |
| Naissance après décès (certaine : la naissance commence après la fin de la période du décès) | 15 | Naissance>Décès | non corrigé : erreur à signaler |
| Âge au décès de plus de 120 ans | 7 | Âge improbable | non corrigé : erreur à signaler |
| Baptême avant la naissance | 9 (+ 3 lus dans le lieu) | Baptême avant naissance, Baptême lu avant naissance | non corrigé : erreur à signaler |
| Inhumation avant le décès | 47 | Inhumation avant décès | non corrigé : erreur à signaler |
| Marié à plus de 90 ans / à moins de 12 ans | 13 / 88 | Marié > 90 ans, Marié < 12 ans | non corrigé : erreur à signaler |
| Source « My Assumption » | 53 arbres (12 678 citations : la somme des lignes par arbre) | Citations My Assumption | non corrigé : à pondérer |
| Note qui est un journal d'import (information) | 10 arbres (71 785 journaux : la somme des lignes par arbre, soit 63,2 % des 113 600 fiches `NOTE` des arbres gardés) | Notes journal d'import | non corrigé : à ignorer |
| Note jamais citée (information) | 5 043 | Notes jamais citées | non corrigé : voulu |
| Note partagée entre arbres (≥ 80 caractères) (information) | 107 textes | Notes partagées | non corrigé : preuve possible |
| Même source et même page dans deux arbres (information) | 1 639 groupes | Même source et page | non corrigé : preuve possible |
| Source jamais citée | 4 388 sur 6 978 | Sources jamais citées | non corrigé : voulu |
| Titre de source écrit de plusieurs façons (information) | 56 groupes | Titres de sources | non corrigé : à regrouper par volume |

« Erreur à signaler » veut dire que la donnée est fausse dans la base : on ne la devine pas dans le
chargeur, on la rapporte au Centre acadien. Les lignes « (information) » et les paires à vérifier ne sont pas
toutes des erreurs. Les nombres des deux dernières lignes sources du tableau (« My Assumption », journaux d'import)
sont des sommes : le résumé du script donne une ligne par arbre (53 et 10), le détail par arbre est dans
`erreurs_a_corriger.txt`.

## 1. Arbres copiés ou écrasés

La base a 69 arbres, dont quatre à écarter (liste dans `ARBRES_IGNORES`, `donnees/noms.py`, comparée
sans tenir compte de la casse) :

- `FAMILLES.ACADIENNES` (71) : copie d'AMIRAULT + BABIN + ALLAIN, mêmes `_UID`.
- `babin_test` (72) : copie d'essai de BABIN. Son nom est en minuscules dans `wt_gedcom`.
- `MY_PROJECT` (70) : projet d'essai (export Gramps), de 483 personnes.
- `HANKINSON` (39) : écrasé par le fichier de HARRINGTON lors d'un import manuel du 2025-03-18, donc
  203 personnes identiques à celles de HARRINGTON (40). On garde HARRINGTON. Les données de HANKINSON
  ne sont pas dans le dump : il faut les redemander (export du 1er mars 2025 ou sauvegarde plus ancienne).

**Statistiques.** La vérification *Arbres copiés* compte les `_UID` partagés par paire d'arbres (seuil
50) et trouve 6 paires : AMIRAULT–FAMILLES.ACADIENNES (4 515), BABIN–FAMILLES.ACADIENNES (1 912),
BABIN–babin_test (1 912), ALLAIN–FAMILLES.ACADIENNES (483), FAMILLES.ACADIENNES–babin_test (1 912),
HANKINSON–HARRINGTON (203). C'est la seule vérification qui regarde aussi les arbres ignorés. Sur
`webtree-testing.sql`, il n'y a aucune autre paire d'arbres avec des `_UID` en commun.

**Exemple.** `AMIRAULT` et `FAMILLES.ACADIENNES` ont les mêmes 4 515 `_UID`.

**Vérification :** *Arbres copiés*. **Correction :** `ARBRES_IGNORES` et `ids_arbres_ignores`
(`donnees/noms.py`), utilisés par `charger_personnes` et `instantane_depuis_base`. Les scripts de
`pipeline` peuvent les inclure avec `--inclure-ignores` (pour `genealogie-erreurs`).
Le fait que HANKINSON ait été écrasé est à signaler à la personne qui gère le site.

## 2. Identifiants trompeurs

Rien à corriger dans les données : ce sont des champs qu'il ne faut pas prendre pour des identités.

- **`_UID`** (sur 65 % des fiches) ne relie pas une même personne entre des arbres construits
  séparément : les 7 113 `_UID` présents dans plus d'un arbre viennent tous des copies du point 1.
- **`REFN`** est un compteur par arbre (`1056`, `4416`…), pas une identité.
- **Codes soundex** (`n_soundex_*`, `p_*_soundex`) : faits pour l'anglais, sans les lettres accentuées
  (« Cécile » donne le code de « Ccile »), vides pour `@P.N.` et `@N.N.` ; 18 lignes de noms portent
  des codes d'autres noms. (Mesures de `DATASET_NOTES.md`, non recalculées par le script.)
- Les xrefs (`@I123@`) ne sont uniques que dans un arbre : la clé d'une personne est `(arbre, xref)`.

**Vérification :** aucune. **Correction :** non corrigé, par construction : la bibliothèque identifie
une personne par `(tree_id, person_id)` et ne se sert ni de `_UID` ni de `REFN`.

## 3. Noms

`wt_name.n_type` vaut toujours `NAME` (pas de `_MARNM` ni `_AKA`) et seulement 41 personnes ont deux
lignes de nom. Les autres noms (« dit », entre parenthèses) sont dans `n_full` : 10,3 % des noms ont un
« dit », 5 % de ceux-ci en listent plusieurs (mesures de `DATASET_NOTES.md`). Ce n'est pas un
problème de saisie : le chargeur et `commun/variantes.py` s'en occupent.

### 3.1 Nom de famille `@N.N.` (440) et prénom `@P.N.` (351)

WebTrees écrit `@N.N.` quand le nom de famille est inconnu et `@P.N.` quand c'est le prénom. Ce n'est pas
un nom : deux personnes `@P.N. Gaudet` ne se ressemblent pas plus qu'elles ne le devraient. Les noms
bouche-trou reviennent dans plusieurs arbres : 83 noms sont dans plus d'un arbre (350 personnes, d'après
le relevé précédent).

**Exemple.** `@P.N. GAUDET` : prénom `@P.N.`, nom de famille GAUDET.

**Vérifications :** *Noms de famille @N.N.*, *Prénoms @P.N.*. **Correction :** `NOMS_INCONNUS` (`commun/noms.py`,
avec `@N.N.`, `@P.N.`, `? SANS NOM` et `?`) ; `normaliser_nom` retire ces marques de `nom_norm`, et le
chargeur (`_partie_nom`, `charger_personnes`) les traite comme un nom absent. Avant cette correction,
la constante ne contenait que `@P.N.` et `@N.M.` (qui n'existe pas dans la base) : les 440 `@N.N.`
passaient comme de vrais noms (« marie n n »).

### 3.2 Prénom de remplacement (689)

Des prénoms qui n'en sont pas : « anonyme » (657), « unknown » (9), « ? » (7), « anonyne » (4, faute de frappe),
« anonymes » (2), « non identifiée » (2), « épouse non identifiée » (2), et un cas chacun de « anonymous »,
« non identidiée », « père inconnu », « fille (filia) », « inconnue » et « inconnu » : 689 au total.
Seule la valeur entière du prénom compte (casse ignorée) : « Fille » ou « Anonymes » dans un vrai nom ou prénom
restent des noms, et les mentions comme « anonyme (amérindienne) » ne sont pas retirées.

**Vérification :** *Prénoms de remplacement*. **Correction :** `PRENOMS_INCONNUS` (`commun/noms.py`),
appliqué par `_partie_nom(..., donnee="prenom")`. Dans `retirer_inconnus`, seuls les mots seuls
(« anonyme », « unknown »...) sont retirés du nom complet (`_MOTS_PRENOM_INCONNU`). Sans prénom du tout (champ vide) : 0 cas (*Prénoms vides*).

### 3.3 Noms avec des chiffres (6) et numéros de génération (10)

Une date ou un numéro collé dans le nom : `Paulette Rose d'E4ON`, `Kesk8a @N.N.`, `Eva OSBORNE 2`, `Edmond Bénédict (Benoît0 ROBICHAUD`
(6 cas, vérification *Noms ~ chiffres*, **non corrigé : erreur à signaler**). Dix autres noms n'ont qu'un numéro de
génération (`Nicolas Babineau 1er`, `Jacques Amirault 3ième`, `Jean-Baptiste Clermont 1st Le Marquis`, `2nd`, `2e`) : c'est
normal, pas une erreur ; ils sont comptés à part (*Noms avec numéro de génération*, information) et `RE_NUMERAUX`
(`commun/noms.py`) écarte les ordinaux des prénoms.
Avant la séparation, les 16 noms étaient comptés ensemble.

### 3.4 Même nom et même année de naissance deux fois dans un arbre (826 groupes)

Il y a 826 groupes (environ 1 720 fiches) de même nom normalisé et de même année de naissance dans un arbre (noms
bouche-trou comme « anonyme » ou `@N.N.` écartés). **Presque tous sont des homonymes** : pour 803 groupes (1 672 fiches),
toutes les fiches ont des parents connus et différents (cousins du même nom), donc ce ne sont pas des doublons
(*Homonymes, parents différents*, information). Seuls **23 groupes (49 fiches)** sont des doublons possibles : 10 ont les
mêmes parents, 13 ont au moins une fiche sans parent connu (*Même nom + naissance*). Une première version comptait 872
groupes en mélangeant tout : 837 d'entre eux avaient en fait des parents différents.

**Exemple.** `marie anne amirault (n. 1760) : I0206, I0208 [mêmes parents]` (arbre 2).

**Vérifications :** *Même nom + naissance* (doublons possibles), *Homonymes, parents différents* (information).
**Correction :** non corrigé : les doublons possibles à l'intérieur d'un arbre sont à vérifier puis à signaler ;
l'appariement du projet les traite comme des paires ordinaires.

### 3.5 Nom de famille tronqué par un point (44)

Des noms coupés et terminés par un point : « PROV. », « LEVAS. », « Marguerite La Madel. ». Les initiales seules
(« M. ») et « Jr. » / « Sr. » ne comptent pas.

**Vérification :** *Noms de famille tronqués*. **Correction :** non corrigé : erreur à signaler (on ne devine pas
le nom entier).

### 3.6 Barre oblique inverse dans le nom (27)

`1 NAME Georgene /WHITE\RAMEY/` : deux noms de famille séparés par `\`. On la trouve seulement dans le GEDCOM de la fiche
(la table `name` ne l'a pas). Elle sépare aussi des prénoms (`'Anaïs\Anésie'`).

**Vérification :** *Noms avec \*. **Correction :** non corrigé : seulement dans le GEDCOM, que le chargeur ne relit pas
pour les noms.

### 3.7 Nom de famille ou prénom répété (22 et 2)

Le nom de famille est aussi le dernier prénom (`Walter Trask` / `Trask`, 22), ou le même prénom deux fois de suite
(`Marie Marie LEBLANC`, `May May`, 2). Les initiales répétées (`J. J.`) ne comptent pas, ni les répétitions dans les
parenthèses des surnoms (`Joseph Patient (Jean Patient)`).

**Vérifications :** *Nom de famille dans prénoms*, *Prénoms répétés*. **Correction :** non corrigé : erreur à signaler.

### 3.8 Nom de famille à une lettre d'un nom courant (38) (information)

Un nom de famille porté par une seule personne, à une lettre près d'un nom de 500 personnes ou plus (`COMAU` /
COMEAU, `SAULNIR` / Saulnier, `Ducet` / Doucet). Beaucoup sont des fautes de frappe, mais certains sont de vrais noms
(`Sabin` / Babin, `Herbert` / Hébert, `Richards` / Richard) : on ne corrige pas par distance d'édition.

**Vérification :** *Noms de famille proches*. **Correction :** non corrigé : à vérifier à la main.

### 3.9 Sexe contraire au prénom (41) (information)

Un premier prénom porté par au moins 200 personnes, dont 99 % ou plus du même sexe, et une personne de l'autre sexe
(« Joseph Mignault » inscrit F). La liste est une information à vérifier à la main, pas une liste d'erreurs : « Jean »
pour une femme (prénom de femme en anglais) et « Marie » comme premier élément du nom composé d'un homme (« Marie Joseph »)
sont d'un usage normal et ne sont plus comptés (47 cas de moins que les 88 de la première version).

**Vérification :** *Sexe contraire au prénom*. **Correction :** non corrigé : à vérifier à la main.

## 4. Dates

Les dates suivent GEDCOM (mois anglais, `ABT`/`BEF`/`AFT`/`BET`). Sur 346 413 lignes datées (arbres
gardés), 410 ne sont pas lues par `analyser_date` (`commun/dates.py`) :

| Cas | Nombre | Détail | Vérification |
| --- | ---: | --- | --- |
| « A OR B » | 309 | BIRT 170, MARR 59, BAPM 49, DEAT 28 | Dates A OR B |
| Jour et mois sans année | 73 | BIRT 32, MARR 31, DEAT 5, BAPM 3, BURI 2 | Dates sans année |
| Calendrier julien `@#DJULIAN@` | 7 | BIRT 6, DEAT 1 | Dates juliennes |
| Fautes de frappe, années à 2 chiffres ou avec « ?? » | 21 | « 12 OCR 1888 », « APRÈS 1950 », « 17 0 CT 1916 », « 5 JAN 19 », « 16 MAY 19?? » | Dates illisibles |

**Exemples.** `1700 OR 1701` ; `12 MAR` ; `@#DJULIAN@ 3 MAR 1700`. Une année à 2 chiffres ou avec « ?? » (`5 JAN 19`,
`16 MAY 19??`, 6 cas) est comptée dans les dates illisibles, pas dans « sans année » (qui en avait 79).

**Années impossibles (14 cas, 13 années différentes).** Années hors de 1400..(année courante + 1), ou mois > 12 : 21, 19 (deux fois), 150,
186, 196, 1014, 1363, 2906, 2935, 2937, 2940, 2964, 2977 (dans la table `dates`).

**Vérifications :** *Années impossibles* (la table `dates`) et les quatre ci-dessus (le GEDCOM brut :
les dates illisibles n'ont pas de ligne dans la table `dates`).
**Correction :** pour « A OR B » et les années hors limites : `analyser_date` (`commun/dates.py`).
« A OR B » est lue comme « environ » la plus ancienne des deux dates (comme `ABT`). Une année hors de
`ANNEE_MIN`..`ANNEE_MAX` (`annee_plausible`) donne `None` : la date est ignorée plutôt que fausse ; le
chargeur applique la même borne aux années de la table `dates` (`SQL_ANNEE`).
Dates juliennes, sans année, fautes de frappe : non corrigé (trop rares ; sans année, il n'y a rien
d'utilisable).

## 5. Événements

### 5.1 Naissance seulement en `EVEN` (264)

Des personnes qui n'ont pas de `BIRT` mais un `1 EVEN` dont le `TYPE` est `BirthIlleg` (241),
`Stillborn` (21) ou `Birth-Covt` (2) : c'est leur naissance, mais elle n'est pas lue comme telle.

**Exemple.** `1 EVEN` / `2 TYPE BirthIlleg` / `2 DATE 1800`, et aucun `1 BIRT`.

**Vérification :** *Naissance en EVEN*. **Correction :** `EVEN_NAISSANCE` et `naissance_even` (`commun/gedcom.py`),
appliqués dans `_charger_arbre` quand la personne n'a pas de naissance datée. Limite : l'année de
naissance vue par les proches (`_naissances_lot`) vient encore seulement de la table `dates`.

### 5.2 `EVEN` sans signification (122 009) (information)

Restes du logiciel d'origine : `TYPE ChildParent` (55 173), `TYPE _FIL` avec `EVEN LEGITIMATE_CHILD`
(47 332), `TYPE _UST` (19 504). Ce ne sont pas des événements. Il y a aussi des `EVEN` utiles (`Annulment`, `Common-law`).

**Vérification :** *EVEN sans sens*. **Correction :** non corrigé : le chargeur ne lit que
`FAITS_PERSONNE` (`donnees/personnes.py`) et ignore les `EVEN`.

### 5.3 `EVEN` de type Note avec date ou lieu (2 016)

Du texte libre qui contient parfois un vrai événement. **Vérification :** *EVEN Note*. **Correction :**
non corrigé : trop varié pour être lu automatiquement.

### 5.4 `DEAT` sans date (120 839) (information)

Presque toutes les fiches ont un `1 DEAT` ; seules 14 % ont une date. Un `DEAT` nu veut seulement dire
« décédé ». Il ne faut donc pas compter les `DEAT` pour savoir qui est mort à une date connue.

**Vérification :** *DEAT sans date*. **Correction :** non corrigé : voulu ; on regarde la date, pas la présence.

### 5.5 Événements avec un bloc `ADDR` (12 327) (information)

Un `2 ADDR` avec `3 CITY`, `3 STAE`, `3 CTRY` sous un événement : mariage 3 499, naissance 3 228, baptême 2 229,
décès 1 904, inhumation 1 138, `EVEN` 306, autres 23 (`OCCU` 10, `ORDN` 6, `ADOP` 2, `ANUL` 2, `NATU`, `RETI` et `DIV` 1 chacun). Le chargeur lit seulement `PLAC`. **Aucun de ces événements n'est sans `PLAC`**
(0 sur 12 327) : l'adresse répète le lieu (`PLAC Acadie, Port-Royal` avec `CITY Port-Royal`). Un repli sur `ADDR`
ne ferait donc rien gagner.

**Vérifications :** *Événements avec ADDR*, *ADDR sans PLAC*. **Correction :** non corrigé : sans objet.

### 5.6 Même événement deux fois avec deux dates (28)

Deux `BAPM` (18) ou deux `BURI` (10) sur la même fiche, avec des dates différentes (`BAPM : 23 OCT 1907 / 5 NOV 1907`,
une fois `10 FEB 1864 / 10 FEB 1964`). Les qualificatifs `ABT`/`BEF`/`AFT`/`EST`/`CAL` sont retirés avant de comparer
(`ABT 1850` et `1850` ne sont pas deux dates). Le chargeur garde le premier. Il n'y a ni double `BIRT` avec deux dates, ni double `DEAT`.

**Vérification :** *Événement en double*. **Correction :** non corrigé : on ne devine pas laquelle est juste.

### 5.7 Année seulement dans la note d'un événement sans date (797) (information)

Un événement sans `DATE` dont la note donne une année : `BIRT` avec « Selon Placide Gaudet, il est né en 1847 ». La note est
dans la fiche ou dans une note partagée. Des années qui n'en sont pas (pages, siècles) sont comptées aussi.

**Vérification :** *Année dans une note*. **Correction :** non corrigé : texte libre.

### 5.8 `CAUS Y` (44 070) (information)

La « cause » de l'événement est seulement « Y » : aucune vraie cause. **Vérification :** *CAUS = Y*.
**Correction :** non corrigé : sans objet.

## 6. Lieux

Le `PLAC` est du texte libre (11 519 chaînes différentes, 1 à 9 niveaux) : le même lieu s'écrit de
plusieurs façons, et seulement 20 à 30 % des événements en ont un.

### 6.1 Composantes vides au début (« ?, , , ») (21 702)

Un export a laissé des composantes vides : `?, , , , CANADA, Meteghan, Nouvelle-Écosse`. Par événement :
naissance 8 141, baptême 6 205, mariage 3 499, décès 2 091, inhumation 1 609, `EVEN` 155 (environ un
lieu rempli sur cinq).

**Vérification :** *Lieux '?, , ,'*. **Correction :** `nettoyer_lieu` (`commun/lieux.py`)
retire les composantes vides et « ? ». Les composantes vides **au milieu** (`Digby, , , , , Meteghan, Nouvelle-Écosse`)
sont 4 629 de plus (baptême 1 653, naissance 1 557, mariage 905, décès 258, inhumation 251, `EVEN` 5) ; vérification
*Lieux vides au milieu*, même correction.

### 6.2 Annotations dans le lieu (3 381)

Du texte qui n'est pas un lieu (sans compter les composantes vides ci-dessus), surtout au début : `âgé de 3 mois, Plympton…`, `né le 30 nov 1855,
paroisse St. Michel…`, `inhumée le 7 fév 1907`, du latin du registre (`natum`). Par événement :
naissance 2 527, décès 662, baptême 71, `EVEN` 63, inhumation 44, mariage 12, `OCCU` 2. Les débuts ajoutés au dernier relevé :
`àgé` et `¸agé` (fautes pour « âgé »), `il fut déporté…`, `lors de son mariage…`, `71 when she died`, `tué en guerre`,
`il avait 26 ans` (18 événements de plus). La vérification n'a plus de filtre à part : elle signale tout lieu que `nettoyer_lieu` change (hors
composantes vides ou « ? », comptées en 6.1), comme le chargeur ; elle ajoute 31 événements que l'ancien filtre manquait (`Il était charpentier`,
`décédée de la variole, Québec`). Tout ce qui lit le texte
du lieu (comparaison, plongements, invites) voit ces annotations, et changer les dates ne les change pas.

**Vérification :** *Lieux annotés*. **Correction :** `nettoyer_lieu` (`commun/lieux.py`), appliquée aux
lieux d'événements et de mariages dans `donnees/personnes.py` ; s'il ne reste rien, le lieu est absent.

### 6.3 Date de baptême dans le lieu de naissance (2 428)

Dans le lieu de naissance : `baptisé le 17 nov 1913, Doucetteville, comté de Digby`. 1 760 ont une année
et sont donc récupérables ; 668 n'en ont pas (« baptisé le 16 août », « le même jour ») ou sont douteux.
Pour 3 personnes, le baptême ainsi lu est plus d'un an avant la naissance enregistrée.

**Vérifications :** *Baptême dans lieu naissance*, *Baptême lu avant naissance*. **Correction :**
`date_bapteme` et `analyser_lieu` (`commun/lieux.py`), appliqués dans `donnees/personnes.py`
(`_charger_arbre`) : la date remplit `BAPM` seulement si la personne n'en a aucun de daté.

### 6.4 Lieux de la table `places` qui ressemblent à des dates (2 330) ou ont des chiffres (1 240)

`wt_places.p_place` ne contient que des composantes de lieux (pas les `PLAC` complets). Un lieu comme
comme « Grand-Pré 1755 » y est une erreur de saisie.

**Vérifications :** *Lieux ~ dates*, *Lieux ~ chiffres*. **Correction :** non corrigé : le chargeur lit
les `PLAC` du GEDCOM, pas cette table.

### 6.5 Lieu écrit du grand au petit (435 lieux, 16 284 événements)

Le GEDCOM écrit le plus petit lieu d'abord (`Meteghan, Digby, Nouvelle-Écosse`). Ici la première composante est un pays,
une province ou un comté et une autre ne l'est pas : `Acadie, Port-Royal` (1 065 événements), `CANADA, Abram's River,
Nouvelle-Écosse`. C'est 5,1 % des 8 449 lieux différents et 14,1 % des 115 466 événements qui ont un lieu. La mesure est prudente
(une courte liste de grandes divisions, comparée sans accents : « Massachusetts, Etats-Unis » n'est plus compté à l'envers). Un relevé à la main avait donné environ 24 % avec une autre définition : le
script ne le retrouve pas.

**Vérification :** *Lieux ordre inverse*. **Correction :** non corrigé : sans table de lieux, on ne sait pas lequel est la ville.

### 6.6 Le même lieu écrit de plusieurs façons (991 groupes) (information)

Accents, majuscules, traits d'union, « St / Ste / Saint », « comté de X » ou « X » seul. La clé de regroupement (`_cle_lieu`)
efface accents, majuscules, traits, « comté de » et « County ». Plus grands groupes :

| Groupe | Écritures | Événements |
| --- | ---: | ---: |
| Sainte-Anne-du-Ruisseau, (comté de) Yarmouth, Nouvelle-Écosse | 7 | 6 669 |
| Pointe-de-l'Église, (comté de) Digby | 4 | 3 039 |
| Meteghan, (comté de) Digby | 4 | 3 014 |
| paroisse Saint-Michel, Wedgeport | 3 | 2 757 |
| Saulnierville, (comté de) Digby | 2 | 2 690 |
| Port-Royal / Port Royal, Acadie | 2 | 2 408 |
| Plympton, (comté de) Digby | 3 | 2 192 |
| Saint-Bernard, Digby (`St. bernard`, `Saint Bernard`…) | 5 | 2 131 |

**Anglais et français (9 paires connues).** Salmon River 3 774 / Rivière-aux-Saumons 1 597 ; Church Point 132 /
Pointe-de-l'Église 5 530 ; Lower East Pubnico 13 / Pubnico-Est 133 ; West Pubnico 33 / Pubnico-Ouest 2 167 ; Nova Scotia
4 783 / Nouvelle-Écosse 84 435 ; New Brunswick 27 / Nouveau-Brunswick 615 ; United States 210 / États-Unis 3 675 ;
England 9 / Angleterre 133 ; Louisiana 44 / Louisiane 738 (nombre d'événements dont le lieu a cette composante, pas le nombre de lieux différents). La liste est un
exemple (`PAIRES_ANGLAIS_FRANCAIS`), pas une table d'alias.

**Attention : ne pas fusionner par distance d'édition.** Yarmouth / Dartmouth, Acadie / Tracadie et Pubnico-Est /
Pubnico-Ouest sont à une ou deux lettres d'écart mais sont des lieux différents. Un regroupement sûr passe par une clé sur
la forme (ci-dessus) ou par une table d'alias faite à la main.

**Vérifications :** *Lieux plusieurs écritures*, *Lieux anglais/français*. **Correction :** non corrigé : pas de table d'alias.

### 6.7 Éléments de `places` qui ne sont pas des lieux (4 968) ; institutions (2 128)

Dans `wt_places`, des éléments qui sont des annotations (`baptisé le 23 mai 1705`, `âgée de 64 ans`, « ? ») : ce sont des
erreurs de saisie. D'autres sont un cimetière, un hôpital, une église ou un salon funéraire (`Yarmouth Regional Hospital`,
`St. Peter's Roman Catholic Church Cemetery`) : des lieux précis, pas des villes, qui changent la hiérarchie (information). « Convent » seul est une ville de Louisiane, pas un couvent : il n'est pas compté.

**Vérifications :** *Places non lieux*, *Places institutions*. **Correction :** non corrigé : le chargeur lit les `PLAC` du
GEDCOM, que `nettoyer_lieu` nettoie déjà.

### 6.8 Coordonnées douteuses (21)

Dans `wt_place_location` (41 652 lieux avec coordonnées) : latitude négative ou impossible, longitude exactement 0, longitude
positive pour un lieu d'Amérique du Nord. Les lignes :

| id | Lieu | Latitude ; longitude | Problème |
| ---: | --- | --- | --- |
| 1 | FRANCE | 46,0977 ; 0,0 | longitude 0 |
| 2033 | Port-Royal | −65,5153 ; 44,7417 | permutées (devraient être 44,74 ; −65,52) |
| 23523 | Îles de la Madeleine, Quebec | −61,91 ; 0,0 | la longitude est dans la latitude, latitude manquante |
| 49801 | Basse-Normandie, FRANCE | −1,1485 ; 48,9519 | permutées |
| 51097 | Saint-Nicolas-près-Granville, Manche | 488 355 ; −1,5672 | latitude impossible (48,8355 avec la virgule déplacée ?) |
| 16073 | Fort McMurray, Alberta | 13,0 ; 56,728 | latitude fausse, longitude positive |
| 49865, 49964, 50072, 50099, 50373, 50459, 50533, 50556, 51237, 51354, 51355, 51372, 51557, 51600, 51701 | 15 communes du Calvados et de l'Orne | 48,5 à 49,3 ; 0,0 | longitude 0 (valeur manquante) |

**Vérification :** *Coordonnées douteuses*. **Correction :** non corrigé : à signaler ; la bibliothèque ne lit pas les coordonnées.

## 7. Familles et liens

Au plus un `FAMC` par personne ; `PEDI` vaut `birth` sauf 9 `adopted`. Sur 58 051 familles gardées,
9 n'ont aucun conjoint (champ vide, pas `NULL` dans la base).

| Problème | Nombre | Vérification |
| --- | ---: | --- |
| Personne enfant et mari/épouse de la même famille | 1 | Son propre parent |
| Mari = épouse | 0 | Mari = épouse |
| Même couple dans deux familles | 0 | Couple en double |
| Mari de sexe F (4) ou inconnu (13) ; épouse de sexe M (4) ou inconnu (16) | 37 | Sexe du conjoint |
| Deux conjoints du même sexe | 8 | Couple même sexe |
| Famille sans mari / sans épouse (information) | 401 / 1 854 | Famille sans mari / Famille sans épouse |
| Famille de plus de 15 enfants | 86 | Famille > 15 enfants |

La première étude comptait 9 « mari = épouse » et 10 « couples en double » : il s'agissait probablement des 9 familles
sans conjoint du tout, dont les deux champs sont vides (le script ne les compte plus). Une fois ces familles écartées, il n'en reste
aucun.

**Corrections :** non corrigé : les erreurs de lien sont à signaler. Le chargeur lit les familles
telles quelles ; une famille sans mari ou sans épouse est normale (un seul parent connu).

## 8. Cohérence des dates entre personnes

Mesures sur les années (la naissance de chaque personne et celle de ses parents). Les vérifications entre un parent et un
enfant comptent des **paires** (une ligne par parent et par enfant) : un même parent ou un même enfant peut revenir. Le
résumé du script donne aussi les parents et les enfants distincts (colonne `detail`).

| Problème | Paires | Personnes distinctes | Vérification |
| --- | ---: | --- | --- |
| Enfant né avant la naissance d'un parent | 25 | 15 parents, 23 enfants | Enfant avant parent |
| Parent de moins de 15 ans à la naissance (dont 62 de moins de 12 ans) | 101 | 63 parents, 94 enfants | Parent < 15 ans |
| Mère de plus de 50 ans | 149 | 80 mères, 149 enfants | Mère > 50 ans |
| Père de plus de 70 ans | 53 | 26 pères, 53 enfants | Père > 70 ans |
| Enfant né plus d'un an après le décès d'un parent (60 paires avec le père, 57 avec la mère) | 117 | 52 parents, 115 enfants | Enfant après décès parent |

Les autres vérifications comptent des personnes :

| Problème | Nombre | Vérification |
| --- | ---: | --- |
| Naissance certainement après le décès | 15 | Naissance>Décès |
| Âge au décès de plus de 120 ans | 7 | Âge improbable |
| Baptême plus d'un an avant la naissance | 9 | Baptême avant naissance |
| Année d'inhumation avant l'année du décès | 47 | Inhumation avant décès |
| Marié à plus de 90 ans | 13 | Marié > 90 ans |
| Marié à moins de 12 ans (mariage avant la naissance compris) | 88 | Marié < 12 ans |

Une date incomplète (« 1933 », « MAR 1933 ») couvre une période. *Naissance après décès* ne signale que les cas où le premier
jour possible de la naissance est après le dernier jour possible du décès (`d_julianday1` de la naissance contre
`d_julianday2` du décès) : la naissance « 5 MAR 1933 » contre un décès « 1933 » n'est plus signalée (avec l'ancienne règle, 11 des 26 cas
étaient de ce genre : 26 → 15). *Âge improbable* prend de même l'écart le plus court (7, sans changement).

Le compte des parents de moins de 15 ans, avec les enfants nés avant leur parent, serait de 126 (87
de moins de 12 ans) : ces derniers sont comptés à part ci-dessus.

**Exemple.** `enfant n. 1690, mari I1 n. 1700`.

**Correction :** non corrigé : on ne devine pas quelle date est fausse. À signaler au Centre acadien .

## 9. Sources

- 343 308 citations (`SOUR`) vers 7 537 sources ; les sources sont par arbre (`@S12@` ne veut rien
  dire ailleurs), mais 541 titres reviennent dans plusieurs arbres.
- La « source » **« My Assumption, personnel du Centre acadien »** (12 678 citations dans 53 arbres : la somme des 53 lignes par arbre du script) est
  une déduction du personnel, pas un document : un fait qui ne cite qu'elle est plus faible.
- `person_comparisons` (29 980 paires entre arbres) a été produite par un appariement sur le nom
  normalisé identique : toutes ses paires s'accordent sur le nom, ce n'est pas une vérité terrain.
  `person_comparisons0` et `person_comparisons1` en sont d'anciennes copies : utiliser la plus récente.

**Vérification :** *Citations My Assumption* (le nombre par arbre). **Correction :** non corrigé : à
pondérer par la personne qui utilise la donnée.

### 9.1 Notes

Les notes sont des fiches `NOTE` de la table `other` (113 600 sur les arbres gardés), reliées aux personnes et aux
événements par des renvois `NOTE @N12@` (fiche ou événement).

- **Journaux d'import (71 785 sur 113 600, soit 63,2 %).** 113 600 est le nombre de fiches `NOTE` de la table `other` dans
  les arbres gardés ; 71 785 est la somme des 10 lignes par arbre du script (« 9 418 journaux sur 10 550 notes »…). Des notes créées par l'import Gramps : « Records not imported
  into INDI (individual) Gramps ID 50 : Line ignored as not understood… » (ou « Enregistrements non importés… »). Elles
  viennent de 10 arbres (de 2 130 à 13 457 par arbre) et ne disent rien sur la personne. **À ignorer.** Vérification :
  *Notes journal d'import*.
- **Renvois.** Tous les renvois de notes du GEDCOM (36 763 distincts, dont 36 726 sous un événement) ont une ligne `NOTE`
  dans `link`, y compris au niveau de l'événement : 0 renvoi absent (*Renvois de notes absents*). Un relevé à la main
  disait que les notes d'événement n'étaient que dans le GEDCOM : ce n'est pas vrai.
- **Notes jamais citées : 5 043** (hors journaux d'import), des notes que ni `link` ni une fiche ne citent (*Notes jamais
  citées*, information).
- **Notes partagées entre arbres : 107 textes** d'au moins 80 caractères (hors copies), 366 notes en tout ; surtout des
  notes de source (`_subq`, `_bibl`) ou « Selon… » copiées d'un arbre à l'autre (*Notes partagées*, information) : elles
  disent que deux arbres citent la même chose.

**Correction :** non corrigé : à filtrer par la personne qui utilise les notes (les journaux d'import d'abord).

### 9.2 Sources citées, jamais citées, écrites de plusieurs façons

- **Jamais citées : 4 388 sources sur 6 978** (63 %), vérifiées dans `link` **et** dans le GEDCOM des personnes et des
  familles (*Sources jamais citées*). Par exemple, `Stephen White, Dictionnaire généalogique…` est dans de nombreux arbres sans être citée.
- **Écrites de plusieurs façons : 56 titres** (accents, majuscules, ponctuation : `1871 recensement` / `1871 Recensement`).
  La clé garde les chiffres, donc deux volumes (`vol. 1`, `vol. 2`) ou deux années ne sont pas regroupés (*Titres de
  sources*, information). Il y a aussi des titres vides (`"" ( , ).`) : des sources sans titre.
- **Même source, même page, même fait, dans deux arbres : 1 639 groupes** (`(titre, page, fait)`, hors copies), avec
  228 088 paires de fiches de deux arbres différents, dont 696 avec la même date (*Même source et page*). Preuve que deux
  fiches parlent du même événement, utile pour trouver des doublons. Les 228 088 paires sont une borne haute : quelques
  pages très citées (par exemple « registre #2 ») donnent des groupes de plusieurs centaines de fiches ; les 696 paires avec
  la même date sont la preuve la plus forte.

**Correction :** non corrigé : information pour l'appariement, pas une erreur à corriger.

## Constats écartés ou différents du relevé à la main

Un premier relevé (avec de petits modèles de langage) avait donné d'autres chiffres. Ceux du script font foi :

| Constat du relevé | Script | Pourquoi |
| --- | --- | --- |
| « née » dans environ 120 noms de femmes | 5 | « née » se trouvait dans « Irenée » : seuls 5 noms ont le mot (`DEVEAU née Muise`). Pas gardé. |
| Prénom répété, 28 | 4 | Les autres sont des répétitions dans des surnoms entre parenthèses (`Joseph Patient (Jean Patient)`). |
| Nom de famille tronqué, environ 50 | 44 | Les initiales seules (`M.`, `S.`) sont écartées. |
| Typos à une lettre d'un nom courant, 56 | 38 | Une seule personne par variante, nom courant de 500 personnes ou plus. |
| « Comté de Digby, Gloucester, Massachusetts, ÉTATS-UNIS » : 7 109 | 1 événement (125 avec « Gloucester ») | Le chiffre venait sans doute d'une autre table (`placelinks`). |
| Hiérarchie mélangée dans 24 % des lieux | 14,1 % des événements, 5,1 % des lieux différents | Définition plus étroite (liste de grandes divisions). |
| Notes d'événement seulement dans le GEDCOM, environ 30 000 de plus que `link` | 0 absent | Tous les renvois sont dans `link`. |
| Même source et page dans deux arbres : 34 952 paires, 287 avec la même date | 228 088 paires, 696 avec la même date | Définition différente (ici : toutes les paires de fiches de deux arbres pour un même `(titre, page, fait)`). |
| Journaux d'import, environ 63 % des notes | 63,2 % | Confirmé. |
| Sources jamais citées, 4 388 sur 6 978 | 4 388 sur 6 978 | Confirmé, aussi dans le GEDCOM des familles. |
| `ADDR` | 12 327, **0 sans `PLAC`** | Un repli sur `ADDR` ne servirait à rien. |

## Vérifier avec un autre dump

Lancer `genealogie-erreurs --parquet DOSSIER` (ou sur la base MariaDB, sans option) et comparer le résumé
à celui du haut de ce document (le code de sortie est 1 si une vérification a planté). La section « Résumé » suit les noms de la sortie du script.
Les chiffres des points 2 et 3 (soundex, « dit », noms en double) et des sources viennent de
`DATASET_NOTES.md` ou d'un relevé antérieur et ne sont pas recalculés par le script.
