"""Les vérifications de `trouver_erreurs` sur une mini-base inventée (aucune vraie donnée).

On part de `fausse_base` et on y ajoute, un par un, des cas qui doivent être repérés."""

from __future__ import annotations

import fausse_base
import pytest

from genealogie_acadienne.pipeline import trouver_erreurs as te


def _personne(conn, xref, sexe="M", givn="Paul", surn="Test", gedcom="", naissance=None,
              famc=None, arbre=1):
    conn.execute("INSERT INTO wt_individuals VALUES (?, ?, ?, ?)",
                 (xref, arbre, sexe, f"0 @{xref}@ INDI\n1 NAME {givn} /{surn}/\n{gedcom}"))
    conn.execute("INSERT INTO wt_name VALUES (?, ?, 0, 'NAME', ?, ?, ?)",
                 (arbre, xref, f"{givn} /{surn}/", givn, surn))
    if naissance:
        fausse_base._date(conn, arbre, xref, "BIRT", naissance)
    if famc:
        conn.execute("INSERT INTO wt_link VALUES (?, ?, 'FAMC', ?)", (arbre, xref, famc))
        conn.execute("INSERT INTO wt_link VALUES (?, ?, 'CHIL', ?)", (arbre, famc, xref))


def _famille(conn, fam, mari, epouse, arbre=1):
    conn.execute("INSERT INTO wt_families VALUES (?, ?, ?, ?, ?)",
                 (fam, arbre, mari, epouse, f"0 @{fam}@ FAM\n"))


@pytest.fixture
def conn():
    c = fausse_base.creer()
    # noms
    _personne(c, "I10", givn="@P.N.", surn="@N.N.",
              gedcom="1 BIRT\n2 DATE 12 MAR\n2 PLAC baptisé le 17 nov 1913, Meteghan\n"
                     "1 DEAT\n2 DATE @#DJULIAN@ 3 MAR 1700\n")
    _personne(c, "I11", givn="anonyme", gedcom="1 BIRT\n2 DATE 1700 OR 1701\n"
                                               "2 PLAC ?, , , Meteghan\n")
    # naissance seulement en EVEN, date mal tapée, lieu avec annotation sans année
    _personne(c, "I12", gedcom="1 EVEN\n2 TYPE BirthIlleg\n2 DATE 1800\n"
                               "1 BIRT\n2 DATE 12 OCR 1888\n")
    _personne(c, "I13", sexe="F", givn="Zoé", gedcom="1 EVEN\n2 TYPE Stillborn\n2 DATE 1800\n"
                                                    "1 BIRT\n2 PLAC âgé de 3 mois, Pubnico\n")
    c.execute("DELETE FROM wt_individuals WHERE i_id = 'I13'")      # sans BIRT : seulement l'EVEN
    _personne(c, "I13", sexe="F", givn="Zoé", gedcom="1 EVEN\n2 TYPE Stillborn\n2 DATE 1800\n")
    # liens : mari = épouse, couple en double, conjoint de mauvais sexe
    _famille(c, "F9", "I10", "I10")
    _famille(c, "F10", "I1", "I2")           # même couple que F1
    _famille(c, "F11", "I2", "I5")           # I2 est une femme : « mari » de sexe F ; deux femmes
    # enfants incohérents dans F1 (I1 n. 1700, I2 n. 1705) et F2 (I5 n. 1730, décédée 1790)
    _personne(c, "I20", famc="F1", naissance=1690)       # né avant son père
    _personne(c, "I21", famc="F1", naissance=1790)       # mère de 85 ans, père de 90 ans
    _personne(c, "I22", famc="F1", naissance=1710)       # père de 10 ans
    _personne(c, "I23", famc="F2", naissance=1800)       # né après le décès de sa mère
    # un enfant qui est aussi son propre parent
    c.execute("INSERT INTO wt_link VALUES (1, 'I1', 'FAMC', 'F1')")
    c.execute("INSERT INTO wt_link VALUES (1, 'F1', 'CHIL', 'I1')")
    # deux fiches de même nom et même naissance
    _personne(c, "I30", givn="Luc", surn="Dup", naissance=1900)
    _personne(c, "I31", givn="Luc", surn="Dup", naissance=1900)
    # baptême avant la naissance, inhumation avant le décès
    fausse_base._date(c, 1, "I30", "BAPM", 1890)
    fausse_base._date(c, 1, "I31", "DEAT", 1950)
    fausse_base._date(c, 1, "I31", "BURI", 1940)
    # arbre 2 : copie d'une partie (mêmes _UID)
    for i in range(3):
        c.execute("INSERT INTO wt_individuals VALUES (?, 2, 'M', ?)",
                  (f"I{i}", f"0 @I{i}@ INDI\n1 _UID ABC{i}\n"))
        c.execute("INSERT INTO wt_individuals VALUES (?, 1, 'M', ?)",
                  (f"J{i}", f"0 @J{i}@ INDI\n1 _UID ABC{i}\n"))
    c.execute("INSERT INTO wt_gedcom VALUES (2, 'COPIE')")
    c.commit()
    yield c
    c.close()


