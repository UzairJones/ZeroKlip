# Installation

This page installs the web version. To use ZeroKlip on one Windows computer without Python or commands,
see [the desktop app](desktop.md).

The system has two parts:

- **backend/**: Python 3.11+ (FastAPI, SQLAlchemy, Alembic). It serves the API and the built web app.
- **frontend/**: React + TypeScript (Vite). Built once into `frontend/dist`, which the backend serves.

The database is **SQLite** by default (one file, ideal for one company and a handful of users) or
**PostgreSQL** for larger installations.

## Requirements

- Python **3.11** or newer
- Node.js **20** or newer (only to build the web app)
- About 300 MB of disk space plus your data

## 1. Backend

```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux:    source .venv/bin/activate
pip install -r requirements.txt
pip install -e .          # optional: provides the `zeroklip` command (otherwise use `python -m zeroklip`)
```

## 2. Web app

```bash
cd frontend
npm install
npm run build             # type-checks, then writes frontend/dist
```

## 3. Create the company

```bash
cd backend
python -m zeroklip init --company "Example Trading (Pty) Ltd" \
    --admin-email you@example.co.za --admin-name "Your Name" \
    --vat-number 4xxxxxxxxx --year-end-month 2
```

You are asked for the administrator password (12+ characters). For unattended installs set
`ZEROKLIP_ADMIN_PASSWORD` instead. `init`:

- creates the data folder (`backend/data` unless `ZEROKLIP_DATA_DIR` is set);
- creates the **encryption key** `data.key` (back it up separately: without it, encrypted ID and
  bank numbers cannot be read);
- creates the database schema with Alembic, including the append-only triggers;
- loads the South African chart of accounts, VAT codes, currencies, pay items and asset categories;
- creates the company, the current financial year and the administrator.

Options: `--not-vat-registered`, `--vat-category A..F` (default B).

## 4. Run it

```bash
python -m zeroklip serve                 # http://127.0.0.1:8000
```

`serve` applies any pending database migrations first.

On a workstation without HTTPS, browsers will not send a `Secure` cookie, so for **local testing
only** set:

```bash
# Windows PowerShell:  $env:ZEROKLIP_COOKIE_SECURE="false"
# Linux:               export ZEROKLIP_COOKIE_SECURE=false
```

Never do this on a server: put it behind HTTPS instead ([deployment](deployment-south-africa.md)).

## Other commands

| Command | Purpose |
|---|---|
| `python -m zeroklip migrate` | Upgrade the database schema after installing a new version |
| `python -m zeroklip create-user --email x --name "X" --role bookkeeper` | Add a user from the command line |
| `python -m zeroklip reset-password --email x` | Give a user a temporary password (e.g. a locked-out administrator) |
| `python -m zeroklip backup --out D:\Backups` | Zip backup of the database and attachments |
| `python -m zeroklip restore backup.zip` | Restore a backup |
| `python -m zeroklip verify-audit` | Check the audit trail hash chain (exit code 2 if broken) |
| `python -m zeroklip run-recurring` | Generate due recurring invoices (for cron, if the built-in scheduler is off) |
| `python -m zeroklip demo` | Load demo data, **test installations only** |
| `python -m zeroklip generate-key` | Print a new random key for `ZEROKLIP_DATA_KEY` |

## Development mode

Run the API and the Vite dev server side by side:

```bash
cd backend && ZEROKLIP_COOKIE_SECURE=false python -m zeroklip serve        # port 8000
cd frontend && npm run dev                                             # http://localhost:5173
```

The dev server proxies `/api` to port 8000, so cookies and CSRF work as in production.

## Upgrading

1. Back up (`python -m zeroklip backup`).
2. Replace the code (git pull or copy the new release).
3. `pip install -r requirements.txt` and `npm install && npm run build`.
4. `python -m zeroklip migrate` (or just restart: `serve` migrates).
5. Run the tests if you changed anything: `cd backend && python -m pytest`.
