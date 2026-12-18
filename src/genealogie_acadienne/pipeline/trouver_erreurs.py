"""
Trouver les erreurs de saisie dans la base.

Les valeurs qui n'ont pas de sens, par exemple :
  - une DATE qui a été tapée dans la colonne des LIEUX (ex. "1820")
  - une année impossible (an 0, an 9999, dans le futur)
  - une naissance APRÈS un décès
  - un âge de décès absurde (plus de 120 ans)
  - des chiffres ajoutés au NOM d'une personne
  - des noms bouche-trou (@N.N., @P.N., « anonyme »), des lieux qui contiennent
    une annotation (« baptisé le ... »), des dates illisibles (« A OR B »...)
  - des incohérences entre les dates de la famille (enfant né avant son parent,
    mère de plus de 50 ans, baptême avant la naissance...)
  - des erreurs de liens (son propre parent, mari = épouse, couple en double)
  - des arbres qui sont des copies (mêmes `_UID`)

Chaque vérification correspond à un problème décrit dans
`documents/problemes_donnees.md` (avec les chiffres et l'endroit où il est corrigé).

Les arbres de `ARBRES_IGNORES` (copies, essais) sont exclus des résultats ;
`--inclure-ignores` les remet (la vérification des copies, elle, les regarde toujours).

Ce script NE MODIFIE PAS la base de données. Il ne fait que lire.

    genealogie-erreurs                     # base MariaDB (.env)
    genealogie-erreurs --parquet DOSSIER   # export Parquet

# TODO / À FAIRE :
  - des liens vers la page web de chaque personne
  - baptême après le décès, mariage avant la naissance du conjoint
"""

import argparse
import datetime
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pandas as pd

from ..commun.dates import analyser_date
from ..commun.lieux import date_bapteme, nettoyer_lieu
from ..commun.noms import NOMS_INCONNUS, PRENOMS_INCONNUS, normaliser, normaliser_nom
from ..commun.variantes import NiveauNom, comparer_noms
from ..donnees.db import run_query, t
from ..donnees.noms import ARBRES_IGNORES, ids_arbres_ignores
from ..donnees.source_parquet import (
    TABLES_PAR_DEFAUT,
    ajouter_option_parquet,
    ouvrir_connexion,
)

ANNEE_COURANTE = datetime.date.today().year
FICHIER_SORTIE = "erreurs_a_corriger.txt"
MAX_LIGNES_FICHIER = 2000   # lignes écrites par vérification (le résumé donne le total)

# Pour chaque 'rapport' d'erreur
COLONNES = ["verification", "tree_id", "record_id", "valeur", "type_record", "champ"]

EVEN_NAISSANCE = ("BirthIlleg", "Stillborn", "Birth-Covt")   # EVEN TYPE qui sont des naissances
NOMS_BOUCHE_TROU = ("@N.N.", "@P.N.")      # nom de famille / prénom inconnu (WebTrees)
PRENOMS_BOUCHE_TROU = PRENOMS_INCONNUS | {"??"}
EVEN_BRUIT = ("ChildParent", "LEGITIMATE_CHILD", "_FIL", "_UST")   # restes du logiciel d'origine
SEUIL_UID_COPIE = 50                       # _UID en commun à partir duquel un arbre est une copie

def _vide():
    return pd.DataFrame(columns=COLONNES)


def _rapport(df, verification, champ, type_record):
    """Complète un DataFrame (tree_id, record_id, valeur) au format de sortie."""
    if df is None or len(df) == 0:
        return _vide()
    df = df.copy()
    df["verification"] = verification
    df["champ"] = champ
    df["type_record"] = type_record
    return df[COLONNES].reset_index(drop=True)


def lieux_ressemblant_a_des_dates(conn):
    """Lieux qui contiennent une année (4 chiffres)"""
    sql = f"""
        SELECT p_file AS tree_id, p_id AS record_id, p_place AS valeur
        FROM `{t('places')}`
        WHERE p_place REGEXP '[12][0-9]{{3}}'
    """
    df = run_query(sql, conn=conn)
    if df.empty:
        return _vide()
    df["verification"] = "Lieu contenant une année"
    df["champ"] = "places.p_place"
    df["type_record"] = "lieu"
    return df[COLONNES]


def lieux_avec_chiffres(conn):
    """Lieux contenant n'importe quel chiffre"""
    sql = f"""
        SELECT p_file AS tree_id, p_id AS record_id, p_place AS valeur
        FROM `{t('places')}`
        WHERE p_place REGEXP '[0-9]'
          AND p_place NOT REGEXP '[12][0-9]{{3}}'
    """
    df = run_query(sql, conn=conn)
    if df.empty:
        return _vide()
    df["verification"] = "Lieu contenant des chiffres"
    df["champ"] = "places.p_place"
    df["type_record"] = "lieu"
    return df[COLONNES]


def annees_impossibles(conn):
    """Années hors de l'intervalle plausible, ou mois/jour invalides."""
    sql = f"""
        SELECT d_file AS tree_id, d_gid AS record_id, d_fact,
               d_day, d_mon, d_year
        FROM `{t('dates')}`
        WHERE (d_year <> 0 AND (d_year < 1400 OR d_year > {ANNEE_COURANTE + 1}))
           OR d_mon > 12
           OR d_day > 31
    """
    df = run_query(sql, conn=conn)
    if df.empty:
        return _vide()
    df["verification"] = "Date impossible"
    df["champ"] = "dates (" + df["d_fact"].astype(str) + ")"
    df["valeur"] = (
        df["d_year"].astype(str) + "-" + df["d_mon"].astype(str) + "-" + df["d_day"].astype(str)
    )
    df["type_record"] = "date"
    return df[COLONNES]


def naissance_apres_deces(conn):
    """Personnes dont la naissance est certainement postérieure au décès.

    Une date partielle (« 1933 », « MAR 1933 ») couvre un intervalle [jour1, jour2] : on compare
    donc le PREMIER jour possible de la naissance (jour1) au DERNIER jour possible du décès (jour2).
    « 5 MAR 1933 » contre un décès en « 1933 » n'est pas une erreur."""
    # on regarde les dates dans le même arbre qui ont le même record_id pour trouver les dates de naissance et de décès correspondantes.
    sql = f"""
        SELECT b.d_file AS tree_id, b.d_gid AS record_id,
               b.d_year AS annee_naissance, d.d_year AS annee_deces
        FROM `{t('dates')}` b
        JOIN `{t('dates')}` d
          ON b.d_file = d.d_file AND b.d_gid = d.d_gid
        WHERE b.d_fact = 'BIRT' AND d.d_fact = 'DEAT'
          AND b.d_julianday1 > 0 AND d.d_julianday2 > 0
          AND b.d_julianday1 > d.d_julianday2
    """
    df = run_query(sql, conn=conn)
    if df.empty:
        return _vide()
    df["verification"] = "Naissance après décès"
    df["champ"] = "dates BIRT/DEAT"
    df["valeur"] = "naissance " + df["annee_naissance"].astype(str) + " / décès " + df["annee_deces"].astype(str)
    df["type_record"] = "date"
    return df[COLONNES]

def age_au_deces_improbable(conn, limite=120):
    """Personnes mortes à plus de `limite` ans (plus de 120 ans, par exemple), même en prenant
    l'écart le plus court possible : dernier jour possible de la naissance (jour2) jusqu'au
    premier jour possible du décès (jour1)."""
    sql = f"""
        SELECT b.d_file AS tree_id, b.d_gid AS record_id,
               b.d_year AS annee_naissance, d.d_year AS annee_deces,
               (d.d_julianday1 - b.d_julianday2) / 365.25 AS age
        FROM `{t('dates')}` b
        JOIN `{t('dates')}` d
          ON b.d_file = d.d_file AND b.d_gid = d.d_gid
        WHERE b.d_fact = 'BIRT' AND d.d_fact = 'DEAT'
          AND b.d_julianday2 > 0 AND d.d_julianday1 > 0
          AND (d.d_julianday1 - b.d_julianday2) / 365.25 > {limite}
    """
    df = run_query(sql, conn=conn)
    if df.empty:
        return _vide()
    df["verification"] = f"Âge au décès > {limite} ans"
    df["champ"] = "dates BIRT/DEAT"
    df["valeur"] = (
        df["age"].round(0).astype(int).astype(str)
        + " ans (n. " + df["annee_naissance"].astype(str)
        + ", d. " + df["annee_deces"].astype(str) + ")"
    )
    df["type_record"] = "date"
    return df[COLONNES]


# Numéro de génération collé au nom : « 1er », « 2e », « 2ième », « 3ème », « 1st », « 2nd », « 3rd », « 4th ».
_ORDINAL = re.compile(r"(?<![\w])\d+\s?(?:er|[èe]re|e|[èeé]me|i[èe]me|st|nd|rd|th)(?![\w])", re.IGNORECASE)


def _noms_a_chiffres(conn):
    df = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_full AS valeur FROM `{t('name')}` "
        f"WHERE n_type = 'NAME'", conn=conn)
    df = df[df["valeur"].fillna("").str.contains(r"[0-9]", regex=True)].reset_index(drop=True)
    reste = df["valeur"].map(lambda v: _ORDINAL.sub(" ", str(v)))
    return df, reste.str.contains(r"[0-9]", regex=True)


def noms_avec_chiffres(conn):
    """Noms de personnes contenant des chiffres (date collée dans le nom ?), sans les numéros
    de génération (« 2e », « 3ième », « 1st »), qui sont comptés à part."""
    df, autres = _noms_a_chiffres(conn)
    return _rapport(df[autres.values], "Nom contenant des chiffres", "name.n_full", "name")


def noms_avec_ordinal(conn):
    """Noms avec seulement un numéro de génération (« Pierre 2e », « Jean 3ième ») : normal, information."""
    df, autres = _noms_a_chiffres(conn)
    return _rapport(df[~autres.values], "Nom avec numéro de génération (information)", "name.n_full", "name")



# ---------------------------------------------------------------------------
# Données communes aux vérifications (lues une fois par connexion)
# ---------------------------------------------------------------------------

_CACHE: dict = {}


def _memo(conn, cle, calculer):
    """Garde le résultat de `calculer()` pour cette connexion (vidé dans `main`)."""
    entree = _CACHE.get(cle)
    if entree is None or entree[0] is not conn:
        entree = (conn, calculer())
        _CACHE[cle] = entree
    return entree[1]


