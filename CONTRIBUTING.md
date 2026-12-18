# Contributing

Thanks for helping. Bug reports, fixes, documentation and tax-table updates are all welcome.

## Getting set up

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest

cd ../frontend
npm install
npm run dev                     # Vite dev server, proxies /api to http://127.0.0.1:8000
```

Read [docs/developer/architecture.md](docs/developer/architecture.md) first. A few rules keep
the books trustworthy:

- Only `services/posting.py` writes to the ledger. Posted transactions are never edited or
  deleted; corrections are reversals.
- Money is `Decimal`, stored as scaled integers. Never use floats for amounts.
- Every API route needs a permission check (a test enforces this).
- Schema changes need an Alembic migration (a test checks the migrations match the models).
- New or changed tax figures need their SARS source in the pull request, and the Sources list
  in [docs/compliance/south-africa.md](docs/compliance/south-africa.md) kept up to date. See
  [docs/admin/updating-tax-tables.md](docs/admin/updating-tax-tables.md).

## Pull requests

- Keep each pull request to one change, with tests.
- Run `python -m pytest` in `backend/` and `npm run build` in `frontend/` before opening it.
  Commit the rebuilt `frontend/dist` when the web app changes, so people without Node can run it.
- Never commit a database, `data.key`, `.env` files or real customer data.

## Security problems

Report them privately: see [SECURITY.md](SECURITY.md).
