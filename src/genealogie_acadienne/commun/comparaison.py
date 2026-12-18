"""
Comparer deux personnes pour décider si c'est la même.

Une fois que `noms.py` a trouvé des gens du même nom, on les
compare ici. Module pur : aucune base de données, aucune entrée/sortie. Chaque métrique est une petite fonction `comparer_xxx(a, b)` qui
regarde une seule chose et renvoie un rapport (valeurs + `verdict`).

Les 7 métriques : naissance, baptême, décès, sépulture, mariage (nom du conjoint +
année), ascendants, et descendants (et le 8ème, période de vie estimée).

Étapes :
  1. les personnes sont déjà chargées en objets `Personne` (`modele.py`) ;
  2. `comparer(a, b)` lance toutes les métriques et renvoie un rapport par
     métrique
  3. on compare les proches par npm normalisé et les dates par année
  4. si une date manque, on estime la période de vie à partir des proches et
     des dates connues.

Pour les parents et les enfants, on ne regarde que le nom et l'année de naissance. Mais on pourrait en regarder plus profondément. Faire attention de ne pastourner en rond entre proches.

À ajouter :
  - comparer les noms de façon plus souple : homophones, fautes de frappe, deuxièmes prénoms (RapidFuzz ou comparaison phonétique), variantes orthographiques, etc.
  - un contrôle plus profond des ascendants/descendants : plus d'un niveau, ou tous leurs faits sauf le lien de parenté
  - créer une formule pour pondérer les critères, pour donner un score final à la comparaison. Elle devrait tenir compte d'information contradictoires vs valeurs inconnues, les critères plus fortes, etc.	
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from .modele import Mariage, Personne, Proche
from .variantes import cles_nom, meme_nom_variante

ECART_GENERATION = 28  # âge typique d'un parent à la naissance d'un enfant
ECART_MARIAGE = 28     # années entre une naissance et le mariage
MARGE_PERIODE = 40     # écart max toléré entre deux périodes de vie estimées

# --- Types des rapports de comparaison -------------------------------------
# Chaque métrique renvoie un petit rapport (un TypedDict ci-dessous). Le champ `verdict` résume la métrique
VerdictAnnee = Literal["identique", "proche", "different", "inconnu"]
VerdictMariage = Literal["identique", "proche", "meme_conjoint", "autre_conjoint", "inconnu"]
VerdictPeriode = Literal["chevauchement", "proche", "different", "inconnu"]
VerdictNoms = Literal["communs", "aucun_commun", "inconnu"]


class RapportAnnee(TypedDict, total=False):
    """Comparaison d'une année (naissance, décès, baptême, sépulture)."""
    metrique: str
    a: int | None
    b: int | None
    ecart: int | None
    verdict: VerdictAnnee


class RapportMariage(TypedDict, total=False):
    """Comparaison des mariages (conjoints partagés, unions exactes/proches)."""
    metrique: str
    n_a: int
    n_b: int
    noms_communs: list[str]
    n_noms_communs: int
    n_exacts: int
    n_proches: int
    verdict: VerdictMariage


class RapportPeriode(TypedDict, total=False):
    """Comparaison des périodes de vie estimées (chevauchement / écart)."""
    metrique: str
    a: tuple[int | None, int | None] | None
    b: tuple[int | None, int | None] | None
    methode_a: str
    methode_b: str
    ecart: int | None
    verdict: VerdictPeriode


class RapportNoms(TypedDict, total=False):
    """Comparaison de noms de proches (ascendants, descendants)."""
    metrique: str
    n_a: int
    n_b: int
    communs: list[str]
    n_communs: int
    verdict: VerdictNoms


Rapport = dict[str, Any]
RapportComplet = dict[str, Any]


def annee_naissance_estimee(p: Personne) -> tuple[int | None, str]:
    """Estime l'année de naissance. Renvoie (annee, methode).
    On essaie, dans l'ordre : la vraie naissance, le baptême, puis les proches (enfants, mariage, conjoint, parents), le chr."""
    if p.faits.get("BIRT"):
        return p.faits["BIRT"], "naissance"
    # Le baptême se passe directement après la naissance habituellement.
    if p.faits.get("BAPM"):
        return p.faits.get("BAPM"), "bapteme"

    # Trouver le date de naissance du premier enfant, puis soustraire l'écart de génération.
    annees_enfants = [e["naissance"] for e in p.enfants if e["naissance"]]
    if annees_enfants:
        return min(annees_enfants) - ECART_GENERATION, "via enfants"

    # Trouver le date du premier mariage, puis soustraire l'écart de mariage.
    annees_mariage = [m["annee"] for m in p.mariages if m["annee"]]
    if annees_mariage:
        return min(annees_mariage) - ECART_MARIAGE, "via mariage"

    # Trouver le moyenne des dates de naissance des conjoints.
    annees_conjoint = [c["naissance"] for c in p.conjoints if c["naissance"]]
    if annees_conjoint:
        return round(sum(annees_conjoint) / len(annees_conjoint)), "via conjoint"

    # Trouver le date de naissance du parent le plus âgé, puis ajouter l'écart de génération.
    annees_parents = [r["naissance"] for r in p.parents if r["naissance"]]
    if annees_parents:
        return max(annees_parents) + ECART_GENERATION, "via parents"

    # Le chr se trouve seulment 4 fois dans la base de données.
    if p.faits.get("CHR"):
        return p.faits.get("CHR"), "chr"

    return None, "inconnue"

