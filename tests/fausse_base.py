"""Une mini-base WebTrees en mémoire (SQLite) pour tester les chargements.

Les requêtes du paquet sont écrites pour MySQL/MariaDB avec des marques `%s`.
SQLite comprend la même syntaxe pour ce qu'on utilise (backticks, NULLIF,
CASE, TRIM/REPLACE, sous-requêtes) ; `run_query` change `%s` en `?`.
Aucune vraie base, aucun réseau.
"""

from __future__ import annotations

import sqlite3

import pandas as pd

# Arbre 1 :
#   F1 = I1 Jean Babin (1700) + I2 Marie Léger (1705), mariés en 1725
#        enfants : I3 Pierre Babin (1726), I4 Anne Babin (sans date)
#   F2 = I3 Pierre Babin + I5 Anne Comeau, mariés en 1750, enfant I6
#   F3 = I7 (sans conjoint) : famille avec un seul parent
SCHEMA = """
CREATE TABLE wt_gedcom (gedcom_id INTEGER, gedcom_name TEXT);
CREATE TABLE wt_individuals (i_id TEXT, i_file INTEGER, i_sex TEXT, i_gedcom TEXT);
CREATE TABLE wt_name (n_file INTEGER, n_id TEXT, n_num INTEGER, n_type TEXT,
                      n_full TEXT, n_givn TEXT, n_surn TEXT);
CREATE TABLE wt_families (f_id TEXT, f_file INTEGER, f_husb TEXT, f_wife TEXT, f_gedcom TEXT);
CREATE TABLE wt_link (l_file INTEGER, l_from TEXT, l_type TEXT, l_to TEXT);
CREATE TABLE wt_dates (d_file INTEGER, d_gid TEXT, d_fact TEXT, d_year INTEGER,
                       d_mon INTEGER, d_day INTEGER, d_julianday1 INTEGER,
                       d_julianday2 INTEGER);
CREATE TABLE wt_places (p_id INTEGER, p_file INTEGER, p_place TEXT);
CREATE TABLE wt_sources (s_id TEXT, s_file INTEGER, s_name TEXT, s_gedcom TEXT);
"""

INDIVIDUS = [
    # id, sexe, nom complet, prénoms, nom de famille, naissance
    ("I1", "M", "Jean /Babin/", "Jean", "Babin", 1700),
    ("I2", "F", "Marie /Léger/", "Marie", "Léger", 1705),
    ("I3", "M", "Pierre /Babin/", "Pierre", "Babin", 1726),
    ("I4", "F", "Anne /Babin/", "Anne", "Babin", None),
    ("I5", "F", "Anne /Comeau/", "Anne", "Comeau", 1730),
    ("I6", "M", "Joseph /Babin/", "Joseph", "Babin", 1752),
    ("I7", "F", "Cécile /Thibodeau/", "Cécile", "Thibodeau", None),
]
# Autres noms : (id, n_num, n_type, nom complet, prénoms, nom de famille)
AUTRES_NOMS = [
    ("I2", 1, "NAME", "Marie /Leger/ dite Rose", "Marie", "Leger"),
    ("I2", 2, "_MARNM", "Marie /Babin/", "Marie", "Babin"),
    ("I2", 3, "_AKA", "MARIE /LÉGER/", "MARIE", "LÉGER"),   # même nom : ignoré
    ("I7", 1, "NAME", "/Thibodeau/", "@P.N.", "Thibodeau"),
]
FAMILLES = [("F1", "I1", "I2"), ("F2", "I3", "I5"), ("F3", None, "I7")]
ENFANTS = [("F1", "I3"), ("F1", "I4"), ("F2", "I6")]
MARIAGES = [("F1", 1725), ("F2", 1750)]
DECES = [("I5", 1790)]
LIEUX = ["Port-Royal", "Grand-Pré", "Grand-Pré 1755"]   # le dernier : année dans un lieu
# GEDCOM brut supplémentaire (dates complètes + lieux)
GEDCOM_INDIVIDUS = {
    "I1": "1 BIRT\n2 DATE ABT 3 MAR 1700\n2 PLAC Port-Royal,\n3 CONC  Acadie\n1 DEAT Y",
}
GEDCOM_FAMILLES = {"F1": "1 MARR\n2 DATE 1725\n2 PLAC Grand-Pré"}