def _ids(df):
    return set(df["record_id"])


def test_noms(conn):
    assert _ids(te.noms_famille_bouche_trou(conn)) == {"I10"}
    assert _ids(te.prenoms_bouche_trou(conn)) == {"I10", "I7"}      # I7 : @P.N. dans la mini-base
    assert _ids(te.prenoms_de_remplacement(conn)) == {"I11"}
    assert _ids(te.memes_noms_et_naissance_dans_un_arbre(conn)) == {"I30"}


def test_dates_illisibles(conn):
    assert list(te.dates_alternatives(conn)["record_id"]) == ["I11"]
    assert list(te.dates_julien(conn)["record_id"]) == ["I10"]
    assert list(te.dates_sans_annee(conn)["record_id"]) == ["I10"]
    assert list(te.dates_illisibles_autres(conn)["record_id"]) == ["I12"]


def test_lieux(conn):
    assert _ids(te.lieux_debutant_par_point_d_interrogation(conn)) == {"I11"}
    assert _ids(te.lieux_avec_annotation(conn)) == {"I10"}
    bapteme = te.bapteme_dans_lieu_de_naissance(conn)
    assert list(bapteme["record_id"]) == ["I10"]
    assert "17 NOV 1913" in bapteme["valeur"].iloc[0]


def test_evenements(conn):
    df = te.naissances_seulement_en_even(conn)
    assert _ids(df) == {"I13"}               # I12 a un BIRT : écarté


def test_familles(conn):
    assert _ids(te.personne_son_propre_parent(conn)) == {"I1"}
    assert _ids(te.mari_egal_epouse(conn)) == {"F9"}
    assert _ids(te.couples_en_double(conn)) == {"F1"}
    assert "F10" in te.couples_en_double(conn)["valeur"].iloc[0]
    sexes = te.conjoint_de_sexe_inattendu(conn)
    assert {"F11", "F9"} <= _ids(sexes)
    assert _ids(te.couple_de_meme_sexe(conn)) == {"F9", "F11"}
    assert _ids(te.famille_sans_mari(conn)) == {"F3"}
    assert _ids(te.famille_sans_epouse(conn)) == set()


def test_coherence_des_dates(conn):
    assert _ids(te.enfant_ne_avant_un_parent(conn)) == {"I20", "I1"}   # I1 : son propre parent
    assert _ids(te.parent_trop_jeune(conn)) >= {"I22"}
    assert _ids(te.mere_trop_agee(conn)) == {"I21", "I23"}
    assert _ids(te.pere_trop_age(conn)) == {"I21", "I23"}
    assert _ids(te.enfant_ne_apres_deces_d_un_parent(conn)) == {"I23"}
    assert _ids(te.bapteme_avant_naissance(conn)) == {"I30"}
    assert _ids(te.inhumation_avant_deces(conn)) == {"I31"}


def test_arbres_copies(conn):
    df = te.arbres_copies(conn, seuil=3)
    assert len(df) == 1 and "COPIE" in df["valeur"].iloc[0]
    assert te.arbres_copies(conn, seuil=4).empty


def test_executer_exclut_les_arbres_ignores(conn):
    conn.execute("INSERT INTO wt_gedcom VALUES (3, 'MY_PROJECT')")
    _personne(conn, "I40", givn="anonyme", arbre=3)
    conn.commit()
    verifs = [v for v in te.VERIFICATIONS if v[0] == "Prénoms de remplacement"]
    sans = te.executer(conn, verifications=verifs, afficher=lambda *a: None)
    avec = te.executer(conn, inclure_ignores=True, verifications=verifs, afficher=lambda *a: None)
    assert _ids(sans["Prénoms de remplacement"]) == {"I11"}
    assert _ids(avec["Prénoms de remplacement"]) == {"I11", "I40"}