def periode_active(p: Personne) -> tuple[int | None, int | None, str]:
    """Estime la période où la personne était vivante : (naissance estimée, fin, methode).

    la `fin` est la dernière trace de vie : décès/sépulture, ou la dernière date active connue (mariage, naissance d'un enfant).
    Renvoie (None, None, "inconnue") si on ne sait vraiment rien.
    """
    debut, methode = annee_naissance_estimee(p)

    # Trouver les dates de décès, sépulture, baptême, chr.
    traces = []
    for fait in ("DEAT", "BURI", "BAPM", "CHR"):
        if p.faits.get(fait):
            traces.append(p.faits[fait])
    # Ajouter les dates de mariage, de naissance d'un enfant.
    traces += [m["annee"] for m in p.mariages if m["annee"]]
    traces += [e["naissance"] for e in p.enfants if e["naissance"]]

    fin = max(traces) if traces else debut
    if debut is not None and fin is not None and fin < debut:
        fin = debut
    if debut is None:
        return None, None, "inconnue"
    return debut, fin, methode

def _comparer_annee(ya: int | None, yb: int | None, proche: int = 3) -> RapportAnnee:
    """Compare deux années : verdict identique / proche / different / inconnu."""
    if ya is None or yb is None:
        return {"a": ya, "b": yb, "ecart": None, "verdict": "inconnu"}
    ecart = abs(ya - yb)
    verdict = "identique" if ecart == 0 else "proche" if ecart <= proche else "different"
    return {"a": ya, "b": yb, "ecart": ecart, "verdict": verdict}

def comparer_naissance(a: Personne, b: Personne, proche: int = 3) -> RapportAnnee:
    r = _comparer_annee(a.faits.get("BIRT"), b.faits.get("BIRT"), proche)
    r["metrique"] = "naissance"
    return r

def comparer_deces(a: Personne, b: Personne, proche: int = 3) -> RapportAnnee:
    r = _comparer_annee(a.faits.get("DEAT"), b.faits.get("DEAT"), proche)
    r["metrique"] = "deces"
    return r

def comparer_bapteme(a: Personne, b: Personne, proche: int = 3) -> RapportAnnee:
    ya = a.faits.get("BAPM") or a.faits.get("CHR")
    yb = b.faits.get("BAPM") or b.faits.get("CHR")
    r = _comparer_annee(ya, yb, proche)
    r["metrique"] = "bapteme"
    return r


def comparer_sepulture(a: Personne, b: Personne, proche: int = 3) -> RapportAnnee:
    r = _comparer_annee(a.faits.get("BURI"), b.faits.get("BURI"), proche)
    r["metrique"] = "sepulture"
    return r