def _lire_gedcom(conn):
    """Lit une fois tout le GEDCOM brut : (événements, UID, citations, notes).

    événements : une ligne par fait de niveau 1 (BIRT, EVEN, MARR...), avec
    arbre, id, genre ("indi" / "fam"), fait, valeur du fait, TYPE, DATE, PLAC,
    `adresse` (le fait a un `2 ADDR`), ville / état / pays de cette adresse, CAUS.
    UID : (arbre, uid) de chaque ligne `1 _UID`.
    citations : une ligne par `SOUR` du fait ou de la fiche : arbre, id, fait ("(fiche)"
    pour une citation de niveau 1), id de la source, PAGE, DATE du fait.
    notes : une ligne par `NOTE` (niveau 1 ou 2) : arbre, id, fait, renvoi (« N12 ») ou texte
    écrit dans la fiche, et la date du fait.
    """
    lignes, uids, citations, notes = [], [], [], []
    for table, id_col, genre in (("individuals", "i_id", "indi"), ("families", "f_id", "fam")):
        sql = f"SELECT {id_col[0]}_file, {id_col}, {id_col[0]}_gedcom FROM `{t(table)}`"
        for arbre, xref, texte in run_query(sql, conn=conn).itertuples(index=False):
            courant = None
            dernier = None
            citation = None
            note = None
            for ligne in str(texte or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
                morceaux = ligne.strip().split(" ", 2)
                if len(morceaux) < 2 or not morceaux[0].isdigit():
                    continue
                niveau, etiquette = int(morceaux[0]), morceaux[1]
                brut = morceaux[2].rstrip() if len(morceaux) > 2 else ""
                valeur = brut.strip()
                if niveau == 1:
                    dernier = citation = note = None
                    if etiquette == "_UID":
                        uids.append((arbre, valeur))
                    courant = {"tree_id": arbre, "record_id": xref, "genre": genre,
                               "fait": etiquette, "valeur_fait": valeur,
                               "type": None, "date": None, "lieu": None,
                               "adresse": False, "ville": None, "etat": None, "pays": None,
                               "caus": None}
                    lignes.append(courant)
                    if etiquette == "SOUR":
                        citation = {"tree_id": arbre, "record_id": xref, "fait": "(fiche)",
                                    "source": valeur.strip("@"), "page": None, "evt": None}
                        citations.append(citation)
                    elif etiquette == "NOTE":
                        note = {"tree_id": arbre, "record_id": xref, "fait": "(fiche)",
                                "texte": valeur, "evt": None}
                        notes.append(note)
                elif courant is None:
                    continue
                elif niveau == 2 and etiquette in ("DATE", "PLAC", "TYPE"):
                    cle = {"DATE": "date", "PLAC": "lieu", "TYPE": "type"}[etiquette]
                    if courant[cle] is None:       # première occurrence seulement
                        courant[cle] = valeur or None
                    dernier = cle
                    citation = note = None
                elif niveau == 2:
                    dernier = None
                    citation = note = None
                    if etiquette == "ADDR":
                        courant["adresse"] = True
                        dernier = "adresse"
                    elif etiquette == "CAUS":
                        courant["caus"] = valeur
                    elif etiquette == "SOUR" and courant["fait"] != "SOUR":
                        citation = {"tree_id": arbre, "record_id": xref, "fait": courant["fait"],
                                    "source": valeur.strip("@"), "page": None, "evt": courant}
                        citations.append(citation)
                    elif etiquette == "NOTE" and courant["fait"] != "NOTE":
                        note = {"tree_id": arbre, "record_id": xref, "fait": courant["fait"],
                                "texte": valeur, "evt": courant}
                        notes.append(note)
                    elif etiquette == "PAGE" and courant["fait"] == "SOUR":
                        citations[-1]["page"] = valeur or None
                    elif etiquette in ("CONC", "CONT") and courant["fait"] == "NOTE" and notes:
                        notes[-1]["texte"] += brut if etiquette == "CONC" else " " + valeur
                elif niveau == 3 and etiquette in ("CONC", "CONT") and dernier == "lieu":
                    suite = brut if etiquette == "CONC" else " " + valeur
                    courant["lieu"] = ((courant["lieu"] or "") + suite).strip() or None
                elif niveau == 3 and dernier == "adresse" and etiquette in ("CITY", "STAE", "CTRY"):
                    cle = {"CITY": "ville", "STAE": "etat", "CTRY": "pays"}[etiquette]
                    courant[cle] = valeur or None
                elif niveau == 3 and etiquette == "PAGE" and citation is not None:
                    citation["page"] = valeur or None
                elif niveau == 3 and etiquette in ("CONC", "CONT") and note is not None:
                    note["texte"] += brut if etiquette == "CONC" else " " + valeur
    for c in citations:
        evt = c.pop("evt")
        c["date"] = evt["date"] if evt else None
    for n in notes:
        evt = n.pop("evt")
        n["date"] = evt["date"] if evt else None
    colonnes_cit = ["tree_id", "record_id", "fait", "source", "page", "date"]
    colonnes_note = ["tree_id", "record_id", "fait", "texte", "date"]
    return (pd.DataFrame(lignes), pd.DataFrame(uids, columns=["tree_id", "uid"]),
            pd.DataFrame(citations, columns=colonnes_cit), pd.DataFrame(notes, columns=colonnes_note))


def _evenements(conn):
    return _memo(conn, "gedcom", lambda: _lire_gedcom(conn))[0]


def _annee_par_personne(conn, fait):
    """Une ligne par personne/famille : (tree_id, record_id, annee, jour) de sa première date `fait`."""
    def calculer():
        df = run_query(
            f"SELECT d_file AS tree_id, d_gid AS record_id, d_year AS annee, d_julianday1 AS jour "
            f"FROM `{t('dates')}` WHERE d_fact = %s AND d_year > 0", params=(fait,), conn=conn)
        return (df.sort_values("jour").drop_duplicates(["tree_id", "record_id"])
                .reset_index(drop=True))
    return _memo(conn, ("annee", fait), calculer)


def _parents_enfants(conn):
    """Une ligne par (famille, parent, enfant), avec sexe et années de naissance / décès."""
    def calculer():
        fam = run_query(
            f"SELECT f_file AS tree_id, f_id AS fam, f_husb, f_wife FROM `{t('families')}`",
            conn=conn)
        enf = run_query(
            f"SELECT l_file AS tree_id, l_from AS fam, l_to AS enfant FROM `{t('link')}` "
            f"WHERE l_type = 'CHIL'", conn=conn)
        sexe = run_query(f"SELECT i_file AS tree_id, i_id AS id, i_sex AS sexe "
                         f"FROM `{t('individuals')}`", conn=conn)
        parents = pd.concat([
            fam.assign(role="mari", parent=fam["f_husb"]),
            fam.assign(role="épouse", parent=fam["f_wife"])]).dropna(subset=["parent"])
        parents = parents[["tree_id", "fam", "role", "parent"]]
        df = parents.merge(enf, on=["tree_id", "fam"])
        for colonne, source in (("annee_enfant", ("BIRT", "enfant")),
                                ("annee_parent", ("BIRT", "parent")),
                                ("deces_parent", ("DEAT", "parent"))):
            a = _annee_par_personne(conn, source[0])[["tree_id", "record_id", "annee"]]
            a.columns = ["tree_id", source[1], colonne]
            df = df.merge(a, on=["tree_id", source[1]], how="left")
        return df.merge(sexe.rename(columns={"id": "parent", "sexe": "sexe_parent"}),
                        on=["tree_id", "parent"], how="left")
    return _memo(conn, "parents_enfants", calculer)


# ---------------------------------------------------------------------------
# Noms
# ---------------------------------------------------------------------------

def noms_famille_bouche_trou(conn):
    """Nom de famille « @N.N. » (inconnu) : un faux nom, pas une personne."""
    df = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_full AS valeur FROM `{t('name')}` "
        f"WHERE n_type = 'NAME' AND n_surn = '@N.N.'", conn=conn)
    return _rapport(df, "Nom de famille bouche-trou (@N.N.)", "name.n_surn", "name")


def prenoms_bouche_trou(conn):
    """Prénom « @P.N. » (inconnu)."""
    df = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_full AS valeur FROM `{t('name')}` "
        f"WHERE n_type = 'NAME' AND n_givn = '@P.N.'", conn=conn)
    return _rapport(df, "Prénom bouche-trou (@P.N.)", "name.n_givn", "name")


def prenoms_de_remplacement(conn):
    """Prénoms qui ne sont pas des prénoms : « anonyme », « Unknown », « ? »..."""
    df = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_full AS valeur, n_givn "
        f"FROM `{t('name')}` WHERE n_type = 'NAME'", conn=conn)
    sel = df[df["n_givn"].fillna("").str.strip().str.lower().isin(PRENOMS_BOUCHE_TROU)]
    return _rapport(sel, "Prénom de remplacement (anonyme, Unknown, ?)", "name.n_givn", "name")


def prenoms_vides(conn):
    """Personnes sans prénom du tout (champ vide)."""
    df = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_full AS valeur FROM `{t('name')}` "
        f"WHERE n_type = 'NAME' AND (n_givn IS NULL OR TRIM(n_givn) = '')", conn=conn)
    return _rapport(df, "Prénom vide", "name.n_givn", "name")


def _est_bouche_trou(texte):
    """Valeur qui n'est qu'un marqueur d'inconnu (« anonyme », « @N.N. », « ? », « non identifiée »)."""
    brut = str(texte or "").strip()
    return bool(brut) and (brut.upper() in NOMS_INCONNUS or brut.casefold() in PRENOMS_INCONNUS
                           or normaliser_nom(brut) == "")


def _noms_naissance_parents(conn):
    """Une ligne par (fiche, FAMC) : tree_id, record_id, nom, n_givn, n_surn, nom_norm, annee, famc
    (noms bouche-trou et fiches sans naissance écartés)."""
    noms = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_num, "
        f"TRIM(REPLACE(n_full, '/', '')) AS nom, n_givn, n_surn FROM `{t('name')}` "
        f"WHERE n_type = 'NAME' ORDER BY n_file, n_id, n_num", conn=conn)
    noms = noms.drop_duplicates(["tree_id", "record_id"])
    bouche_trou = (noms["n_givn"].map(_est_bouche_trou) | noms["n_surn"].map(_est_bouche_trou)
                   | noms["n_givn"].fillna("").str.startswith("@")
                   | noms["n_surn"].fillna("").str.startswith("@"))
    noms = noms[~bouche_trou.values].copy()
    noms["nom_norm"] = noms["nom"].map(normaliser_nom)
    noms = noms[noms["nom_norm"] != ""]
    naiss = _annee_par_personne(conn, "BIRT")[["tree_id", "record_id", "annee"]]
    df = noms.merge(naiss, on=["tree_id", "record_id"])
    famc = run_query(f"SELECT l_file AS tree_id, l_from AS record_id, l_to AS famc "
                     f"FROM `{t('link')}` WHERE l_type = 'FAMC'", conn=conn)
    return df.merge(famc, on=["tree_id", "record_id"], how="left")


def _groupes_homonymes(conn):
    """Tous les groupes de fiches de même nom normalisé et même année de naissance dans un arbre
    (noms bouche-trou écartés). Une ligne par groupe : tree_id, nom, annee, ids, famc (liste),
    `memes_parents` (deux fiches au moins ont le même FAMC), `sans_parents` (une fiche au moins n'en a pas)."""
    df = _noms_naissance_parents(conn)
    lignes = []
    for (arbre, nom, annee), g in df.groupby(["tree_id", "nom_norm", "annee"]):
        if len(g) < 2:
            continue
        connus = g["famc"].dropna()
        lignes.append({"tree_id": arbre, "record_id": g["record_id"].iloc[0], "nom": nom,
                       "annee": annee, "ids": list(g["record_id"]),
                       "memes_parents": bool(connus.duplicated().any()),
                       "sans_parents": bool(g["famc"].isna().any())})
    return pd.DataFrame(lignes, columns=["tree_id", "record_id", "nom", "annee", "ids",
                                         "memes_parents", "sans_parents"])


def _rapport_homonymes(g, verification):
    if g.empty:
        return _vide()
    g = g.copy()
    g["valeur"] = [f"{r.nom} (n. {int(r.annee)}) : " + ", ".join(r.ids)
                   + (" [mêmes parents]" if r.memes_parents else "")
                   + (" [parents inconnus]" if r.sans_parents else "")
                   for r in g.itertuples()]
    return _rapport(g, verification, "name / dates BIRT", "name")


def memes_noms_et_naissance_dans_un_arbre(conn):
    """Doublons possibles dans un arbre : même nom normalisé et même année de naissance, et les
    fiches ont le même parent (FAMC) ou l'une d'elles n'a pas de parent connu. Les groupes dont
    tous les parents connus diffèrent sont des homonymes (cousins du même nom) : voir
    `homonymes_de_parents_differents`."""
    g = _groupes_homonymes(conn)
    return _rapport_homonymes(g[g["memes_parents"] | g["sans_parents"]],
                              "Même nom et même naissance dans un arbre")


