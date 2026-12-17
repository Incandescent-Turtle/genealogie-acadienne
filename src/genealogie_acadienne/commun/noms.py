"""
Trouver les noms partagés entre plusieurs arbres.

Première étape du pipeline : repérer les personnes qui pourraient être des doublons parce qu'elles portent le même nom dans des arbres différents.

Étapes :
  1. `donnees.noms.charger_personnes` lit tous les noms (table `name`), écarte
     les arbres de `ARBRES_IGNORES` et normalise chacun avec `normaliser`
     (minuscules, sans accents ni ponctuation) ;
  2. `trouver_noms_partages` regroupe par nom normalisé et garde les noms
     présents dans au moins 2 arbres (chaque groupe reçoit un `groupe_id`).

Module pur : il travaille sur un DataFrame déjà chargé, sans base de données.

Ici, on rapproche les noms de façon EXACTE (après normalisation) : deux graphies différentes du même nom ne se rencontrent pas encore.

Appariement par prénoms (`trouver_paires`) : on regroupe par NOM DE FAMILLE, puis
on compare les ENSEMBLES de prénoms (alias « dit ... » compris). Ça retrouve
« Marie Louise Comeaux » ~ « Louise Comeaux » (prénom principal omis).

À ajouter :
  - rapprocher les noms proches : homophones, fautes de frappe, deuxièmes
    prénoms (RapidFuzz ou comparaison phonétique)
  - gérer les noms à particule ou les noms de famille multiples
  - regarder aussi les personnes dans le même arbre
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd


# Lettres et ligatures que NFKD ne décompose pas : on les ramène à des lettres simples.
REPLIS_LETTRES = str.maketrans({
    "œ": "oe", "æ": "ae", "ø": "o", "ß": "ss", "ł": "l", "đ": "d", "ð": "d",
    "ı": "i", "þ": "th", "ħ": "h", "ŧ": "t",
})


def normaliser(texte: str | None) -> str:
    """Minuscules, sans accents ni ponctuation, espaces compactés.

    Les ligatures et lettres barrées sont repliées (« Cœur » -> « coeur »).
    """
    if texte is None:
        return ""
    texte = unicodedata.normalize("NFKD", str(texte))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = texte.lower().translate(REPLIS_LETTRES)
    texte = "".join(c if c.isalnum() or c.isspace() else " " for c in texte)
    return " ".join(texte.split())


def chercher_meme_nom(df: pd.DataFrame, nom_complet: str, tree_id: int) -> pd.DataFrame:
    """Renvoie les personnes de l'arbre `tree_id` au nom exactement identique."""
    cible = normaliser(nom_complet)
    sous = df[df["tree_id"] == tree_id]
    return sous[sous["nom_norm"] == cible]


def trouver_noms_partages(
    df: pd.DataFrame, min_personnes: int = 2, min_arbres: int = 2
) -> pd.DataFrame:
    """Renvoie toutes les personnes qui partagent leur nom avec d'autres. On regroupe par nom normalisé."""
    df = df[df["nom_norm"] != ""].copy()
    groupes = df.groupby("nom_norm")
    df["n_personnes"] = groupes["person_id"].transform("size")
    df["n_arbres"] = groupes["tree_id"].transform("nunique")

    masque = (df["n_personnes"] >= min_personnes) & (df["n_arbres"] >= min_arbres)
    partages = df[masque].copy()

    ordre = (partages.groupby("nom_norm")["person_id"].size()
             .sort_values(ascending=False).reset_index(name="taille"))
    ordre["groupe_id"] = range(1, len(ordre) + 1)
    partages = partages.merge(ordre[["nom_norm", "groupe_id"]], on="nom_norm")

    partages = partages.sort_values(["groupe_id", "tree_id", "person_id"])
    colonnes = ["tree_id", "person_id", "nom_complet", "nom_norm",
                "n_personnes", "n_arbres", "groupe_id"]
    return partages[colonnes].reset_index(drop=True)


# --- Prénoms et alias « dit » ----------------------------------------------

