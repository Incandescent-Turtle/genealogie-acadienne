"""Formes canoniques des noms (aucune base)."""

import pytest

from genealogie_acadienne.commun.variantes import (
    CANONIQUE_PRENOM,
    CANONIQUES_PRENOM,
    GROUPES_PRENOMS,
    classer_parentheses,
    cle_nom_famille,
    cle_prenom,
    cles_noms_famille,
    cles_prenom,
    cles_prenoms,
    nom_famille_probable,
    parentheses_nom_famille,
    parentheses_prenoms,
)


@pytest.mark.parametrize("a, b", [
    ("Comeau", "Comeaux"), ("Thibodeau", "Thibodeaux"), ("Arsenault", "Arseneau"),
    ("Doucet", "Doucette"), ("Melanson", "Melançon"), ("Theriot", "Terriot"),
    ("Thériault", "Theriot"), ("Savoie", "Savoy"), ("Boudreau", "Boudrot"),
    ("LeBlanc", "Le Blanc"), ("Landry", "Landrie"), ("d'Entremont", "Entremont"),
])
def test_variantes_nom_famille(a, b):
    assert cle_nom_famille(a) == cle_nom_famille(b)


def test_noms_differents_restent_differents():
    assert cle_nom_famille("Comeau") != cle_nom_famille("Cormier")
    assert cle_nom_famille("Babin") != cle_nom_famille("Bourg")


def test_prenoms():
    assert cle_prenom("Mary") == cle_prenom("Marie") == "marie"
    assert cle_prenom("John") == "jean" and cle_prenom("Élisabeth") == "elisabeth"
    assert cle_prenom("Osite") == "osite"  # absent de la table : tel quel
    assert cles_prenoms("Mary Louise Comeaux dite Rose", "Comeaux") == {"marie", "louise", "rosalie"}


@pytest.mark.parametrize("a, b", [
    ("Harry", "Henri"), ("Henry", "Henri"), ("Hattie", "Henriette"), ("Bob", "Robert"),
    ("Ralph", "Raphaël"), ("Tim", "Timothée"), ("Alphée", "Alpheus"), ("Fred", "Frédéric"),
    ("Ned", "Édouard"), ("Peggy", "Marguerite"), ("Polly", "Mary"), ("Dolly", "Dorothée"),
    ("Sophie", "Sophia"), ("Jim", "Jacques"), ("Willie", "Guillaume"), ("Lizzie", "Élisabeth"),
])
def test_surnoms_et_formes_anglaises(a, b):
    assert cle_prenom(a) == cle_prenom(b)


def test_surnoms_dans_les_cles_de_personne():
    # prénom propre « Henri » et alias « Harry » : même clé
    assert cles_prenoms("Henri Faux dit Harry", "Faux") == {"henri"}
    assert cles_prenoms("Harry Faux", "Faux") == {"henri"}


def test_surnom_ambigu_a_plusieurs_formes_canoniques():
    assert cles_prenom("Fred") == {"alfred", "frederic"}
    assert cles_prenom("Sam") == {"samuel", "anselme"}
    assert cles_prenom("Alex") == {"alexandre", "alexis"}
    assert cles_prenom("Jenny") == {"genevieve", "jeanne"}
    assert cles_prenom("Marie") == {"marie"} and cles_prenom("Inconnu") == {"inconnu"}
    # cle_prenom reste une seule chaîne : la première forme canonique
    assert cle_prenom("Fred") == "frederic"
    assert CANONIQUE_PRENOM["jenny"] == "genevieve"
    assert cles_prenoms("Fred Faux", "Faux") == {"alfred", "frederic"}
    # les deux formes se retrouvent : Alfred ~ Fred ~ Frédéric par le surnom
    assert cles_prenoms("Alfred Faux", "Faux") & cles_prenoms("Fred Faux", "Faux")
    assert cles_prenoms("Frédéric Faux", "Faux") & cles_prenoms("Fred Faux", "Faux")


def test_toute_variante_est_dans_le_dictionnaire():
    assert all(g[0] in CANONIQUES_PRENOM[v] for g in GROUPES_PRENOMS for v in g)