def homonymes_de_parents_differents(conn):
    """Même nom normalisé et même année de naissance dans un arbre, avec des parents connus tous
    différents : presque toujours des homonymes (cousins), pas des doublons. Information."""
    g = _groupes_homonymes(conn)
    return _rapport_homonymes(g[~g["memes_parents"] & ~g["sans_parents"]],
                              "Homonymes de même naissance, parents différents (information)")


def memes_noms_variantes_et_naissance_dans_un_arbre(conn, niveau_min=NiveauNom.SOUS_ENSEMBLE):
    """Comme `memes_noms_et_naissance_dans_un_arbre`, mais pour les noms DIFFÉRENTS qui sont le
    même nom à leurs variantes près (`variantes.comparer_noms`, niveau global d'au moins
    `niveau_min` : Elise / Élisabeth, Marie Doucet / Marie Anne Doucet) : même année de naissance
    dans un arbre, et les fiches ont le même parent (FAMC) ou l'une n'en a pas. Une ligne par
    paire ; les noms identiques restent dans la vérification exacte (les deux sont disjointes)."""
    df = _noms_naissance_parents(conn)
    lignes = []
    for (arbre, annee), g in df.groupby(["tree_id", "annee"]):
        fiches = {}
        for r in g.itertuples():
            f = fiches.setdefault(r.record_id, {"nom": r.nom, "norm": r.nom_norm, "surn": r.n_surn,
                                                "famc": set()})
            if isinstance(r.famc, str):
                f["famc"].add(r.famc)
        ids = sorted(fiches)
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                fx, fy = fiches[x], fiches[y]
                if fx["norm"] == fy["norm"]:
                    continue
                niveau = comparer_noms(fx["nom"], fx["surn"], fy["nom"], fy["surn"]).niveau
                memes = bool(fx["famc"] & fy["famc"])
                sans = not fx["famc"] or not fy["famc"]
                if niveau >= niveau_min and (memes or sans):
                    lignes.append({"tree_id": arbre, "record_id": x,
                                   "nom": f"{fx['norm']} ~ {fy['norm']} ({niveau.name})",
                                   "annee": annee, "ids": [x, y],
                                   "memes_parents": memes, "sans_parents": sans})
    g = pd.DataFrame(lignes, columns=["tree_id", "record_id", "nom", "annee", "ids",
                                      "memes_parents", "sans_parents"])
    return _rapport_homonymes(g, "Même naissance dans un arbre, noms variantes")


def _noms(conn):
    """Un nom par personne (le premier `NAME`), sans les noms inconnus."""
    def calculer():
        df = run_query(
            f"SELECT n_file AS tree_id, n_id AS record_id, n_num, n_full, n_givn, n_surn "
            f"FROM `{t('name')}` WHERE n_type = 'NAME' ORDER BY n_file, n_id, n_num", conn=conn)
        return df.drop_duplicates(["tree_id", "record_id"]).reset_index(drop=True)
    return _memo(conn, "noms", calculer)


def _sans_accents(texte):
    texte = unicodedata.normalize("NFD", str(texte).casefold())
    return "".join(c for c in texte if not unicodedata.combining(c))


def noms_de_famille_tronques(conn):
    """Nom de famille coupé et terminé par un point (« PROV. », « LEVAS. »). Les initiales seules
    (« M. ») et « Jr. » / « Sr. » ne comptent pas."""
    df = _noms(conn)
    surn = df["n_surn"].fillna("").str.strip()
    lettres = surn.str.count(r"[^\W\d_]")
    sel = df[surn.str.endswith(".") & ~surn.str.startswith("@") & (lettres >= 3)
             & ~surn.str.endswith(("Jr.", "Sr."))].copy()
    sel["valeur"] = sel["n_full"]
    return _rapport(sel, "Nom de famille tronqué (point final)", "name.n_surn", "name")


def noms_avec_barre_oblique_inverse(conn):
    """Nom écrit avec « \\ » entre deux noms de famille (« WHITE\\RAMEY ») : seulement dans le
    GEDCOM (`1 NAME`), pas dans la table `name`."""
    ev = _evenements(conn)
    sel = ev[(ev["fait"] == "NAME") & ev["valeur_fait"].str.contains("\\", regex=False)].copy()
    sel["valeur"] = sel["valeur_fait"]
    return _rapport(sel, "Nom avec une barre oblique inverse", "gedcom NAME", "name")


def nom_de_famille_repete_dans_les_prenoms(conn):
    """Le nom de famille est aussi le dernier prénom (« Walter Trask » + « Trask »)."""
    df = _noms(conn)
    prenoms = df["n_givn"].fillna("").str.split()
    dernier = prenoms.str[-1].fillna("")
    surn = df["n_surn"].fillna("").str.strip()
    sel = df[(prenoms.str.len() >= 2) & (surn != "") & (dernier.str.casefold() == surn.str.casefold())
             & ~surn.str.startswith("@")].copy()
    sel["valeur"] = sel["n_full"]
    return _rapport(sel, "Nom de famille répété comme dernier prénom", "name.n_givn", "name")


def prenoms_repetes(conn):
    """Deux fois le même prénom de suite (« Marie Marie »). Les initiales (« J. J. », « A A »)
    ne comptent pas."""
    df = _noms(conn)
    def repete(givn):
        mots = str(givn or "").casefold().split()
        return any(a == b and len(a.rstrip(".")) > 1 for a, b in zip(mots, mots[1:]))
    sel = df[df["n_givn"].map(repete)].copy()
    sel["valeur"] = sel["n_full"]
    return _rapport(sel, "Prénom répété", "name.n_givn", "name")


def noms_de_famille_rares_proches_d_un_nom_courant(conn, courant=500):
    """Nom de famille porté par une seule personne, à une lettre près d'un nom de famille de
    `courant` personnes ou plus (« COMAU » / COMEAU). Information : une faute de frappe probable,
    mais parfois un vrai nom."""
    df = _noms(conn)
    df = df[~df["n_surn"].fillna("").str.startswith("@")].copy()
    df["cle"] = df["n_surn"].fillna("").map(lambda x: _sans_accents(x).strip())
    df = df[df["cle"] != ""]
    n = df["cle"].value_counts()
    courants = [c for c, k in n.items() if k >= courant]
    voisins = _voisins_a_une_lettre(courants)
    rares = df[df["cle"].map(n) == 1]
    lignes = []
    for r in rares.itertuples():
        for c in voisins(r.cle):
            lignes.append({"tree_id": r.tree_id, "record_id": r.record_id,
                           "valeur": f"{r.n_surn} ({r.n_full}) ~ {c} ({n[c]} personnes)"})
            break
    return _rapport(pd.DataFrame(lignes), f"Nom de famille à une lettre d'un nom courant (>= {courant})",
                    "name.n_surn", "name")


def _voisins_a_une_lettre(mots):
    """Une fonction mot -> mots de `mots` à une insertion, suppression ou substitution près."""
    cles = set(mots)
    def voisins(m):
        trouves = []
        for i in range(len(m) + 1):
            if m[:i] + m[i + 1:] in cles and i < len(m):          # suppression
                trouves.append(m[:i] + m[i + 1:])
            if i < len(m):
                for c in cles:
                    if len(c) == len(m) and c != m and c[:i] == m[:i] and c[i + 1:] == m[i + 1:]:
                        trouves.append(c)                         # substitution
        for c in cles:
            if len(c) == len(m) + 1:                              # insertion
                for i in range(len(c)):
                    if c[:i] + c[i + 1:] == m:
                        trouves.append(c)
                        break
        return list(dict.fromkeys(trouves))
    return voisins


def sexe_contraire_au_prenom(conn, minimum=200, part=0.99):
    """Premier prénom donné presque toujours au même sexe (>= `part` sur au moins `minimum`
    personnes), mais personne de l'autre sexe connu (« Joseph » inscrit F). Information : on ne
    compte pas « Jean » pour une femme (« Jean » est un prénom de femme en anglais) ni « Marie »
    comme premier élément du nom composé d'un homme (« Marie Joseph »)."""
    df = _noms(conn)
    sexe = run_query(f"SELECT i_file AS tree_id, i_id AS record_id, i_sex AS sexe "
                     f"FROM `{t('individuals')}`", conn=conn)
    df = df.merge(sexe, on=["tree_id", "record_id"])
    df["p"] = df["n_givn"].fillna("").str.split().str[0].fillna("").map(_sans_accents)
    df = df[(df["p"] != "") & ~df["p"].str.startswith("@") & df["sexe"].isin(["M", "F"])]
    par = df.groupby("p")["sexe"].agg(n="size", m=lambda x: (x == "M").mean())
    par = par[par["n"] >= minimum]
    majoritaire = par[(par["m"] >= part) | (par["m"] <= 1 - part)]
    sel = df[df["p"].isin(majoritaire.index)].copy()
    attendu = sel["p"].map(lambda p: "M" if majoritaire.loc[p, "m"] >= part else "F")
    sel = sel[sel["sexe"] != attendu].copy()
    nb_prenoms = sel["n_givn"].fillna("").str.split().str.len()
    usage_normal = ((sel["p"] == "jean") & (sel["sexe"] == "F")) | \
                   ((sel["p"] == "marie") & (sel["sexe"] == "M") & (nb_prenoms >= 2))
    sel = sel[~usage_normal].copy()
    sel["valeur"] = sel["n_full"] + " : sexe " + sel["sexe"]
    return _rapport(sel, "Sexe contraire au prénom (information)", "individuals.i_sex", "name")


# ---------------------------------------------------------------------------
# Dates (texte GEDCOM)
# ---------------------------------------------------------------------------

def _dates_illisibles(conn):
    """Lignes d'événements dont la DATE n'est pas lue par `analyser_date`."""
    def calculer():
        ev = _evenements(conn)
        ev = ev[ev["date"].notna()]
        return ev[~ev["date"].map(lambda d: analyser_date(d) is not None)]
    return _memo(conn, "dates_illisibles", calculer)


def _rapport_date(conn, masque, verification, toutes=False):
    """`toutes` : chercher dans toutes les dates, pas seulement celles que le parseur refuse."""
    if toutes:
        df = _evenements(conn)
        df = df[df["date"].notna()]
    else:
        df = _dates_illisibles(conn)
    df = df[masque(df["date"])].copy()
    df["valeur"] = df["date"] + "  [" + df["fait"] + "]"
    return _rapport(df, verification, "gedcom DATE", "date")


def dates_alternatives(conn):
    """Dates « A OR B » (deux dates possibles). `analyser_date` les lit comme « environ » la
    plus ancienne des deux ; on les signale quand même."""
    return _rapport_date(conn, lambda s: s.str.contains(r"\bOR\b", case=False, regex=True),
                         "Date « A OR B »", toutes=True)


def dates_julien(conn):
    """Dates du calendrier julien (`@#DJULIAN@`)."""
    return _rapport_date(conn, lambda s: s.str.contains("@#DJULIAN@", regex=False),
                         "Date julienne")


_MOIS_GEDCOM = r"(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
_APRES_LE_MOIS = re.compile(rf"\b{_MOIS_GEDCOM}\b\.?\s*\S", re.IGNORECASE)


def _annee_tronquee(date):
    """Du texte après le mois mais pas d'année de 3 ou 4 chiffres : année à 2 chiffres (« 5 JAN 19 »),
    année avec « ?? » (« 16 MAY 19?? »), année coupée (« 2 MAY 18 37 »). Pas une date sans année."""
    return bool(_APRES_LE_MOIS.search(date)) and not re.search(r"\d{3,4}", date)