# Mots à ne pas compter comme prénom : marqueurs d'alias (« dit Rose » -> on garde
# « rose » mais pas « dit »/« dite ») et le connecteur « ou » (« dit X ou Y »).
MARQUEURS_ALIAS = {"dit", "dite", "dits", "dites"}
CONNECTEURS_ALIAS = {"ou"}
# « dit aussi X », « dite soit X ou Y » : ces mots ne font pas partie de l'alias.
MOTS_VIDES_ALIAS = {"aussi", "soit"}

# Valeurs mises à la place d'un nom inconnu (« ? SANS NOM », « @N.N. », « anonyme »...) :
# ce sont des données manquantes, jamais un prénom ni un nom de famille.
# Une seule source de vérité, utilisée par le chargeur (`donnees.personnes`), `donnees.noms`
# et `retirer_inconnus`.
#  - NOMS_INCONNUS : marqueurs complets (comparés tels quels) dans n_givn / n_surn / n_full
#    (« @P.N. » prénom inconnu, « @N.N. » et « @N.M. » nom de famille inconnu) ;
#  - PRENOMS_INCONNUS : prénoms de remplacement, la valeur entière du prénom (comparée sans la casse) :
#    traités comme absents. Seulement des valeurs entières, jamais un mot dans un vrai prénom ;
#  - MOTS_INCONNU : mots normalisés d'un nom inconnu (pour `est_inconnu`, `tokens_prenoms`).
NOMS_INCONNUS = {"@P.N.", "@N.N.", "@N.M.", "? SANS NOM", "?"}
_MOTS_PRENOM_INCONNU = {"anonyme", "anonymous", "unknown", "inconnu", "inconnue"}
PRENOMS_INCONNUS = _MOTS_PRENOM_INCONNU | {
    "?", "anonyne", "anonymes", "non identifié", "non identifiée", "non identidiée",
    "père inconnu", "épouse non identifiée", "fille (filia)"}
MOTS_INCONNU = _MOTS_PRENOM_INCONNU | {"sans", "nom", "nn", "unk"}

_RE_INCONNUS = re.compile(
    r"@[PNM]\.[NM]\.|\?\s*SANS\s+NOM\b|(?<![\w?])\?(?![\w?])", re.IGNORECASE)
_RE_PRENOMS_INCONNUS = re.compile(
    r"(?<!\w)(?:" + "|".join(sorted(_MOTS_PRENOM_INCONNU)) + r")(?!\w)",
    re.IGNORECASE)


def retirer_inconnus(texte: str | None) -> str:
    """Le nom sans ses marqueurs d'inconnu : « Alice @N.N. » -> « Alice »,
    « anonyme Doucet » -> « Doucet », « anonyme ? SANS NOM » -> « ».
    Le reste du texte n'est pas modifié (espaces compactés)."""
    if not texte:
        return ""
    texte = _RE_INCONNUS.sub(" ", str(texte))
    return " ".join(_RE_PRENOMS_INCONNUS.sub(" ", texte).split())


def normaliser_nom(texte: str | None) -> str:
    """`normaliser(retirer_inconnus(texte))` : le `nom_norm` d'une personne.
    Vide si le nom n'est fait que de marqueurs d'inconnu (donc pas regroupé avec les autres)."""
    return normaliser(retirer_inconnus(texte))


# Numéraux : chiffres et ordinaux (1er, 2nd, #2) et chiffres romains en MAJUSCULES
# (« Charles II »), qui ne sont pas des prénoms. Écartés, non conservés.
RE_NUMERAUX = re.compile(r"(?<!\w)#?\s?\d[^\W_]*|(?<!\w)(?:II|III|IV|VI|VII|VIII|IX|XI|XII)(?!\w)")

# « née X », « veuve X », « wid. X » : le nom qui suit est un nom de famille de plus.
_ETAT = r"(?:née?|nee|veuve|vve|widow|wid)"
RE_ETAT = re.compile(rf"(?<!\w){_ETAT}(?!\w)\.?[\s:]*([^()]*?)(?=\s+dites?\b|\(|$)", re.IGNORECASE)
RE_ETAT_PARENTHESE = re.compile(rf"(?<!\w)({_ETAT}\.?)\s*\(([^)]*)\)?", re.IGNORECASE)