def test_dit_comme_nom_de_famille():
    assert cles_noms_famille("Doucet", "Jean Doucet dit Laverdure") == {
        cle_nom_famille("Doucet"), cle_nom_famille("Laverdure")}
    assert cles_noms_famille("", None) == frozenset()


def test_nom_famille_probable():
    assert nom_famille_probable("Jean Doucet dit Laverdure", "") == "doucet"
    assert nom_famille_probable("Jean", "") == ""
    assert nom_famille_probable("x", "Babin") == "Babin"


def test_cles_noms_famille_parentheses():
    # « Johnson (Jeanson) » : deux clés, pas une clé collée
    cles = cles_noms_famille("Johnson (Jeanson)", "Anne Johnson (Jeanson)")
    assert cles == {cle_nom_famille("Johnson"), cle_nom_famille("Jeanson")}
    assert cle_nom_famille("Johnson (Jeanson)") == cle_nom_famille("Johnson")
    # variante de prénom : clé de plus (blocage large)
    assert cle_nom_famille("Francis") in cles_noms_famille("Faux", "François (Francis) Faux")


def test_cles_noms_famille_nee_et_veuve():
    assert cles_noms_famille("Faux", "Anne Faux née Dupont") == {
        cle_nom_famille("Faux"), cle_nom_famille("Dupont")}
    assert cles_noms_famille("Faux", "Anne Faux (veuve Martin)") == {
        cle_nom_famille("Faux"), cle_nom_famille("Martin")}
    assert cles_noms_famille("Faux", "Anne Faux née (Dupont)") == {
        cle_nom_famille("Faux"), cle_nom_famille("Dupont")}


def test_nom_inconnu_jamais_une_cle():
    for surn in ("? SANS NOM", "@N.N.", "NN", "Anonyme", "Unknown", "?", ""):
        assert cles_noms_famille(surn, f"Anne {surn}") == frozenset()
    assert cles_noms_famille("Faux", "Anne Faux dit Inconnu") == {cle_nom_famille("Faux")}


def test_chiffres_et_chiffres_romains_ignores_dans_les_cles():
    assert cle_nom_famille("Faux 2") == cle_nom_famille("Faux")
    assert cles_prenoms("Charles II Faux", "Faux") == {"charles"}


@pytest.mark.parametrize("a, b", [("MacGrath", "McGrath"), ("Mac Iver", "McIver"),
                                  ("MacKenna", "McKenna"), ("MACDONALD", "McDonald")])
def test_mac_mc(a, b):
    assert cle_nom_famille(a) == cle_nom_famille(b)


def test_mac_mc_pas_de_faux_rapprochement():
    for nom in ("Mack", "Macy", "Mace", "Macon"):
        assert cle_nom_famille(nom) != cle_nom_famille("Mc" + nom[3:]) or nom[3:] == ""
        assert cle_nom_famille(nom).startswith("mac")


def test_classer_parentheses():
    # graphie du nom de famille
    assert classer_parentheses("Anne Doucet (Dousset)", "Doucet") == {"dousset": "nom"}
    assert classer_parentheses("Anne Melanson (Melançon)", "Melanson") == {"melancon": "nom"}
    # prénom : forme anglaise d'un prénom de la personne, ou prénom connu
    assert classer_parentheses("François (Francis) Faux", "Faux") == {"francis": "prenom"}
    assert classer_parentheses("Anne (Annie) Faux", "Faux") == {"annie": "prenom"}
    # rien ne permet de trancher
    assert classer_parentheses("Anne Faux (Zorglub)", "Faux") == {"zorglub": "les_deux"}
    # variante dans le nom de famille, plusieurs variantes
    assert classer_parentheses("Eva Johnson (Jeanson)", "Johnson (Jeanson)") == {"jeanson": "nom"}
    assert classer_parentheses("Anne (Nana, Zorglub) Faux", "Faux") == {
        "nana": "les_deux", "zorglub": "les_deux"}
    assert classer_parentheses("Anne Faux", "Faux") == {}
    assert parentheses_nom_famille("Anne Faux (Zorglub)", "Faux") == {"zorglub"}
    assert parentheses_prenoms("Anne Faux (Zorglub)", "Faux") == {"zorglub"}
    assert parentheses_prenoms("Anne Doucet (Dousset)", "Doucet") == frozenset()