def dates_sans_annee(conn):
    """Jour et mois sans année (« 12 MAR »). Une année à 2 chiffres ou avec « ?? » est une date
    illisible, comptée dans `dates_illisibles_autres`."""
    def sans_annee(s):
        return (~s.str.contains(r"\bOR\b", case=False, regex=True)
                & ~s.str.contains("@#D", regex=False)
                & ~s.str.contains(r"\d{3,4}", regex=True)
                & ~s.map(_annee_tronquee).astype(bool))
    return _rapport_date(conn, sans_annee, "Date sans année")


def dates_illisibles_autres(conn):
    """Autres dates illisibles : fautes de frappe (« 12 OCR 1888 », « APRÈS 1950 »), années à
    2 chiffres ou avec « ?? » (« 5 JAN 19 », « 16 MAY 19?? »)."""
    def annee_impossible(d):
        """Date bien écrite dont seule l'année est hors limites (« 3 FEB 2935 ») : pas une faute de frappe."""
        return analyser_date(re.sub(r"\b\d{3,4}\b", "1800", d)) is not None

    def autres(s):
        return (~s.str.contains(r"\bOR\b", case=False, regex=True)
                & ~s.str.contains("@#D", regex=False)
                & (s.str.contains(r"\d{3,4}", regex=True) | s.map(_annee_tronquee).astype(bool))
                & ~s.map(annee_impossible).astype(bool))
    return _rapport_date(conn, autres, "Date illisible (faute de frappe)")


# ---------------------------------------------------------------------------
# Lieux (texte GEDCOM)
# ---------------------------------------------------------------------------

def _sans_composantes_vides(lieu):
    """Retire les composantes vides ou « ? » du début (« ?, , , , Meteghan » -> « Meteghan »)."""
    morceaux = [m.strip() for m in lieu.split(",")]
    i = 0
    while i < len(morceaux) and morceaux[i] in ("", "?"):
        i += 1
    return ", ".join(morceaux[i:])


def _sans_composantes_vides_partout(lieu):
    """Le lieu sans ses composantes vides ou « ? » (partout, pas seulement au début)."""
    return ",".join(m for m in lieu.split(",") if m.strip().strip("?").strip()).strip()


def _lieux(conn):
    ev = _evenements(conn)
    return ev[ev["lieu"].notna()]


def lieux_debutant_par_point_d_interrogation(conn):
    """Lieux qui commencent par « ?, , , » (composantes vides d'un export)."""
    ev = _lieux(conn)
    sel = ev[ev["lieu"].str.match(r"^\?\s*,")].copy()
    sel["valeur"] = sel["lieu"] + "  [" + sel["fait"] + "]"
    return _rapport(sel, "Lieu commençant par « ?, , , »", "gedcom PLAC", "lieu")


def lieux_composantes_vides_au_milieu(conn):
    """Lieux avec des composantes vides ou « ? » ailleurs qu'au début (« Digby, , , , , Meteghan »)."""
    ev = _lieux(conn)
    base = ev["lieu"].map(_sans_composantes_vides)
    sel = ev[base.map(lambda b: any(not m.strip().strip("?").strip() for m in b.split(","))).values].copy()
    sel["valeur"] = sel["lieu"] + "  [" + sel["fait"] + "]"
    return _rapport(sel, "Lieu avec composantes vides au milieu", "gedcom PLAC", "lieu")


def lieux_avec_annotation(conn):
    """Lieux que `nettoyer_lieu` change autrement qu'en retirant des composantes vides ou « ? »
    (« baptisé le ... », « âgé de ... », « Il était charpentier »). Même règle que le chargeur,
    sans filtre à part. Les composantes vides ont leurs propres vérifications."""
    ev = _lieux(conn)
    def annote(lieu):
        base = _sans_composantes_vides(lieu)
        return (nettoyer_lieu(base) or "") != _sans_composantes_vides_partout(base)
    a_garder = {lieu: annote(lieu) for lieu in ev["lieu"].unique()}
    sel = ev[ev["lieu"].map(a_garder).values].copy()
    sel["valeur"] = sel["lieu"] + "  [" + sel["fait"] + "]"
    return _rapport(sel, "Lieu avec annotation", "gedcom PLAC", "lieu")


def bapteme_dans_lieu_de_naissance(conn):
    """Naissances dont le lieu contient « baptisé le ... » (la date du baptême est tapée
    dans le lieu). Dit si la date est récupérable (avec année) par `date_bapteme`."""
    ev = _lieux(conn)
    ev = ev[(ev["fait"] == "BIRT")
            & ev["lieu"].str.contains(r"(?:^|,)\s*\(?\s*(?:bap|bsp)", case=False, regex=True)].copy()
    ev["valeur"] = ev["lieu"].map(
        lambda lieu: ("récupérable : " + date_bapteme(lieu)) if date_bapteme(lieu)
        else "sans année, non récupérable : " + lieu)
    return _rapport(ev, "Date de baptême dans le lieu de naissance", "gedcom BIRT PLAC", "lieu")


def bapteme_recupere_avant_naissance(conn):
    """Baptême lu dans le lieu de naissance, mais plus d'un an avant la naissance enregistrée."""
    ev = _lieux(conn)
    ev = ev[ev["fait"] == "BIRT"]
    naiss = _annee_par_personne(conn, "BIRT").set_index(["tree_id", "record_id"])["annee"]
    lignes = []
    for r in ev.itertuples():
        d = date_bapteme(r.lieu)
        a = analyser_date(d) if d else None
        n = naiss.get((r.tree_id, r.record_id))
        if a and n is not None and a.annee < n - 1:
            lignes.append({"tree_id": r.tree_id, "record_id": r.record_id,
                           "valeur": f"baptême lu {d}, naissance {n}"})
    return _rapport(pd.DataFrame(lignes), "Baptême (lu dans le lieu) avant la naissance",
                    "gedcom BIRT PLAC", "lieu")


# Grandes divisions (pays, provinces, états) : écrites avant la ville, l'ordre est à l'envers.
_GRANDS_LIEUX = {_s for _s in (
    "canada", "nouvelle-écosse", "nova scotia", "n.-é.", "ns", "nouveau-brunswick", "new brunswick",
    "québec", "quebec", "ontario", "états-unis", "état-unis", "united states", "usa", "é.u.",
    "france", "angleterre", "england", "acadie", "louisiane", "louisiana", "massachusetts",
    "île-du-prince-édouard", "île saint-jean", "maine", "ohio", "connecticut")}
_COMTE = re.compile(r"^(?:comte\s+d[eu']|county\s+of)|\bcounty$|^comte", re.IGNORECASE)

# Paires anglais / français d'un même lieu (liste d'exemples, pas une table d'alias).
PAIRES_ANGLAIS_FRANCAIS = [
    ("Salmon River", "Rivière-aux-Saumons"), ("Church Point", "Pointe-de-l'Église"),
    ("Lower East Pubnico", "Pubnico-Est"), ("West Pubnico", "Pubnico-Ouest"),
    ("Nova Scotia", "Nouvelle-Écosse"), ("New Brunswick", "Nouveau-Brunswick"),
    ("United States", "États-Unis"), ("England", "Angleterre"), ("Louisiana", "Louisiane"),
]


_GRANDS_LIEUX_SANS_ACCENTS = {_sans_accents(x) for x in _GRANDS_LIEUX}


def _est_grand_lieu(composante):
    """Comparé sans accents ni casse : « Etats-Unis » et « États-Unis » sont le même pays."""
    c = _sans_accents(composante.strip())
    return c in _GRANDS_LIEUX_SANS_ACCENTS or bool(_COMTE.search(c))


def _lieux_nettoyes(conn):
    """Valeurs de lieu distinctes (nettoyées par `nettoyer_lieu`) avec leur nombre d'événements
    et un exemple (arbre, id)."""
    def calculer():
        ev = _lieux(conn)[["tree_id", "record_id", "lieu"]].copy()
        ev = ev[~ev["tree_id"].isin(_arbres_ecartes(conn))]      # les copies compteraient deux fois
        ev["lieu"] = ev["lieu"].map(nettoyer_lieu)
        ev = ev.dropna(subset=["lieu"])
        g = ev.groupby("lieu").agg(n=("lieu", "size"), tree_id=("tree_id", "first"),
                                   record_id=("record_id", "first")).reset_index()
        return g
    return _memo(conn, "lieux_nettoyes", calculer)


def lieux_ordre_inverse(conn):
    """Lieu écrit du grand au petit (« Acadie, Port-Royal », « Canada, Nouvelle-Écosse, Digby ») :
    la première composante est un pays, une province ou un comté et une autre ne l'est pas."""
    g = _lieux_nettoyes(conn)
    def inverse(lieu):
        c = [x.strip() for x in lieu.split(",") if x.strip()]
        return len(c) >= 2 and _est_grand_lieu(c[0]) and not all(_est_grand_lieu(x) for x in c)
    sel = g[g["lieu"].map(inverse)].copy()
    sel["valeur"] = sel["lieu"] + "  [" + sel["n"].astype(str) + " événements]"
    return _rapport(sel, "Lieu dans l'ordre inverse (grand avant petit)", "gedcom PLAC", "lieu")


def _cle_lieu(lieu):
    """Clé qui efface accents, majuscules, traits d'union, « St / Ste / Saint », « comté de X » / « X County »
    (seulement pour regrouper les écritures ; ne devine pas un autre lieu)."""
    morceaux = []
    for c in lieu.split(","):
        c = _sans_accents(c)
        c = re.sub(r"^(?:comte de |comte du |county of )|(?: county)$", "", c.strip())
        c = re.sub(r"[-'’.]", " ", c)
        c = re.sub(r"\b(?:saint|sainte|st|ste)\b", "st", c)
        c = re.sub(r"\b(?:nouvelle ecosse|nova scotia|n e|ns)\b", "ns", c)
        c = re.sub(r"\b(?:etats unis|etat unis|united states|e u|usa)\b", "usa", c)
        c = " ".join(c.split())
        if c:
            morceaux.append(c)
    return ", ".join(morceaux)


def lieux_ecrits_de_plusieurs_facons(conn):
    """Un même lieu écrit de plusieurs façons (accents, majuscules, traits d'union, « St / Saint »,
    « comté de X » / « X County »). Une ligne par groupe de plus d'une écriture. Information : il n'y a
    pas de table d'alias. Fusionner par distance d'édition est dangereux (Yarmouth / Dartmouth,
    Acadie / Tracadie, Pubnico-Est / Pubnico-Ouest) : on ne regroupe que par la clé ci-dessus."""
    g = _lieux_nettoyes(conn).copy()
    g["cle"] = g["lieu"].map(_cle_lieu)
    lignes = []
    for cle, h in g.groupby("cle"):
        if len(h) < 2:
            continue
        h = h.sort_values("n", ascending=False)
        lignes.append({"tree_id": h["tree_id"].iloc[0], "record_id": h["record_id"].iloc[0],
                       "n": int(h["n"].sum()),
                       "valeur": f"{len(h)} écritures, {int(h['n'].sum())} événements : "
                                 + " | ".join(f"{a} ({b})" for a, b in zip(h["lieu"].head(5), h["n"].head(5)))})
    df = pd.DataFrame(lignes)
    if len(df):
        df = df.sort_values("n", ascending=False)
    return _rapport(df, "Lieu écrit de plusieurs façons (information)", "gedcom PLAC", "lieu")


