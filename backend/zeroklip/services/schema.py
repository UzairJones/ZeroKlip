"""Database schema management (Alembic) and backups."""
from __future__ import annotations

import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from zeroklip.config import BACKEND_DIR, Settings


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.attributes["database_url"] = database_url
    return config


def upgrade(database_url: str) -> None:
    command.upgrade(alembic_config(database_url), "head")
    ensure_guards(database_url)


def ensure_guards(database_url: str) -> None:
    """(Re)install the triggers that keep the ledger and audit trail append-only.

    Run after every upgrade, so a database that lost them (an old copy, or a doctored backup that was
    restored) gets them back before anyone can use it."""
    from sqlalchemy import create_engine

    from zeroklip.db import guards

    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            guards.install(connection)
    finally:
        engine.dispose()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def head_revision(database_url: str) -> str:
    return ScriptDirectory.from_config(alembic_config(database_url)).get_current_head()


def sqlite_path(settings: Settings) -> Path:
    if not settings.is_sqlite:
        raise RuntimeError("Use pg_dump for PostgreSQL backups (see docs/admin/backup-and-restore.md)")
    return Path(settings.database_url.split("sqlite:///", 1)[1])


def backup(settings: Settings, out: Path) -> Path:
    """Consistent online backup of the SQLite database plus attachments, in one zip.

    The encryption key (data.key) is deliberately NOT included: store it separately.
    """
    out = out if out.suffix == ".zip" else out / f"zeroklip-backup-{datetime.now():%Y%m%d-%H%M%S}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    database = sqlite_path(settings)
    temp = out.with_suffix(".db.tmp")
    source = sqlite3.connect(database)
    target = sqlite3.connect(temp)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(temp, "finance.db")
        attachments = settings.attachments_dir
        if attachments.is_dir():
            for path in sorted(attachments.iterdir()):
                if path.is_file():
                    archive.write(path, f"attachments/{path.name}")
        archive.writestr("README.txt", "ZeroKlip backup.\n"
                         "Restore with: zeroklip restore <this file>\n"
                         "The data key (data.key / ZEROKLIP_DATA_KEY) is NOT in this file; you need it to read "
                         "encrypted fields (ID, tax and bank numbers).\n")
    temp.unlink(missing_ok=True)
    return out


def restore(settings: Settings, archive_path: Path) -> None:
    database = sqlite_path(settings)
    if database.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(database, database.with_suffix(f".before-restore-{stamp}.db"))
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if "finance.db" not in names:
            raise RuntimeError("Not a ZeroKlip backup (finance.db missing)")
        database.parent.mkdir(parents=True, exist_ok=True)
        with archive.open("finance.db") as src, open(database, "wb") as dst:
            shutil.copyfileobj(src, dst)
        for suffix in ("-wal", "-shm"):
            Path(str(database) + suffix).unlink(missing_ok=True)
        settings.attachments_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            if name.startswith("attachments/") and name.count("/") == 1:
                leaf = name.split("/", 1)[1]
                if leaf and all(c.isalnum() or c in "._-" for c in leaf):
                    with archive.open(name) as src, open(settings.attachments_dir / leaf, "wb") as dst:
                        shutil.copyfileobj(src, dst)