# TODO / À FAIRE : Pour comparer les conjoints, on devrait utiliser RapidFuzz ou une comparaison phonétique, ou regarder les deuxièmes prénoms.
def comparer_mariage(a: Personne, b: Personne, proche: int = 2,
                     variantes: bool = False) -> RapportMariage:
    """Compare les mariages en regardant le NOM DU CONJOINT et l'ANNÉE.

    Avec `variantes=True`, deux conjoints sont les mêmes s'ils le sont à leurs variantes
    près (`meme_nom_variante`) et non seulement si leur nom normalisé est identique.

    Chacun peut avoir plusieurs mariages. Un mariage peut avoir un conjoint INCONNU (nom absent dans le GEDCOM).
    """
    mariages_a, mariages_b = a.mariages, b.mariages
    noms_a = {m["conjoint_norm"] for m in mariages_a if m["conjoint_norm"]}
    noms_b = {m["conjoint_norm"] for m in mariages_b if m["conjoint_norm"]}
    # Conjoints communs entre les deux personnes (sans prendre en compte les conjoints inconnus)
    if variantes:
        cles_a = {n: _cles_conjoint(m) for m in mariages_a if (n := m["conjoint_norm"])}
        cles_b = {n: _cles_conjoint(m) for m in mariages_b if (n := m["conjoint_norm"])}
        conjoints_communs = _communs_variantes(cles_a, cles_b)
    else:
        conjoints_communs = noms_a & noms_b

    def meme_conjoint(m_a: Mariage, m_b: Mariage) -> bool:
        if m_a["conjoint_norm"] == m_b["conjoint_norm"]:
            return True
        return variantes and meme_nom_variante(_cles_conjoint(m_a), _cles_conjoint(m_b))

    def compatibles(mariage_a: Mariage, mariage_b: Mariage) -> bool:
        """Deux mariages peuvent être la même union. Conjoints connus qui concordent, ou au moins un conjoint inconnu."""
        nom_a, nom_b = mariage_a["conjoint_norm"], mariage_b["conjoint_norm"]
        if nom_a and nom_b:
            # Si les conjoints sont connus et sont les mêmes
            return meme_conjoint(mariage_a, mariage_b)
        # Si un des conjoints est inconnu
        return True

    n_exacts = n_proches = 0
    for mariage_a in mariages_a:
        annee_a, nom_a = mariage_a["annee"], mariage_a["conjoint_norm"]
        if not annee_a:
            continue
        exact_nom = False
        meilleur_ecart = None
        for mariage_b in mariages_b:
            if not mariage_b["annee"] or not compatibles(mariage_a, mariage_b):
                continue
            ecart = abs(annee_a - mariage_b["annee"])
            meilleur_ecart = ecart if meilleur_ecart is None else min(meilleur_ecart, ecart)
            if ecart == 0 and nom_a and mariage_b["conjoint_norm"] and meme_conjoint(mariage_a, mariage_b):
                exact_nom = True
        if exact_nom:
            n_exacts += 1
        elif meilleur_ecart is not None and meilleur_ecart <= proche:
            n_proches += 1

    if not mariages_a or not mariages_b:
        verdict = "inconnu"
    elif n_exacts:
        verdict = "identique"
    elif n_proches:
        verdict = "proche"
    elif conjoints_communs:
        verdict = "meme_conjoint"
    elif noms_a and noms_b:
        verdict = "autre_conjoint"
    else:
        verdict = "inconnu"

    return {"metrique": "mariage",
            "n_a": len(mariages_a), "n_b": len(mariages_b),
            "noms_communs": sorted(conjoints_communs),
            "n_noms_communs": len(conjoints_communs),
            "n_exacts": n_exacts, "n_proches": n_proches,
            "verdict": verdict}


def comparer_periode_estimee(a: Personne, b: Personne, marge: int = MARGE_PERIODE) -> RapportPeriode:
    # Debut et fin de la période de vie estimée
    da, fa, methode_a = periode_active(a)
    db, fb, methode_b = periode_active(b)
    r: RapportPeriode = {"metrique": "periode_estimee",
         "a": (da, fa) if da is not None else None,
         "b": (db, fb) if db is not None else None,
         "methode_a": methode_a, "methode_b": methode_b}
    if da is None or db is None:
        r["ecart"] = None
        r["verdict"] = "inconnu"
        return r

    # Écart entre les deux intervalles (0 s'ils se chevauchent).
    ecart = max(0, max(da, db) - min(fa, fb))
    r["ecart"] = ecart
    r["verdict"] = ("chevauchement" if ecart == 0 else "proche" if ecart <= marge else "different")
    return r


def _cles_conjoint(m: Mariage):
    return cles_nom(m.get("conjoint") or m["conjoint_norm"])


def _cles_proche(x: Proche):
    return cles_nom(x.get("nom") or x["nom_norm"])


def _communs_variantes(cles_a: dict, cles_b: dict) -> set[str]:
    """Noms normalisés partagés, chaque proche partagé compté UNE fois.

    `cles_x` : {nom normalisé: clés du nom}. Deux proches sont partagés si leurs noms normalisés
    sont égaux OU s'ils sont le même nom à leurs variantes près (`meme_nom_variante`). On
    renvoie les noms d'un seul côté (le plus petit ensemble, à égalité l'ordre alphabétique),
    pour que le résultat ne dépende pas de l'ordre de `a` et `b`."""
    vus_a = {n for n, k in cles_a.items()
             if n in cles_b or any(meme_nom_variante(k, kb) for kb in cles_b.values())}
    vus_b = {n for n, k in cles_b.items()
             if n in cles_a or any(meme_nom_variante(ka, k) for ka in cles_a.values())}
    return min(vus_a, vus_b, key=lambda s: (len(s), sorted(s)))