def lieux_anglais_et_francais(conn):
    """Paires de lieux anglais / français connues (`PAIRES_ANGLAIS_FRANCAIS`) : combien d'événements
    utilisent chaque forme (information : pas de table d'alias)."""
    ev = _lieux(conn)[["tree_id", "record_id", "lieu"]].copy()
    ev = ev[~ev["tree_id"].isin(_arbres_ecartes(conn))]
    ev["lieu"] = ev["lieu"].map(nettoyer_lieu)
    comp = ev.dropna().assign(c=lambda d: d["lieu"].str.split(",")).explode("c")
    comp["c"] = comp["c"].str.strip().map(_sans_accents)
    n = comp["c"].value_counts()
    lignes = []
    for a, b in PAIRES_ANGLAIS_FRANCAIS:
        na, nb = int(n.get(_sans_accents(a), 0)), int(n.get(_sans_accents(b), 0))
        if na and nb:
            lignes.append({"tree_id": 0, "record_id": "-", "valeur": f"{a} ({na}) / {b} ({nb})"})
    return _rapport(pd.DataFrame(lignes), "Lieu anglais et français (information)", "gedcom PLAC", "lieu")


_INSTITUTION = re.compile(
    r"cimeti[èe]re|cemetery|h[ôo]pital|hospital|[ée]glise\b(?!\s*$)|\bchurch\b(?!\s+point)|chapelle|"
    r"chapel|funeral|fun[ée]raire|couvent|convent|presbyt[èe]re|cath[ée]drale|nursing|foyer", re.IGNORECASE)


def lieux_non_lieux_dans_places(conn):
    """Éléments de la table `places` qui ne sont pas des lieux : « ? », annotations (« baptisé le... »)."""
    df = run_query(f"SELECT p_file AS tree_id, p_id AS record_id, p_place AS valeur FROM `{t('places')}`",
                   conn=conn)
    sel = df[df["valeur"].map(lambda v: nettoyer_lieu(v) != v)]
    return _rapport(sel, "Lieu de la table places qui n'est pas un lieu", "places.p_place", "lieu")


def lieux_institutions(conn):
    """Éléments de la table `places` qui sont un cimetière, un hôpital, une église... (information :
    ce sont des lieux précis, pas des villes ; ils changent la hiérarchie)."""
    df = run_query(f"SELECT p_file AS tree_id, p_id AS record_id, p_place AS valeur FROM `{t('places')}`",
                   conn=conn)
    valeur = df["valeur"].fillna("")
    sel = df[valeur.str.contains(_INSTITUTION) & (valeur.str.strip().str.casefold() != "convent")]   # Convent : ville de Louisiane
    return _rapport(sel, "Lieu qui est une institution (information)", "places.p_place", "lieu")


def coordonnees_douteuses(conn):
    """Coordonnées de `place_location` impossibles (|latitude| > 90, |longitude| > 180), longitude exactement
    0, latitude négative, ou longitude positive pour un lieu d'Amérique du Nord."""
    df = run_query(f"SELECT id, parent_id, place, latitude, longitude FROM `{t('place_location')}`",
                   conn=conn)
    par_id = df.set_index("id")
    def chaine(i):
        morceaux = []
        while i is not None and i == i and len(morceaux) < 12:
            ligne = par_id.loc[int(i)]
            morceaux.append(str(ligne["place"]))
            i = ligne["parent_id"]
        return ", ".join(morceaux)
    avec = df[df["latitude"].notna() & df["longitude"].notna()]
    mauvais = (avec["latitude"].abs() > 90) | (avec["longitude"].abs() > 180) \
        | (avec["longitude"] == 0) | (avec["latitude"] < 0)
    sel = avec[mauvais].copy()
    sel["chaine"] = sel["id"].map(chaine).astype(str)
    autre = avec[~mauvais & (avec["longitude"] > 0)].copy()
    autre["chaine"] = autre["id"].map(chaine).astype(str)
    autre = autre[autre["chaine"].str.contains("CANADA|ÉTATS-UNIS|USA|Acadie|Nouvelle-Écosse",
                                                case=False, regex=True)]
    sel = pd.concat([sel, autre])
    sel["tree_id"] = 0
    sel["record_id"] = sel["id"].astype(str)
    sel["valeur"] = (sel["chaine"] + " : latitude " + sel["latitude"].astype(str)
                     + ", longitude " + sel["longitude"].astype(str))
    return _rapport(sel, "Coordonnées douteuses", "place_location", "lieu")


# ---------------------------------------------------------------------------
# Événements
# ---------------------------------------------------------------------------

def naissances_seulement_en_even(conn):
    """Personnes dont la seule naissance est un `1 EVEN` de TYPE BirthIlleg, Stillborn,
    Birth-Covt (pas de BIRT) : le chargeur doit les lire comme naissance."""
    ev = _evenements(conn)
    indi = ev[ev["genre"] == "indi"]
    avec_birt = set(zip(*indi[indi["fait"] == "BIRT"][["tree_id", "record_id"]].T.values))
    sel = indi[(indi["fait"] == "EVEN") & indi["type"].isin(EVEN_NAISSANCE)].copy()
    sel = sel[[(a, b) not in avec_birt for a, b in zip(sel["tree_id"], sel["record_id"])]]
    sel["valeur"] = ("EVEN TYPE " + sel["type"] + " ; date " + sel["date"].fillna("-")
                     + " ; lieu " + sel["lieu"].fillna("-"))
    return _rapport(sel, "Naissance seulement en EVEN (BirthIlleg, Stillborn...)",
                    "gedcom EVEN TYPE", "evenement")


def even_note_avec_date_ou_lieu(conn):
    """`1 EVEN` de TYPE Note qui porte une date ou un lieu (un vrai événement caché ?)."""
    ev = _evenements(conn)
    sel = ev[(ev["fait"] == "EVEN") & (ev["type"].fillna("").str.lower() == "note")
             & (ev["date"].notna() | ev["lieu"].notna())].copy()
    sel["valeur"] = sel["date"].fillna("-") + " ; " + sel["lieu"].fillna("-")
    return _rapport(sel, "EVEN TYPE Note avec date ou lieu", "gedcom EVEN", "evenement")


def even_sans_signification(conn):
    """`1 EVEN` de TYPE ChildParent, _FIL, _UST ou `1 EVEN LEGITIMATE_CHILD` : restes du logiciel d'origine,
    pas des événements (information)."""
    ev = _evenements(conn)
    sel = ev[(ev["fait"] == "EVEN") & (ev["type"].isin(EVEN_BRUIT)
                                       | ev["valeur_fait"].isin(EVEN_BRUIT))].copy()
    sel["valeur"] = sel["type"].fillna(sel["valeur_fait"])
    return _rapport(sel, "EVEN sans signification (ChildParent, LEGITIMATE_CHILD...)",
                    "gedcom EVEN", "evenement")


def deces_sans_date(conn):
    """`1 DEAT` sans date : veut seulement dire « décédé » (information : présent sur toutes
    les fiches)."""
    ev = _evenements(conn)
    sel = ev[(ev["genre"] == "indi") & (ev["fait"] == "DEAT") & ev["date"].isna()].copy()
    sel["valeur"] = sel["valeur_fait"].replace("", "(vide)")
    return _rapport(sel, "DEAT sans date (« décédé » seulement)", "gedcom DEAT", "evenement")


def evenements_avec_adresse(conn):
    """Événements qui ont un bloc `ADDR` (ville / état / pays) en plus ou à la place du `PLAC` :
    le chargeur ne lit que `PLAC` (information)."""
    ev = _evenements(conn)
    sel = ev[ev["adresse"]].copy()
    sel["valeur"] = (sel["fait"] + " ; ville " + sel["ville"].fillna("-") + " ; état "
                     + sel["etat"].fillna("-") + " ; pays " + sel["pays"].fillna("-")
                     + " ; PLAC " + sel["lieu"].fillna("(aucun)"))
    return _rapport(sel, "Événement avec ADDR (information)", "gedcom ADDR", "evenement")


def adresse_sans_lieu(conn):
    """Événements qui ont un bloc `ADDR` mais aucun `PLAC` : seuls ceux-là perdraient un lieu
    que le chargeur ne lit pas."""
    ev = _evenements(conn)
    sel = ev[ev["adresse"] & ev["lieu"].isna()].copy()
    sel["valeur"] = sel["fait"] + " ; ville " + sel["ville"].fillna("-") + " ; pays " + sel["pays"].fillna("-")
    return _rapport(sel, "ADDR sans PLAC", "gedcom ADDR", "evenement")


_QUALIFICATIF = re.compile(r"^\s*(?:ABT|BEF|AFT|EST|CAL|INT|ABOUT|CIRCA)\b\.?\s*", re.IGNORECASE)


def _sans_qualificatif(date):
    """« ABT 1850 » et « 1850 » sont la même date : on retire ABT/BEF/AFT/EST/CAL avant de comparer."""
    return " ".join(_QUALIFICATIF.sub("", str(date)).upper().split())


def meme_evenement_deux_fois(conn):
    """Même fait (BAPM, BURI, BIRT, DEAT) écrit deux fois sur la fiche, avec deux dates différentes
    (sans tenir compte de ABT/BEF/AFT/EST/CAL) : le chargeur garde la première."""
    ev = _evenements(conn)
    ev = ev[(ev["genre"] == "indi") & ev["fait"].isin(["BAPM", "BURI", "BIRT", "DEAT"]) & ev["date"].notna()]
    ev = ev.assign(date_sans_mot=ev["date"].map(_sans_qualificatif))
    lignes = []
    for (arbre, xref, fait), g in ev.groupby(["tree_id", "record_id", "fait"]):
        if g["date_sans_mot"].nunique() > 1:
            lignes.append({"tree_id": arbre, "record_id": xref,
                           "valeur": fait + " : " + " / ".join(g["date"])})
    return _rapport(pd.DataFrame(lignes), "Même événement deux fois, dates différentes",
                    "gedcom BAPM/BURI/BIRT/DEAT", "evenement")


_ANNEE_DANS_TEXTE = re.compile(r"\b(?:1[4-9]\d\d|20\d\d)\b")


def annee_seulement_dans_une_note(conn):
    """Événement sans date dont une note (dans la fiche ou la note partagée) donne une année
    (« baptisé en 1750 ») : information, pas lue par le chargeur."""
    notes = _notes_gedcom(conn)
    texte = _texte_des_notes(conn)
    n = notes[(notes["fait"] != "(fiche)") & notes["date"].isna()].copy()
    n["texte_note"] = [texte.get((a, b.strip("@")), b) if b.startswith("@") else b
                       for a, b in zip(n["tree_id"], n["texte"])]
    sel = n[n["texte_note"].str.contains(_ANNEE_DANS_TEXTE)].copy()
    sel["valeur"] = sel["fait"] + " : " + sel["texte_note"].str.slice(0, 100)
    return _rapport(sel, "Année seulement dans une note (information)", "gedcom NOTE", "evenement")


def cause_seulement_y(conn):
    """`CAUS Y` : la cause est seulement « Y » (information : pas une vraie cause)."""
    ev = _evenements(conn)
    sel = ev[ev["caus"] == "Y"].copy()
    sel["valeur"] = sel["fait"] + " CAUS Y"
    return _rapport(sel, "CAUS = Y (information)", "gedcom CAUS", "evenement")


# ---------------------------------------------------------------------------
# Familles et liens
# ---------------------------------------------------------------------------

def personne_son_propre_parent(conn):
    """Personne qui est à la fois enfant et mari/épouse de la même famille."""
    df = _parents_enfants(conn)
    sel = df[df["parent"] == df["enfant"]].copy()
    sel["record_id"] = sel["enfant"]
    sel["valeur"] = "famille " + sel["fam"] + " (" + sel["role"] + ")"
    return _rapport(sel, "Personne parente d'elle-même", "link CHIL / HUSB / WIFE", "famille")


def mari_egal_epouse(conn):
    """Famille où le mari et l'épouse sont la même personne."""
    df = run_query(f"SELECT f_file AS tree_id, f_id AS record_id, f_husb AS valeur "
                   f"FROM `{t('families')}` WHERE f_husb IS NOT NULL AND f_husb <> '' AND f_husb = f_wife",
                   conn=conn)
    return _rapport(df, "Mari = épouse", "families.f_husb / f_wife", "famille")


