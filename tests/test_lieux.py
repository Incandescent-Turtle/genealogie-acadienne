import pytest

from genealogie_acadienne.commun.lieux import nettoyer_lieu


@pytest.mark.parametrize("avant, apres", [
    ("baptisé le 17 nov 1913, Belleplage, comté de Test, N.-É., Canada",
     "Belleplage, comté de Test, N.-É., Canada"),
    ("baptsée le 9 jan 1892, paroisse Ste.-Anne-du-Lac, N.-É.", "paroisse Ste.-Anne-du-Lac, N.-É."),
    ("baptisé le 16 août, né hier, Pointe-Fictive", "Pointe-Fictive"),
    ("âgé de 3 mois et 20 jours, Havrefictif, Test, Canada", "Havrefictif, Test, Canada"),
    ("âge 9 jours, né le 30 nov 1855, paroisse St. Michel (Valbidon), N.-É.",
     "paroisse St. Michel (Valbidon), N.-É."),
    ("né juillet 1853(3 dies natum), paroisse St. Michel (Valbidon), N.-É.",
     "paroisse St. Michel (Valbidon), N.-É."),
    ("(die 14 xxx mensis natum), paroisse Ste.-Anne, N.-É.", "paroisse Ste.-Anne, N.-É."),
    ("cérémonies supplées le 6 février 1883, Valbidon, N.-É.", "Valbidon, N.-É."),
    ("possiblement baptisée le 8 juillet, Valbidon", "Valbidon"),
    ("né le 6 août 1884, Valbidon, N.-É., Canada", "Valbidon, N.-É., Canada"),
    ("baptisé le 9 jan, 1892, Valbidon", "Valbidon"),
    # segments vides ou « ? »
    ("?, , , , , Valbidon, Test", "Valbidon, Test"),
    ("Valbidon, , Test, ?", "Valbidon, Test"),
    ("?, ?, Valbidon", "Valbidon"),
    # funérailles, sépulture, revalidation, faute de frappe de « baptisé »
    ("funérailles le 16 sept 1891/noyé, Valbidon, Test", "Valbidon, Test"),
    ("funéraille le 24 mai 1989, Valbidon", "Valbidon"),
    ("(funérailles à Valbidon-Est), Test", "Test"),
    ("sépulture le 4 avril 1798, Valbidon", "Valbidon"),
    ("revalidé le 16 août 1769, Valbidon", "Valbidon"),
    ("mariage revalidé le 30 août 1957, Valbidon", "Valbidon"),
    ("mariage de Paul et Anne revalidé, Valbidon", "Valbidon"),
    ("bapotisée le 27 mai 1942, Valbidon", "Valbidon"),
])
def test_annotation_retiree(avant, apres):
    assert nettoyer_lieu(avant) == apres


@pytest.mark.parametrize("avant", [
    "?", "?, , ?", ",", "revalidé le 22 janv. 1770", "mariage revalidé le 30 août 1957",
    "baptisé le 5 mai 1864", "baptisé le 8 déc.", "baptisée le 15 nov 1854, âgée de 4 jours",
    "5 mai 1864", "1864", "", "   ", None,
])
def test_rien_ne_reste(avant):
    assert nettoyer_lieu(avant) is None


@pytest.mark.parametrize("lieu", [
    "Port-Fictif, Test, Canada",
    "Saint-Alphonse, Test, Canada",
    "Station Road, Test",
    "Church Point, Test",
    "Funeral Home de Valbidon, Test",
    "Baptist Cemetery, Test",
    "Valbidon?, Test",
    "paroisse St. Michel (Valbidon), N.-É.",
    "Nédélec, Test",
    "Ste-Agathe,Test",      # pas d'espace après la virgule : inchangé
    "Neuville, Agedale",
])
def test_lieu_intact(lieu):
    assert nettoyer_lieu(lieu) == lieu


