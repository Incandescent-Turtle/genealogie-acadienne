"""
Formes canoniques des prénoms et des noms de famille.

Deux graphies du même nom doivent donner la même CLÉ :
  - prénoms : table de variantes (Marie / Mary / Maria, Jean / John...) ;
  - noms de famille : règles orthographiques simples pour les finales
    acadiennes (Comeau / Comeaux, Thibodeau / Thibodeaux / Thibideau,
    Arsenault / Arseneau, Doucet / Doucette, Melanson / Melançon...).

Ce sont des HEURISTIQUES : elles rapprochent trop parfois (c'est voulu, la
génération de candidats doit être large), et elles ne remplacent pas une
vraie comparaison. Module pur : aucune base.

Voir aussi `noms.py` (`normaliser`, `alias_dit`,
`tokens_prenoms`), sur lesquels ce module s'appuie.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import IntEnum
from functools import lru_cache
from typing import NamedTuple

from .noms import (
    _decomposer,
    alias_dit,
    est_inconnu,
    mots_nom,
    normaliser,
    tokens_prenoms,
)

# Groupes de variantes de prénoms : la première forme est la forme canonique.
# Formes françaises d'abord (la base est surtout francophone), puis anglaises,
# latines (registres) et abréviations courantes.
GROUPES_PRENOMS: list[tuple[str, ...]] = [
    ("marie", "mary", "maria", "marye", "polly", "molly", "mamie", "minnie"),
    ("jean", "john", "joannes", "jn", "johnnie", "johnny", "jack"),
    ("joseph", "jos", "josephus", "joe"),
    ("pierre", "peter", "petrus", "pre", "pierrot"),
    ("jacques", "james", "jacob", "jacobus", "jim", "jimmy", "jimmie", "jack"),
    ("francois", "francis", "frank", "franciscus"),
    ("francoise", "frances", "fanny", "fannie"),
    ("marguerite", "margaret", "margarita", "marguarite", "margot", "maggie", "peggy", "meg"),
    ("anne", "ann", "anna", "annie", "nancy"),
    ("elisabeth", "elizabeth", "isabelle", "isabel", "elisa", "elise", "betsy", "lizzie", "eliza",
     "betty",
     "bessie"),
    ("catherine", "katherine", "catharine", "catarina", "kate", "katie", "kitty", "cathy"),
    ("madeleine", "magdeleine", "madelaine", "magdalena", "madeline"),
    ("charles", "carolus", "charlie"),
    ("louis", "lewis", "ludovicus"),
    ("louise", "louisa", "eloise"),
    ("paul", "paulus"),
    ("michel", "michael", "mitchell", "michaelus"),
    ("guillaume", "william", "guilielmus", "bill", "billy", "willie", "willy"),
    ("antoine", "anthony", "antonius", "tony"),
    ("etienne", "stephen", "steven", "stephanus"),
    ("germain", "germanus"),
    ("cecile", "cecilia", "cecily"),
    ("genevieve", "genevive", "jenny"),  # jenny aussi dans jeanne
    ("rosalie", "rose", "rosa"),
    ("helene", "helen", "ellen", "eleanor", "nellie"),
    ("jeanne", "jane", "joan", "jeannette", "jenny"),
    ("agnes", "agnez", "aggie"),
    ("olivier", "oliver"),
    ("claude", "claudius"),
    ("alexis", "alexius", "alex"),
    ("simon", "simeon"),
    ("augustin", "augustine", "austin"),
    ("isidore", "isidor"),
    ("zacharie", "zachary", "zacharias"),
    ("abraham", "abram"),
    ("baptiste", "batiste", "bte"),
    # Surnoms et formes anglaises (relevés dans les « dit » et les parenthèses des données).
    ("henri", "henry", "harry"),
    ("henriette", "henrietta", "hattie"),
    ("robert", "bob", "bobby", "rob", "robbie"),
    ("raphael", "ralph", "rafael"),
    ("timothee", "timothy", "tim", "timmy"),
    ("alphee", "alpheus"),
    ("frederic", "frederick", "fred", "freddie", "freddy"),
    ("alfred", "fred", "freddie"),
    ("anselme", "sam", "sammy"),
    ("edouard", "edward", "eddie", "eddy", "ned"),
    ("dorothee", "dorothy", "dolly"),
    ("sophie", "sophia"),
    ("samuel", "sam", "sammy"),
    ("benjamin", "ben", "bennie"),
    ("alexandre", "alexander", "alex"),
    ("laurent", "lawrence"),
    ("edmond", "edmund"),
    ("denis", "dennis"),
    ("marc", "mark", "marcus"),
    ("patrice", "patrick"),
    ("emilie", "emily", "millie"),
    ("gertrude", "gertie"),
    ("charlotte", "lottie"),
    ("leon", "leo"),
    ("eveline", "evelyn"),
    ("lea", "leah"),
    ("lucie", "lucy"),
    ("marthe", "martha"),
    ("georgine", "georgina"),
    ("cyriaque", "cyriac"),
    ("leandre", "leander"),
]

# Une variante peut figurer dans PLUSIEURS groupes (surnom ambigu : fred = Alfred ou
# Frédéric, sam = Samuel ou Anselme, jenny = Geneviève ou Jeanne) : elle a alors plusieurs
# formes canoniques, et `cles_prenom` les renvoie toutes.
# {variante: formes canoniques}
CANONIQUES_PRENOM: dict[str, frozenset[str]] = {}
for _groupe in GROUPES_PRENOMS:
    for _variante in _groupe:
        CANONIQUES_PRENOM[_variante] = CANONIQUES_PRENOM.get(_variante, frozenset()) | {_groupe[0]}

# {variante: première forme canonique} : pour le code qui veut UNE seule forme.
CANONIQUE_PRENOM: dict[str, str] = {
    variante: next(g[0] for g in GROUPES_PRENOMS if variante in g)
    for variante in CANONIQUES_PRENOM
}

# Règles pour les finales des noms de famille, appliquées dans l'ordre,
# sur le nom normalisé et collé (sans espaces).
REGLES_NOM_FAMILLE: list[tuple[str, str]] = [
    (r"ph", "f"),
    (r"nc", "ns"),                                   # Melançon (-> melancon) ~ Melanson
    (r"(eaux|eaud|eault|eau|aux|aud|ault|ots|ot)$", "o"),  # Comeau(x), Arsenault, Boudrot
    (r"(ette|ett)$", "et"),                          # Doucette ~ Doucet
    (r"(ie|y)$", "i"),                               # Savoie ~ Savoy, Landrie ~ Landry
    (r"e$", ""),
    (r"([a-z])\1+", r"\1"),                          # lettres doublées (Terriot ~ Theriot)
]

# « Mac » / « Mc » (MacGrath ~ McGrath, Mac Iver ~ McIver) : « mac » en tête devient « mc »
# s'il est suivi d'au moins 3 lettres. Ça laisse Mack, Macy, Mace, Macon (Mac + 1 ou 2
# lettres : ce ne sont pas des préfixes) ; Macias deviendrait « mcias », sans conflit réel.
RE_MAC = re.compile(r"^mac(?=[a-z]{3})")

# Particules enlevées en tête du nom de famille (« d'Entremont » ~ « Entremont »).
# « le » / « la » font partie du nom (LeBlanc, La Rosette) : on les garde.
PARTICULES = {"de", "d", "du", "des"}


def cle_prenom(prenom: str | None) -> str:
    """Forme canonique d'UN prénom normalisé (« Mary » -> « marie »).

    Pour un surnom ambigu (« Fred »), renvoie la première forme canonique ;
    `cles_prenom` les renvoie toutes.
    """
    p = normaliser(prenom).replace(" ", "")
    return CANONIQUE_PRENOM.get(p, p)


@lru_cache(maxsize=200_000)
def cles_prenom(prenom: str | None) -> frozenset[str]:
    """Toutes les formes canoniques d'un prénom (« Fred » -> {« alfred », « frederic »})."""
    p = normaliser(prenom).replace(" ", "")
    return CANONIQUES_PRENOM.get(p, frozenset({p}))