RE_PARENTHESE = re.compile(r"\(([^)]*)(?:\)|$)")
RE_A = re.compile(r"(?<!\w)à(?!\w)", re.IGNORECASE)
# Titres et préfixes (« Dr Jean Faux », « Père Jean », « Capt. Faux », « (Soeur Ursule) ») :
# retirés des prénoms, alias et clés, et non conservés. Règle prudente, selon l'ambiguïté :
#   - TITRES : sans ambiguïté, retirés partout dans le nom ;
#   - TITRES_DEBUT : seulement comme PREMIER mot du nom, car ailleurs ce sont autre chose :
#     « père » après le nom est le suffixe « le père » (voir SUFFIXES), « sr » est alors
#     « senior », « mere »/« fr » ne se distinguent pas d'un nom ou d'un prénom.
# « Saint » / « Sainte » ne sont JAMAIS retirés (noms religieux, noms de lieux).
TITRES = {"dr", "docteur", "doctor", "rev", "reverend", "abbe", "frere", "soeur", "sister",
          "brother", "father", "mme", "mlle", "mr", "mrs", "miss", "madame", "monsieur",
          "capt", "captain", "capitaine", "col", "colonel", "sieur", "sgt", "lt", "hon",
          "judge", "cure", "mgr", "seigneur"}
TITRES_DEBUT = {"pere", "mere", "sr", "fr"}

# Parenthèses qu'on laisse dans le corps (au lieu d'en faire des variantes) : suffixes
# (Jr, Sr, aîné, cadet...) et titres.
MOTS_RESERVES = {"jr", "sr", "junior", "senior", "fils", "pere", "aine", "jeune", "cadet"} \
    | TITRES | TITRES_DEBUT

# Mots qui arrêtent un maillon de la chaîne « à » (pas un prénom) : « à Jean le jeune »,
# « à Marc de la Pointe », « à Pierre dit Nanna ».
MOTS_FIN_MAILLON = {"au", "aux", "a", "de", "du", "des", "la", "le", "les", "l", "d", "et",
                    "ou", "en", "chez", "of", "the", "soit", "aussi"} | MARQUEURS_ALIAS
MAX_MOTS_MAILLON = 3  # « Jean Emmanuel » : un prénom composé, pas une phrase


def _separer_ascendance(texte: str) -> tuple[str, tuple[str, ...]]:
    """Sépare la chaîne patronymique « X à Y à Z » du reste du nom (texte brut).

    Renvoie (texte sans la chaîne, segments qui suivent un « à »). La chaîne peut être
    entre parenthèses (« Pierre Doucet (à Jean) »), au milieu (« Germain (à Joseph)
    LeBlanc ») ou à la fin (« Marc LeBlanc à Benjamin à Luc »). Dans une parenthèse, ce
    qui précède le « à » reste (« (dit Sylvain à Michel) » -> « (dit Sylvain) »).
    """
    segments: list[str] = []

    def parenthese(m: re.Match) -> str:
        contenu = m.group(1)
        a = RE_A.search(contenu)
        if not a:
            return m.group(0)
        segments.append(contenu[a.end():])
        avant = contenu[:a.start()].strip()
        return f"({avant})" if avant else " "

    texte = RE_PARENTHESE.sub(parenthese, texte)
    a = RE_A.search(texte)
    if a:
        segments.append(texte[a.end():])
        texte = texte[:a.start()]
    return texte, tuple(segments)


@lru_cache(maxsize=100_000)
def _maillons(texte: str, surn_norm: str) -> tuple[str, ...]:
    """Prénoms de la chaîne « à », père d'abord, normalisés (voir `prenoms_ascendants`)."""
    surn = set(normaliser(surn_norm).split())
    maillons: list[str] = []
    for segment in _separer_ascendance(RE_NUMERAUX.sub(" ", texte))[1]:
        for morceau in RE_A.split(re.sub(r"\([^)]*\)?", " ", segment)):
            mots: list[str] = []
            for mot in normaliser(morceau).split():
                if len(mot) < 2 or mot in MOTS_FIN_MAILLON or mot in surn \
                        or len(mots) >= MAX_MOTS_MAILLON:
                    break
                mots.append(mot)
            if not mots:
                return tuple(maillons)  # maillon illisible : la suite n'est pas fiable
            maillons.append(" ".join(mots))
    return tuple(maillons)


