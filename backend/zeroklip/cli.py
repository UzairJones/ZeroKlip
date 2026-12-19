"""Command line: zeroklip init | serve | migrate | create-user | reset-password | backup | restore |
verify-audit | run-recurring | demo | generate-key"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from zeroklip import __version__


def _runtime(create_key: bool = False):
    from zeroklip.config import load_settings
    from zeroklip.main import configure_runtime

    settings = load_settings()
    configure_runtime(settings, create_key=create_key)
    return settings


def _password(prompt: str, env_name: str) -> str:
    value = os.environ.get(env_name)
    if value:
        return value
    if not sys.stdin.isatty():
        raise SystemExit(f"No terminal for a password prompt: set {env_name}")
    first = getpass.getpass(f"{prompt}: ")
    second = getpass.getpass("Repeat it: ")
    if first != second:
        raise SystemExit("The passwords do not match")
    return first


def cmd_init(args) -> int:
    from sqlalchemy import select

    from zeroklip.db import session_scope
    from zeroklip.errors import DomainError
    from zeroklip.models import Company
    from zeroklip.security.passwords import password_problem
    from zeroklip.services import schema, setup

    settings = _runtime(create_key=True)
    schema.upgrade(settings.database_url)
    with session_scope(write=False) as db:
        if db.execute(select(Company.id)).first():
            print("This database already has a company. Nothing to do.")
            return 0
    password = _password("Choose the administrator password (12+ characters)", "ZEROKLIP_ADMIN_PASSWORD")
    problem = password_problem(password, args.admin_email, args.admin_name)
    if problem:
        raise SystemExit(f"Password not accepted: {problem}")
    company = {"legal_name": args.company, "financial_year_end_month": args.year_end_month,
               "vat_registered": not args.not_vat_registered, "vat_number": args.vat_number,
               "vat_category": args.vat_category}
    try:
        with session_scope() as db:
            setup.initialize(db, company=company, admin_email=args.admin_email, admin_name=args.admin_name,
                             admin_password=password)
    except DomainError as exc:
        raise SystemExit(f"Set-up failed: {exc.message}") from None
    print(f"Company '{args.company}' is ready.")
    print(f"Data directory: {settings.data_dir}")
    if not settings.data_key:
        print(f"Encryption key: {settings.key_file}  <-- back this file up separately and keep it secret.")
    print("Start the server with:  python -m zeroklip serve")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from zeroklip.services import schema

    settings = _runtime()
    schema.upgrade(settings.database_url)
    host = args.host or settings.host
    port = args.port or settings.port
    print(f"ZeroKlip {__version__} on http://{host}:{port}")
    if not settings.cookie_secure:
        print("WARNING: ZEROKLIP_COOKIE_SECURE=false - only for local development over http://")
    uvicorn.run("zeroklip.main:create_app", factory=True, host=host, port=port, server_header=False,
                proxy_headers=bool(settings.trusted_proxies),
                forwarded_allow_ips=",".join(settings.trusted_proxies) or None, log_level="info")
    return 0


def cmd_migrate(args) -> int:
    from zeroklip.services import schema

    settings = _runtime()
    schema.upgrade(settings.database_url)
    print("Database is up to date.")
    return 0


def cmd_create_user(args) -> int:
    from zeroklip.db import session_scope
    from zeroklip.errors import DomainError
    from zeroklip.services import setup
    from zeroklip.services.audit import Actor

    _runtime()
    password = _password(f"Temporary password for {args.email}", "ZEROKLIP_USER_PASSWORD")
    try:
        with session_scope() as db:
            setup.create_user(db, Actor.system("cli"), email=args.email, full_name=args.name, role=args.role,
                              password=password, must_change_password=True)
    except DomainError as exc:
        raise SystemExit(exc.message) from None
    print(f"Created {args.email} ({args.role}). They must change the password at first sign-in.")
    return 0


def cmd_reset_password(args) -> int:
    from sqlalchemy import select

    from zeroklip.db import session_scope
    from zeroklip.errors import DomainError
    from zeroklip.models import User
    from zeroklip.services import auth
    from zeroklip.services.audit import Actor

    _runtime()
    password = _password(f"New temporary password for {args.email}", "ZEROKLIP_USER_PASSWORD")
    try:
        with session_scope() as db:
            user = db.execute(select(User).where(User.email == args.email.lower())).scalar_one_or_none()
            if user is None:
                raise SystemExit("No such user")
            auth.admin_reset_password(db, user.id, password, Actor.system("cli"))
    except DomainError as exc:
        raise SystemExit(exc.message) from None
    print("Password reset; the user must choose a new one at sign-in.")
    return 0


def cmd_backup(args) -> int:
    from zeroklip.services import schema

    settings = _runtime()
    path = schema.backup(settings, Path(args.out).resolve())
    print(f"Backup written to {path}")
    print("Remember: the encryption key is not inside the backup. Keep a copy of it somewhere safe.")
    return 0


def cmd_restore(args) -> int:
    from zeroklip.services import schema

    settings = _runtime()
    if not args.yes:
        answer = input(f"Replace the database at {schema.sqlite_path(settings)} with {args.archive}? [y/N] ")
        if answer.strip().lower() != "y":
            print("Cancelled.")
            return 1
    from zeroklip import db as dbm

    dbm.get_engine().dispose()
    schema.restore(settings, Path(args.archive))
    schema.upgrade(settings.database_url)   # also puts back the append-only triggers
    print("Restored. The previous database was kept next to it with a .before-restore suffix.")
    from zeroklip.db import init_engine, session_scope
    from zeroklip.services.audit import verify_chain

    init_engine(settings.database_url)
    with session_scope(write=False) as db:
        result = verify_chain(db)
    if not result["ok"]:
        print(f"WARNING: the restored audit trail is broken at entry {result['broken_at']}: {result['reason']}. "
              "This backup may have been altered; investigate before using it.")
        return 2
    print(f"Audit trail intact: {result['entries']} entries verified.")
    return 0


def cmd_verify_audit(args) -> int:
    from zeroklip.db import session_scope
    from zeroklip.services.audit import verify_chain

    _runtime()
    with session_scope(write=False) as db:
        result = verify_chain(db)
    if result["ok"]:
        print(f"Audit trail intact: {result['entries']} entries verified.")
        return 0
    print(f"AUDIT TRAIL BROKEN at entry {result['broken_at']}: {result['reason']}")
    return 2


def cmd_run_recurring(args) -> int:
    from zeroklip.db import session_scope
    from zeroklip.services import recurring
    from zeroklip.services.audit import Actor

    _runtime()
    with session_scope() as db:
        created = recurring.run_due(db, Actor.system("cli"))
    print(f"Generated {len(created)} invoice(s).")
    return 0


def cmd_demo(args) -> int:
    from sqlalchemy import select

    from zeroklip.db import session_scope
    from zeroklip.errors import DomainError
    from zeroklip.models import User
    from zeroklip.services import demo
    from zeroklip.services.audit import Actor

    _runtime()
    try:
        with session_scope() as db:
            admin = db.execute(select(User).where(User.role == "admin").order_by(User.id)).scalars().first()
            actor = Actor(admin.id, admin.email, admin.role, "cli") if admin else Actor.system("demo")
            result = demo.load(db, actor)
    except DomainError as exc:
        raise SystemExit(exc.message) from None
    print(f"Demo data loaded from {result['start']} ({result['customers']} customers, {result['suppliers']} suppliers).")
    return 0


def cmd_generate_key(args) -> int:
    from zeroklip.security.crypto import generate_key_text

    print(generate_key_text())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zeroklip", description="ZeroKlip")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create the database, the company and the first administrator")
    p.add_argument("--company", required=True, help="legal name, e.g. 'Example Trading (Pty) Ltd'")
    p.add_argument("--admin-email", required=True)
    p.add_argument("--admin-name", required=True)
    p.add_argument("--vat-number")
    p.add_argument("--vat-category", default="B", choices=list("ABCDEF"))
    p.add_argument("--not-vat-registered", action="store_true")
    p.add_argument("--year-end-month", type=int, default=2, help="financial year-end month (2 = February)")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("serve", help="run the web server (applies migrations first)")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.set_defaults(func=cmd_serve)

    sub.add_parser("migrate", help="upgrade the database schema").set_defaults(func=cmd_migrate)

    p = sub.add_parser("create-user", help="add a user (prompts for a temporary password)")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--role", required=True, choices=["admin", "accountant", "bookkeeper", "payroll", "viewer", "auditor"])
    p.set_defaults(func=cmd_create_user)

    p = sub.add_parser("reset-password", help="give a user a temporary password")
    p.add_argument("--email", required=True)
    p.set_defaults(func=cmd_reset_password)

    p = sub.add_parser("backup", help="write a zip backup (SQLite database + attachments)")
    p.add_argument("--out", default="backups", help="folder or .zip path")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("restore", help="restore a zip backup")
    p.add_argument("archive")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.set_defaults(func=cmd_restore)

    sub.add_parser("verify-audit", help="check the audit trail hash chain").set_defaults(func=cmd_verify_audit)
    sub.add_parser("run-recurring", help="generate due recurring invoices").set_defaults(func=cmd_run_recurring)
    sub.add_parser("demo", help="load demo data into an empty company").set_defaults(func=cmd_demo)
    sub.add_parser("generate-key", help="print a new random ZEROKLIP_DATA_KEY").set_defaults(func=cmd_generate_key)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