def cle_nom_famille(nom: str | None) -> str:
    """Clé orthographique d'un nom de famille (« Thibodeaux » -> « tibodo »).

    On enlève les particules en tête (« d'Entremont » -> « entremont »), on
    colle les mots, on simplifie « th » -> « t », puis on applique
    `REGLES_NOM_FAMILLE`.
    """
    mots = mots_nom(nom)
    while len(mots) > 1 and mots[0] in PARTICULES:
        mots = mots[1:]
    cle = "".join(mots).replace("th", "t")
    cle = RE_MAC.sub("mc", cle)
    for motif, remplacement in REGLES_NOM_FAMILLE:
        cle = re.sub(motif, remplacement, cle)
    return cle


def cles_prenoms(nom_complet: str | None, nom_famille: str | None) -> frozenset[str]:
    """Prénoms canoniques d'une personne (alias « dit » compris, nom de famille exclu).

    Un surnom ambigu donne toutes ses formes canoniques (« Fred » -> alfred, frederic).

    Exemple : (« Mary Louise Comeaux dite Rose », « Comeaux »)
              -> {"marie", "louise", "rosalie"}
    """
    cles: set[str] = set()
    for t in tokens_prenoms(nom_complet, nom_famille or ""):
        cles |= cles_prenom(t)
    return frozenset(cles)