def couples_en_double(conn):
    """Même mari et même épouse dans plusieurs familles du même arbre."""
    df = run_query(
        f"SELECT f_file AS tree_id, f_id, f_husb, f_wife FROM `{t('families')}` "
        f"WHERE f_husb IS NOT NULL AND f_wife IS NOT NULL AND f_husb <> '' AND f_wife <> ''",
        conn=conn)
    lignes = []
    for (arbre, mari, epouse), g in df.groupby(["tree_id", "f_husb", "f_wife"]):
        if len(g) > 1:
            lignes.append({"tree_id": arbre, "record_id": g["f_id"].iloc[0],
                           "valeur": f"{mari} + {epouse} : familles " + ", ".join(g["f_id"])})
    return _rapport(pd.DataFrame(lignes), "Couple en double", "families", "famille")


def _conjoints(conn):
    df = run_query(
        f"SELECT f.f_file AS tree_id, f.f_id AS record_id, f.f_husb, f.f_wife, "
        f"h.i_sex AS sexe_mari, w.i_sex AS sexe_epouse FROM `{t('families')}` f "
        f"LEFT JOIN `{t('individuals')}` h ON h.i_file = f.f_file AND h.i_id = f.f_husb "
        f"LEFT JOIN `{t('individuals')}` w ON w.i_file = f.f_file AND w.i_id = f.f_wife", conn=conn)
    return df


def conjoint_de_sexe_inattendu(conn):
    """Mari qui n'est pas de sexe M, ou épouse qui n'est pas de sexe F (F, ou U pour inconnu)."""
    df = _conjoints(conn)
    lignes = []
    for r in df.itertuples():
        if r.f_husb and r.sexe_mari != "M":
            lignes.append({"tree_id": r.tree_id, "record_id": r.record_id,
                           "valeur": f"mari {r.f_husb} de sexe {r.sexe_mari}"})
        if r.f_wife and r.sexe_epouse != "F":
            lignes.append({"tree_id": r.tree_id, "record_id": r.record_id,
                           "valeur": f"épouse {r.f_wife} de sexe {r.sexe_epouse}"})
    return _rapport(pd.DataFrame(lignes), "Conjoint de sexe inattendu (ou inconnu)",
                    "individuals.i_sex", "famille")


def couple_de_meme_sexe(conn):
    """Famille dont les deux conjoints sont du même sexe connu."""
    df = _conjoints(conn)
    sel = df[df["f_husb"].notna() & df["f_wife"].notna()
             & (df["sexe_mari"] == df["sexe_epouse"]) & df["sexe_mari"].isin(["M", "F"])].copy()
    sel["valeur"] = sel["f_husb"] + " + " + sel["f_wife"] + " (" + sel["sexe_mari"] + ")"
    return _rapport(sel, "Couple de même sexe", "individuals.i_sex", "famille")


def famille_sans_mari(conn):
    """Famille sans mari (information : normal pour un enfant d'un seul parent connu)."""
    df = run_query(f"SELECT f_file AS tree_id, f_id AS record_id, f_wife AS valeur "
                   f"FROM `{t('families')}` WHERE f_husb IS NULL OR f_husb = ''", conn=conn)
    return _rapport(df, "Famille sans mari", "families.f_husb", "famille")


def famille_sans_epouse(conn):
    """Famille sans épouse (information)."""
    df = run_query(f"SELECT f_file AS tree_id, f_id AS record_id, f_husb AS valeur "
                   f"FROM `{t('families')}` WHERE f_wife IS NULL OR f_wife = ''", conn=conn)
    return _rapport(df, "Famille sans épouse", "families.f_wife", "famille")


def familles_tres_nombreuses(conn, limite=15):
    """Familles de plus de `limite` enfants (possible, mais souvent deux familles fusionnées)."""
    df = run_query(
        f"SELECT l_file AS tree_id, l_from AS record_id, COUNT(*) AS n FROM `{t('link')}` "
        f"WHERE l_type = 'CHIL' GROUP BY l_file, l_from HAVING COUNT(*) > {int(limite)}",
        conn=conn)
    df["valeur"] = df["n"].astype(str) + " enfants"
    return _rapport(df, f"Famille de plus de {limite} enfants", "link CHIL", "famille")


# ---------------------------------------------------------------------------
# Cohérence des dates entre parents et enfants
# ---------------------------------------------------------------------------

def _parents_valeur(df, texte):
    df = df.copy()
    df["record_id"] = df["enfant"]
    df["valeur"] = [texte(r) for r in df.itertuples()] if len(df) else []
    return df


def _rapport_parents(sel, verification, champ="dates BIRT / link CHIL"):
    """Rapport d'une paire (parent, enfant) par ligne ; garde la colonne `parent_id` pour que
    `executer` compte les parents et les enfants distincts (puis la retire)."""
    rapport = _rapport(sel, verification, champ, "date")
    if not rapport.empty:
        rapport["parent_id"] = sel["parent"].to_numpy()
    return rapport


def enfant_ne_avant_un_parent(conn):
    """Enfant né avant la naissance de son père ou de sa mère."""
    df = _parents_enfants(conn)
    sel = df[df["annee_enfant"] < df["annee_parent"]]
    sel = _parents_valeur(sel, lambda r: f"enfant n. {int(r.annee_enfant)}, "
                                         f"{r.role} {r.parent} n. {int(r.annee_parent)}")
    return _rapport_parents(sel, "Enfant né avant son parent", "dates BIRT / link CHIL")


def parent_trop_jeune(conn, age=15):
    """Parent de moins de `age` ans à la naissance de l'enfant (11 ans ou moins : à vérifier)."""
    df = _parents_enfants(conn)
    ecart = df["annee_enfant"] - df["annee_parent"]
    sel = df[(ecart >= 0) & (ecart < age)]
    sel = _parents_valeur(sel, lambda r: f"{r.role} {r.parent} de {int(r.annee_enfant - r.annee_parent)}"
                                         f" ans (n. {int(r.annee_parent)}, enfant n. {int(r.annee_enfant)})")
    return _rapport_parents(sel, f"Parent de moins de {age} ans", "dates BIRT / link CHIL")


def mere_trop_agee(conn, age=50):
    """Mère de plus de `age` ans à la naissance de l'enfant."""
    df = _parents_enfants(conn)
    sel = df[(df["role"] == "épouse") & (df["annee_enfant"] - df["annee_parent"] > age)]
    sel = _parents_valeur(sel, lambda r: f"mère {r.parent} de {int(r.annee_enfant - r.annee_parent)}"
                                         f" ans (n. {int(r.annee_parent)}, enfant n. {int(r.annee_enfant)})")
    return _rapport_parents(sel, f"Mère de plus de {age} ans", "dates BIRT / link CHIL")


def pere_trop_age(conn, age=70):
    """Père de plus de `age` ans à la naissance de l'enfant."""
    df = _parents_enfants(conn)
    sel = df[(df["role"] == "mari") & (df["annee_enfant"] - df["annee_parent"] > age)]
    sel = _parents_valeur(sel, lambda r: f"père {r.parent} de {int(r.annee_enfant - r.annee_parent)}"
                                         f" ans (n. {int(r.annee_parent)}, enfant n. {int(r.annee_enfant)})")
    return _rapport_parents(sel, f"Père de plus de {age} ans", "dates BIRT / link CHIL")


def enfant_ne_apres_deces_d_un_parent(conn):
    """Enfant né plus d'un an après le décès de son père ou de sa mère."""
    df = _parents_enfants(conn)
    sel = df[df["annee_enfant"] > df["deces_parent"] + 1]
    sel = _parents_valeur(sel, lambda r: f"enfant n. {int(r.annee_enfant)}, "
                                         f"{r.role} {r.parent} d. {int(r.deces_parent)}")
    return _rapport_parents(sel, "Enfant né après le décès d'un parent", "dates DEAT / link CHIL")


def bapteme_avant_naissance(conn):
    """Baptême plus d'un an (en années) avant la naissance."""
    df = run_query(
        f"SELECT b.d_file AS tree_id, b.d_gid AS record_id, b.d_year AS an_n, p.d_year AS an_b "
        f"FROM `{t('dates')}` b JOIN `{t('dates')}` p "
        f"ON b.d_file = p.d_file AND b.d_gid = p.d_gid "
        f"WHERE b.d_fact = 'BIRT' AND p.d_fact = 'BAPM' AND b.d_julianday1 > 0 "
        f"AND p.d_julianday1 > 0 AND p.d_year < b.d_year - 1", conn=conn)
    df["valeur"] = "naissance " + df["an_n"].astype(str) + " / baptême " + df["an_b"].astype(str)
    return _rapport(df, "Baptême avant la naissance", "dates BIRT/BAPM", "date")


def inhumation_avant_deces(conn):
    """Année d'inhumation avant l'année du décès."""
    df = run_query(
        f"SELECT d.d_file AS tree_id, d.d_gid AS record_id, d.d_year AS an_d, u.d_year AS an_u "
        f"FROM `{t('dates')}` d JOIN `{t('dates')}` u "
        f"ON d.d_file = u.d_file AND d.d_gid = u.d_gid "
        f"WHERE d.d_fact = 'DEAT' AND u.d_fact = 'BURI' AND d.d_julianday1 > 0 "
        f"AND u.d_julianday1 > 0 AND u.d_year < d.d_year", conn=conn)
    df["valeur"] = "décès " + df["an_d"].astype(str) + " / inhumation " + df["an_u"].astype(str)
    return _rapport(df, "Inhumation avant le décès", "dates DEAT/BURI", "date")


def _ages_au_mariage(conn):
    def calculer():
        fam = run_query(
            f"SELECT f_file AS tree_id, f_id AS fam, f_husb, f_wife FROM `{t('families')}`",
            conn=conn)
        mar = _annee_par_personne(conn, "MARR").rename(columns={"record_id": "fam", "annee": "an_m"})
        nais = _annee_par_personne(conn, "BIRT")[["tree_id", "record_id", "annee"]]
        df = fam.merge(mar[["tree_id", "fam", "an_m"]], on=["tree_id", "fam"])
        lignes = []
        for colonne in ("f_husb", "f_wife"):
            x = df.merge(nais.rename(columns={"record_id": colonne, "annee": "an_n"}),
                         on=["tree_id", colonne])
            x["conjoint"] = x[colonne]
            x["age"] = x["an_m"] - x["an_n"]
            lignes.append(x[["tree_id", "fam", "conjoint", "an_n", "an_m", "age"]])
        return pd.concat(lignes, ignore_index=True)
    return _memo(conn, "ages_mariage", calculer)


def _mariage(conn, condition, verification):
    df = _ages_au_mariage(conn)
    sel = df[condition(df["age"])].copy()
    sel["record_id"] = sel["fam"]
    sel["valeur"] = ("conjoint " + sel["conjoint"] + " de " + sel["age"].astype(int).astype(str)
                     + " ans (n. " + sel["an_n"].astype(int).astype(str) + ", mariage "
                     + sel["an_m"].astype(int).astype(str) + ")")
    return _rapport(sel, verification, "dates MARR / BIRT", "date")


def marie_apres_90_ans(conn):
    """Conjoint de plus de 90 ans au mariage."""
    return _mariage(conn, lambda a: a > 90, "Marié à plus de 90 ans")


def marie_avant_12_ans(conn):
    """Conjoint de moins de 12 ans au mariage (y compris mariage avant la naissance)."""
    return _mariage(conn, lambda a: a < 12, "Marié à moins de 12 ans")


# ---------------------------------------------------------------------------
# Arbres et sources
# ---------------------------------------------------------------------------

