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