def _textes_noms_famille(nom_famille: str | None, nom_complet: str | None = None) -> list[str]:
    """Textes qui peuvent être le nom de famille d'une personne (voir `cles_noms_famille`)."""
    textes: list[str] = []
    if nom_famille and not est_inconnu(nom_famille):
        textes.append(nom_famille)
    for source in (nom_famille, nom_complet):
        _, variantes, autres = _decomposer(source)
        textes += [v for v in variantes if len(v.split()) <= 2]
        textes += autres
    textes += alias_dit(nom_complet)
    return [t for t in textes if not est_inconnu(t)]


def cles_noms_famille(nom_famille: str | None, nom_complet: str | None = None) -> frozenset[str]:
    """Clés de nom de famille d'une personne.

    - le nom lui-même (sans ses parenthèses : « Johnson (Jeanson) » -> johnson) ;
    - les mots entre parenthèses, du nom de famille ou du nom complet : une variante de
      graphie (« Johnson (Jeanson) ») ou de prénom (« François (Francis) ») est une clé
      de plus (large exprès : il vaut mieux un bloc de trop qu'un oubli) ;
    - les noms après « née » / « veuve » ;
    - les alias « dit » du nom complet (un « dit » acadien est souvent un nom de famille :
      « Jean Doucet dit Laverdure » peut apparaître comme « Jean Laverdure »).

    Un nom inconnu (« ? SANS NOM », « @N.N. ») n'est jamais une clé.
    """
    cles = (cle_nom_famille(t) for t in _textes_noms_famille(nom_famille, nom_complet))
    return frozenset(c for c in cles if c)


def nom_famille_probable(nom_complet: str | None, nom_famille: str | None) -> str:
    """Le nom de famille, ou à défaut le dernier mot du nom complet avant un « dit »."""
    if nom_famille:
        return nom_famille
    mots = normaliser(nom_complet).split()
    for i, mot in enumerate(mots):
        if mot in ("dit", "dite"):
            mots = mots[:i]
            break
    return mots[-1] if len(mots) > 1 else ""


# --- Mots entre parenthèses : nom de famille ou prénom ? ---------------------

# Seuil de ressemblance (difflib) à partir duquel un mot entre parenthèses est une
# variante de GRAPHIE du nom de famille (Johnson ~ Jeanson : 0,71 ; Doucet ~ Dousset : 0,77 ;
# Melanson ~ Melançon : 0,88). Choisi à la main sur des exemples, pas ajusté sur les données.
SEUIL_GRAPHIE = 0.7