# --- vérifications ajoutées : noms, lieux, GEDCOM, notes et sources (données inventées) ---

@pytest.fixture
def conn2():
    c = fausse_base.creer()
    c.executescript("""
        CREATE TABLE wt_other (o_id TEXT, o_file INTEGER, o_type TEXT, o_gedcom TEXT);
        CREATE TABLE wt_place_location (id INTEGER, parent_id REAL, place TEXT,
                                        latitude REAL, longitude REAL);
    """)
    c.execute("INSERT INTO wt_gedcom VALUES (2, 'AUTRE')")
    _personne(c, "A1", givn="Eva", surn="Prov.")
    _personne(c, "A2", givn="Walter Trask", surn="Trask")
    _personne(c, "A3", givn="Marie Marie", surn="Test")
    _personne(c, "A4", givn="Luc", surn="Test", gedcom="1 NAME Luc /WHITE\\RAMEY/\n")
    _personne(c, "A5", givn="Luc", surn="Vexan")
    for i in range(3):
        _personne(c, f"B{i}", givn="Luc", surn="Vexen")
    # événements : adresse sans lieu, même baptême deux fois, année seulement dans une note
    _personne(c, "A6", gedcom="1 BIRT\n2 ADDR\n3 CITY Valbidon\n"
                              "1 BAPM\n2 DATE 1 JAN 1800\n1 BAPM\n2 DATE 2 FEB 1800\n"
                              "1 DEAT\n2 NOTE décédé en 1790\n2 CAUS Y\n")
    # citations : deux arbres, même titre long, même page, même date
    cit = ("1 BIRT\n2 DATE 1 JAN 1800\n2 SOUR @S1@\n3 PAGE p. 12\n")
    _personne(c, "A7", gedcom=cit)
    _personne(c, "A8", gedcom=cit, arbre=2)
    for arbre in (1, 2):
        c.execute("INSERT INTO wt_sources VALUES ('S1', ?, 'Registre inventé de Valbidon', '')", (arbre,))
        c.execute("INSERT INTO wt_sources VALUES ('S2', ?, 'Jamais citée', '')", (arbre,))
    c.execute("INSERT INTO wt_link VALUES (1, 'A7', 'SOUR', 'S1')")
    c.execute("INSERT INTO wt_link VALUES (2, 'A8', 'SOUR', 'S1')")
    # notes : journal d'import, note jamais citée, note partagée
    longue = "Une note assez longue pour être partagée entre deux arbres de la mini-base inventée."
    for arbre, xref, texte in [(1, "N1", "Records not imported into INDI (individual) Gramps ID 1"),
                               (1, "N2", longue), (2, "N3", longue)]:
        c.execute("INSERT INTO wt_other VALUES (?, ?, 'NOTE', ?)", (xref, arbre, f"0 @{xref}@ NOTE {texte}"))
    c.execute("INSERT INTO wt_places VALUES (1, 1, 'baptisé le 3 mai')")
    c.execute("INSERT INTO wt_places VALUES (2, 1, 'Cimetière de Valbidon')")
    c.execute("INSERT INTO wt_place_location VALUES (1, NULL, 'Valbidon', -65.0, 44.0)")
    c.execute("INSERT INTO wt_place_location VALUES (2, NULL, 'Ailleurs', 45.0, -63.0)")
    c.commit()
    yield c
    c.close()


def test_noms_ajoutes(conn2):
    assert _ids(te.noms_de_famille_tronques(conn2)) == {"A1"}
    assert _ids(te.nom_de_famille_repete_dans_les_prenoms(conn2)) == {"A2"}
    assert _ids(te.prenoms_repetes(conn2)) == {"A3"}
    assert _ids(te.noms_avec_barre_oblique_inverse(conn2)) == {"A4"}
    proches = te.noms_de_famille_rares_proches_d_un_nom_courant(conn2, courant=3)
    assert _ids(proches) == {"A5"} and "vexen" in proches["valeur"].iloc[0]


def test_lieux_ajoutes(conn2):
    assert set(te.lieux_non_lieux_dans_places(conn2)["record_id"]) == {1}
    assert set(te.lieux_institutions(conn2)["record_id"]) == {2}
    assert _ids(te.coordonnees_douteuses(conn2)) == {"1"}
    assert te.lieux_anglais_et_francais(conn2).empty


