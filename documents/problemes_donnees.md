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

Le fichier `erreurs_a_corriger.txt` donne le résumé, puis les cas (les 2 000 premiers de chaque
vérification ; le résumé donne le total). Les lignes marquées « (information) » ne sont pas des
erreurs de saisie mais des particularités à connaître.

**Les noms des corrections.** Les corrections marquées « (branche `feat/lieux-propres`) » sont
écrites en parallèle sur cette branche ; le nom indiqué est celui prévu.

## Résumé

| Problème | Nombre | Vérification | Correction |
| --- | ---: | --- | --- |
| Arbres copiés ou écrasés | 6 paires d'arbres | Arbres copiés | `ARBRES_IGNORES` (`donnees/noms.py`) |
| `_UID`, `REFN`, soundex trompeurs | — | — | non corrigé : à ne pas utiliser |
| Nom de famille `@N.N.` | 440 | Noms de famille @N.N. | `NOMS_INCONNUS` (branche `feat/lieux-propres`) |
| Prénom `@P.N.` | 351 | Prénoms @P.N. | `NOMS_INCONNUS` (branche `feat/lieux-propres`) |
| Prénom de remplacement (« anonyme »…) | 675 | Prénoms de remplacement | `PRENOMS_INCONNUS` (branche `feat/lieux-propres`) |
| Noms avec chiffres | 16 | Noms ~ chiffres | non corrigé : erreur à signaler |
| Même nom et même naissance dans un arbre | 872 groupes | Même nom + naissance | non corrigé : doublons à signaler |
| Date « A OR B » | 309 | Dates A OR B | `analyser_date` (branche `feat/lieux-propres`) |
| Date julienne | 7 | Dates juliennes | non corrigé : trop rare |
| Jour et mois sans année | 79 | Dates sans année | non corrigé : pas de date utilisable |
| Date illisible (faute de frappe) | 15 | Dates illisibles | non corrigé : erreur à signaler |
| Année impossible | 14 | Années impossibles | `analyser_date` (branche `feat/lieux-propres`) |
| Naissance en `EVEN` seulement | 264 | Naissance en EVEN | `EVEN_NAISSANCE` (branche `feat/lieux-propres`) |
| `EVEN` sans signification | 122 009 | EVEN sans sens | non corrigé : ignoré par le chargeur |
| `EVEN` de type Note avec date ou lieu | 2 016 | EVEN Note | non corrigé : texte libre |
| `DEAT` sans date | 120 839 | DEAT sans date | non corrigé : voulu (sens « décédé ») |
| Lieu commençant par « ?, , , » | 21 702 | Lieux '?, , ,' | `nettoyer_lieu` (branche `feat/lieux-propres`) |
| Lieu avec annotation | 3 332 | Lieux annotés | `nettoyer_lieu` (`commun/lieux.py`) |
| Date de baptême dans le lieu de naissance | 2 428 (1 760 récupérables) | Baptême dans lieu naissance | `date_bapteme` / `analyser_lieu` (`commun/lieux.py`), appliqué dans `donnees/personnes.py` |
| Lieu qui ressemble à une date / contient des chiffres | 2 330 / 1 240 | Lieux ~ dates, Lieux ~ chiffres | non corrigé : table `places`, sans effet sur le chargeur |
| Personne parente d'elle-même | 1 | Son propre parent | non corrigé : erreur à signaler |
| Mari = épouse, couple en double | 0, 0 | Mari = épouse, Couple en double | — (rien à corriger) |
| Conjoint de sexe inattendu ou inconnu | 37 | Sexe du conjoint | non corrigé : erreur à signaler |
| Couple de même sexe | 8 | Couple même sexe | non corrigé : erreur à signaler |
| Famille sans mari / sans épouse | 401 / 1 854 | Famille sans mari / sans épouse | non corrigé : normal (information) |
| Famille de plus de 15 enfants | 86 | Famille > 15 enfants | non corrigé : à vérifier |
| Enfant né avant un parent | 25 | Enfant avant parent | non corrigé : erreur à signaler |
| Parent de moins de 15 ans à la naissance | 101 | Parent < 15 ans | non corrigé : erreur à signaler |
| Mère de plus de 50 ans / père de plus de 70 ans | 149 / 53 | Mère > 50 ans, Père > 70 ans | non corrigé : erreur à signaler |
| Enfant né plus d'un an après le décès d'un parent | 117 | Enfant après décès parent | non corrigé : erreur à signaler |
| Naissance après décès | 26 | Naissance>Décès | non corrigé : erreur à signaler |
| Âge au décès de plus de 120 ans | 7 | Âge improbable | non corrigé : erreur à signaler |
| Baptême avant la naissance | 9 (+ 3 lus dans le lieu) | Baptême avant naissance, Baptême lu avant naissance | non corrigé : erreur à signaler |
| Inhumation avant le décès | 47 | Inhumation avant décès | non corrigé : erreur à signaler |
| Marié à plus de 90 ans / à moins de 12 ans | 13 / 88 | Marié > 90 ans, Marié < 12 ans | non corrigé : erreur à signaler |
| Source « My Assumption » | 12 678 citations | Citations My Assumption | non corrigé : à pondérer |