def arbres_copies(conn, seuil=SEUIL_UID_COPIE):
    """Paires d'arbres qui partagent au moins `seuil` `_UID` : l'un est une copie de l'autre
    (hors copies, aucun `_UID` n'est partagé entre arbres)."""
    uids = _memo(conn, "gedcom", lambda: _lire_gedcom(conn))[1]
    arbres_par_uid = uids.drop_duplicates().groupby("uid")["tree_id"].apply(list)
    paires = Counter()
    for arbres in arbres_par_uid:
        if len(arbres) > 1:
            arbres = sorted(arbres)
            for i, a in enumerate(arbres):
                for b in arbres[i + 1:]:
                    paires[(a, b)] += 1
    noms = run_query(f"SELECT gedcom_id, gedcom_name FROM `{t('gedcom')}`", conn=conn)
    noms = dict(zip(noms["gedcom_id"], noms["gedcom_name"]))
    lignes = [{"tree_id": a, "record_id": "-",
               "valeur": f"{noms.get(a, a)} et {noms.get(b, b)} (arbre {b}) partagent {n} _UID"}
              for (a, b), n in sorted(paires.items()) if n >= seuil]
    return _rapport(pd.DataFrame(lignes), "Arbres copiés (_UID en commun)", "gedcom _UID", "arbre")


def citations_my_assumption(conn):
    """Citations de la « source » « My Assumption » (une déduction du personnel, pas un
    document), comptées par arbre (information)."""
    df = run_query(
        f"SELECT l.l_file AS tree_id, COUNT(*) AS n FROM `{t('link')}` l "
        f"JOIN `{t('sources')}` s ON s.s_file = l.l_file AND s.s_id = l.l_to "
        f"WHERE l.l_type = 'SOUR' AND s.s_name LIKE '%My Assumption%' "
        f"GROUP BY l.l_file", conn=conn)
    df["record_id"] = "-"
    df["valeur"] = df["n"].astype(str) + " citations"
    return _rapport(df, "Citations « My Assumption »", "link SOUR / sources.s_name", "source")


def _arbres_ecartes(conn):
    """Arbres retirés des vérifications qui comparent les arbres entre eux (les copies donneraient
    des milliers de faux doublons)."""
    return [] if _CACHE.get("_inclure_ignores") else ids_arbres_ignores(conn)


def _citations(conn):
    return _memo(conn, "gedcom", lambda: _lire_gedcom(conn))[2]


def _notes_gedcom(conn):
    return _memo(conn, "gedcom", lambda: _lire_gedcom(conn))[3]


def _notes_partagees(conn):
    """Les `NOTE` de la table `other` : (arbre, id, texte). Le texte vient du GEDCOM de la note."""
    def calculer():
        df = run_query(f"SELECT o_file AS tree_id, o_id AS record_id, o_gedcom FROM `{t('other')}` "
                       f"WHERE o_type = 'NOTE'", conn=conn)
        textes = []
        for brut in df["o_gedcom"].fillna(""):
            lignes = brut.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            morceaux = [re.sub(r"^0 @[^@]*@ NOTE ?", "", lignes[0])]
            for ligne in lignes[1:]:
                p = ligne.split(" ", 2)
                if len(p) > 1 and p[1] in ("CONC", "CONT"):
                    morceaux.append((p[2] if len(p) > 2 else "") if p[1] == "CONC"
                                    else " " + (p[2] if len(p) > 2 else ""))
            textes.append("".join(morceaux))
        df["texte"] = textes
        return df[["tree_id", "record_id", "texte"]]
    return _memo(conn, "notes_partagees", calculer)


def _texte_des_notes(conn):
    n = _notes_partagees(conn)
    return dict(zip(zip(n["tree_id"], n["record_id"]), n["texte"]))


_JOURNAL_IMPORT = re.compile(r"^\s*(?:Records? not imported|Enregistrements? non import)", re.IGNORECASE)


def notes_journal_d_import(conn):
    """Notes qui sont le journal d'un import GEDCOM (« Records not imported into INDI... ») : pas de
    l'information sur la personne. Une ligne par arbre (information)."""
    n = _notes_partagees(conn)
    sel = n[n["texte"].map(lambda x: bool(_JOURNAL_IMPORT.match(x)))]
    total = n.groupby("tree_id").size()
    par_arbre = sel.groupby("tree_id").size()
    df = pd.DataFrame({"tree_id": par_arbre.index, "record_id": "-",
                       "valeur": [f"{k} journaux sur {total[a]} notes" for a, k in par_arbre.items()]})
    return _rapport(df, "Notes : journal d'import (information)", "other NOTE", "note")


def renvois_de_notes_absents_de_link(conn):
    """Renvois `NOTE @N1@` du GEDCOM (fiche ou événement) qui n'ont pas de ligne `NOTE` dans `link`."""
    notes = _notes_gedcom(conn)
    ptr = notes[notes["texte"].str.match(r"^@[^@]+@$")]
    lk = run_query(f"SELECT l_file AS tree_id, l_from AS record_id, l_to AS cible FROM `{t('link')}` "
                   f"WHERE l_type = 'NOTE'", conn=conn)
    connus = set(zip(lk["tree_id"], lk["record_id"], lk["cible"]))
    sel = ptr[pd.Series([(a, b, c.strip("@")) not in connus for a, b, c in
                         zip(ptr["tree_id"], ptr["record_id"], ptr["texte"])], index=ptr.index, dtype=bool)].copy()
    sel["valeur"] = sel["fait"] + " " + sel["texte"]
    return _rapport(sel, "Renvoi de note absent de link", "gedcom NOTE / link", "note")


def notes_jamais_citees(conn):
    """Notes de la table `other` auxquelles aucune fiche ne renvoie (ni dans `link`), sans compter les
    journaux d'import (information)."""
    n = _notes_partagees(conn)
    n = n[~n["texte"].map(lambda x: bool(_JOURNAL_IMPORT.match(x)))]
    lk = run_query(f"SELECT l_file AS tree_id, l_to AS cible FROM `{t('link')}` WHERE l_type = 'NOTE'",
                   conn=conn)
    cites = set(zip(lk["tree_id"], lk["cible"]))
    sel = n[pd.Series([(a, b) not in cites for a, b in zip(n["tree_id"], n["record_id"])],
                      index=n.index, dtype=bool)].copy()
    sel["valeur"] = sel["texte"].str.slice(0, 100)
    return _rapport(sel, "Note jamais citée (information)", "other NOTE", "note")


def notes_partagees_entre_arbres(conn, longueur=80):
    """Même note (au moins `longueur` caractères) dans plus d'un arbre : une preuve que deux
    arbres parlent des mêmes gens (information)."""
    n = _notes_partagees(conn)
    n = n[~n["tree_id"].isin(_arbres_ecartes(conn)) & (n["texte"].str.len() >= longueur)
          & ~n["texte"].map(lambda x: bool(_JOURNAL_IMPORT.match(x)))].copy()
    n["cle"] = n["texte"].str.casefold().str.split().str.join(" ")
    lignes = []
    for cle, g in n.groupby("cle"):
        if g["tree_id"].nunique() > 1:
            lignes.append({"tree_id": g["tree_id"].iloc[0], "record_id": g["record_id"].iloc[0],
                           "valeur": f"{len(g)} notes dans {g['tree_id'].nunique()} arbres : {cle[:100]}"})
    return _rapport(pd.DataFrame(lignes), "Note partagée entre arbres (information)", "other NOTE", "note")


def _titres_sources(conn):
    def calculer():
        df = run_query(f"SELECT s_file AS tree_id, s_id AS source, s_name AS titre FROM `{t('sources')}`",
                       conn=conn)
        df["titre"] = df["titre"].fillna("")
        return df
    return _memo(conn, "titres_sources", calculer)


FAITS_PAR_PERSONNE = ("BIRT", "BAPM", "DEAT", "BURI")   # faits des fiches individuelles


def _citations_comparables(conn, faits=("BIRT", "BAPM", "DEAT", "BURI", "MARR")):
    """Citations de `faits` ayant une PAGE, avec le titre de la source et la page normalisés
    (minuscules, espaces simples), sans les arbres écartés ni les titres vides. Une ligne par
    (titre, page, fait, arbre, fiche)."""
    cit = _citations(conn)
    cit = cit[cit["page"].notna() & cit["fait"].isin(list(faits))
              & ~cit["tree_id"].isin(_arbres_ecartes(conn))].copy()
    titres = _titres_sources(conn)
    cit = cit.merge(titres, on=["tree_id", "source"])
    cit["titre"] = cit["titre"].str.casefold().str.split().str.join(" ")
    cit["page"] = cit["page"].str.casefold().str.split().str.join(" ")
    cit = cit[(cit["titre"].str.count(r"[^\W\d_]") >= 10) & (cit["page"] != "")]   # titres vides écartés
    return cit.drop_duplicates(["titre", "page", "fait", "tree_id", "record_id"])


def paires_meme_citation(conn, memes_arbres=False):
    """Paires de personnes dont les fiches citent le même titre de source et la même PAGE pour le
    même fait (naissance, baptême, décès, inhumation) avec la même date : même événement.
    Une ligne par paire non ordonnée : `tree_id_a`, `record_id_a`, `tree_id_b`, `record_id_b`
    (clés triées), `fait`, `titre`, `page`, `date`. Par défaut seulement entre arbres différents ;
    avec `memes_arbres=True` aussi dans un même arbre. Les arbres de `ARBRES_IGNORES` sont exclus."""
    cit = _citations_comparables(conn, FAITS_PAR_PERSONNE)
    cit = cit[cit["date"].notna()].copy()
    cit["date"] = cit["date"].str.upper().str.split().str.join(" ")
    cit = cit[cit["date"] != ""]
    lignes = []
    for (titre, page, fait, date), g in cit.groupby(["titre", "page", "fait", "date"]):
        cles = sorted(zip(g["tree_id"], g["record_id"]))
        for i, x in enumerate(cles):
            for y in cles[i + 1:]:
                if memes_arbres or x[0] != y[0]:
                    lignes.append({"tree_id_a": x[0], "record_id_a": x[1], "tree_id_b": y[0],
                                   "record_id_b": y[1], "fait": fait, "titre": titre,
                                   "page": page, "date": date})
    colonnes = ["tree_id_a", "record_id_a", "tree_id_b", "record_id_b", "fait", "titre", "page", "date"]
    return pd.DataFrame(lignes, columns=colonnes)


def memes_sources_et_page_dans_deux_arbres(conn):
    """Personnes de deux arbres différents qui citent le même titre de source, la même PAGE et le même
    fait (naissance, baptême, décès, inhumation, mariage). Une ligne par (titre, page, fait) : bonne
    preuve que les deux fiches parlent du même événement (information)."""
    cit = _citations_comparables(conn)
    lignes = []
    for (titre, page, fait), g in cit.groupby(["titre", "page", "fait"]):
        k = g["tree_id"].nunique()
        if k < 2:
            continue
        n = len(g)
        entre = n * (n - 1) // 2 - sum(m * (m - 1) // 2 for m in g.groupby("tree_id").size())
        meme_date = 0
        for d, h in g[g["date"].notna()].groupby("date"):
            m = len(h)
            meme_date += m * (m - 1) // 2 - sum(x * (x - 1) // 2 for x in h.groupby("tree_id").size())
        lignes.append({"tree_id": g["tree_id"].iloc[0], "record_id": g["record_id"].iloc[0],
                       "valeur": f"{entre} paires de fiches ({meme_date} avec la même date), "
                                 f"{k} arbres : {fait} ; {titre[:50]} ; {page[:30]}"})
    return _rapport(pd.DataFrame(lignes), "Même source et même page dans deux arbres (information)",
                    "gedcom SOUR PAGE", "source")