def test_gedcom_ajoute(conn2):
    assert _ids(te.evenements_avec_adresse(conn2)) == {"A6"}
    assert _ids(te.adresse_sans_lieu(conn2)) == {"A6"}
    assert "BAPM" in te.meme_evenement_deux_fois(conn2)["valeur"].iloc[0]
    assert _ids(te.annee_seulement_dans_une_note(conn2)) == {"A6"}
    assert _ids(te.cause_seulement_y(conn2)) == {"A6"}


def test_notes_et_sources(conn2):
    assert list(te.notes_journal_d_import(conn2)["tree_id"]) == [1]
    assert len(te.notes_partagees_entre_arbres(conn2)) == 1
    assert len(te.notes_jamais_citees(conn2)) == 2           # N2 et N3 : aucun renvoi
    assert te.renvois_de_notes_absents_de_link(conn2).empty
    assert set(te.sources_jamais_citees(conn2)["record_id"]) == {"S2"}
    pairs = te.memes_sources_et_page_dans_deux_arbres(conn2)
    assert len(pairs) == 1 and "1 paires de fiches (1 avec la même date)" in pairs["valeur"].iloc[0]


# --- corrections après relecture : intervalles de dates, homonymes, initiales, ordinaux... ---

@pytest.fixture
def conn3():
    c = fausse_base.creer()
    c.executescript("""
        CREATE TABLE wt_other (o_id TEXT, o_file INTEGER, o_type TEXT, o_gedcom TEXT);
    """)
    jour = fausse_base.jour_julien
    # naissance « 5 MAR 1933 » (jour exact) et décès « 1933 » (toute l'année) : possible
    _personne(c, "C1")
    fausse_base._date(c, 1, "C1", "BIRT", 1933, jour1=jour(1933) + 60, jour2=jour(1933) + 60)
    fausse_base._date(c, 1, "C1", "DEAT", 1933)
    # naissance en 1935, décès en 1933 : certain
    _personne(c, "C2")
    fausse_base._date(c, 1, "C2", "BIRT", 1935)
    fausse_base._date(c, 1, "C2", "DEAT", 1933)
    # 1800 -> 1920 (année seule des deux côtés) : peut avoir 119 ans ; 1800 -> 1925 : plus de 120
    _personne(c, "C3")
    fausse_base._date(c, 1, "C3", "BIRT", 1800)
    fausse_base._date(c, 1, "C3", "DEAT", 1920)
    _personne(c, "C4", givn="Pia")
    fausse_base._date(c, 1, "C4", "BIRT", 1800)
    fausse_base._date(c, 1, "C4", "DEAT", 1925)
    # homonymes : mêmes parents (D1, D2), un sans parent (D3, D4), parents différents (D5, D6)
    _personne(c, "D1", givn="Luc", surn="Aucoin", naissance=1900, famc="F1")
    _personne(c, "D2", givn="Luc", surn="Aucoin", naissance=1900, famc="F1")
    _personne(c, "D3", givn="Eva", surn="Aucoin", naissance=1900, famc="F1")
    _personne(c, "D4", givn="Eva", surn="Aucoin", naissance=1900)
    _personne(c, "D5", givn="Ida", surn="Aucoin", naissance=1900, famc="F1")
    _personne(c, "D6", givn="Ida", surn="Aucoin", naissance=1900, famc="F2")
    _personne(c, "D7", givn="anonyme", surn="Aucoin", naissance=1900)
    _personne(c, "D8", givn="anonyme", surn="Aucoin", naissance=1900)
    # prénoms répétés et initiales
    _personne(c, "E1", givn="J. J.", surn="Test")
    _personne(c, "E2", givn="A A", surn="Test")
    _personne(c, "E3", givn="Marie Marie", surn="Test")
    # noms avec chiffres
    _personne(c, "G1", givn="Pierre 2e", surn="Test")
    _personne(c, "G2", givn="Jean 3ième", surn="Test")
    _personne(c, "G3", givn="John 1st", surn="Test")
    _personne(c, "G4", givn="Paul 1933", surn="Test")
    _personne(c, "G5", givn="Luc 2e 1900", surn="Test")
    # dates : année à deux chiffres, avec ??, jour et mois seuls
    _personne(c, "H1", gedcom="1 BIRT\n2 DATE 5 JAN 19\n")
    _personne(c, "H2", gedcom="1 BIRT\n2 DATE 16 MAY 19??\n")
    _personne(c, "H3", gedcom="1 BIRT\n2 DATE 12 MAR\n")
    # même événement : ABT 1800 / 1800 ne diffèrent pas ; 1800 / 1801 oui
    _personne(c, "H4", gedcom="1 BAPM\n2 DATE ABT 1800\n1 BAPM\n2 DATE 1800\n")
    _personne(c, "H5", gedcom="1 BAPM\n2 DATE 1800\n1 BAPM\n2 DATE BEF 1801\n")
    # lieux avec annotation que seule `nettoyer_lieu` voit
    _personne(c, "H6", gedcom="1 BIRT\n2 PLAC Il était charpentier, Québec\n")
    _personne(c, "H7", gedcom="1 DEAT\n2 PLAC décédée de la variole, Québec\n")
    _personne(c, "H8", gedcom="1 BIRT\n2 PLAC ?, , , Meteghan\n")
    _personne(c, "H9", gedcom="1 BIRT\n2 PLAC Meteghan, Digby\n")
    # sexe contraire au prénom (seuil bas)
    for i in range(10):
        _personne(c, f"S{i}", givn="Jean", surn="Test")
        _personne(c, f"T{i}", sexe="F", givn="Marie", surn="Test")
        _personne(c, f"U{i}", givn="Joseph", surn="Test")
    _personne(c, "X1", sexe="F", givn="Jean", surn="Test")            # normal : prénom de femme en anglais
    _personne(c, "X2", sexe="M", givn="Marie Joseph", surn="Test")   # normal : nom composé
    _personne(c, "X3", sexe="M", givn="Marie", surn="Test")          # à voir
    _personne(c, "X4", sexe="F", givn="Joseph", surn="Test")         # à voir
    c.execute("INSERT INTO wt_places VALUES (1, 1, 'Convent')")
    c.execute("INSERT INTO wt_places VALUES (2, 1, 'Couvent Sainte-Anne')")
    c.commit()
    yield c
    c.close()


