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
from difflib import SequenceMatcher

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
    ("elisabeth", "elizabeth", "isabelle", "isabel", "elisa", "betsy", "lizzie", "eliza", "betty",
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
    textes: list[str] = []
    if nom_famille and not est_inconnu(nom_famille):
        textes.append(nom_famille)
    for source in (nom_famille, nom_complet):
        _, variantes, autres = _decomposer(source)
        textes += [v for v in variantes if len(v.split()) <= 2]
        textes += autres
    textes += alias_dit(nom_complet)
    cles = (cle_nom_famille(t) for t in textes if not est_inconnu(t))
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
