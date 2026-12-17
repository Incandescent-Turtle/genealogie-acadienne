"""Dates GEDCOM (aucune base)."""

import pytest

from genealogie_acadienne.commun.dates import (
    DateGedcom, analyser_date, annee, compatibles, decaler_date, ecart_annees, formater_date)


@pytest.mark.parametrize("texte, attendu", [
    ("1745", DateGedcom(1745)),
    ("MAR 1745", DateGedcom(1745, 3)),
    ("12 MAR 1745", DateGedcom(1745, 3, 12)),
    ("abt 12 mar 1745", DateGedcom(1745, 3, 12, "environ")),
    ("EST 1745", DateGedcom(1745, None, None, "environ")),
    ("BEF 1745", DateGedcom(1745, None, None, "avant")),
    ("AFT 1745", DateGedcom(1745, None, None, "apres")),
    ("BET 1740 AND 1745", DateGedcom(1740, None, None, "entre", 1745)),
    ("FROM 1740 TO 1745", DateGedcom(1740, None, None, "entre", 1745)),
    ("1745/46", DateGedcom(1745)),
    ("3 AOUT 1755", DateGedcom(1755, 8, 3)),
])
def test_analyser(texte, attendu):
    assert analyser_date(texte) == attendu


@pytest.mark.parametrize("texte", [None, "", "Y", "vers la fin", "12 XYZ 1745", "BET 1740"])
def test_illisible(texte):
    assert analyser_date(texte) is None


def test_ecarts():
    assert ecart_annees(analyser_date("1745"), analyser_date("1748")) == 3
    assert ecart_annees(analyser_date("ABT 1745"), analyser_date("1747")) == 0
    assert ecart_annees(analyser_date("BET 1740 AND 1745"), analyser_date("1750")) == 5
    assert ecart_annees(None, analyser_date("1750")) is None
    assert compatibles(analyser_date("1745"), analyser_date("1747")) is True
    assert compatibles(analyser_date("1745"), analyser_date("1750")) is False
    assert annee("ABT 3 MAR 1700") == 1700 and annee(None) is None


def test_formater_et_decaler():
    assert formater_date(analyser_date("abt 12 mar 1745")) == "ABT 12 MAR 1745"
    assert decaler_date("12 MAR 1745", 3) == "12 MAR 1748"
    assert decaler_date("BET 1740 AND 1745", -2) == "BET 1738 AND 1743"
    assert decaler_date("illisible", 3) == "illisible"


def test_hesitation_or_prend_la_plus_ancienne_environ():
    from genealogie_acadienne.commun.dates import DateGedcom, analyser_date, annee, formater_date
    assert analyser_date("22 AUG 1892 OR 25 AUG 1892") == DateGedcom(1892, 8, 22, "environ")
    assert analyser_date("1707 OR 1706") == DateGedcom(1706, None, None, "environ")
    assert analyser_date("AUG 1892 OR 5 MAR 1893") == DateGedcom(1892, 8, None, "environ")
    assert annee("1706 OR 1707") == 1706
    assert formater_date(analyser_date("22 AUG 1892 OR 25 AUG 1892")) == "ABT 22 AUG 1892"
    assert analyser_date("1706 OR") is None and analyser_date("1706 OR 1707 OR 1708") is None
    assert analyser_date("1706 OR 150") is None


def test_annees_hors_intervalle_refusees():
    import datetime
    from genealogie_acadienne.commun.dates import ANNEE_MAX, ANNEE_MIN, analyser_date, annee, annee_plausible
    assert (ANNEE_MIN, ANNEE_MAX) == (1400, datetime.date.today().year + 1)
    for texte in ("31 JAN 150", "10 JAN 2977", "7 MAR 1014", "ABT 1399", "BET 1700 AND 2977", "1399"):
        assert analyser_date(texte) is None and annee(texte) is None
    assert annee("1400") == 1400 and annee(str(ANNEE_MAX)) == ANNEE_MAX
    assert annee(str(ANNEE_MAX + 1)) is None
    assert annee_plausible(1750) and not annee_plausible(None) and not annee_plausible(2977)