« Erreur à signaler » veut dire que la donnée est fausse dans la base : on ne la devine pas dans le
chargeur, on la rapporte au Centre acadien.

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
« dit », 5 % de ceux-ci en listent plusieurs (mesures de `DATASET_NOTES.md`). C'est géré par
`noms_alternatifs` et `commun/variantes.py`, pas un problème de saisie.

### 3.1 Nom de famille `@N.N.` (440) et prénom `@P.N.` (351)

WebTrees écrit `@N.N.` quand le nom de famille est inconnu et `@P.N.` quand c'est le prénom. Ce n'est pas
un nom : deux personnes `@P.N. Gaudet` ne se ressemblent pas plus qu'elles ne le devraient. Les noms
bouche-trou reviennent dans plusieurs arbres : 83 noms sont dans plus d'un arbre (350 personnes, d'après
le relevé précédent).

**Exemple.** `@P.N. GAUDET` : prénom `@P.N.`, nom de famille GAUDET.

**Vérifications :** *Noms de famille @N.N.*, *Prénoms @P.N.*. **Correction :** `NOMS_INCONNUS` (branche
`feat/lieux-propres`) dans la construction des noms du chargeur. Attention : la constante actuelle de
`donnees/personnes.py` (`{"@P.N.", "@N.M."}`) écrit `@N.M.`, alors que la base contient `@N.N.` ;
`charger_personnes` (`donnees/noms.py`) a la même faute.

### 3.2 Prénom de remplacement (675)

Des prénoms qui n'en sont pas : « anonyme » (657), « unknown » (9), « ? » (7), « inconnue » (1),
« inconnu » (1).

**Vérification :** *Prénoms de remplacement*. **Correction :** `PRENOMS_INCONNUS` (branche
`feat/lieux-propres`). Sans prénom du tout (champ vide) : 0 cas (*Prénoms vides*).

### 3.3 Noms avec des chiffres (16)

Une date ou un numéro collé dans le nom. **Vérification :** *Noms ~ chiffres*. **Correction :** non
corrigé : erreur à signaler.

### 3.4 Même nom et même année de naissance deux fois dans un arbre (872 groupes)

Environ 1 800 fiches. Pour 22 groupes, les fiches ont les mêmes parents, donc ce sont presque
sûrement des doublons dans l'arbre. Les autres sont souvent des homonymes (cousins du même nom).

