"""Lecture des événements dans un GEDCOM brut (module pur)."""

from __future__ import annotations

from genealogie_acadienne import evenements_gedcom

GEDCOM = """0 @I1@ INDI
1 NAME Jean /Babin/
2 GIVN Jean
1 SEX M
1 BIRT
2 DATE ABT 12 MAR 1745
2 PLAC Grand-Pré,
3 CONC  Acadie
2 SOUR @S1@
3 PAGE p. 12
1 BAPM
2 DATE 14 MAR 1745
1 BIRT
2 DATE 1746
1 DEAT Y
1 BURI
2 PLAC Saint-Charles-des-Mines
"""


def test_evenements():
    ev = evenements_gedcom(GEDCOM)
    # première occurrence de BIRT seulement ; la SOUR/PAGE ne gêne pas
    assert ev["BIRT"] == {"date": "ABT 12 MAR 1745", "lieu": "Grand-Pré, Acadie"}
    assert ev["BAPM"] == {"date": "14 MAR 1745", "lieu": None}
    assert ev["DEAT"] == {"date": None, "lieu": None}
    assert ev["BURI"] == {"date": None, "lieu": "Saint-Charles-des-Mines"}
    assert "NAME" in ev  # sans filtre, tous les faits de niveau 1


def test_filtre_et_vide():
    assert set(evenements_gedcom(GEDCOM, ("BIRT", "BURI"))) == {"BIRT", "BURI"}
    assert evenements_gedcom(None) == {} and evenements_gedcom("") == {}
    assert evenements_gedcom("1 BIRT\r\n2 DATE 1700\r\n") == {"BIRT": {"date": "1700", "lieu": None}}


def test_naissance_even_types_reconnus():
    from genealogie_acadienne.commun.gedcom import EVEN_NAISSANCE, naissance_even
    assert EVEN_NAISSANCE == ("BirthIlleg", "Stillborn", "Birth-Covt")
    texte = ("0 @I1@ INDI\n1 EVEN\n2 TYPE Annulment\n2 DATE 1700\n"
             "1 EVEN\n2 TYPE BirthIlleg\n2 DATE 3 MAR 1701\n2 PLAC Port-Fictif,\n3 CONC  Test\n"
             "1 EVEN\n2 TYPE Stillborn\n2 DATE 1710")
    assert naissance_even(texte) == {"date": "3 MAR 1701", "lieu": "Port-Fictif, Test"}
    assert naissance_even("1 EVEN\n2 TYPE stillborn\n2 DATE 1710") == {"date": "1710", "lieu": None}
    assert naissance_even("1 EVEN\n2 TYPE Annulment\n2 DATE 1700") is None
    assert naissance_even("1 BIRT\n2 TYPE BirthIlleg\n2 DATE 1700") is None
    assert naissance_even("1 EVEN\n2 DATE 1700") is None
    assert naissance_even(None) is None and naissance_even("") is None
