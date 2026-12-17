"""
Nettoyage des lieux GEDCOM (`PLAC`).

Le champ lieu contient parfois du texte qui n'est pas un lieu, le plus souvent
au début : « baptisé le 17 nov 1913, Village, Comté », « âgé de 3 mois, Village »,
« né le 6 août 1884, Village »... `nettoyer_lieu` retire ces segments (séparés
par des virgules) et garde le reste tel quel. Pas de récupération des dates.

Conservateur : seuls les segments clairement annotés sont retirés (voir
`_est_annotation`). Un lieu sans annotation reste identique, octet pour octet.
"""

from __future__ import annotations

import re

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
          | [âa]g[ée]e?s?\b     # âgé, âgée, âge, age
          | c[ée]r[ée]monies?\b # cérémonies supplées
          | inhum\w*           # inhumé(e) le ... (lieux de décès / sépulture)
          | fun[ée]railles\b
          | enterr\w*
          | d[ée]c[ée]d\w*
          | (?:il|elle)\s+(?:[ée]tait|est)\b   # « elle était âgée de 23 ans »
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


def _est_annotation(segment: str) -> bool:
    s = segment.strip().strip("()").strip()
    return bool(_DEBUT_ANNOTATION.match(s) or _LATIN.search(s) or _DATE.match(s))


def nettoyer_lieu(texte: str | None) -> str | None:
    """Retire d'un lieu les segments qui sont des annotations (baptême, âge,
    naissance, date seule...). Renvoie None s'il ne reste rien.

    Un lieu sans annotation est renvoyé tel quel."""
    if texte is None or not str(texte).strip():
        return None
    segments = texte.split(",")
    gardes = [s for s in segments if not _est_annotation(s)]
    if len(gardes) == len(segments):
        return texte
    reste = ",".join(gardes).strip()
    return reste or None
