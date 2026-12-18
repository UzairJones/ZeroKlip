# API and tests

## API conventions

- Base path `/api/v1`. JSON in and out. Money and quantities are **decimal strings** (`"1150.00"`).
- Authentication: `POST /auth/login` sets the `zeroklip_session` cookie and returns the user with a
  `csrf_token`. Send `X-CSRF-Token: <token>` on every POST, PUT, PATCH and DELETE.
- Errors: `{"detail": "message"}` with 400/401/403/404/409/422/413/429. A 403 for MFA or a pending
  password change has `{"detail": {"code": "...", "message": "..."}}`.
- Lists that can grow return `{"items": [...], "total": n}` and accept `limit` and `offset`; most
  accept `format=csv`.
- Uploads (attachments, bank statements) are the raw request body
  (`Content-Type: application/octet-stream`) with metadata in the query string. There is no
  multipart parser.

To browse the OpenAPI documentation in development, set `ZEROKLIP_API_DOCS=true` and open `/api/docs`.

### Main routes

| Area | Routes |
|---|---|
| Auth | `/auth/login`, `/auth/logout`, `/auth/me`, `/auth/change-password`, `/auth/mfa/{setup,enable,verify,disable}` |
| Admin | `/users`, `/roles`, `/audit`, `/audit/verify` |
| Company | `/company`, `/compliance/calendar`, `/meta` |
| Ledger | `/accounts`, `/tax-codes`, `/cost-centres`, `/currencies`, `/exchange-rates`, `/fiscal-years`, `/periods/*`, `/journals`, `/gl/transactions` |
| Sales | `/customers`, `/sales/documents`, `/sales/payments`, `/sales/allocations`, `/sales/recurring` |
| Purchases | `/suppliers`, `/purchases/documents`, `/purchases/payments`, `/purchases/allocations` |
| Banking | `/banking/accounts`, `/banking/cashbook`, `/banking/transfers`, `/banking/statements/*`, `/banking/rules`, `/banking/reconciliations` |
| Inventory | `/items`, `/items/{id}/adjust`, `/items/{id}/movements` |
| Assets | `/asset-categories`, `/assets`, `/depreciation/*`, `/assets-tax-schedule` |
| Loans | `/loans`, `/loans/{id}/schedule`, `/loans/{id}/transactions` |
| Budgets | `/budgets`, `/budgets/{id}/grid` |
| Payroll | `/payroll/employees`, `/payroll/pay-items`, `/payroll/runs`, `/payroll/payslips/{id}`, `/payroll/irp5`, `/payroll/tax-years` |
| Tax | `/vat/periods`, `/vat/compute`, `/vat/returns`, `/income-tax/*`, `/fx/revaluation` |
| Reports | `/reports`, `/reports/{key}` |
| Privacy | `/privacy/requests`, `/privacy/incidents`, `/privacy/retention`, `/privacy/subjects/{type}/{id}/{export,anonymise}` |
| Files | `/attachments` |
| Dashboard | `/dashboard` |

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

Each test gets a fresh SQLite database with its own encryption key. The suite covers:

- **South African rules**: bracket continuity and thresholds for every tax year, PAYE examples,
  company and SBC tax, ID/VAT/CIPC number validation, public holidays (Easter, Sunday rule), VAT
  periods for categories A-F, eFiling due dates, the compliance calendar.
- **Ledger**: scaled-decimal behaviour (including the `SUM(a) - SUM(b)` trap), balanced postings,
  locked periods, control accounts, append-only triggers, reversals, gapless numbering, segregation
  of duties, audit-chain tamper detection, migrations matching the models.
- **Sales and purchases**: invoice and credit note postings, tax-inclusive pricing, receipts and
  allocations, realised and unrealised exchange differences, duplicate supplier invoices,
  non-claimable VAT, bad-debt write-off (field 17), weighted average stock, quote conversion,
  VAT201 in both credit-note modes, VAT submission locking and transfer.
- **Banking, assets, loans**: CSV/OFX/QIF parsing and de-duplication, matching, rules,
  reconciliation, depreciation pro-rating, disposals, wear-and-tear apportionment, loan schedules.
- **Payroll**: PAYE with medical credits, bonus method, retirement cap, ETI bands, the payroll journal,
  EMP201, IRP5 codes, pro-rating, duplicate salary payments.
- **API security**: every route has a permission; roles; CSRF; lockout; rate limiting; MFA with
  replay protection; session revocation; security headers; body limits; path traversal.
- **End to end**: the demo data reconciles across trial balance, balance sheet, cash flow, age
  analyses, stock and VAT; backup and restore round-trip.

The web app is type-checked by `npm run build` (`tsc --noEmit`).

## Adding a report

1. Write a function in `services/reports.py` that returns `report(title, columns, rows, subtitle, **meta)`.
2. Add it to `CATALOGUE` and to the `if/elif` in `api/routes/reports.py`.
3. The web app shows it automatically (parameters come from the catalogue entry).
4. Add a test that checks it against the ledger.