def prenoms_ascendants(nom_complet: str | None, nom_famille: str | None = "") -> tuple[str, ...]:
    """Chaîne patronymique acadienne « X à Y à Z » : prénoms du père, puis du grand-père...

    « Pierre Doucet (à Jean) » -> ("jean",) ; « Marc LeBlanc à Benjamin à Luc » ->
    ("benjamin", "luc"). Ce sont des indices sur le PÈRE et le GRAND-PÈRE de la personne
    (pas sur elle) : ils ne servent ni de prénom ni de clé de blocage, mais pourront servir
    de preuve dans la comparaison de deux personnes.

    Règle prudente : un maillon s'arrête au premier mot qui n'est pas un prénom possible
    (« le », « de », « dit »..., le nom de famille, un chiffre) ; un maillon vide arrête la
    chaîne. Les noms de lieux (« dit Jacques à Creek ») ne peuvent pas être reconnus sans
    liste de prénoms et passent donc (rares : voir l'investigation).
    """
    return _maillons(nom_complet or "", nom_famille or "")


@lru_cache(maxsize=100_000)
def _decomposer(texte: str | None) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """Découpe un nom en (corps normalisé, variantes entre parenthèses, noms « née/veuve »).

    - le corps garde prénoms, nom de famille et alias « dit » ; il ne garde ni les
      parenthèses de variantes, ni les numéraux, ni les clauses « née X » / « veuve X » ;
    - une variante est un mot ou nom entre parenthèses (« Johnson (Jeanson) » -> « jeanson »),
      séparée aux virgules et à « ou » ; elle sert de prénom ET de nom de famille de plus ;
    - les titres (voir `TITRES`) sont retirés ;
    - la chaîne « à Y à Z » (père, grand-père) est retirée : voir `prenoms_ascendants` ;
    - « (dit X) », suffixes et titres restent dans le corps, comme avant.
    """
    texte = _separer_ascendance(RE_NUMERAUX.sub(" ", texte or ""))[0]
    texte = RE_ETAT_PARENTHESE.sub(r"\1 \2 ", texte)  # « née (Muise) » -> « née Muise »
    variantes: list[str] = []
    autres: list[str] = []

    def parenthese(m: re.Match) -> str:
        contenu = m.group(1)
        etat = RE_ETAT.match(contenu)
        if etat:
            autres.append(etat.group(1))
            return " "
        mots = set(normaliser(contenu).split())
        if mots & (MARQUEURS_ALIAS | MOTS_RESERVES):
            return f" {contenu} "
        for partie in re.split(r"[,;/]|\bou\b|\bor\b", contenu, flags=re.IGNORECASE):
            partie = normaliser(partie)
            if len(partie) > 1:
                variantes.append(partie)
        return " "

    texte = RE_PARENTHESE.sub(parenthese, texte)
    autres += RE_ETAT.findall(texte)
    texte = RE_ETAT.sub(" ", texte)
    autres_norm = tuple(a for a in (normaliser(x) for x in autres) if len(a) > 1)
    mots = normaliser(texte).split()
    mots = [m for i, m in enumerate(mots)
            if m not in TITRES and not (i == 0 and len(mots) > 1 and m in TITRES_DEBUT)]
    return " ".join(mots), tuple(variantes), autres_norm


def mots_nom(texte: str | None) -> list[str]:
    """Mots normalisés d'un nom, sans parenthèses de variantes ni numéraux."""
    return [m for m in _decomposer(texte)[0].split() if not any(c.isdigit() for c in m)]


def est_inconnu(texte: str | None) -> bool:
    """Vrai pour un nom manquant : vide, « ? SANS NOM », « @N.N. », « anonyme »..."""
    mots = mots_nom(texte)
    return all(len(m) == 1 or m in MOTS_INCONNU for m in mots)