def test_annotations_deces_et_sepulture():
    assert nettoyer_lieu("inhumée le 7 fév 1907, âgée de 2 mois") is None
    assert nettoyer_lieu("funérailles le 5 oct 1906, Valbidon, N.-É.") == "Valbidon, N.-É."
    assert nettoyer_lieu("Elle était âgée de 23 ans") is None
    assert nettoyer_lieu("Cimetière Saint-Alphonse, Test") == "Cimetière Saint-Alphonse, Test"


def test_baptist_est_un_lieu():
    assert nettoyer_lieu("Baptist Cemetery, Digby") == "Baptist Cemetery, Digby"
    assert nettoyer_lieu("bap. le 4 août 1829 - 9 mois, Valbidon") == "Valbidon"


from genealogie_acadienne.commun.lieux import analyser_lieu, date_bapteme


@pytest.mark.parametrize("texte, date", [
    ("baptisé le 17 nov 1913, Valbidon, Test", "17 NOV 1913"),
    ("baptsée le 1er août 1892, Valbidon", "1 AUG 1892"),
    ("bsptisé le 3 fév. 1900", "3 FEB 1900"),
    ("baptsié le 9 déc 1850", "9 DEC 1850"),
    ("baptisée le 5 janv. 1860, âgée de 4 jours, Valbidon", "5 JAN 1860"),
    ("baptisé le 2 juillet 1871", "2 JUL 1871"),
    ("baptisé le 2 juin 1871", "2 JUN 1871"),
    ("baptisé le 9 sept 1871", "9 SEP 1871"),
    ("baptisé le mars 1801, Valbidon", "MAR 1801"),
    ("baptisé le 1913, Valbidon", "1913"),
    ("baptisé le 9 jan, 1892, Valbidon", "9 JAN 1892"),
    ("baptisé le 22 nov. 1767 - 8 ans, Valbidon", "22 NOV 1767"),
])
def test_date_bapteme_recuperee(texte, date):
    assert date_bapteme(texte) == date


@pytest.mark.parametrize("texte", [
    "baptisé le 16 août, né hier, Valbidon", "baptisé le même jour", "baptisé le 8 déc.",
    "possiblement baptisée le 8 juillet 1900", "Baptist Cemetery, 1900", "Valbidon, 1900",
    "né le 6 août 1884, Valbidon", None, "",
])
def test_date_bapteme_non_recuperee(texte):
    assert date_bapteme(texte) is None


def test_analyser_lieu():
    assert analyser_lieu("baptisé le 17 nov 1913, Valbidon") == ("Valbidon", "17 NOV 1913")
    assert analyser_lieu("Valbidon") == ("Valbidon", None)


def test_residus_age_et_recensement():
    assert nettoyer_lieu("8 mois et 27 jours, Valbidon, Test") == "Valbidon, Test"
    assert nettoyer_lieu("24 jours au décès, Valbidon") == "Valbidon"
    assert nettoyer_lieu('"age 2 months"') is None
    assert nettoyer_lieu("avant le recensement de 1752") is None
    assert nettoyer_lieu("Ville-Fictive, 14, Calvados") == "Ville-Fictive, 14, Calvados"
    assert nettoyer_lieu("13 William street, Valbidon") == "13 William street, Valbidon"


def test_autres_annotations():
    assert nettoyer_lieu("àgé de 18 jours, Valbidon, Test") == "Valbidon, Test"
    assert nettoyer_lieu("inhumé le 24 oct 1946, ¸agé de 23 ans, Valbidon") == "Valbidon"
    assert nettoyer_lieu("Il fut déporté à Fictive, Valbidon") == "Valbidon"
    assert nettoyer_lieu("lors de son mariage, il était âgé de 23 ans, Valbidon") == "Valbidon"
    assert nettoyer_lieu("71 when she died, Valbidon, Test County") == "Valbidon, Test County"
    assert nettoyer_lieu("tué en guerre - 23 ans, Valbidon") == "Valbidon"
    assert nettoyer_lieu("lors de son mariage, elle avait 19 ans, Valbidon") == "Valbidon"
    # des lieux voisins restent intacts
    for lieu in ("Fort-Fictif, Test", "Whenever Road, Test", "Lors, Test", "Aigle, Test"):
        assert nettoyer_lieu(lieu) == lieu