def test_naissance_et_deces_en_intervalle(conn3):
    assert _ids(te.naissance_apres_deces(conn3)) == {"C2"}
    assert "C3" not in _ids(te.age_au_deces_improbable(conn3))
    assert "C4" in _ids(te.age_au_deces_improbable(conn3))


def test_homonymes(conn3):
    doublons = te.memes_noms_et_naissance_dans_un_arbre(conn3)
    assert _ids(doublons) == {"D1", "D3"}                 # mêmes parents ; un sans parent
    assert "[mêmes parents]" in doublons.set_index("record_id").loc["D1", "valeur"]
    assert _ids(te.homonymes_de_parents_differents(conn3)) == {"D5"}   # D7/D8 : « anonyme », écartés


def test_noms_repetes_et_chiffres(conn3):
    assert _ids(te.prenoms_repetes(conn3)) == {"E3"}          # « J. J. » et « A A » : initiales
    assert _ids(te.noms_avec_chiffres(conn3)) == {"G4", "G5"}
    assert _ids(te.noms_avec_ordinal(conn3)) == {"G1", "G2", "G3"}


def test_dates_a_annee_tronquee(conn3):
    assert _ids(te.dates_sans_annee(conn3)) >= {"H3"}
    assert not {"H1", "H2"} & _ids(te.dates_sans_annee(conn3))
    assert {"H1", "H2"} <= _ids(te.dates_illisibles_autres(conn3))
    assert "H3" not in _ids(te.dates_illisibles_autres(conn3))


def test_meme_evenement_sans_qualificatif(conn3):
    assert _ids(te.meme_evenement_deux_fois(conn3)) == {"H5"}


def test_lieux_annotation_comme_le_chargeur(conn3):
    assert _ids(te.lieux_avec_annotation(conn3)) == {"H6", "H7"}


def test_grands_lieux_sans_accents():
    assert te._est_grand_lieu("Etats-Unis") and te._est_grand_lieu("États-Unis")
    assert te._est_grand_lieu("Comté de Digby") and te._est_grand_lieu("Digby County")
    assert not te._est_grand_lieu("Meteghan")


