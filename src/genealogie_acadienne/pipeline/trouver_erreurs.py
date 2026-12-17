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
from collections import Counter

import pandas as pd

from ..commun.dates import analyser_date
from ..commun.lieux import date_bapteme, nettoyer_lieu
from ..commun.noms import PRENOMS_INCONNUS, normaliser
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

def _vide():
    return pd.DataFrame(columns=COLONNES)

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
    """Personnes dont la date de naissance est postérieure à la date de décès."""
    # jb c'est la date de naissance et jd c'est la date de décès
    # on regarde les dates dans le même arbre qui ont le même record_id pour trouver les dates de naissance et de décès correspondantes.
    sql = f"""
        SELECT b.d_file AS tree_id, b.d_gid AS record_id,
               b.d_year AS annee_naissance, d.d_year AS annee_deces,
               b.d_julianday1 AS jb, d.d_julianday1 AS jd
        FROM `{t('dates')}` b
        JOIN `{t('dates')}` d
          ON b.d_file = d.d_file AND b.d_gid = d.d_gid
        WHERE b.d_fact = 'BIRT' AND d.d_fact = 'DEAT'
          AND b.d_julianday1 > 0 AND d.d_julianday1 > 0
          AND b.d_julianday1 > d.d_julianday1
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
    """Personnes mortes à plus de `limite` ans (plus de 120 ans, par exemple)"""
    # jb c'est la date de naissance et jd c'est la date de décès
    sql = f"""
        SELECT b.d_file AS tree_id, b.d_gid AS record_id,
               b.d_year AS annee_naissance, d.d_year AS annee_deces,
               (d.d_julianday1 - b.d_julianday1) / 365.25 AS age
        FROM `{t('dates')}` b
        JOIN `{t('dates')}` d
          ON b.d_file = d.d_file AND b.d_gid = d.d_gid
        WHERE b.d_fact = 'BIRT' AND d.d_fact = 'DEAT'
          AND b.d_julianday1 > 0 AND d.d_julianday1 > 0
          AND (d.d_julianday1 - b.d_julianday1) / 365.25 > {limite}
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