def classer_parentheses(nom_complet: str | None, nom_famille: str | None = "") -> dict[str, str]:
    """Classe chaque variante entre parenthèses d'un nom : {variante: "nom" | "prenom" | "les_deux"}.

    Pour le blocage, une variante sert toujours de clé de nom de famille ET de prénom (large
    exprès). Pour la COMPARAISON, on veut savoir ce que c'est :
      - "nom"      : s'écrit comme le nom de famille (même clé `cle_nom_famille`, ou
                     ressemblance `difflib` >= `SEUIL_GRAPHIE`) : « Dousset » pour Doucet ;
      - "prenom"   : sinon, un prénom connu (table de variantes) ou une forme d'un des prénoms
                     de la personne : « Francis » pour François ;
      - "les_deux" : sinon (rien ne permet de trancher).
    Les variantes viennent du nom de famille et du nom complet (« Johnson (Jeanson) »).
    """
    variantes: list[str] = []
    for source in (nom_famille, nom_complet):
        variantes += [v for v in _decomposer(source)[1] if v not in variantes]
    surn = "".join(mots_nom(nom_famille)) or ""
    cle_surn = cle_nom_famille(nom_famille) if surn else ""
    propres: set[str] = set()
    mots_variantes = {m for v in variantes for m in v.split()}
    for t in tokens_prenoms(nom_complet, nom_famille or "") - mots_variantes:
        propres |= cles_prenom(t)
    classes: dict[str, str] = {}
    for v in variantes:
        colle = v.replace(" ", "")
        if surn and (cle_nom_famille(v) == cle_surn
                     or SequenceMatcher(None, colle, surn).ratio() >= SEUIL_GRAPHIE):
            classes[v] = "nom"
        elif all(m in CANONIQUES_PRENOM or cles_prenom(m) & propres for m in v.split()):
            classes[v] = "prenom"
        else:
            classes[v] = "les_deux"
    return classes


def parentheses_nom_famille(nom_complet: str | None, nom_famille: str | None = "") -> frozenset[str]:
    """Variantes entre parenthèses qui peuvent être un nom de famille ("nom" ou "les_deux")."""
    return frozenset(v for v, c in classer_parentheses(nom_complet, nom_famille).items() if c != "prenom")


def parentheses_prenoms(nom_complet: str | None, nom_famille: str | None = "") -> frozenset[str]:
    """Variantes entre parenthèses qui peuvent être un prénom ("prenom" ou "les_deux")."""
    return frozenset(v for v, c in classer_parentheses(nom_complet, nom_famille).items() if c != "nom")


# --- Comparer deux noms à leurs variantes près ---------------------------------

class NiveauNom(IntEnum):
    """Niveau de ressemblance de deux noms (plus grand = plus sûr). Jamais de fermeture
    transitive : un nom appartient à un ENSEMBLE de groupes (Fred : Alfred et Frédéric), et
    deux noms se ressemblent s'ils partagent un groupe, pas par chaîne de groupes.

    - IDENTIQUE        : même graphie normalisée (casse, accents, ponctuation) ;
    - VARIANTE         : un même groupe de la table / une même clé orthographique (Elise ~ Élisabeth) ;
    - VARIANTE_AMBIGUE : seulement par un surnom listé dans plusieurs groupes (Fred, Harry, Jack) ;
    - SOUS_ENSEMBLE    : l'un des deux a omis des prénoms (Marie Louise ~ Louise ;
                         Marie Doucet ~ Marie Anne Doucet). Niveau à part, sous les variantes
                         (une omission est moins sûre qu'une variante) et au-dessus du
                         phonétique (les prénoms gardés sont bien les mêmes) ;
    - PHONETIQUE       : même code phonétique (fonction fournie par l'appelant) ;
    - PARTIEL          : des prénoms en commun, mais chaque côté en a un que l'autre n'a pas
                         (Marie Louise / Marie Anne) ;
    - AUCUN            : rien de commun, ou prénoms / nom de famille inconnus.
    """
    AUCUN = 0
    PARTIEL = 1
    PHONETIQUE = 2
    SOUS_ENSEMBLE = 3
    VARIANTE_AMBIGUE = 4
    VARIANTE = 5
    IDENTIQUE = 6


