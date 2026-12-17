## Documentation
On manque de bonne documentation.

## Periode Estimée
On construit une periode estimée de la vie d'une personne en utilisant ses dates de naissance et de décès et de mariage et les chose comme ça. 
On le fait bizzarement maintenant. On crée une date de naissance estimée, mais pas un date de décès estimée. Mais quand on a une vrai date de naissance, on crée une date de décès estimée. Donc on devrait aussi le faire quand on estime la date de naissance (on ajour 40 ans ou qqch comme ça).

## Separation des script d'apparier et de comparer
On devrait separer la logique -- comparer_personnes.py devrait formuler le rapport complet entre deux individus. 
apparier_personnes.py devrait utiliser correspondances_noms.py pour obtenir tous les noms à examiner, puis utiliser comparer_personnes.py pour obtenir un rapport entre les deux. PUIS, mettre tout ça dans la base de données.

## Charger par lots 
Maintenant c'est plus lent -- pour chaque personne on charge les données reparti à 9 requêtes SQL. Donc pour 300 Marie LeBlanc, c'est 9*300 requêtes. Au lieu de 9 par lots. 

## Record Count
`SELECT COUNT(*) AS total_humans FROM wt_individuals;`
149553
`SELECT COUNT(*) AS total_name_records FROM wt_name;`
149594

## Faits
Il existe 12.000 noms dans la base qui sont partagés. Ça veut dire qu'il y a 12.000 noms qui ont plus d'une personne avec ce nom.
par exemple, il en existe 316 avec le nom Marie LeBlanc, répartis sur 42 arbres.

## * Securité
L'injection SQL avec les parameters ( si on prend un limite d'âge ou qqch, il faut assurer qu'il ne puisse pas être injecté )

## Les deuxièmes prénoms
Souvant, les filles avec le prénom "Marie" étaient appelées par leur deuxième prénom.
Donc, dans les archives, on manque les prénoms comme "Marie" parfois.
Ce serait bien de regarder tous les prénoms. Par exemple:

Si on avait deux personnes:

`Marie Louise LeBlanc` et `Louise Geneviève LeBlanc`

On voudrait comparer "Marie LeBlanc" et "Louise LeBlanc" (de M. L. LeBlanc) contre "Louise LeBlanc" and "Geneviève LeBlanc" pour identifier les personnes qui ont peut-être le même nom. Ici on trouverait que les deux peuvent être "Louise LeBlanc". Parce qu'elles partagent un nom, c'est possible qu'elles sont la même personne.

C'est plus clair avec cet exemple-ci:

Marie Alma Comeaux 
Alma Comeaux 

Ici on veux comparer "Marie Comeaux" et "Alma Comeaux" (de M. A. Comeaux) contre "Alma Comeaux", et on trouverait qu'elles sont toutes les deux "Alma Comeaux". 

Pour faire ça, on peut simplement examiner toutes les personnes qui ont un nom en commun avec cette personne (toutes les Marie LeBlanc, toutes les Alma LeBlanc)

## Quand les actes de mariage sont manquants

## Personnes qui sont les mêmes je pense :
Zacharie Agapit d'ENTREMONT : D'ENTREMONT et DUON
http://webtrees.test/index.php?route=%2Ftree%2FDUON%2Findividual%2FI0669%2FZacharie-Agapit-d-039-Entremont#tab-tree
http://webtrees.test/index.php?route=%2Ftree%2FDENTREMONT%2Findividual%2F1590%2FZacharie-Agapit-d-039-ENTREMONT#tab-tree

Abbie Thibault : AMIRAULT et THIBAULT
http://webtrees.test/index.php?route=%2Ftree%2FTHIBAULT%2Findividual%2FI0271%2FAbbie-Agnes-Thibault#tab-tree
http://webtrees.test/index.php?route=%2Ftree%2FAMIRAULT%2Findividual%2FI3476%2FAbbie-Thibault#tab-tree

abraham mius d entremont de pleinmarais

## statistiques.md
Regarde ce fichier pour voir les statistiques de personnes, par exemple la moyenne âge de naissance.
## Lieux avec annotations
Les champs lieu du GEDCOM (`PLAC`) contiennent parfois du texte qui n'est pas un lieu, surtout au début : « baptisé le 17 nov 1913, Village, Comté », « âgé de 3 mois, Village », « né le 6 août 1884, ... », « baptisé le 16 août, né hier, ... », « inhumée le 7 fév 1907 », ou seulement une date. Sur les données réelles : environ 2 500 des 39 500 lieux de naissance remplis (dont ~1 500 qui n'avaient rien d'autre), 71 lieux de baptême, ~650 de décès et ~45 de sépulture.
Le chargeur (`donnees/personnes.py`) applique maintenant `nettoyer_lieu` (`commun/lieux.py`) aux lieux d'événements et de mariages : on retire seulement les segments séparés par des virgules qui sont clairement des annotations (bapt*, né/née, âgé/âge, cérémonies, inhumé, funérailles, « elle était âgée », « ... natum », ou une date seule). On ne récupère pas les dates. S'il ne reste rien, le lieu est absent (None). Les lieux sans annotation restent identiques. Il reste quelques cas non traités (« 8 mois et 27 jours, Village », « avant le recensement de 1752 »...), voir les chaînes qui contiennent encore un chiffre.
Récupération du baptême : quand le lieu de naissance contient « baptisé(e) le JJ mois AAAA » (typos baptsée, bsptisé... acceptées, « possiblement » exclu) et que la personne n'a aucun BAPM daté, le chargeur remplit `dates["BAPM"]` (texte GEDCOM, ex. « 17 NOV 1913 ») et `faits["BAPM"]` (l'année) avec `date_bapteme`. Il faut une année ; sans année (« baptisé le 16 août », « le même jour ») on ne devine rien. On ne récupère que depuis BIRT et on n'écrase jamais un BAPM existant. Sur les vraies données : 2 422 personnes ont un segment de baptême dans le lieu de naissance, 1 753 baptêmes récupérés (tous avec jour, mois et année), 7 ignorés car BAPM déjà daté, 662 sans année. Pour 243 des 1 753 l'année de baptême diffère de l'année de naissance (71 de plus d'un an, surtout des baptêmes tardifs d'adultes ou d'enfants plus âgés ; 6 baptêmes avant la naissance enregistrée).

## Problèmes des données
Le catalogue de tous les problèmes connus (avec les chiffres, la vérification de `genealogie-erreurs` qui les trouve et où ils sont corrigés) est dans `documents/problemes_donnees.md`.
