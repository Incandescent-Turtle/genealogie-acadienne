from familles import personne

from genealogie_acadienne.commun.candidats import IndexCandidats, cles_blocage, generer_candidats


def test_cles_blocage_noms_alternatifs():
    p = personne("I1", "Marie Louise Comeaux", "F", nom_famille="Comeaux",
                 noms_alternatifs=["Marie Babin"])
    assert {nf for nf, _ in cles_blocage(p)} == {"como", "babin"}


def test_candidats_relaches():
    requete = personne("Q", "Marie Louise Comeaux", "F", tree_id=9, nom_famille="Comeaux")
    population = [
        personne("A", "Louise Comeau", "F", tree_id=1, nom_famille="Comeau"),     # prénom omis + variante
        personne("B", "Mary Comeaux", "F", tree_id=2, nom_famille="Comeaux"),      # anglicisé
        personne("C", "Rose Comeau dite Louise", "F", tree_id=3, nom_famille="Comeau"),  # alias
        personne("D", "Anne Comeau", "F", tree_id=1, nom_famille="Comeau"),        # aucun prénom commun
        personne("E", "Louis Comeau", "M", tree_id=1, nom_famille="Comeau"),       # autre prénom
        personne("F", "Louise Cormier", "F", tree_id=1, nom_famille="Cormier"),    # autre nom
        personne("G", "Marie Comeau", "F", tree_id=9, nom_famille="Comeau"),       # même arbre
        personne("H", "Marie Comeau", "M", tree_id=4, nom_famille="Comeau"),       # sexe différent
        personne("J", "Marie Comeau", "U", tree_id=5, nom_famille="Comeau"),       # sexe inconnu : gardée
    ]
    attendus = [(1, "A"), (2, "B"), (3, "C"), (5, "J")]
    index = IndexCandidats(population + [requete])
    assert index.candidats(requete, exclure_meme_arbre=True) == attendus
    assert (9, "G") in index.candidats(requete)                   # même arbre : proposé par défaut
    assert (4, "H") in index.candidats(requete, exclure_meme_arbre=True, sexe_compatible=False)
    assert index.candidats(requete, exclure_meme_arbre=True, arbres_exclus=[1, 2]) == [(3, "C"), (5, "J")]
    assert generer_candidats([requete], population, exclure_meme_arbre=True)[(9, "Q")] == attendus


# --- mode variantes -----------------------------------------------------------------

from genealogie_acadienne.commun.variantes import NiveauNom


def test_candidats_variantes_defaut_inchange():
    q = personne("Q", "Pierre", "M", tree_id=9)
    population = [personne("A", "Pierre", "M", tree_id=1), q]
    assert IndexCandidats(population).candidats(q) == []              # pas de nom de famille : aucune clé
    assert generer_candidats([q], population) == {(9, "Q"): []}


def test_candidats_variantes_noms_identiques_de_toute_forme():
    q = personne("Q", "Pierre", "M", tree_id=9)
    population = [personne("A", "Pierre", "M", tree_id=1), personne("B", "? Doucet", "M", tree_id=2), q,
                  personne("C", "Jean", "M", tree_id=3)]
    index = IndexCandidats(population, variantes=True)
    assert index.candidats(q) == [(1, "A")]
    r = index.candidats_avec_niveau(q)
    assert r == {(1, "A"): NiveauNom.IDENTIQUE}
    assert generer_candidats([q], population, variantes=True) == {(9, "Q"): [(1, "A")]}


def test_candidats_variantes_superset_et_niveau():
    q = personne("Q", "Fred Doucet", "M", tree_id=9, nom_famille="Doucet")
    population = [
        personne("A", "Alfred Doucet", "M", tree_id=1, nom_famille="Doucet"),
        personne("B", "Fred Doucet", "M", tree_id=2, nom_famille="Doucet"),
        personne("C", "Frederic Doucet", "M", tree_id=3, nom_famille="Doucet"),
        personne("D", "Fred Comeau", "M", tree_id=4, nom_famille="Comeau"),
    ]
    defaut = IndexCandidats(population).candidats(q)
    index = IndexCandidats(population, variantes=True)
    assert set(defaut) <= set(index.candidats(q))
    assert index.candidats_avec_niveau(q) == {(1, "A"): NiveauNom.VARIANTE_AMBIGUE,
                                              (2, "B"): NiveauNom.IDENTIQUE,
                                              (3, "C"): NiveauNom.VARIANTE_AMBIGUE}


def test_candidats_variantes_phonetique_seulement_si_fournie():
    q = personne("Q", "Marie Doucet", "F", tree_id=9, nom_famille="Doucet")
    population = [personne("A", "Marie Doussin", "F", tree_id=1, nom_famille="Doussin")]
    fonem = lambda t: t[0]  # noqa: E731
    assert IndexCandidats(population, variantes=True).candidats(q) == []
    index = IndexCandidats(population, variantes=True, phonetique=fonem)
    assert index.candidats_avec_niveau(q) == {(1, "A"): NiveauNom.PHONETIQUE}