def noms_avec_chiffres(conn):
    """Noms de personnes contenant des chiffres (date collée dans le nom ?)."""
    sql = f"""
        SELECT n_file AS tree_id, n_id AS record_id, n_full AS valeur
        FROM `{t('name')}`
        WHERE n_type = 'NAME' AND n_full REGEXP '[0-9]'
    """
    df = run_query(sql, conn=conn)
    if df.empty:
        return _vide()
    df["verification"] = "Nom contenant des chiffres"
    df["champ"] = "name.n_full"
    df["type_record"] = "name"
    return df[COLONNES]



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
    """Lit une fois tout le GEDCOM brut : (événements, UID).

    événements : une ligne par fait de niveau 1 (BIRT, EVEN, MARR...), avec
    arbre, id, genre ("indi" / "fam"), fait, valeur du fait, TYPE, DATE, PLAC.
    UID : (arbre, uid) de chaque ligne `1 _UID`.
    """
    lignes, uids = [], []
    for table, id_col, genre in (("individuals", "i_id", "indi"), ("families", "f_id", "fam")):
        sql = f"SELECT {id_col[0]}_file, {id_col}, {id_col[0]}_gedcom FROM `{t(table)}`"
        for arbre, xref, texte in run_query(sql, conn=conn).itertuples(index=False):
            courant = None
            dernier = None
            for ligne in str(texte or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
                morceaux = ligne.strip().split(" ", 2)
                if len(morceaux) < 2 or not morceaux[0].isdigit():
                    continue
                niveau, etiquette = int(morceaux[0]), morceaux[1]
                brut = morceaux[2].rstrip() if len(morceaux) > 2 else ""
                valeur = brut.strip()
                if niveau == 1:
                    dernier = None
                    if etiquette == "_UID":
                        uids.append((arbre, valeur))
                    courant = {"tree_id": arbre, "record_id": xref, "genre": genre,
                               "fait": etiquette, "valeur_fait": valeur,
                               "type": None, "date": None, "lieu": None}
                    lignes.append(courant)
                elif courant is None:
                    continue
                elif niveau == 2 and etiquette in ("DATE", "PLAC", "TYPE"):
                    cle = {"DATE": "date", "PLAC": "lieu", "TYPE": "type"}[etiquette]
                    if courant[cle] is None:       # première occurrence seulement
                        courant[cle] = valeur or None
                    dernier = cle
                elif niveau == 3 and etiquette in ("CONC", "CONT") and dernier == "lieu":
                    suite = brut if etiquette == "CONC" else " " + valeur
                    courant["lieu"] = ((courant["lieu"] or "") + suite).strip() or None
                elif niveau == 2:
                    dernier = None
    return pd.DataFrame(lignes), pd.DataFrame(uids, columns=["tree_id", "uid"])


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


def memes_noms_et_naissance_dans_un_arbre(conn):
    """Même nom normalisé et même année de naissance deux fois dans le même arbre
    (doublon dans l'arbre ?). Indique si les fiches ont les mêmes parents."""
    noms = run_query(
        f"SELECT n_file AS tree_id, n_id AS record_id, n_num, "
        f"TRIM(REPLACE(n_full, '/', '')) AS nom, n_givn, n_surn FROM `{t('name')}` "
        f"WHERE n_type = 'NAME' ORDER BY n_file, n_id, n_num", conn=conn)
    noms = noms.drop_duplicates(["tree_id", "record_id"])
    noms = noms[~noms["n_givn"].fillna("").str.startswith("@")
                & ~noms["n_surn"].fillna("").str.startswith("@")]
    noms["nom_norm"] = noms["nom"].map(normaliser)
    noms = noms[noms["nom_norm"] != ""]
    naiss = _annee_par_personne(conn, "BIRT")[["tree_id", "record_id", "annee"]]
    df = noms.merge(naiss, on=["tree_id", "record_id"])
    famc = run_query(f"SELECT l_file AS tree_id, l_from AS record_id, l_to AS famc "
                     f"FROM `{t('link')}` WHERE l_type = 'FAMC'", conn=conn)
    df = df.merge(famc, on=["tree_id", "record_id"], how="left")
    lignes = []
    for (arbre, nom, annee), g in df.groupby(["tree_id", "nom_norm", "annee"]):
        if len(g) < 2:
            continue
        memes = g["famc"].notna().all() and g["famc"].nunique() == 1
        lignes.append({
            "tree_id": arbre, "record_id": g["record_id"].iloc[0],
            "valeur": f"{nom} (n. {annee}) : " + ", ".join(g["record_id"])
                      + (" [mêmes parents]" if memes else "")})
    return _rapport(pd.DataFrame(lignes), "Même nom et même naissance dans un arbre",
                    "name / dates BIRT", "name")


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


def dates_sans_annee(conn):
    """Jour et mois sans année (« 12 MAR »)."""
    def sans_annee(s):
        return (~s.str.contains(r"\bOR\b", case=False, regex=True)
                & ~s.str.contains("@#D", regex=False)
                & ~s.str.contains(r"\d{3,4}", regex=True))
    return _rapport_date(conn, sans_annee, "Date sans année")


def dates_illisibles_autres(conn):
    """Autres dates illisibles : fautes de frappe (« 12 OCR 1888 », « APRÈS 1950 », « 19?? »)."""
    def autres(s):
        return (~s.str.contains(r"\bOR\b", case=False, regex=True)
                & ~s.str.contains("@#D", regex=False)
                & s.str.contains(r"\d{3,4}", regex=True))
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


def _lieux(conn):
    ev = _evenements(conn)
    return ev[ev["lieu"].notna()]


def lieux_debutant_par_point_d_interrogation(conn):
    """Lieux qui commencent par « ?, , , » (composantes vides d'un export)."""
    ev = _lieux(conn)
    sel = ev[ev["lieu"].str.match(r"^\?\s*,")].copy()
    sel["valeur"] = sel["lieu"] + "  [" + sel["fait"] + "]"
    return _rapport(sel, "Lieu commençant par « ?, , , »", "gedcom PLAC", "lieu")


def lieux_avec_annotation(conn):
    """Lieux qui contiennent du texte qui n'est pas un lieu (« baptisé le ... », « âgé de ... »),
    d'après `nettoyer_lieu`. Les « ?, , , » du début ne comptent pas ici."""
    ev = _lieux(conn)
    ev = ev[ev["lieu"].str.contains(r"[0-9]|bap|bsp|n[ée]e?\b|[aâà]g[ée]|c[ée]r[ée]monie|inhum|"
                                    r"fun[ée]rail|natum|natus|elle|fut|lors de|when|¸|tu[ée]", case=False, regex=True)]
    base = ev["lieu"].map(_sans_composantes_vides)
    nettoye = base.map(nettoyer_lieu)
    sel = ev[(nettoye.fillna("") != base).values].copy()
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


def enfant_ne_avant_un_parent(conn):
    """Enfant né avant la naissance de son père ou de sa mère."""
    df = _parents_enfants(conn)
    sel = df[df["annee_enfant"] < df["annee_parent"]]
    sel = _parents_valeur(sel, lambda r: f"enfant n. {int(r.annee_enfant)}, "
                                         f"{r.role} {r.parent} n. {int(r.annee_parent)}")
    return _rapport(sel, "Enfant né avant son parent", "dates BIRT / link CHIL", "date")


def parent_trop_jeune(conn, age=15):
    """Parent de moins de `age` ans à la naissance de l'enfant (11 ans ou moins : à vérifier)."""
    df = _parents_enfants(conn)
    ecart = df["annee_enfant"] - df["annee_parent"]
    sel = df[(ecart >= 0) & (ecart < age)]
    sel = _parents_valeur(sel, lambda r: f"{r.role} {r.parent} de {int(r.annee_enfant - r.annee_parent)}"
                                         f" ans (n. {int(r.annee_parent)}, enfant n. {int(r.annee_enfant)})")
    return _rapport(sel, f"Parent de moins de {age} ans", "dates BIRT / link CHIL", "date")


def mere_trop_agee(conn, age=50):
    """Mère de plus de `age` ans à la naissance de l'enfant."""
    df = _parents_enfants(conn)
    sel = df[(df["role"] == "épouse") & (df["annee_enfant"] - df["annee_parent"] > age)]
    sel = _parents_valeur(sel, lambda r: f"mère {r.parent} de {int(r.annee_enfant - r.annee_parent)}"
                                         f" ans (n. {int(r.annee_parent)}, enfant n. {int(r.annee_enfant)})")
    return _rapport(sel, f"Mère de plus de {age} ans", "dates BIRT / link CHIL", "date")


def pere_trop_age(conn, age=70):
    """Père de plus de `age` ans à la naissance de l'enfant."""
    df = _parents_enfants(conn)
    sel = df[(df["role"] == "mari") & (df["annee_enfant"] - df["annee_parent"] > age)]
    sel = _parents_valeur(sel, lambda r: f"père {r.parent} de {int(r.annee_enfant - r.annee_parent)}"
                                         f" ans (n. {int(r.annee_parent)}, enfant n. {int(r.annee_enfant)})")
    return _rapport(sel, f"Père de plus de {age} ans", "dates BIRT / link CHIL", "date")


def enfant_ne_apres_deces_d_un_parent(conn):
    """Enfant né plus d'un an après le décès de son père ou de sa mère."""
    df = _parents_enfants(conn)
    sel = df[df["annee_enfant"] > df["deces_parent"] + 1]
    sel = _parents_valeur(sel, lambda r: f"enfant n. {int(r.annee_enfant)}, "
                                         f"{r.role} {r.parent} d. {int(r.deces_parent)}")
    return _rapport(sel, "Enfant né après le décès d'un parent", "dates DEAT / link CHIL", "date")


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


# Les vérifications : (nom de l'onglet, fonction, exempte du filtre des arbres ignorés)
VERIFICATIONS = [
    ("Lieux ~ dates", lieux_ressemblant_a_des_dates, False),
    ("Lieux ~ chiffres", lieux_avec_chiffres, False),
    ("Années impossibles", annees_impossibles, False),
    ("Naissance>Décès", naissance_apres_deces, False),
    ("Âge improbable", age_au_deces_improbable, False),
    ("Noms ~ chiffres", noms_avec_chiffres, False),
    ("Noms de famille @N.N.", noms_famille_bouche_trou, False),
    ("Prénoms @P.N.", prenoms_bouche_trou, False),
    ("Prénoms de remplacement", prenoms_de_remplacement, False),
    ("Prénoms vides", prenoms_vides, False),
    ("Même nom + naissance", memes_noms_et_naissance_dans_un_arbre, False),
    ("Dates A OR B", dates_alternatives, False),
    ("Dates juliennes", dates_julien, False),
    ("Dates sans année", dates_sans_annee, False),
    ("Dates illisibles", dates_illisibles_autres, False),
    ("Lieux '?, , ,'", lieux_debutant_par_point_d_interrogation, False),
    ("Lieux annotés", lieux_avec_annotation, False),
    ("Baptême dans lieu naissance", bapteme_dans_lieu_de_naissance, False),
    ("Baptême lu avant naissance", bapteme_recupere_avant_naissance, False),
    ("Naissance en EVEN", naissances_seulement_en_even, False),
    ("EVEN Note", even_note_avec_date_ou_lieu, False),
    ("EVEN sans sens", even_sans_signification, False),
    ("DEAT sans date", deces_sans_date, False),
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
]


def executer(conn, inclure_ignores=False, verifications=VERIFICATIONS, afficher=print):
    """Lance les vérifications. Renvoie {nom: DataFrame}.

    Sans `inclure_ignores`, les lignes des arbres de `ARBRES_IGNORES` sont retirées
    (sauf pour la vérification des copies, qui sert justement à les repérer)."""
    ignores = [] if inclure_ignores else ids_arbres_ignores(conn)
    _CACHE.clear()
    resultats = {}
    for nom_onglet, fonction, exempte in verifications:
        afficher(f"Vérification : {nom_onglet} ...")
        try:
            df = fonction(conn)
        except Exception as e:
            afficher(f"Erreur pendant '{nom_onglet}': {e}")
            df = _vide()
        if ignores and not exempte and not df.empty:
            df = df[~df["tree_id"].isin(ignores)].reset_index(drop=True)
        resultats[nom_onglet] = df
        afficher(f"   -> {len(df)} cas trouvés")
    _CACHE.clear()
    return resultats


def main(argv=None):
    parser = argparse.ArgumentParser(description="Trouver les erreurs de saisie.")
    ajouter_option_parquet(parser)
    parser.add_argument("--inclure-ignores", action="store_true",
                        help=f"garder aussi les arbres ignorés ({', '.join(ARBRES_IGNORES)})")
    args = parser.parse_args(argv)

    with ouvrir_connexion(args.parquet, tables=TABLES_PAR_DEFAUT + ("sources",)) as conn:
        resultats = executer(conn, args.inclure_ignores)
    resume = [{"verification": nom, "nb_problemes": len(df)} for nom, df in resultats.items()]

    df_resume = pd.DataFrame(resume)
    print("\n" + df_resume.to_string(index=False))

    with open(FICHIER_SORTIE, "w", encoding="utf-8") as f:
        f.write("RÉSUMÉ\n")
        f.write(df_resume.to_string(index=False))
        f.write("\n")
        for nom_onglet, df in resultats.items():
            f.write("\n" + "=" * 50 + "\n")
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
    print(f"SUCCÈS : erreurs écrites dans {FICHIER_SORTIE}")


if __name__ == "__main__":
    main()