def test_surnoms_non_verifies_retires():
    for v in ("sophique", "pierrotte", "edee"):
        assert v not in CANONIQUES_PRENOM


def test_titres_pas_des_cles():
    assert cles_noms_famille("Faux", "Dr Paul Faux dit Docteur") == {cle_nom_famille("Faux")}
    assert cles_noms_famille("Docteur", "Paul Docteur") == frozenset()
    assert cles_prenoms("Père Jean Faux", "Faux") == {"jean"}


def test_elise_est_une_variante_d_elisabeth():
    assert (cles_prenoms("Elise Melanson", "Melanson")
            == cles_prenoms("Elizabeth Melanson", "Melanson"))


def test_meme_nom_variante_regle_du_sous_ensemble():
    from genealogie_acadienne.commun.variantes import cles_nom, meme_nom_variante
    ml = cles_nom("Marie Louise Doucet", "Doucet")
    assert meme_nom_variante(ml, cles_nom("Louise Doucet"))          # sans nom_famille
    assert meme_nom_variante(ml, cles_nom("Mary Louise Doucette", "Doucette"))
    assert not meme_nom_variante(ml, cles_nom("Marie Anne Doucet"))
    assert not meme_nom_variante(ml, cles_nom("Marie Louise Comeau"))
    assert not meme_nom_variante(cles_nom("Doucet", "Doucet"), ml)   # sans prénom


# --- comparaison graduée : comparer_noms, meme_nom ---------------------------------

from genealogie_acadienne.commun.variantes import (  # noqa: E402
    NiveauNom, cles_nom, comparer_noms, meme_nom, meme_nom_variante,
)

N = NiveauNom


def niveau(a, b, phon=None):
    return comparer_noms(a, None, b, None, phon).niveau


def test_ordre_des_niveaux():
    assert (N.IDENTIQUE > N.VARIANTE > N.VARIANTE_AMBIGUE > N.SOUS_ENSEMBLE
            > N.PHONETIQUE > N.PARTIEL > N.AUCUN)


@pytest.mark.parametrize("nom", ["Pierre", "? Doucet", "Marie ?", "N.N. Doucet", "@N.N. Doucet",
                                 "Marie Louise Doucet", "? SANS NOM"])
def test_noms_identiques_toujours_identiques(nom):
    assert niveau(nom, nom) == N.IDENTIQUE
    assert niveau(nom, nom.upper()) == N.IDENTIQUE
    assert meme_nom_variante(cles_nom(nom), cles_nom(nom))
    assert meme_nom(cles_nom(nom), cles_nom(nom), N.IDENTIQUE)


def test_noms_vides_ne_concordent_pas():
    assert niveau("", "") == N.AUCUN
    assert niveau(None, "Marie Doucet") == N.AUCUN


def test_pas_de_chaine_fred_alfred_frederic():
    assert niveau("Fred Doucet", "Alfred Doucet") == N.VARIANTE_AMBIGUE
    assert niveau("Fred Doucet", "Frédéric Doucet") == N.VARIANTE_AMBIGUE
    assert niveau("Alfred Doucet", "Frédéric Doucet") < N.SOUS_ENSEMBLE
    assert not meme_nom_variante(cles_nom("Alfred Doucet"), cles_nom("Frédéric Doucet"))


def test_pas_de_chaine_harry():
    # Harry est listé avec Henri ; s'il l'était aussi avec Harold, Henri !~ Harold quand même
    assert niveau("Harry Doucet", "Henri Doucet") in (N.VARIANTE, N.VARIANTE_AMBIGUE)
    assert niveau("Henri Doucet", "Harold Doucet") < N.SOUS_ENSEMBLE


def test_variante_directe():
    assert niveau("Marie Doucet", "Mary Doucet") == N.VARIANTE
    assert niveau("Elise Melanson", "Élisabeth Melanson") == N.VARIANTE
    assert niveau("Jean Doucet", "John Doucette") == N.VARIANTE   # nom : Doucet ~ Doucette


