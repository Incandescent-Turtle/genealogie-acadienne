"""
Nettoyage des lieux GEDCOM (`PLAC`).

Le champ lieu contient parfois du texte qui n'est pas un lieu, le plus souvent
au début : « baptisé le 17 nov 1913, Village, Comté », « âgé de 3 mois, Village »,
« né le 6 août 1884, Village »... `nettoyer_lieu` retire ces segments (séparés
par des virgules) et garde le reste tel quel. Pas de récupération des dates.

Conservateur : seuls les segments vides, « ? » ou clairement annotés sont retirés (voir
`_est_annotation`). Un lieu sans annotation reste identique, octet pour octet.
"""

from __future__ import annotations

import re
import unicodedata

from .dates import MOIS_GEDCOM, analyser_date, annee_plausible

_MOIS = (
    r"jan(?:v(?:ier)?|uary)?|f[ée]v(?:r(?:ier)?)?|feb(?:ruary)?|mars?|apr(?:il)?|avr(?:il)?|mai|may|"
    r"juin|june?|juil(?:let)?|july?|ao[ûu]t?|aug(?:ust)?|sept?(?:embre|ember)?|oct(?:obre|ober)?|"
    r"nov(?:embre|ember)?|d[ée]c(?:embre|ember)?"
)

# segment d'annotation : début du segment (insensible à la casse)
_DEBUT_ANNOTATION = re.compile(
    r"""^(?:possiblement\s+|peut-être\s+|probablement\s+)?
        (?: (?:bap(?:t(?!ist\b)|s)|bsp)\w*   # baptisé, baptsée, baptsié... (pas « Baptist »)
          | bap\.
          | née?(?:\s|$)        # né, née, né le, né hier
          | nés?\s
          | [¸]?[àâa]g[ée]e?s?\b # âgé, âgée, âge, age, et les fautes « àgé », « ¸agé »
          | c[ée]r[ée]monies?\b # cérémonies supplées
          | inhum\w*           # inhumé(e) le ... (lieux de décès / sépulture)
          | fun[ée]railles?\b   # funérailles (et « funéraille », faute fréquente)
          | s[ée]pulture\b
          | (?:mariage\b.*)?\brevalid\w*   # « revalidé le ... », « mariage revalidé »
          | bapotis\w*         # faute de frappe de « baptisé »
          | enterr\w*
          | d[ée]c[ée]d\w*
          | (?:il|elle)\s+(?:[ée]tait|est|fut|avait)\b   # « elle était âgée de 23 ans », « il fut déporté »
          | lors\s+de\s+(?:son|leur)\s+(?:mariage|d[ée]c[èe]s)\b   # « lors de son mariage »
          | (?:\d+\s+)?when\s+(?:she|he)\b   # « 71 when she died »
          | tu[ée]e?\s+en\s+guerre\b
          | au\s+recensement\b
          | [àa]\s+l['’]\s*[âa]ge\b
        )""",
    re.IGNORECASE | re.VERBOSE,
)
_LATIN = re.compile(r"\bnatum\b|\bnatus\b", re.IGNORECASE)

# segment qui n'est qu'une date : « le 5 mai 1864 », « 8 déc. », « mai 1850 », « 1913 »
_DATE = re.compile(
    rf"""^(?:le\s+)?
        (?: \d{{1,2}}(?:er)?\s+(?:{_MOIS})\.?(?:\s+\d{{4}})?   # 5 mai 1864, 8 déc.
          | (?:{_MOIS})\.?\s+\d{{4}}                          # mai 1864
          | \d{{4}}                                           # 1864
          | \d{{1,2}}[-/]\d{{1,2}}[-/]\d{{2,4}}               # 5/5/1864
        )$""",
    re.IGNORECASE | re.VERBOSE,
)