def test_sexe_contraire_usage_normal_ecarte(conn3):
    df = te.sexe_contraire_au_prenom(conn3, minimum=10, part=0.75)
    assert {"X3", "X4"} <= _ids(df)
    assert not {"X1", "X2"} & _ids(df)


def test_institutions_sans_convent(conn3):
    assert set(te.lieux_institutions(conn3)["record_id"]) == {2}


def test_paires_parents_et_enfants_comptees(conn):
    res = te.executer(conn, verifications=[v for v in te.VERIFICATIONS if v[0] == "Mère > 50 ans"],
                      afficher=lambda *a: None)
    df = res["Mère > 50 ans"]
    assert "parent_id" not in df.columns
    assert df.attrs["detail"].startswith(f"{len(df)} paires, ")
    assert "mères" in df.attrs["detail"] and "enfants" in df.attrs["detail"]


def test_une_verification_qui_plante_fait_echouer_main(conn, tmp_path, monkeypatch, capsys):
    from contextlib import contextmanager

    def plante(conn):
        raise RuntimeError("table absente")

    @contextmanager
    def fausse_connexion(*args, **kwargs):
        yield conn

    monkeypatch.setattr(te, "VERIFICATIONS", [("Plante", plante, False),
                                             ("Prénoms vides", te.prenoms_vides, False)])
    monkeypatch.setattr(te, "ouvrir_connexion", fausse_connexion)
    monkeypatch.chdir(tmp_path)
    assert te.main([]) == 1
    sortie = capsys.readouterr().out
    assert "ERREUR" in sortie and "SUCCÈS" not in sortie
    assert "table absente" in (tmp_path / te.FICHIER_SORTIE).read_text(encoding="utf-8")
    monkeypatch.setattr(te, "VERIFICATIONS", [("Prénoms vides", te.prenoms_vides, False)])
    assert te.main([]) == 0


def test_paires_meme_citation():
    c = fausse_base.creer()
    c.execute("INSERT INTO wt_gedcom VALUES (2, 'AUTRE')")
    cit = "1 BIRT\n2 DATE 1 JAN 1800\n2 SOUR @S1@\n3 PAGE p. 12\n"
    _personne(c, "A", gedcom=cit)
    _personne(c, "B", gedcom=cit, arbre=2)
    _personne(c, "C", gedcom=cit)                                        # même arbre que A
    _personne(c, "D", gedcom=cit.replace("1 JAN", "2 JAN"), arbre=2)     # autre date
    _personne(c, "E", gedcom=cit.replace("p. 12", "p. 13"), arbre=2)     # autre page
    for arbre in (1, 2):
        c.execute("INSERT INTO wt_sources VALUES ('S1', ?, 'Registre inventé de Valbidon', '')", (arbre,))
    c.commit()
    entre = te.paires_meme_citation(c)
    assert {(r.record_id_a, r.record_id_b) for r in entre.itertuples()} == {("A", "B"), ("C", "B")}
    toutes = te.paires_meme_citation(c, memes_arbres=True)
    assert {(r.record_id_a, r.record_id_b) for r in toutes.itertuples()} == {
        ("A", "B"), ("C", "B"), ("A", "C")}
    assert set(toutes["fait"]) == {"BIRT"}
    c.close()


def test_homonymes_variantes(conn3):
    c = conn3
    _personne(c, "V1", givn="Elise", surn="Melanson", naissance=1910, famc="FV")
    _personne(c, "V2", givn="Elizabeth", surn="Melanson", naissance=1910, famc="FV")
    _personne(c, "V3", givn="Elise", surn="Melanson", naissance=1910, famc="FV")   # identique à V1
    _personne(c, "V4", givn="Marie Anne", surn="Melanson", naissance=1910, famc="FV")
    _personne(c, "V5", givn="Marie Louise", surn="Melanson", naissance=1910, famc="FV")
    r = te.memes_noms_variantes_et_naissance_dans_un_arbre(c)
    paires = {tuple(v.split(" : ")[1].split(" [")[0].split(", ")) for v in r["valeur"]}
    assert ("V1", "V2") in paires and ("V2", "V3") in paires
    assert ("V1", "V3") not in paires                      # noms identiques : vérification exacte
    assert not any(p for p in paires if "V4" in p and "V5" in p)   # partiel : pas un doublon
    # la vérification exacte ne change pas
    assert _ids(te.memes_noms_et_naissance_dans_un_arbre(c)) >= {"D1", "D3", "V1"}
