"""Chargement des `Personne` sur une mini-base SQLite (aucune vraie base)."""

from __future__ import annotations

import pytest

import fausse_base
from genealogie_acadienne.donnees import personnes as donnees_personnes


@pytest.fixture
def gens():
    """Toutes les personnes de la mini-base, chargées avec `charger_groupe`."""
    conn = fausse_base.creer()
    ids = [(1, x[0]) for x in fausse_base.INDIVIDUS]
    return donnees_personnes.charger_groupe(conn, ids)


def test_proches_ont_leur_identifiant(gens):
    pierre = gens[(1, "I3")]
    assert pierre.nom_complet == "Pierre Babin" and pierre.faits == {"BIRT": 1726}
    assert sorted(p["person_id"] for p in pierre.parents) == ["I1", "I2"]
    assert [e["person_id"] for e in pierre.enfants] == ["I6"]
    assert [c["person_id"] for c in pierre.conjoints] == ["I5"]
    assert {p["person_id"]: p["naissance"] for p in pierre.parents} == {"I1": 1700, "I2": 1705}


def test_mariages_ont_l_identifiant_du_conjoint(gens):
    assert gens[(1, "I1")].mariages == [{
        "annee": 1725, "conjoint": "Marie Léger", "conjoint_norm": "marie leger",
        "conjoint_id": "I2", "date": "1725", "lieu": "Grand-Pré",
    }]
    # F3 n'a qu'un parent : conjoint inconnu
    assert gens[(1, "I7")].mariages == [{
        "annee": None, "conjoint": None, "conjoint_norm": None, "conjoint_id": None,
        "date": None, "lieu": None,
    }]


def test_charger_personne_introuvable():
    with pytest.raises(ValueError):
        donnees_personnes.charger_personne(fausse_base.creer(), 1, "I99")


def test_parties_du_nom_et_noms_alternatifs(gens):
    marie = gens[(1, "I2")]
    assert (marie.nom_complet, marie.prenoms, marie.nom_famille) == ("Marie Léger", "Marie", "Léger")
    assert marie.noms_alternatifs == ["Marie Leger dite Rose", "Marie Babin"]
    assert gens[(1, "I1")].noms_alternatifs == []


def test_parties_inconnues_vides():
    """`@P.N.` / `@N.M.` (inconnu dans WebTrees) deviennent des chaînes vides."""
    from genealogie_acadienne.donnees.personnes import _partie_nom
    assert _partie_nom("@P.N.") == "" and _partie_nom(None) == ""
    assert _partie_nom(" Jean  Baptiste ") == "Jean Baptiste"
    assert _partie_nom("@N.N.") == "" and _partie_nom("? SANS NOM") == ""
    assert _partie_nom("Anonyme", "prenom") == "" and _partie_nom("Unknown", "prenom") == ""
    for v in ("anonyne", "Anonymes", "Non identifiée", "non identidiée", "père inconnu",
              "épouse non identifiée", "fille (filia)"):
        assert _partie_nom(v, "prenom") == ""
    assert _partie_nom("Marie-Fille", "prenom") == "Marie-Fille"   # jamais un mot dans un vrai prénom
    assert _partie_nom("Anonyme") == "Anonyme"  # seulement inconnu comme prénom


def test_noms_inconnus_retires_du_nom_norm():
    conn = fausse_base.creer()
    for xref, full, givn, surn in [
        ("I1", "Alice @N.N.", "Alice", "@N.N."),
        ("I2", "anonyme @N.N.", "anonyme", "@N.N."),
        ("I3", "Unknown Saulnier", "Unknown", "Saulnier"),
        ("I4", "@P.N. Saulnier", "@P.N.", "Saulnier"),
    ]:
        conn.execute("UPDATE wt_name SET n_full=?, n_givn=?, n_surn=? WHERE n_id=? AND n_num=0",
                     (full, givn, surn, xref))
    gens = donnees_personnes.charger_groupe(conn, [(1, f"I{i}") for i in range(1, 8)])
    assert (gens[(1, "I1")].nom_norm, gens[(1, "I1")].nom_famille) == ("alice", "")
    assert (gens[(1, "I2")].nom_norm, gens[(1, "I2")].prenoms, gens[(1, "I2")].nom_famille) == ("", "", "")
    assert (gens[(1, "I3")].nom_norm, gens[(1, "I3")].prenoms) == ("saulnier", "")
    assert gens[(1, "I4")].nom_norm == "saulnier"
    assert gens[(1, "I5")].nom_norm == "anne comeau"
    # le nom complet d'origine est conservé
    assert gens[(1, "I2")].nom_complet == "anonyme @N.N."