def _comparer_noms(proches_a: list[Proche], proches_b: list[Proche],
                   variantes: bool = False) -> RapportNoms:
    """Noms en commun entre deux listes de proches (parents, enfants...).

    Avec `variantes=True`, deux proches sont « en commun » si leur nom normalisé est égal ou
    s'ils ont le même nom à leurs variantes près (`meme_nom_variante`), comptés une fois."""
    sa = {x["nom_norm"] for x in proches_a if x["nom_norm"]}
    sb = {x["nom_norm"] for x in proches_b if x["nom_norm"]}
    if variantes:
        communs = _communs_variantes({x["nom_norm"]: _cles_proche(x) for x in proches_a if x["nom_norm"]},
                                     {x["nom_norm"]: _cles_proche(x) for x in proches_b if x["nom_norm"]})
    else:
        communs = sa & sb
    if not sa or not sb:
        verdict = "inconnu"
    elif communs:
        verdict = "communs"
    else:
        verdict = "aucun_commun"
    return {"n_a": len(sa), "n_b": len(sb),
            "communs": sorted(communs), "n_communs": len(communs),
            "verdict": verdict}


def comparer_ascendants(a: Personne, b: Personne, variantes: bool = False) -> RapportNoms:
    r = _comparer_noms(a.parents, b.parents, variantes)
    r["metrique"] = "ascendants"
    return r

def comparer_descendants(a: Personne, b: Personne, variantes: bool = False) -> RapportNoms:
    r = _comparer_noms(a.enfants, b.enfants, variantes)
    r["metrique"] = "descendants"
    return r


METRIQUES = (
    comparer_naissance,
    comparer_bapteme,
    comparer_deces,
    comparer_sepulture,
    comparer_mariage,
    comparer_periode_estimee,
    comparer_ascendants,
    comparer_descendants,
)


METRIQUES_VARIANTES = (comparer_mariage, comparer_ascendants, comparer_descendants)


def comparer(a: Personne, b: Personne, *, variantes: bool = False) -> RapportComplet:
    """Lance toutes les métriques et renvoie {nom_metrique: rapport}.

    `variantes=True` : les proches (conjoints, parents, enfants) sont comparés à leurs
    variantes de nom près (`meme_nom_variante`) au lieu du nom normalisé exact."""
    resultats: RapportComplet = {}
    for fn in METRIQUES:
        r = fn(a, b, variantes=True) if variantes and fn in METRIQUES_VARIANTES else fn(a, b)
        resultats[r["metrique"]] = r
    return resultats


def _intervalle_txt(bornes: tuple[int | None, int | None] | None) -> str:
    """Debut-Fin ou juste le debut si c'est la même année."""
    if not bornes:
        return "?"
    debut, fin = bornes
    return f"{debut}" if debut == fin else f"{debut}-{fin}"


def _ecart_txt(ecart: int | None) -> str:
    """Écart en années, ou vide si inconnu."""
    return "" if ecart is None else f"écart {ecart} an(s)"


def _detail_comparaison(nom: str, r: Rapport) -> str:
    """Texte propre à chaque type de métrique (noms, intervalle, mariage, année)."""
    if "communs" in r:  # noms (parents, enfants, conjoints)
        communs = f" : {', '.join(r['communs'])}" if r["communs"] else ""
        return f"{r['n_communs']} commun(s){communs} (A={r['n_a']}, B={r['n_b']})"
    if nom == "periode_estimee":  # intervalle
        ecart = "chevauchement" if r["ecart"] == 0 else _ecart_txt(r["ecart"])
        return (f"A={_intervalle_txt(r['a'])} ({r['methode_a']}) "
                f"B={_intervalle_txt(r['b'])} ({r['methode_b']}) {ecart}")
    if nom == "mariage":  # conjoints partagés + mariages exacts
        noms = f" : {', '.join(r['noms_communs'])}" if r["noms_communs"] else ""
        return (f"{r['n_noms_communs']} conjoint(s) commun(s){noms}, "
                f"{r['n_exacts']} exact(s), {r['n_proches']} proche(s) "
                f"(A={r['n_a']}, B={r['n_b']})")
    return f"A={r['a']} B={r['b']} {_ecart_txt(r['ecart'])}"


def afficher_comparaison(a: Personne, b: Personne, rapport: RapportComplet) -> None:
    print(f"A : {a}")
    print(f"B : {b}\n")
    for nom, r in rapport.items():
        print(f"  {nom:16s} [{r['verdict']:14s}] {_detail_comparaison(nom, r)}")
