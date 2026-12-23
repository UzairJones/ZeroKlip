# Configuration

All settings are environment variables starting with `ZEROKLIP_`. Company-level settings (VAT, SARS
references, invoice text, SMTP, security policies) are set in the app under **Company settings**.

| Variable | Default | Meaning |
|---|---|---|
| `ZEROKLIP_DATA_DIR` | `backend/data`; desktop app: `%LOCALAPPDATA%\ZeroKlip` | Folder for the SQLite database, attachments and the key file |
| `ZEROKLIP_DATABASE_URL` | `sqlite:///<data dir>/finance.db` | SQLAlchemy URL. PostgreSQL: `postgresql+psycopg://user:pass@host/zeroklip` (install `psycopg[binary]`) |
| `ZEROKLIP_DATA_KEY` | (none) | Base64 32-byte key for field encryption. If unset, `<data dir>/data.key` is used (created by `init`). Generate with `python -m zeroklip generate-key` |
| `ZEROKLIP_COOKIE_SECURE` | `true` | Session cookie only over HTTPS. Set `false` **only** for local http testing |
| `ZEROKLIP_SESSION_IDLE_MINUTES` | `30` | Sign out after this much inactivity (5-240) |
| `ZEROKLIP_SESSION_MAX_HOURS` | `12` | Absolute session lifetime (1-24) |
| `ZEROKLIP_API_DOCS` | `false` | Serve OpenAPI docs at `/api/docs` (development only) |
| `ZEROKLIP_MAX_UPLOAD_MB` | `10` | Largest attachment or statement file |
| `ZEROKLIP_MAX_REQUEST_MB` | `12` | Largest request body (413 above it) |
| `ZEROKLIP_BCRYPT_ROUNDS` | `12` | Password hashing cost (4-15). Keep 12+ in production |
| `ZEROKLIP_TRUSTED_PROXIES` | (none) | Comma-separated reverse-proxy IPs whose `X-Forwarded-For` is trusted (e.g. `127.0.0.1`) |
| `ZEROKLIP_LOGIN_ATTEMPTS_PER_MINUTE` | `10` | Sign-in attempts allowed per client IP per minute |
| `ZEROKLIP_SCHEDULER` | `true` | Run the hourly background job (recurring invoices, session clean-up) inside the server. Turn off when running several server processes and use cron with `run-recurring` |
| `ZEROKLIP_HOST` / `ZEROKLIP_PORT` | `127.0.0.1` / `8000` | Where `serve` listens |
| `ZEROKLIP_FRONTEND_DIST` | `frontend/dist` | Built web app to serve |
| `ZEROKLIP_ADMIN_PASSWORD` / `ZEROKLIP_USER_PASSWORD` | (none) | Non-interactive passwords for `init`, `create-user`, `reset-password` |

## The encryption key

Special personal information (ID, passport, tax and bank account numbers) and the SMTP password are
encrypted with AES-256-GCM before they are stored. The SMTP password is never shown again, and changing
the mail server, port, security or username clears it unless a new password is entered with the change,
so nobody can send the stored password to another server. Security "None" can't be combined with a
username and password. The key is **not** in the database:

- `ZEROKLIP_DATA_KEY` (preferred on servers, from a secrets manager or a root-only environment file), or
- `<data dir>/data.key` (created by `init`, readable only by the service account).

Back the key up **separately** from the database backups. If it is lost, encrypted fields cannot be
recovered; everything else still works.

## PostgreSQL

```bash
pip install "psycopg[binary]>=3.1"
export ZEROKLIP_DATABASE_URL="postgresql+psycopg://zeroklip:***@db.internal:5432/zeroklip"
python -m zeroklip init ...
```

The append-only triggers are created for PostgreSQL as well (a PL/pgSQL function raises on UPDATE or
DELETE of `gl_transactions`, `gl_lines`, `vat_entries` and `audit_log`). Give the application's
database user ordinary DML rights only (no `TRIGGER` or `ALTER` privilege) so it cannot remove them.