def alias_dit(nom_complet: str | None) -> list[str]:
    """Les alias « dit » d'un nom, normalisés, dans l'ordre.

    Exemples :
      « Jean Doucet dit Laverdure »          -> ["laverdure"]
      « Marie Bourgeois dite Clarisse ou Rose » -> ["clarisse", "rose"]
      « Pierre Babin dit La Grange »         -> ["la grange"]
      « Jean Hubert dit aussi Jack »         -> ["jack"]
    """
    mots = mots_nom(nom_complet)
    alias: list[str] = []
    courant: list[str] | None = None
    for mot in mots:
        if mot in MARQUEURS_ALIAS or (mot in CONNECTEURS_ALIAS and courant is not None):
            if courant:
                alias.append(" ".join(courant))
            courant = []
        elif courant is not None and (courant or mot not in MOTS_VIDES_ALIAS):
            courant.append(mot)
    if courant:
        alias.append(" ".join(courant))
    return alias


# Suffixes de génération : mot normalisé -> forme normalisée. Jr/Junior/Sr/Senior sont
# unifiés ; les formes françaises restent telles quelles.
SUFFIXES = {"jr": "junior", "junior": "junior", "younger": "junior",
            "sr": "senior", "senior": "senior", "elder": "senior",
            "fils": "fils", "pere": "pere", "aine": "aine", "jeune": "jeune", "cadet": "cadet"}
# Pour la comparaison : le suffixe dit si la personne est le plus jeune ou le plus âgé
# des deux homonymes (aîné ~ senior ; jeune, cadet, fils ~ junior).
ROLE_SUFFIXE = {"junior": "junior", "fils": "junior", "jeune": "junior", "cadet": "junior",
                "senior": "senior", "pere": "senior", "aine": "senior"}


def suffixe_nom(nom_complet: str | None, nom_famille: str | None = "") -> str:
    """Suffixe de génération du nom, normalisé (« Pierre Faux Jr. » -> « junior »), sinon « ».

    Voir `SUFFIXES`. Ignorés : le premier mot (« Junior Faux » est un prénom, « Père Jean »
    un titre) et les mots du nom de famille (« Le Jeune »). Pour le blocage ces mots restent
    des prénoms / alias comme avant (« dit Cadet » reste un alias) ; ce champ sert à la
    comparaison. `ROLE_SUFFIXE` donne le rôle (junior ou senior).
    """
    surn = set(mots_nom(nom_famille))
    for mot in mots_nom(nom_complet)[1:]:
        if mot in SUFFIXES and mot not in surn:
            return SUFFIXES[mot]
    return ""


def tokens_prenoms(nom_complet: str | None, surn_norm: str) -> frozenset[str]:
    """Ensemble des prénoms + alias d'une personne (nom de famille exclu).

    - on part du nom complet normalisé (« Marie Clorisse Bourgeois dite Clarisse ») ;
    - on enlève les mots du nom de famille (« bourgeois ») ;
    - on enlève les marqueurs d'alias (« dit », « dite »...) et « ou », mais on
      garde l'alias lui-même (« clarisse ») ;
    - on enlève les fragments d'une seule lettre issus des élisions
      (d'Azy -> « d », l'aîné -> « l ») et les mots d'un nom inconnu (« anonyme ») ;
    - les mots entre parenthèses sont gardés (« François (Francis) » -> francois, francis).

    Exemple : ("Marie Bourgeois dite Rose", "bourgeois") -> {"marie", "rose"}
    """
    surn = set(_decomposer(surn_norm)[0].split())
    mots = mots_nom(nom_complet)
    for variante in _decomposer(nom_complet)[1]:
        mots += variante.split()
    return frozenset(
        mot for mot in mots
        if len(mot) > 1 and mot not in surn
        and mot not in MARQUEURS_ALIAS and mot not in CONNECTEURS_ALIAS
        and mot not in MOTS_VIDES_ALIAS and mot not in MOTS_INCONNU
        and not any(c.isdigit() for c in mot)
    )


# Seuil minimal de prénoms en commun pour chaque type d'appariement.
# Les paires aux prénoms IDENTIQUES sont toujours gardées (exact=True) ;
# "partage2" / "partage1" y ajoutent les paires qui partagent au moins 2 / 1 prénoms.
SEUILS_PARTAGE = {"exact": None, "partage2": 2, "partage1": 1}