def jour_julien(annee: int) -> int:
    """Jour julien approximatif du 1er janvier (assez pour des écarts en années)."""
    return int((annee + 4712) * 365.25)


def _date(conn, arbre, gid, fait, annee, jour1=None, jour2=None):
    """Date « année seule » : elle couvre toute l'année (jour 2 = 31 décembre). `jour1` / `jour2`
    permettent une date plus précise (« 5 MAR 1933 » : jour1 = jour2)."""
    jour1 = jour_julien(annee) if jour1 is None else jour1
    jour2 = jour_julien(annee) + 364 if jour2 is None else jour2
    conn.execute("INSERT INTO wt_dates VALUES (?, ?, ?, ?, 0, 0, ?, ?)",
                 (arbre, gid, fait, annee, jour1, jour2))


def creer(arbre: int = 1) -> sqlite3.Connection:
    """Crée la mini-base et renvoie la connexion SQLite."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO wt_gedcom VALUES (?, ?)", (arbre, "BABIN"))
    for xref, sexe, nom, givn, surn, naissance in INDIVIDUS:
        conn.execute("INSERT INTO wt_individuals VALUES (?, ?, ?, ?)",
                     (xref, arbre, sexe, f"0 @{xref}@ INDI\n1 NAME {nom}\n"
                                         + GEDCOM_INDIVIDUS.get(xref, "")))
        conn.execute("INSERT INTO wt_name VALUES (?, ?, 0, 'NAME', ?, ?, ?)",
                     (arbre, xref, nom, givn, surn))
        if naissance:
            _date(conn, arbre, xref, "BIRT", naissance)
    for xref, num, type_, nom, givn, surn in AUTRES_NOMS:
        conn.execute("INSERT INTO wt_name VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (arbre, xref, num, type_, nom, givn, surn))
    for fam, husb, wife in FAMILLES:
        conn.execute("INSERT INTO wt_families VALUES (?, ?, ?, ?, ?)",
                     (fam, arbre, husb, wife, f"0 @{fam}@ FAM\n" + GEDCOM_FAMILLES.get(fam, "")))
        for conjoint in (husb, wife):
            if conjoint:
                conn.execute("INSERT INTO wt_link VALUES (?, ?, 'FAMS', ?)",
                             (arbre, conjoint, fam))
                conn.execute("INSERT INTO wt_link VALUES (?, ?, ?, ?)",
                             (arbre, fam, "HUSB" if conjoint == husb else "WIFE", conjoint))
    for fam, enfant in ENFANTS:
        conn.execute("INSERT INTO wt_link VALUES (?, ?, 'FAMC', ?)", (arbre, enfant, fam))
        conn.execute("INSERT INTO wt_link VALUES (?, ?, 'CHIL', ?)", (arbre, fam, enfant))
    for fam, annee in MARIAGES:
        _date(conn, arbre, fam, "MARR", annee)
    for xref, annee in DECES:
        _date(conn, arbre, xref, "DEAT", annee)
    for i, lieu in enumerate(LIEUX, start=1):
        conn.execute("INSERT INTO wt_places VALUES (?, ?, ?)", (i, arbre, lieu))
    conn.commit()
    return conn


def exporter(conn: sqlite3.Connection, dossier, copies: tuple[int, ...] = ()) -> None:
    """Écrit les tables de la mini-base comme un export Parquet (une table par fichier).
    `copies` : autres numéros d'arbre où copier l'arbre 1 (pour des paires entre arbres)."""
    from pathlib import Path

    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    for table in tables:
        df = pd.read_sql(f"SELECT * FROM {table}", conn)
        col = next(c for c in df.columns if c.endswith("_file") or c == "gedcom_id")
        parts = [df] + [df.assign(**{col: n}) for n in copies]
        pd.concat(parts, ignore_index=True).to_parquet(dossier / f"{table}.parquet")
