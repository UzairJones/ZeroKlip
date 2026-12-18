"""Database-level guards that the application cannot bypass by accident.

The general ledger (gl_transactions, gl_lines, vat_entries) and the audit log
are append-only: corrections are reversing entries, never edits. These triggers
make that a property of the database itself, on SQLite and PostgreSQL.
"""
from __future__ import annotations

from sqlalchemy import Connection, text

APPEND_ONLY_TABLES = ("gl_transactions", "gl_lines", "vat_entries", "audit_log")


def _sqlite_statements() -> list[str]:
    statements = []
    for table in APPEND_ONLY_TABLES:
        for op in ("UPDATE", "DELETE"):
            name = f"trg_{table}_no_{op.lower()}"
            statements.append(f"DROP TRIGGER IF EXISTS {name}")
            statements.append(
                f"CREATE TRIGGER {name} BEFORE {op} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
            )
    return statements


def _postgres_statements() -> list[str]:
    statements = [
        """
        CREATE OR REPLACE FUNCTION zeroklip_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql
        """
    ]
    for table in APPEND_ONLY_TABLES:
        name = f"trg_{table}_append_only"
        statements.append(f"DROP TRIGGER IF EXISTS {name} ON {table}")
        statements.append(
            f"CREATE TRIGGER {name} BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION zeroklip_append_only()"
        )
    return statements


def install(connection: Connection) -> None:
    dialect = connection.dialect.name
    if dialect == "sqlite":
        statements = _sqlite_statements()
    elif dialect == "postgresql":
        statements = _postgres_statements()
    else:  # pragma: no cover
        return
    for statement in statements:
        connection.execute(text(statement))


def remove(connection: Connection) -> None:
    dialect = connection.dialect.name
    for table in APPEND_ONLY_TABLES:
        if dialect == "sqlite":
            for op in ("update", "delete"):
                connection.execute(text(f"DROP TRIGGER IF EXISTS trg_{table}_no_{op}"))
        elif dialect == "postgresql":
            connection.execute(text(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}"))
    if dialect == "postgresql":
        connection.execute(text("DROP FUNCTION IF EXISTS zeroklip_append_only()"))