# durée ou âge seul : « 8 mois et 27 jours », « 15 jours », « environ 65 ans au mariage »
_DUREE = re.compile(
    r"^(?:environ\s+)?\d+\s*(?:ans?|mois|jours?|semaines?|heures?|years?|months?|days?)\b",
    re.IGNORECASE)
_RECENSEMENT = re.compile(r"^avant\s+le\s+recensement\b", re.IGNORECASE)


def _est_vide(segment: str) -> bool:
    """Segment vide ou fait seulement de « ? » (« ?, , , Margarée, Nouvelle-Écosse »)."""
    return not segment.strip().strip("?").strip()


def _est_annotation(segment: str) -> bool:
    s = segment.strip().strip("()\"").strip()
    return bool(_est_vide(s) or _DEBUT_ANNOTATION.match(s) or _LATIN.search(s) or _DATE.match(s)
                or _DUREE.match(s) or _RECENSEMENT.match(s))


def nettoyer_lieu(texte: str | None) -> str | None:
    """Retire d'un lieu les segments qui sont des annotations (baptême, âge,
    naissance, funérailles, date seule...) ainsi que les segments vides ou « ? »
    (« ?, , , Margarée, Nouvelle-Écosse » -> « Margarée, Nouvelle-Écosse »).
    Renvoie None s'il ne reste rien.

    Un lieu sans annotation est renvoyé tel quel."""
    if texte is None or not str(texte).strip():
        return None
    segments = texte.split(",")
    gardes = [s for s in segments if not _est_annotation(s)]
    if len(gardes) == len(segments):
        return texte
    reste = ",".join(gardes).strip()
    return reste or None


# --- date de baptême écrite dans le lieu de naissance ------------------------
# « baptisé le 17 nov 1913 », « baptsée le 9 jan, 1892 » (l'année peut être le
# segment suivant). Pas de « possiblement ». L'année est obligatoire.
_BAPTEME = re.compile(
    rf"""^(?:bap(?:t(?!ist\b)|s)|bsp)\w*\s+(?:le\s+)?
        (?:(\d{{1,2}})(?:er)?\s+)?(?:({_MOIS})\.?)?\s*(\d{{4}})?(?![\w])""",
    re.IGNORECASE | re.VERBOSE,
)


def _mois_gedcom(mot: str) -> str:
    m = unicodedata.normalize("NFD", mot.lower())
    m = "".join(c for c in m if not unicodedata.combining(c))
    if m.startswith("juil") or m.startswith("jul"):
        n = 7
    elif m.startswith("juin") or m.startswith("jun"):
        n = 6
    else:
        n = {"jan": 1, "fev": 2, "feb": 2, "mar": 3, "avr": 4, "apr": 4, "mai": 5, "may": 5,
             "aou": 8, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}[m[:3]]
    return MOIS_GEDCOM[n]


def date_bapteme(texte: str | None) -> str | None:
    """Date GEDCOM (« 17 NOV 1913 », « NOV 1913 » ou « 1913 ») d'un segment
    « baptisé le ... » d'un lieu de naissance, ou None (pas d'année, doute...)."""
    if not texte:
        return None
    segments = [s.strip().strip("()\"").strip() for s in texte.split(",")]
    for i, seg in enumerate(segments):
        m = _BAPTEME.match(seg)
        if not m:
            continue
        jour, mois, an = m.groups()
        if an is None and i + 1 < len(segments) and re.fullmatch(r"\d{4}", segments[i + 1]):
            an = segments[i + 1]
        if an is None or not annee_plausible(int(an)) or (jour and not mois):
            return None
        brut = " ".join(x for x in (jour, _mois_gedcom(mois) if mois else None, an) if x)
        return brut if analyser_date(brut) else None
    return None


def analyser_lieu(texte: str | None) -> tuple[str | None, str | None]:
    """(lieu nettoyé, date de baptême GEDCOM trouvée dans le lieu ou None)."""
    return nettoyer_lieu(texte), date_bapteme(texte)