COLONNES_PAIRES = ["tree_id_a", "person_id_a", "tree_id_b", "person_id_b",
                   "nom_famille", "nom_a", "nom_b", "n_communs",
                   "prenoms_communs", "exact"]


def _ligne_paire(a, b, communs: frozenset[str], exact: bool) -> dict:
    """Une ligne de sortie pour une paire, dans l'ordre canonique (arbre, id)."""
    if (int(a.tree_id), str(a.person_id)) > (int(b.tree_id), str(b.person_id)):
        a, b = b, a
    return {
        "tree_id_a": a.tree_id, "person_id_a": a.person_id,
        "tree_id_b": b.tree_id, "person_id_b": b.person_id,
        "nom_famille": a.surn_norm,
        "nom_a": a.nom_complet, "nom_b": b.nom_complet,
        "n_communs": len(communs),
        "prenoms_communs": " ".join(sorted(communs)),
        "exact": exact,
    }


def trouver_paires(
    df: pd.DataFrame, type_appariement: str = "exact", entre_arbres: bool = True
) -> pd.DataFrame:
    """Paires de personnes qui portent (au moins en partie) le même nom.

    `df` : colonnes tree_id, person_id, nom_complet, nom_famille
    (voir `donnees.noms.charger_personnes`).

    On regroupe par NOM DE FAMILLE normalisé, puis on apparie les PRÉNOMS
    (alias « dit ... » compris) selon `type_appariement` :
      - "exact"    : mêmes prénoms exactement (ordre ignoré) ;
      - "partage2" : + les paires qui ont au moins 2 prénoms en commun ;
      - "partage1" : + les paires qui ont au moins 1 prénom en commun.

    `entre_arbres=True` : on ignore les paires du même arbre.

    Renvoie un DataFrame trié : les paires exactes d'abord, puis par nombre de
    prénoms en commun décroissant.
    """
    import pandas as pd  # pandas seulement à l'appel : `commun` reste pur à l'import

    if type_appariement not in SEUILS_PARTAGE:
        raise ValueError(f"type_appariement inconnu : {type_appariement!r} "
                         f"(choix : {', '.join(SEUILS_PARTAGE)})")
    seuil = SEUILS_PARTAGE[type_appariement]

    travail = df.copy()
    travail["surn_norm"] = travail["nom_famille"].map(normaliser)
    travail["prenoms"] = [
        tokens_prenoms(nc, sn)
        for nc, sn in zip(travail["nom_complet"], travail["surn_norm"])
    ]
    travail = travail[(travail["surn_norm"] != "") & (travail["prenoms"].map(len) > 0)]

    lignes = []
    for _, bloc in travail.groupby("surn_norm"):
        par_prenoms: dict[frozenset[str], list] = {}
        for personne in bloc.itertuples(index=False):
            par_prenoms.setdefault(personne.prenoms, []).append(personne)
        ensembles = list(par_prenoms)

        for i, sa in enumerate(ensembles):
            membres_a = par_prenoms[sa]
            # (1) même ensemble de prénoms -> correspondance exacte
            for j, a in enumerate(membres_a):
                for b in membres_a[j + 1:]:
                    if not (entre_arbres and a.tree_id == b.tree_id):
                        lignes.append(_ligne_paire(a, b, sa, exact=True))
            if seuil is None:
                continue
            # (2) ensembles différents qui partagent assez de prénoms
            for sb in ensembles[i + 1:]:
                communs = sa & sb
                if len(communs) < seuil:
                    continue
                for a in membres_a:
                    for b in par_prenoms[sb]:
                        if not (entre_arbres and a.tree_id == b.tree_id):
                            lignes.append(_ligne_paire(a, b, communs, exact=False))

    paires = pd.DataFrame(lignes, columns=COLONNES_PAIRES)
    return paires.sort_values(
        ["exact", "n_communs", "nom_famille", "tree_id_a", "person_id_a", "tree_id_b", "person_id_b"],
        ascending=[False, False, True, True, True, True, True],
    ).reset_index(drop=True)