**Exemple.** `jean babin (n. 1750) : I0100, I0233` (identifiants inventés pour l'exemple).

**Vérification :** *Même nom + naissance*. **Correction :** non corrigé : les doublons à l'intérieur
d'un arbre sont à signaler ; l'appariement du projet les traite comme des paires ordinaires.

## 4. Dates

Les dates suivent GEDCOM (mois anglais, `ABT`/`BEF`/`AFT`/`BET`). Sur 346 413 lignes datées (arbres
gardés), 410 ne sont pas lues par `analyser_date` (`commun/dates.py`) :

| Cas | Nombre | Détail | Vérification |
| --- | ---: | --- | --- |
| « A OR B » | 309 | BIRT 170, MARR 59, BAPM 49, DEAT 28 | Dates A OR B |
| Jour et mois sans année | 79 | BIRT 34, MARR 34, DEAT 6… | Dates sans année |
| Calendrier julien `@#DJULIAN@` | 7 | BIRT 6, DEAT 1 | Dates juliennes |
| Fautes de frappe | 15 | « 12 OCR 1888 », « APRÈS 1950 », « 17 0 CT 1916 », « 20 JUNE (1851?) » | Dates illisibles |

**Exemples.** `1700 OR 1701` ; `12 MAR` ; `@#DJULIAN@ 3 MAR 1700`.

**Années impossibles (14).** Années hors de 1400..(année courante + 1), ou mois > 12 : 21, 19, 150,
186, 196, 1014, 1363, 2906, 2935, 2937, 2940, 2964, 2977 (dans la table `dates`). Le plus souvent un
chiffre de trop, ou un chiffre manquant.

**Vérifications :** *Années impossibles* (la table `dates`) et les quatre ci-dessus (le GEDCOM brut :
les dates illisibles n'ont pas de ligne dans la table `dates`).
**Correction :** pour « A OR B » et les années hors limites : `analyser_date` (`commun/dates.py`),
branche `feat/lieux-propres` (elle renvoie `None`, donc la date est ignorée plutôt que fausse).
Dates juliennes, sans année, fautes de frappe : non corrigé (trop rares ; sans année, il n'y a rien
d'utilisable).

## 5. Événements

### 5.1 Naissance seulement en `EVEN` (264)

Des personnes qui n'ont pas de `BIRT` mais un `1 EVEN` dont le `TYPE` est `BirthIlleg` (241),
`Stillborn` (21) ou `Birth-Covt` (2) : c'est leur naissance, mais elle n'est pas lue comme telle.

**Exemple.** `1 EVEN` / `2 TYPE BirthIlleg` / `2 DATE 1800`, et aucun `1 BIRT`.

**Vérification :** *Naissance en EVEN*. **Correction :** `EVEN_NAISSANCE` dans le chargeur (branche
`feat/lieux-propres`).

### 5.2 `EVEN` sans signification (122 009) (information)

Restes du logiciel d'origine : `TYPE ChildParent` (55 173), `TYPE _FIL` avec `EVEN LEGITIMATE_CHILD`
(47 332), `TYPE _UST` (19 504). Ce ne sont pas des événements. Un `EVEN` sur trois sur la base entière
est dans ce cas ; il y a aussi des `EVEN` utiles (`Annulment`, `Common-law`).

**Vérification :** *EVEN sans sens*. **Correction :** non corrigé : le chargeur ne lit que
`FAITS_PERSONNE` (`donnees/personnes.py`) et ignore les `EVEN`.

### 5.3 `EVEN` de type Note avec date ou lieu (2 016)

Du texte libre qui contient parfois un vrai événement. **Vérification :** *EVEN Note*. **Correction :**
non corrigé : trop varié pour être lu automatiquement.

### 5.4 `DEAT` sans date (120 839) (information)

Presque toutes les fiches ont un `1 DEAT` ; seules 14 % ont une date. Un `DEAT` nu veut seulement dire
« décédé ». Il ne faut donc pas compter les `DEAT` pour savoir qui est mort à une date connue.

**Vérification :** *DEAT sans date*. **Correction :** non corrigé : voulu ; on regarde la date, pas la présence.

## 6. Lieux

Le `PLAC` est du texte libre (11 519 chaînes différentes, 1 à 9 niveaux) : le même lieu s'écrit de
plusieurs façons, et seulement 20 à 30 % des événements en ont un.

### 6.1 Composantes vides au début (« ?, , , ») (21 702)

Un export a laissé des composantes vides : `?, , , , CANADA, Meteghan, Nouvelle-Écosse`. Par événement :
naissance 8 141, baptême 6 205, mariage 3 499, décès 2 091, inhumation 1 609, `EVEN` 155 (environ un
lieu rempli sur cinq).

**Vérification :** *Lieux '?, , ,'*. **Correction :** `nettoyer_lieu` (branche `feat/lieux-propres`).

### 6.2 Annotations dans le lieu (3 332)

Du texte qui n'est pas un lieu, surtout au début : `âgé de 3 mois, Plympton…`, `né le 30 nov 1855,
paroisse St. Michel…`, `inhumée le 7 fév 1907`, du latin du registre (`natum`). Par événement :
naissance 2 523, décès 647, baptême 71, inhumation 43, `EVEN` 42, mariage 6. Tout ce qui lit le texte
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
« Grand-Pré 1755 » ou « Pubnico 2 » y est une erreur de saisie.

**Vérifications :** *Lieux ~ dates*, *Lieux ~ chiffres*. **Correction :** non corrigé : le chargeur lit
les `PLAC` du GEDCOM, pas cette table.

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

La première étude comptait 9 « mari = épouse » et 10 « couples en double » : c'était les 9 familles
sans conjoint du tout, dont les deux champs sont vides. Une fois ces familles écartées, il n'en reste
aucun.

**Corrections :** non corrigé : les erreurs de lien sont à signaler. Le chargeur lit les familles
telles quelles ; une famille sans mari ou sans épouse est normale (un seul parent connu).

## 8. Cohérence des dates entre personnes

Mesures sur les années (la naissance de chaque personne et celle de ses parents) :

| Problème | Nombre | Vérification |
| --- | ---: | --- |
| Enfant né avant la naissance d'un parent | 25 | Enfant avant parent |
| Parent de moins de 15 ans à la naissance (dont 62 de moins de 12 ans) | 101 | Parent < 15 ans |
| Mère de plus de 50 ans | 149 | Mère > 50 ans |
| Père de plus de 70 ans | 53 | Père > 70 ans |
| Enfant né plus d'un an après le décès d'un parent (60 pères, 57 mères) | 117 | Enfant après décès parent |
| Naissance après décès | 26 | Naissance>Décès |
| Âge au décès de plus de 120 ans | 7 | Âge improbable |
| Baptême plus d'un an avant la naissance | 9 | Baptême avant naissance |
| Année d'inhumation avant l'année du décès | 47 | Inhumation avant décès |
| Marié à plus de 90 ans | 13 | Marié > 90 ans |
| Marié à moins de 12 ans (mariage avant la naissance compris) | 88 | Marié < 12 ans |

Le compte des parents de moins de 15 ans, avec les enfants nés avant leur parent, serait de 126 (87
de moins de 12 ans) : ces derniers sont comptés à part ci-dessus. Les mères de plus de 50 ans et les
pères de plus de 70 ans sont souvent des confusions entre deux femmes (ou hommes) du même nom, ou une
année fausse.

**Exemple.** `enfant n. 1690, mari I1 n. 1700`.

**Correction :** non corrigé : on ne devine pas quelle date est fausse. À signaler au Centre acadien ;
la comparaison de personnes (`commun/comparaison.py`) tolère déjà des écarts de dates.

## 9. Sources

- 343 308 citations (`SOUR`) vers 7 537 sources ; les sources sont par arbre (`@S12@` ne veut rien
  dire ailleurs), mais 541 titres reviennent dans plusieurs arbres.
- La « source » **« My Assumption, personnel du Centre acadien »** (12 678 citations dans 53 arbres) est
  une déduction du personnel, pas un document : un fait qui ne cite qu'elle est plus faible.
- `person_comparisons` (29 980 paires entre arbres) a été produite par un appariement sur le nom
  normalisé identique : toutes ses paires s'accordent sur le nom, ce n'est pas une vérité terrain.
  `person_comparisons0` et `person_comparisons1` en sont d'anciennes copies : utiliser la plus récente.

**Vérification :** *Citations My Assumption* (le nombre par arbre). **Correction :** non corrigé : à
pondérer par la personne qui utilise la donnée.

## Vérifier avec un autre dump

Lancer `genealogie-erreurs --parquet DOSSIER` (ou sur la base MariaDB, sans option) et comparer le résumé
à celui du haut de ce document. La section « Résumé » suit les noms de la sortie du script.
Les chiffres des points 2 et 3 (soundex, « dit », noms en double) et des sources viennent de
`DATASET_NOTES.md` ou d'un relevé antérieur et ne sont pas recalculés par le script.
