"""Correspondance exacte des noms (après normalisation), sans base."""

from __future__ import annotations

import pandas as pd

from genealogie_acadienne import chercher_meme_nom, normaliser, trouver_noms_partages
from genealogie_acadienne.commun.noms import (
    ROLE_SUFFIXE,
    alias_dit,
    prenoms_ascendants,
    suffixe_nom,
    tokens_prenoms,
)
from genealogie_acadienne.donnees import noms as donnees_noms


def test_normaliser():
    assert normaliser("  Marie-Josèphe  LÉGER ") == "marie josephe leger"
    assert normaliser("Jean /Babin/") == "jean babin"
    assert normaliser(None) == ""


def test_normaliser_ligatures_et_lettres_barrees():
    assert normaliser("Cœur") == normaliser("Coeur") == "coeur"
    assert normaliser("Æthelstan ØSTBY Straße Łukasz Đorđe Dımitri") == (
        "aethelstan ostby strasse lukasz dorde dimitri")
    assert normaliser("ŒUVRE ẞ") == "oeuvre ss"


def _df(lignes):
    df = pd.DataFrame(lignes, columns=["tree_id", "person_id", "nom_complet"])
    df["nom_norm"] = df["nom_complet"].map(normaliser)
    return df


def test_trouver_noms_partages():
    df = _df([
        (1, "I1", "Jean Babin"),
        (2, "I9", "JEAN BABIN"),      # même nom, autre arbre
        (3, "I4", "Jéan Bábin"),      # accents ignorés
        (1, "I2", "Marie Leger"),
        (1, "I3", "Marie Léger"),     # même nom, MÊME arbre seulement
        (2, "I5", "Pierre Comeau"),
        (3, "I6", "Pierre Comeau"),
        (2, "I7", ""),                # nom vide : ignoré
        (3, "I8", ""),
    ])

    partages = trouver_noms_partages(df)

    assert set(partages["nom_norm"]) == {"jean babin", "pierre comeau"}
    babin = partages[partages["nom_norm"] == "jean babin"]
    assert len(babin) == 3 and set(babin["n_arbres"]) == {3}
    # le groupe le plus gros reçoit le groupe_id 1
    assert set(babin["groupe_id"]) == {1}
    assert set(partages[partages["nom_norm"] == "pierre comeau"]["groupe_id"]) == {2}


def test_chercher_meme_nom():
    df = _df([(1, "I1", "Jean Babin"), (2, "I2", "Jean Babin"), (1, "I3", "Paul Babin")])
    trouves = chercher_meme_nom(df, "JEAN  babin", tree_id=1)
    assert trouves["person_id"].tolist() == ["I1"]


def test_charger_personnes_avec_fausse_base(monkeypatch):
    """`charger_personnes` avec une fausse couche SQL : arbres ignorés + normalisation."""
    def faux_run_query(sql, params=None, conn=None):
        if "gedcom" in sql:
            return pd.DataFrame({"gedcom_id": [1, 2], "gedcom_name": ["Babin_Test", "BON"]})
        return pd.DataFrame({
            "tree_id": [1, 2, 2],
            "person_id": ["I1", "I2", "I2"],   # doublon (tree_id, person_id)
            "nom_complet": ["Jean Babin", "Élise Comeau", "Élise Comeau"],
            "nom_famille": ["Babin", "@N.M.", "@N.M."],
        })

    monkeypatch.setattr(donnees_noms, "run_query", faux_run_query)

    df = donnees_noms.charger_personnes(conn=object())

    assert df[["tree_id", "person_id", "nom_norm"]].values.tolist() == [[2, "I2", "elise comeau"]]
    assert df["nom_famille"].isna().all()  # « @N.M. » = inconnu


def test_dit_aussi():
    assert alias_dit("Jean Faux dit aussi Jack") == ["jack"]
    assert alias_dit("Anne Faux dite soit Rose ou Rosa") == ["rose", "rosa"]
    assert tokens_prenoms("Jean Faux dit aussi Jack", "Faux") == {"jean", "jack"}


def test_alias_ignore_les_parentheses_de_variante():
    assert alias_dit("Jean Faux dit Manu (Fo)") == ["manu"]
    assert alias_dit("Jean Faux (dit Manu)") == ["manu"]