class CleNom(NamedTuple):
    """Un nom analysé. Les deux premiers champs sont les clés (groupes) ; les suivants
    gardent la graphie d'origine (normalisée), qui n'est jamais remplacée par un groupe."""
    cles_prenoms: frozenset[str]
    cles_noms_famille: frozenset[str]
    identite: str = ""                    # nom complet normalisé
    prenoms: frozenset[str] = frozenset()  # prénoms et alias normalisés (graphies d'origine)
    textes_famille: frozenset[str] = frozenset()  # noms de famille possibles, normalisés et collés
    ordre: tuple[str, ...] = ()           # mots des prénoms dans l'ordre, initiales comprises


@dataclass(frozen=True)
class RapportNom:
    """Comparaison de deux noms : niveau des prénoms, du nom de famille, et niveau global
    (le plus faible des deux, sauf noms identiques : IDENTIQUE partout)."""
    prenoms: NiveauNom
    noms_famille: NiveauNom
    niveau: NiveauNom


@lru_cache(maxsize=200_000)
def cles_nom(nom_complet: str | None, nom_famille: str | None = None) -> CleNom:
    """Analyse un nom (clés de prénoms, clés de noms de famille, graphies d'origine).

    Sans `nom_famille`, on prend le nom de famille probable (`nom_famille_probable`).
    """
    famille = nom_famille_probable(nom_complet, nom_famille)
    textes = _textes_noms_famille(famille, nom_complet)
    jetons = tokens_prenoms(nom_complet, famille)
    mots_famille = set(mots_nom(famille))
    ordre = tuple(m for m in mots_nom(nom_complet)
                  if m in jetons or (len(m) == 1 and m.isalpha() and m not in mots_famille))
    return CleNom(
        cles_prenoms(nom_complet, famille),
        cles_noms_famille(famille, nom_complet),
        normaliser(nom_complet),
        tokens_prenoms(nom_complet, famille),
        frozenset(t for t in (normaliser(x).replace(" ", "") for x in textes) if t),
        ordre,
    )


Phonetique = Callable[[str], str]


def _code(phonetique: Phonetique | None, texte: str) -> str:
    return phonetique(texte) or "" if phonetique else ""


def _niveau_jeton(x: str, y: str, phonetique: Phonetique | None) -> NiveauNom:
    """Niveau entre deux prénoms normalisés, sans chaîne : seulement par un groupe commun."""
    if x == y:
        return NiveauNom.IDENTIQUE
    gx, gy = cles_prenom(x), cles_prenom(y)
    if gx & gy:
        return NiveauNom.VARIANTE_AMBIGUE if len(gx) > 1 or len(gy) > 1 else NiveauNom.VARIANTE
    code = _code(phonetique, x)
    if code and code == _code(phonetique, y):
        return NiveauNom.PHONETIQUE
    return NiveauNom.AUCUN


def _niveau_prenoms(ka: CleNom, kb: CleNom, phonetique: Phonetique | None) -> NiveauNom:
    a, b = ka.prenoms, kb.prenoms
    if not a or not b:
        return NiveauNom.AUCUN
    if a == b:
        # mêmes prénoms : IDENTIQUE seulement s'ils sont écrits pareil, dans le même ordre
        if ka.ordre == kb.ordre:
            return NiveauNom.IDENTIQUE
        # autre ordre (Marie Anne / Anne Marie) : VARIANTE ; une initiale en plus d'un côté
        # (J. Ernest / Ernest) : un prénom que l'autre n'a pas, donc SOUS_ENSEMBLE
        return NiveauNom.VARIANTE if sorted(ka.ordre) == sorted(kb.ordre) else NiveauNom.SOUS_ENSEMBLE

    def couverture(x: frozenset[str], y: frozenset[str]) -> NiveauNom:
        # chaque prénom de x doit avoir un correspondant dans y ; on garde le plus faible
        return min(max(_niveau_jeton(i, j, phonetique) for j in y) for i in x)

    ab, ba = couverture(a, b), couverture(b, a)
    if ab and ba:                       # chacun retrouve tous ses prénoms chez l'autre
        return min(ab, ba)
    if ab or ba:                        # l'un a omis des prénoms
        return min(NiveauNom.SOUS_ENSEMBLE, max(ab, ba))
    if any(_niveau_jeton(i, j, phonetique) for i in a for j in b):
        return NiveauNom.PARTIEL
    return NiveauNom.AUCUN


