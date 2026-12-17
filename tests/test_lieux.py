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
])
def test_annotation_retiree(avant, apres):
    assert nettoyer_lieu(avant) == apres


@pytest.mark.parametrize("avant", [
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