def test_parentheses_donnent_des_prenoms_en_plus():
    assert tokens_prenoms("François (Francis) Faux", "Faux") == {"francois", "francis"}
    assert tokens_prenoms("Anne Faux (Fo)", "Faux") == {"anne", "fo"}
    assert tokens_prenoms("Anne Johnson (Jeanson)", "Johnson (Jeanson)") == {"anne", "jeanson"}
    assert tokens_prenoms("Anne (Annie, Nana) Faux", "Faux") == {"anne", "annie", "nana"}
    assert tokens_prenoms("Anne Faux (?)", "Faux") == {"anne"}


def test_numeraux_ecartes():
    assert tokens_prenoms("Charles II Faux", "Faux") == {"charles"}
    assert tokens_prenoms("Paul Faux 1er", "Faux") == {"paul"}
    assert tokens_prenoms("Paul Faux (3ième)", "Faux") == {"paul"}
    assert tokens_prenoms("Eva Faux 2", "Faux") == {"eva"}
    assert tokens_prenoms("Vi Faux", "Faux") == {"vi"}  # « Vi » prénom : pas un chiffre romain


def test_nee_et_veuve_pas_des_prenoms():
    assert tokens_prenoms("Anne Faux née Dupont", "Faux") == {"anne"}
    assert tokens_prenoms("Anne Faux (veuve Martin) dite Annie", "Faux") == {"anne", "annie"}
    assert tokens_prenoms("Anne Faux veuve", "Faux") == {"anne"}
    assert tokens_prenoms("Anne Faux wid. Martin", "Faux") == {"anne"}


def test_noms_inconnus_pas_des_prenoms():
    assert tokens_prenoms("Anonyme Faux", "Faux") == frozenset()
    assert tokens_prenoms("Marie ? SANS NOM", "? SANS NOM") == {"marie"}
    assert tokens_prenoms("@P.N. Faux", "Faux") == frozenset()
    assert tokens_prenoms("Unknown ?", "?") == frozenset()


def test_chaine_a_hors_des_prenoms():
    assert tokens_prenoms("Pierre Faux (à Jean)", "Faux") == {"pierre"}
    assert tokens_prenoms("Marc Faux à Benjamin à Luc", "Faux") == {"marc"}
    assert tokens_prenoms("Germain (à Joseph) Faux", "Faux") == {"germain"}
    assert alias_dit("Hilaire Faux dit Hil à Luc") == ["hil"]
    assert alias_dit("Jean Faux dit Paul (à Joseph)") == ["paul"]


def test_prenoms_ascendants():
    assert prenoms_ascendants("Pierre Faux (à Jean)", "Faux") == ("jean",)
    assert prenoms_ascendants("Marc Faux à Benjamin à Luc", "Faux") == ("benjamin", "luc")
    assert prenoms_ascendants("Marie Faux (à François à Frédéric à Pierre)") == (
        "francois", "frederic", "pierre")
    assert prenoms_ascendants("Germain (à Joseph) Faux", "Faux") == ("joseph",)
    assert prenoms_ascendants("Hilaire Faux dit Hil à Luc", "Faux") == ("luc",)
    assert prenoms_ascendants("Anne Faux (à Jean Emmanuel dit Brock)", "Faux") == ("jean emmanuel",)
    # le nom de famille après « à » n'est pas un prénom ; « le jeune », « dit » coupent
    assert prenoms_ascendants("Philippe à Josué Faux", "Faux") == ("josue",)
    assert prenoms_ascendants("Anne Faux (à Joseph le jeune)", "Faux") == ("joseph",)
    assert prenoms_ascendants("Anne Faux (à Pierre dit Nanna)", "Faux") == ("pierre",)
    # pas de chaîne, ou chaîne illisible
    assert prenoms_ascendants("Jean Faux dit Paul", "Faux") == ()
    assert prenoms_ascendants("Anne Faux (à la Pointe)", "Faux") == ()
    assert prenoms_ascendants("Anne Faux (à Jean à de la Pointe à Luc)", "Faux") == ("jean",)
    assert prenoms_ascendants(None) == ()