def _niveau_noms_famille(a: CleNom, b: CleNom, phonetique: Phonetique | None) -> NiveauNom:
    if not a.textes_famille or not b.textes_famille:
        return NiveauNom.AUCUN
    if a.textes_famille & b.textes_famille:
        return NiveauNom.IDENTIQUE
    if a.cles_noms_famille & b.cles_noms_famille:
        return NiveauNom.VARIANTE
    codes_a = {_code(phonetique, t) for t in a.textes_famille} - {""}
    if codes_a & {_code(phonetique, t) for t in b.textes_famille}:
        return NiveauNom.PHONETIQUE
    return NiveauNom.AUCUN


def comparer_cles(a: CleNom, b: CleNom, phonetique: Phonetique | None = None) -> RapportNom:
    """Compare deux noms déjà analysés (`cles_nom`). Voir `comparer_noms`."""
    if a.identite and a.identite == b.identite:
        return RapportNom(NiveauNom.IDENTIQUE, NiveauNom.IDENTIQUE, NiveauNom.IDENTIQUE)
    prenoms = _niveau_prenoms(a, b, phonetique)
    famille = _niveau_noms_famille(a, b, phonetique)
    return RapportNom(prenoms, famille, min(prenoms, famille))


def comparer_noms(nom_a: str | None, nom_famille_a: str | None,
                  nom_b: str | None, nom_famille_b: str | None,
                  phonetique: Phonetique | None = None) -> RapportNom:
    """Compare deux noms complets, prénoms et noms de famille séparément (`NiveauNom`).

    IDENTIQUE veut dire écrit pareil après normalisation (casse, accents, ponctuation, espaces),
    quelle que soit la forme (« Pierre », « ? Doucet », « N.N. Doucet »), et rien de plus large :
    « Marie Anne » / « Anne Marie » (autre ordre) est VARIANTE. Sinon, les prénoms (alias « dit » compris) et les noms
    de famille (variantes de graphie, parenthèses, « dit » compris) sont comparés à part et le
    niveau global est le plus faible des deux. Une initiale est un prénom que l'autre
    côté n'a pas (« J. Ernest Arseneau » ~ « Ernest Arseneau » : SOUS_ENSEMBLE) ; elle ne sert jamais à
    rapprocher un prénom qui commence par cette lettre. Sans prénoms ou sans nom de famille connus de part et
    d'autre : AUCUN.

    `phonetique` : fonction facultative texte -> code (ex. FONEM, fournie par le projet) ;
    sans elle, PHONETIQUE n'est jamais produit.
    """
    return comparer_cles(cles_nom(nom_a, nom_famille_a), cles_nom(nom_b, nom_famille_b), phonetique)


def meme_nom(a: CleNom, b: CleNom, niveau_min: NiveauNom = NiveauNom.SOUS_ENSEMBLE,
             phonetique: Phonetique | None = None) -> bool:
    """Deux noms analysés (`cles_nom`) ont un niveau global d'au moins `niveau_min`."""
    return comparer_cles(a, b, phonetique).niveau >= niveau_min


def meme_nom_variante(a: CleNom, b: CleNom) -> bool:
    """Deux noms sont le même nom à leurs variantes près : identiques, OU un nom de famille en
    commun et des prénoms égaux à leurs variantes près, l'un pouvant en avoir omis
    (« Marie Louise » ~ « Louise » ~ « Mary Louise », mais PAS « Marie Louise » ~ « Marie Anne »).
    Toujours vrai pour des noms identiques : plus large que le nom exact."""
    return meme_nom(a, b, NiveauNom.SOUS_ENSEMBLE)