def test_sous_ensemble_et_partiel():
    ml = "Marie Louise Doucet"
    assert niveau(ml, "Louise Doucet") == N.SOUS_ENSEMBLE
    assert niveau("Louise Doucet", ml) == N.SOUS_ENSEMBLE
    assert niveau("Marie Doucet", "Marie Anne Doucet") == N.SOUS_ENSEMBLE
    assert niveau(ml, "Mary Louise Doucet") == N.VARIANTE
    assert niveau(ml, "Marie Anne Doucet") == N.PARTIEL
    assert niveau(ml, "Anne Doucet") == N.AUCUN
    assert niveau(ml, "Marie Louise Comeau") == N.AUCUN


def test_niveaux_separes_prenoms_et_noms():
    r = comparer_noms("Mary Doucet", None, "Marie Doucette", None)
    assert (r.prenoms, r.noms_famille, r.niveau) == (N.VARIANTE, N.VARIANTE, N.VARIANTE)
    r = comparer_noms("Marie Doucet", None, "Marie Doucet", "Doucet")
    assert r.niveau == N.IDENTIQUE
    r = comparer_noms("Marie Louise Doucet", None, "Louise Doucet", None)
    assert (r.prenoms, r.noms_famille) == (N.SOUS_ENSEMBLE, N.IDENTIQUE)


def test_noms_dit():
    assert niveau("Jean Doucet dit Laverdure", "Jean Laverdure") >= N.SOUS_ENSEMBLE
    assert niveau("Marie Bourgeois dite Rose", "Rose Bourgeois") >= N.SOUS_ENSEMBLE
    assert niveau("Jean Doucet dit Laverdure", "Pierre Laverdure") == N.AUCUN


def test_initiales_et_composes():
    r = comparer_noms("J. Ernest Thimot", None, "Ernest Thimot", None)
    assert (r.prenoms, r.noms_famille, r.niveau) == (N.SOUS_ENSEMBLE, N.IDENTIQUE, N.SOUS_ENSEMBLE)
    assert niveau("J. Ernest Thimot", "Jean Ernest Thimot") == N.SOUS_ENSEMBLE   # J. ne vaut pas Jean
    assert niveau("J. Ernest Thimot", "j ernest thimot") == N.IDENTIQUE
    r = comparer_noms("Marie Anne Doucet", None, "Anne Marie Doucet", None)
    assert (r.prenoms, r.niveau) == (N.VARIANTE, N.VARIANTE)
    assert niveau("Jean-Baptiste Doucet", "Jean Baptiste Doucet") == N.IDENTIQUE
    assert niveau("Jean-Baptiste Doucet", "Baptiste Doucet") == N.SOUS_ENSEMBLE


def fonem_bidon(texte):
    return texte[0] if texte else ""        # même première lettre = même code


def test_phonetique_seulement_si_fournie():
    assert niveau("Marie Vignault", "Marie Vigneau") == N.VARIANTE      # Vignault ~ Vigneau (règle -ault/-eau)
    assert niveau("Marie Doucet", "Marie Doussin") == N.AUCUN
    assert niveau("Marie Doucet", "Marie Doussin", fonem_bidon) == N.PHONETIQUE
    r = comparer_noms("Marie Doucet", None, "Marie Doussin", None, fonem_bidon)
    assert (r.prenoms, r.noms_famille) == (N.IDENTIQUE, N.PHONETIQUE)
    assert niveau("Marie Doucet", "Marie Doussin", lambda t: "") == N.AUCUN


def test_meme_nom_niveau_min():
    a, b = cles_nom("Marie Louise Doucet"), cles_nom("Louise Doucet")
    assert meme_nom(a, b)
    assert not meme_nom(a, b, N.VARIANTE_AMBIGUE)
    assert not meme_nom(cles_nom("Marie Louise Doucet"), cles_nom("Marie Anne Doucet"))
    assert meme_nom(cles_nom("Marie Louise Doucet"), cles_nom("Marie Anne Doucet"), N.PARTIEL)


def test_superset_de_l_ancienne_regle():
    noms = ["Marie Louise Doucet", "Louise Doucet", "Mary Louise Doucette", "Fred Doucet",
            "Alfred Pierre Doucet", "Marie Anne Doucet", "Jean Comeau"]
    for x in noms:
        for y in noms:
            a, b = cles_nom(x), cles_nom(y)
            ancien = bool(a[0] and b[0] and a[1] & b[1] and (a[0] <= b[0] or b[0] <= a[0]))
            if ancien:
                assert meme_nom_variante(a, b), (x, y)