def test_suffixe_nom():
    assert suffixe_nom("Pierre Faux Jr.", "Faux") == "junior"
    assert suffixe_nom("Bernard Jr. Faux", "Faux") == "junior"
    assert suffixe_nom("Paul Faux (Sr)", "Faux") == "senior"
    assert suffixe_nom("Paul Faux (Sénior)", "Faux") == "senior"
    assert suffixe_nom("Jean Faux l'aîné", "Faux") == "aine"
    assert suffixe_nom("Jean Faux dit Cadet", "Faux") == "cadet"
    assert suffixe_nom("Jean Faux dit Le Jeune", "Faux") == "jeune"
    assert suffixe_nom("Jean Faux fils", "Faux") == "fils"
    assert ROLE_SUFFIXE[suffixe_nom("Jean Faux fils")] == "junior"
    assert ROLE_SUFFIXE[suffixe_nom("Jean Faux père")] == "senior"
    # pas de suffixe : prénom « Junior », titre « Père », nom de famille « Le Jeune »
    assert suffixe_nom("Junior Faux", "Faux") == ""
    assert suffixe_nom("Père Jean Faux", "Faux") == ""
    assert suffixe_nom("Jean Le Jeune", "Le Jeune") == ""
    assert suffixe_nom("Jean Faux", "Faux") == "" and suffixe_nom(None) == ""


def test_suffixes_restent_des_prenoms_pour_le_blocage():
    assert tokens_prenoms("Pierre Faux Jr.", "Faux") == {"pierre", "jr"}
    assert alias_dit("Jean Faux dit Cadet") == ["cadet"]


def test_titres_retires():
    assert tokens_prenoms("Dr Jean Faux", "Faux") == {"jean"}
    assert tokens_prenoms("Père Jean Faux", "Faux") == {"jean"}
    assert tokens_prenoms("Sr. Anne Faux", "Faux") == {"anne"}
    assert tokens_prenoms("Anne Faux (Soeur Ursule)", "Faux") == {"anne", "ursule"}
    assert tokens_prenoms("Anne Faux (Docteur)", "Faux") == {"anne"}
    assert tokens_prenoms("Capt. Paul Faux", "Faux") == {"paul"}
    assert tokens_prenoms("Anne Faux dite Soeur Agnès", "Faux") == {"anne", "agnes"}
    assert alias_dit("Edmond Faux dit Abbé") == []
    assert alias_dit("Anne Faux dite Soeur Agnès") == ["agnes"]


def test_titres_ambigus_gardes_ailleurs_qu_en_tete():
    # « père » / « sr » après le nom : suffixes, pas titres
    assert suffixe_nom("Jean Faux père", "Faux") == "pere"
    assert suffixe_nom("Paul Faux Sr.", "Faux") == "senior"
    assert tokens_prenoms("Paul Faux Sr.", "Faux") == {"paul", "sr"}
    assert suffixe_nom("Dr Junior Faux", "Faux") == ""  # Junior = prénom, après retrait du titre
    # saint / sainte jamais retirés
    assert tokens_prenoms("Marie Sainte Faux", "Faux") == {"marie", "sainte"}
    assert tokens_prenoms("Sr. SAINTE-VÉNÉRANDE", "SAINTE-VÉNÉRANDE") == frozenset()


def test_retirer_inconnus_et_normaliser_nom():
    from genealogie_acadienne.commun.noms import normaliser_nom, retirer_inconnus
    assert retirer_inconnus("Alice @N.N.") == "Alice"
    assert retirer_inconnus("@P.N. Saulnier") == "Saulnier"
    assert retirer_inconnus("anonyme Doucet") == "Doucet"
    assert retirer_inconnus("Unknown @N.N.") == ""
    assert retirer_inconnus("Emilie ? SANS NOM") == "Emilie"
    assert retirer_inconnus("Marguerite ? SANS NOM de Saint-Étienne") == "Marguerite de Saint-Étienne"
    assert retirer_inconnus("Jean Babin") == "Jean Babin"
    assert normaliser_nom("Alice @N.N.") == "alice"
    assert normaliser_nom("anonyme @N.N.") == "" and normaliser_nom(None) == ""
    # un nom qui contient seulement un mot proche n'est pas touché
    assert normaliser_nom("Anonymes Dupuis") == "anonymes dupuis"


def test_noms_vides_pas_regroupes():
    from genealogie_acadienne.commun.noms import normaliser_nom
    df = pd.DataFrame({"tree_id": [1, 2], "person_id": ["A", "B"],
                       "nom_complet": ["anonyme @N.N.", "@P.N. @N.N."],
                       "nom_norm": [normaliser_nom("anonyme @N.N."), normaliser_nom("@P.N. @N.N.")]})
    assert trouver_noms_partages(df).empty