def test_dates_completes_et_lieux(gens):
    jean = gens[(1, "I1")]
    assert jean.dates == {"BIRT": "ABT 3 MAR 1700"}
    assert jean.lieux == {"BIRT": "Port-Royal, Acadie"}
    assert gens[(1, "I3")].dates == {} and gens[(1, "I3")].lieux == {}


def _gens_avec_gedcom(modif, bapm_i6=None):
    import fausse_base
    conn = fausse_base.creer()
    for xref, texte in modif.items():
        conn.execute("UPDATE wt_individuals SET i_gedcom = i_gedcom || ? WHERE i_id = ?",
                     (texte, xref))
    if bapm_i6:
        fausse_base._date(conn, 1, "I6", "BAPM", bapm_i6)
    ids = [(1, x[0]) for x in fausse_base.INDIVIDUS]
    return donnees_personnes.charger_groupe(conn, ids)


def test_bapteme_recupere_du_lieu_de_naissance():
    gens = _gens_avec_gedcom({
        "I4": "1 BIRT\n2 PLAC baptisé le 17 nov 1913, Valbidon, Test",
        "I5": "1 BIRT\n2 PLAC baptisée le mars 1801, Valbidon",
        "I6": "1 BIRT\n2 PLAC baptisé le 5 mai 1752, Valbidon",
        "I7": "1 BIRT\n2 PLAC baptisée le 16 août, Valbidon",
    }, bapm_i6=1760)
    i4 = gens[(1, "I4")]
    assert i4.dates["BAPM"] == "17 NOV 1913" and i4.faits["BAPM"] == 1913
    assert i4.lieux == {"BIRT": "Valbidon, Test"}
    assert gens[(1, "I5")].dates["BAPM"] == "MAR 1801" and gens[(1, "I5")].faits["BAPM"] == 1801
    # BAPM déjà daté : pas d'écrasement
    assert gens[(1, "I6")].faits["BAPM"] == 1760 and "BAPM" not in gens[(1, "I6")].dates
    # pas d'année : rien récupéré, mais le lieu est nettoyé
    assert "BAPM" not in gens[(1, "I7")].dates and "BAPM" not in gens[(1, "I7")].faits
    assert gens[(1, "I7")].lieux == {"BIRT": "Valbidon"}


def test_annees_impossibles_pas_dans_faits():
    conn = fausse_base.creer()
    fausse_base._date(conn, 1, "I4", "BIRT", 2977)     # faute de saisie : écartée
    fausse_base._date(conn, 1, "I5", "BIRT", 1014)     # 1730 reste la plus petite valide
    gens = donnees_personnes.charger_groupe(conn, [(1, "I4"), (1, "I5"), (1, "I1")])
    assert gens[(1, "I4")].faits.get("BIRT") is None
    assert gens[(1, "I5")].faits["BIRT"] == 1730
    # proches : l'année de naissance impossible n'est pas gardée non plus
    assert [x["naissance"] for x in gens[(1, "I1")].enfants if x["person_id"] == "I4"] == [None]


def test_naissance_recuperee_de_even():
    gens = _gens_avec_gedcom({
        "I4": "1 EVEN\n2 TYPE BirthIlleg\n2 DATE 3 MAR 1750\n2 PLAC ?, , Valbidon, Test",
        "I5": "1 EVEN\n2 TYPE BirthIlleg\n2 DATE 1700\n2 PLAC Ailleurs",   # a déjà une naissance
        "I6": "1 EVEN\n2 TYPE Annulment\n2 DATE 1700",
        "I7": "1 EVEN\n2 TYPE Stillborn\n2 DATE 31 JAN 150\n2 PLAC Valbidon",  # année impossible
    })
    i4 = gens[(1, "I4")]
    assert i4.dates == {"BIRT": "3 MAR 1750"} and i4.faits["BIRT"] == 1750
    assert i4.lieux == {"BIRT": "Valbidon, Test"}
    assert gens[(1, "I5")].faits["BIRT"] == 1730 and gens[(1, "I5")].dates == {}
    assert gens[(1, "I5")].lieux == {}
    assert "BIRT" not in gens[(1, "I6")].dates and gens[(1, "I6")].faits["BIRT"] == 1752
    assert "BIRT" not in gens[(1, "I7")].dates and gens[(1, "I7")].lieux == {}