def sources_jamais_citees(conn):
    """Sources que ni `link`, ni le GEDCOM des personnes et des familles ne citent."""
    titres = _titres_sources(conn)
    lk = run_query(f"SELECT l_file AS tree_id, l_to AS cible FROM `{t('link')}` WHERE l_type = 'SOUR'",
                   conn=conn)
    cit = _citations(conn)
    cites = set(zip(lk["tree_id"], lk["cible"])) | set(zip(cit["tree_id"], cit["source"]))
    sel = titres[pd.Series([(a, b) not in cites for a, b in zip(titres["tree_id"], titres["source"])],
                           index=titres.index, dtype=bool)].copy()
    sel["record_id"] = sel["source"]
    sel["valeur"] = sel["titre"].str.slice(0, 100)
    return _rapport(sel, "Source jamais citée", "sources", "source")


def titres_de_sources_ecrits_de_plusieurs_facons(conn):
    """Même titre de source écrit de plusieurs façons (accents, ponctuation, majuscules) : la clé garde
    les chiffres (volume, années), donc deux volumes ne sont pas regroupés. Information."""
    titres = _titres_sources(conn)
    titres = titres[titres["titre"].str.strip() != ""].copy()
    titres["cle"] = titres["titre"].map(lambda x: " ".join(re.sub(r"[^a-z0-9 ]", " ", _sans_accents(x)).split()))
    lignes = []
    for cle, g in titres.groupby("cle"):
        ecritures = g["titre"].str.split().str.join(" ").value_counts()
        if len(ecritures) > 1:
            lignes.append({"tree_id": g["tree_id"].iloc[0], "record_id": g["source"].iloc[0],
                           "valeur": f"{len(ecritures)} écritures : " + " | ".join(e[:70] for e in ecritures.index[:3])})
    return _rapport(pd.DataFrame(lignes), "Titre de source écrit de plusieurs façons (information)",
                    "sources.s_name", "source")


# Les vérifications : (nom de l'onglet, fonction, exempte du filtre des arbres ignorés)
VERIFICATIONS = [
    ("Lieux ~ dates", lieux_ressemblant_a_des_dates, False),
    ("Lieux ~ chiffres", lieux_avec_chiffres, False),
    ("Années impossibles", annees_impossibles, False),
    ("Naissance>Décès", naissance_apres_deces, False),
    ("Âge improbable", age_au_deces_improbable, False),
    ("Noms ~ chiffres", noms_avec_chiffres, False),
    ("Noms avec numéro de génération", noms_avec_ordinal, False),
    ("Noms de famille @N.N.", noms_famille_bouche_trou, False),
    ("Prénoms @P.N.", prenoms_bouche_trou, False),
    ("Prénoms de remplacement", prenoms_de_remplacement, False),
    ("Prénoms vides", prenoms_vides, False),
    ("Noms de famille tronqués", noms_de_famille_tronques, False),
    ("Noms avec \\", noms_avec_barre_oblique_inverse, False),
    ("Nom de famille dans prénoms", nom_de_famille_repete_dans_les_prenoms, False),
    ("Prénoms répétés", prenoms_repetes, False),
    ("Noms de famille proches", noms_de_famille_rares_proches_d_un_nom_courant, False),
    ("Sexe contraire au prénom", sexe_contraire_au_prenom, False),
    ("Même nom + naissance", memes_noms_et_naissance_dans_un_arbre, False),
    ("Homonymes, parents différents", homonymes_de_parents_differents, False),
    ("Dates A OR B", dates_alternatives, False),
    ("Dates juliennes", dates_julien, False),
    ("Dates sans année", dates_sans_annee, False),
    ("Dates illisibles", dates_illisibles_autres, False),
    ("Lieux '?, , ,'", lieux_debutant_par_point_d_interrogation, False),
    ("Lieux vides au milieu", lieux_composantes_vides_au_milieu, False),
    ("Lieux annotés", lieux_avec_annotation, False),
    ("Baptême dans lieu naissance", bapteme_dans_lieu_de_naissance, False),
    ("Baptême lu avant naissance", bapteme_recupere_avant_naissance, False),
    ("Lieux ordre inverse", lieux_ordre_inverse, False),
    ("Lieux plusieurs écritures", lieux_ecrits_de_plusieurs_facons, False),
    ("Lieux anglais/français", lieux_anglais_et_francais, False),
    ("Places non lieux", lieux_non_lieux_dans_places, False),
    ("Places institutions", lieux_institutions, False),
    ("Coordonnées douteuses", coordonnees_douteuses, False),
    ("Naissance en EVEN", naissances_seulement_en_even, False),
    ("EVEN Note", even_note_avec_date_ou_lieu, False),
    ("EVEN sans sens", even_sans_signification, False),
    ("DEAT sans date", deces_sans_date, False),
    ("Événements avec ADDR", evenements_avec_adresse, False),
    ("ADDR sans PLAC", adresse_sans_lieu, False),
    ("Événement en double", meme_evenement_deux_fois, False),
    ("Année dans une note", annee_seulement_dans_une_note, False),
    ("CAUS = Y", cause_seulement_y, False),
    ("Son propre parent", personne_son_propre_parent, False),
    ("Mari = épouse", mari_egal_epouse, False),
    ("Couple en double", couples_en_double, False),
    ("Sexe du conjoint", conjoint_de_sexe_inattendu, False),
    ("Couple même sexe", couple_de_meme_sexe, False),
    ("Famille sans mari", famille_sans_mari, False),
    ("Famille sans épouse", famille_sans_epouse, False),
    ("Famille > 15 enfants", familles_tres_nombreuses, False),
    ("Enfant avant parent", enfant_ne_avant_un_parent, False),
    ("Parent < 15 ans", parent_trop_jeune, False),
    ("Mère > 50 ans", mere_trop_agee, False),
    ("Père > 70 ans", pere_trop_age, False),
    ("Enfant après décès parent", enfant_ne_apres_deces_d_un_parent, False),
    ("Baptême avant naissance", bapteme_avant_naissance, False),
    ("Inhumation avant décès", inhumation_avant_deces, False),
    ("Marié > 90 ans", marie_apres_90_ans, False),
    ("Marié < 12 ans", marie_avant_12_ans, False),
    ("Arbres copiés", arbres_copies, True),
    ("Citations My Assumption", citations_my_assumption, False),
    ("Notes journal d'import", notes_journal_d_import, False),
    ("Renvois de notes absents", renvois_de_notes_absents_de_link, False),
    ("Notes jamais citées", notes_jamais_citees, False),
    ("Notes partagées", notes_partagees_entre_arbres, False),
    ("Même source et page", memes_sources_et_page_dans_deux_arbres, False),
    ("Sources jamais citées", sources_jamais_citees, False),
    ("Titres de sources", titres_de_sources_ecrits_de_plusieurs_facons, False),
]


ROLES_PARENTS = {"Mère > 50 ans": "mères", "Père > 70 ans": "pères"}


def _detail(nom, df):
    """Pour les vérifications qui comptent des paires (parent, enfant) : combien de parents et
    d'enfants distincts (« 149 paires, 80 mères, 140 enfants »)."""
    if "parent_id" not in df.columns:
        return ""
    parents = df[["tree_id", "parent_id"]].drop_duplicates().shape[0]
    enfants = df[["tree_id", "record_id"]].drop_duplicates().shape[0]
    mot = ROLES_PARENTS.get(nom)
    if mot is None:
        mot = "parents"
    return f"{len(df)} paires, {parents} {mot}, {enfants} enfants"


def executer(conn, inclure_ignores=False, verifications=VERIFICATIONS, afficher=print):
    """Lance les vérifications. Renvoie {nom: DataFrame}.

    Sans `inclure_ignores`, les lignes des arbres de `ARBRES_IGNORES` sont retirées
    (sauf pour la vérification des copies, qui sert justement à les repérer).

    Une vérification qui plante donne un DataFrame vide avec `df.attrs["erreur"]` (le message) ;
    `df.attrs["detail"]` (texte) précise le compte pour les vérifications par paires."""
    ignores = [] if inclure_ignores else ids_arbres_ignores(conn)
    _CACHE.clear()
    _CACHE["_inclure_ignores"] = inclure_ignores
    resultats = {}
    for nom_onglet, fonction, exempte in verifications:
        afficher(f"Vérification : {nom_onglet} ...")
        erreur = None
        try:
            df = fonction(conn)
        except Exception as e:
            erreur = f"{type(e).__name__}: {e}"
            afficher(f"ERREUR pendant '{nom_onglet}': {erreur}")
            df = _vide()
        if ignores and not exempte and not df.empty:
            df = df[~df["tree_id"].isin(ignores)].reset_index(drop=True)
        detail = _detail(nom_onglet, df)
        if "parent_id" in df.columns:
            df = df.drop(columns="parent_id")
        df.attrs.clear()
        if erreur:
            df.attrs["erreur"] = erreur
        elif detail:
            df.attrs["detail"] = detail
        resultats[nom_onglet] = df
        afficher("   -> ERREUR, aucun résultat" if erreur else f"   -> {len(df)} cas trouvés"
                 + (f" ({detail})" if detail else ""))
    _CACHE.clear()
    return resultats


def main(argv=None):
    """Renvoie 0 si toutes les vérifications ont tourné, 1 sinon (le résumé marque « ERREUR »)."""
    parser = argparse.ArgumentParser(description="Trouver les erreurs de saisie.")
    ajouter_option_parquet(parser)
    parser.add_argument("--inclure-ignores", action="store_true",
                        help=f"garder aussi les arbres ignorés ({', '.join(ARBRES_IGNORES)})")
    args = parser.parse_args(argv)

    supplementaires = ("sources", "other", "place_location")
    if args.parquet:       # un export plus ancien peut ne pas avoir toutes les tables
        supplementaires = tuple(x for x in supplementaires
                                if (Path(args.parquet) / f"{t(x)}.parquet").is_file())
    with ouvrir_connexion(args.parquet, tables=TABLES_PAR_DEFAUT + supplementaires) as conn:
        resultats = executer(conn, args.inclure_ignores, verifications=VERIFICATIONS)
    echecs = [nom for nom, df in resultats.items() if "erreur" in df.attrs]
    resume = [{"verification": nom,
               "nb_problemes": "ERREUR" if "erreur" in df.attrs else len(df),
               "detail": df.attrs.get("erreur", df.attrs.get("detail", ""))}
              for nom, df in resultats.items()]

    df_resume = pd.DataFrame(resume)
    print("\n" + df_resume.to_string(index=False))

    with open(FICHIER_SORTIE, "w", encoding="utf-8") as f:
        f.write("RÉSUMÉ\n")
        f.write(df_resume.to_string(index=False))
        f.write("\n")
        for nom_onglet, df in resultats.items():
            f.write("\n" + "=" * 50 + "\n")
            if "erreur" in df.attrs:
                f.write(f"{nom_onglet} (ERREUR)\n" + "=" * 50 + "\n")
                f.write(f"La vérification a échoué : {df.attrs['erreur']}\n")
                continue
            f.write(f"{nom_onglet} ({len(df)} cas)\n")
            f.write("=" * 50 + "\n")
            if df.empty:
                f.write("Aucun cas trouvé.\n")
            else:
                f.write(df.head(MAX_LIGNES_FICHIER).to_string(index=False))
                f.write("\n")
                if len(df) > MAX_LIGNES_FICHIER:
                    f.write(f"... {len(df) - MAX_LIGNES_FICHIER} autres cas non écrits\n")

    print("\n" + "-" * 50)
    if echecs:
        print(f"ÉCHEC : {len(echecs)} vérification(s) ont planté ({', '.join(echecs)}) ; "
              f"résultats partiels écrits dans {FICHIER_SORTIE}")
        return 1
    print(f"SUCCÈS : erreurs écrites dans {FICHIER_SORTIE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
