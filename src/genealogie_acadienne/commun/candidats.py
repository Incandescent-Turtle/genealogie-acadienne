"""
Génération de candidats par nom « relâché » (blocage).

Pour une personne, les candidats sont les personnes qui partagent :
  - une CLÉ DE NOM DE FAMILLE (`variantes.cles_noms_famille` : variantes
    orthographiques et alias « dit » compris), ET
  - au moins UN PRÉNOM CANONIQUE (`variantes.cles_prenoms` : Marie / Mary,
    prénom principal omis, alias « dit » compris).

C'est volontairement large : « Marie Louise Comeaux » trouve « Louise Comeau »,
« Mary Comeaux » et « Louise Comeaux dite Rose ». Ça généralise
`genealogie_acadienne.trouver_paires` (partage1) aux variantes de noms.

Les noms alternatifs (`Personne.noms_alternatifs`) sont aussi indexés.

Option `variantes=True` (défaut : non, comportement inchangé) : chaque personne est aussi
indexée sous sa graphie d'ORIGINE normalisée (prénoms et noms de famille tels qu'écrits, sans
passer par un groupe), sous son nom complet normalisé (des noms identiques de toute forme, même
« Pierre » ou « ? Doucet », sont toujours candidats) et, si `phonetique` est donnée, sous les codes
phonétiques. Un candidat est trouvé par n'importe laquelle de ces clés ; `candidats_avec_niveau`
donne en plus le meilleur `NiveauNom` atteint.
Module pur : aucune base.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable


from .modele import Personne

from .variantes import (
    NiveauNom,
    Phonetique,
    cles_nom,
    cles_noms_famille,
    cles_prenoms,
    comparer_cles,
    nom_famille_probable,
)
from .voisinage import Cle, cle


def cles_blocage(p: Personne) -> frozenset[tuple[str, str]]:
    """Les clés (nom de famille, prénom) d'une personne, tous noms confondus."""
    cles: set[tuple[str, str]] = set()
    for nom in [p.nom_complet, *p.noms_alternatifs]:
        famille = p.nom_famille if nom == p.nom_complet else ""
        famille = nom_famille_probable(nom, famille)
        for nf in cles_noms_famille(famille, nom):
            for pr in cles_prenoms(nom, famille):
                cles.add((nf, pr))
    return frozenset(cles)


def noms_de(p: Personne) -> list[tuple[str, str]]:
    """Les noms d'une personne : [(nom complet, nom de famille)], nom principal d'abord."""
    return [(p.nom_complet, p.nom_famille)] + [(n, "") for n in p.noms_alternatifs]


def cles_blocage_variantes(p: Personne, phonetique: Phonetique | None = None) -> frozenset[tuple]:
    """Clés de blocage du mode variantes : celles de `cles_blocage` (groupes), plus la graphie
    d'origine (« orig »), le nom complet normalisé (« id ») et les codes phonétiques (« phon »)."""
    cles: set[tuple] = set(cles_blocage(p))
    for nom, famille in noms_de(p):
        k = cles_nom(nom, famille)
        if k.identite:
            cles.add(("id", k.identite))
        for nf in k.textes_famille:
            for pr in k.prenoms:
                cles.add(("orig", nf, pr))
                if phonetique and (code_nf := phonetique(nf)) and (code_pr := phonetique(pr)):
                    cles.add(("phon", code_nf, code_pr))
    return frozenset(cles)


class IndexCandidats:
    """Index inversé (nom de famille, prénom) -> personnes, construit une fois.

    `variantes=True` : index élargi (voir l'en-tête du module) ; `phonetique` : fonction
    texte -> code, utilisée seulement avec `variantes=True`."""

    def __init__(self, population: Iterable[Personne], variantes: bool = False,
                 phonetique: Phonetique | None = None):
        self.variantes = variantes
        self.phonetique = phonetique
        self.personnes: dict[Cle, Personne] = {}
        self._index: dict[tuple, set[Cle]] = defaultdict(set)
        for p in population:
            c = cle(p)
            self.personnes[c] = p
            for b in self._cles(p):
                self._index[b].add(c)

    def _cles(self, p: Personne) -> frozenset[tuple]:
        return cles_blocage_variantes(p, self.phonetique) if self.variantes else cles_blocage(p)

    def niveau(self, p: Personne, q: Personne) -> NiveauNom:
        """Meilleur niveau de ressemblance entre un nom de `p` et un nom de `q`."""
        cles_q = [cles_nom(n, f) for n, f in noms_de(q)]
        return max((comparer_cles(cles_nom(n, f), k, self.phonetique).niveau
                    for n, f in noms_de(p) for k in cles_q), default=NiveauNom.AUCUN)

    def candidats(
        self,
        p: Personne,
        exclure_meme_arbre: bool = False,
        arbres_exclus: Iterable[int] = (),
        sexe_compatible: bool = True,
    ) -> list[Cle]:
        """Les candidats de `p` (sans `p` lui-même), triés par clé.

        `exclure_meme_arbre` : si vrai, on ne propose pas les personnes du même arbre (faux par
        défaut : des doublons existent aussi à l'intérieur d'un arbre).
        `arbres_exclus` : arbres jamais proposés (ex. l'arbre des clones).
        `sexe_compatible` : on écarte les sexes connus et différents (M vs F).
        """
        return sorted(self._filtrer(p, exclure_meme_arbre, arbres_exclus, sexe_compatible))

    def candidats_avec_niveau(
        self,
        p: Personne,
        exclure_meme_arbre: bool = False,
        arbres_exclus: Iterable[int] = (),
        sexe_compatible: bool = True,
    ) -> dict[Cle, NiveauNom]:
        """Comme `candidats`, avec le meilleur `NiveauNom` de chaque candidat (triés par clé)."""
        trouves = self._filtrer(p, exclure_meme_arbre, arbres_exclus, sexe_compatible)
        return {c: self.niveau(p, self.personnes[c]) for c in sorted(trouves)}

    def _filtrer(self, p, exclure_meme_arbre, arbres_exclus, sexe_compatible) -> list[Cle]:
        moi = cle(p)
        exclus = {int(a) for a in arbres_exclus}
        trouves: set[Cle] = set()
        for b in self._cles(p):
            trouves |= self._index.get(b, set())
        resultat = []
        for c in trouves:
            if c == moi or c[0] in exclus:
                continue
            if exclure_meme_arbre and c[0] == moi[0]:
                continue
            q = self.personnes[c]
            if sexe_compatible and {p.sexe, q.sexe} == {"M", "F"}:
                continue
            resultat.append(c)
        return resultat


def generer_candidats(
    requetes: Iterable[Personne], population: Iterable[Personne],
    variantes: bool = False, phonetique: Phonetique | None = None, **options
) -> dict[Cle, list[Cle]]:
    """{clé de la requête: [clés des candidats]} (options : voir `IndexCandidats.candidats` ;
    `variantes` et `phonetique` : voir `IndexCandidats`)."""
    index = IndexCandidats(population, variantes, phonetique)
    return {cle(p): index.candidats(p, **options) for p in requetes}
