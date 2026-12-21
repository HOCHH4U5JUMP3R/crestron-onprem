"""Kleine Schema-Ergaenzungen fuer bestehende Datenbanken.

create_all legt nur fehlende Tabellen an, keine neuen Spalten in vorhandenen Tabellen. Neue Spalten
werden deshalb hier mit einem Standardwert nachgetragen (PostgreSQL und SQLite).
"""
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

# Tabelle -> {Spalte: SQL-Definition}
COLUMNS = {
    "locations": {
        "resource_name": "VARCHAR(256) NOT NULL DEFAULT ''",
        "resource_email": "VARCHAR(256) NOT NULL DEFAULT ''",
        "credential_profile_id": "INTEGER NULL",
    },
}


def add_missing_columns(engine: Engine) -> list[str]:
    added = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in COLUMNS.items():
            if not insp.has_table(table):
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    added.append(f"{table}.{name}")
    return added
