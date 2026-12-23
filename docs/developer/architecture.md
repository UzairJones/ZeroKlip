# Architecture and posting rules

## Layout

```
backend/
  zeroklip/
    config.py            ZEROKLIP_* settings
    main.py              FastAPI app factory, error handlers, middleware
    cli.py               zeroklip command
    desktop.py           the same app in a native window (first-run set-up in desktop.html)
    db/                  engine/sessions, column types, append-only triggers
    models/              SQLAlchemy models (54 tables)
    services/            business logic: posting, documents, payments, banking, payroll, VAT, reports...
    api/routes/          HTTP routes (thin: validate, check permission, call a service, commit)
    security/            passwords, TOTP, roles, field encryption, rate limiting
    sa/                  South African rules: tax tables, VAT201, validators, holidays, calendar
    seed/                chart of accounts, VAT codes, pay items, asset categories
  migrations/            Alembic
  tests/                 pytest (unit, integration and API security)
frontend/
  src/lib                API client (CSRF), auth context, formatting, cached lookups
  src/components         UI kit, data table, generic resource page, pickers
  src/pages              one file per module
desktop/                 packages desktop.py as a Windows program (PyInstaller, Inno Setup)
docs/                    these guides (also bundled into the app)
```

## Principles

1. **One posting engine.** Only `services/posting.py` writes to the general ledger. Every module
   builds debit/credit lines and calls `post()`, which checks that:
   - the date is in an open period of an open year;
   - debits equal credits to the cent;
   - accounts exist and are active;
   - control-account lines name their customer or supplier;
   - VAT entries are not dated inside a submitted VAT period.
2. **Append-only ledger.** `gl_transactions`, `gl_lines`, `vat_entries` and `audit_log` have
   database triggers (SQLite and PostgreSQL) that refuse UPDATE and DELETE. Corrections are
   reversals (`posting.reverse`). Documents are drafts until posted, then immutable.
3. **Exact money.** Amounts are stored as scaled integers (`db/types.py`: `ScaledDecimal`, cents for
   money, 4 decimals for quantities and prices, 6 for rates) and are `Decimal` in Python. SQLite has
   no decimal type, and summing floats drifts. **Caveat:** SQL arithmetic between two scaled
   columns (`SUM(a) - SUM(b)`) loses the type and returns raw integers. Sum separately, or wrap the
   expression in `type_coerce(expr, Money())`. A test covers this.
4. **Gapless numbering.** `numbering.next_number` uses one `UPDATE ... RETURNING` inside the posting
   transaction, so a failed posting rolls the number back.
5. **Serialised writes.** On SQLite, write requests start with `BEGIN IMMEDIATE` (see `db/__init__.py`),
   so a request never acts on a stale snapshot. On PostgreSQL, the audit head row is locked with
   `SELECT ... FOR UPDATE`.
6. **Derived retained earnings.** No closing journals: reports add prior years' profit to retained
   earnings, and closing a year only locks it.
7. **Audit everything, but not personal values.** `services/audit.record` appends a hash-chained
   entry (`prev_hash + canonical JSON`) for every change; details list field names, not values.

## Posting rules

| Source | Debit | Credit |
|---|---|---|
| Tax invoice | 1100 Receivables (total, per customer) | Income (excl.), 2200 VAT output |
| Credit note / bad-debt write-off | Income or 6260 Bad debts, 2200 VAT output | 1100 Receivables |
| Supplier invoice | Expense / asset / 1200 Inventory (excl.), 2210 VAT input | 2000 Payables (per supplier) |
| Supplier credit note | 2000 Payables | Expense, 2210 VAT input |
| Receipt / supplier refund | Bank | 1100 / 2000 |
| Supplier payment / customer refund | 2000 / 1100 | Bank |
| Allocation in foreign currency | 1100 or 2000 / 4520 | 4520 / 1100 or 2000 (realised difference) |
| Cashbook | Bank or account lines (VAT split out) | the other side |
| Stock sale | 5000 Cost of sales | 1200 Inventory (average cost) |
| Depreciation | 6060 Depreciation | Accumulated depreciation per category |
| Asset disposal | Accumulated depreciation, 4600 (book value) | Asset cost |
| Payroll | Salary and employer expense accounts | PAYE, UIF, SDL, fund and medical payables, 2100 Net pay |
| EMP201 payment | PAYE, UIF, SDL payables | Bank, 4800 ETI |
| VAT201 submission | 2200 VAT output | 2210 VAT input, 2220 VAT control (net) |
| Revaluation (and next-day reversal) | 1100 / 4525 | 4525 / 2000 |

## VAT entries

Each posting that involves VAT also writes `vat_entries` rows: tax code, kind (`sale`,
`sale_credit`, `purchase`, `purchase_credit`, `bad_debt`, `receipt`, `payment`, `journal`), base
and tax amounts. `services/vat.py` `map_entry` turns each into VAT201 field amounts (see the VAT
guide), and `compute` checks the result against the movement on the VAT accounts.

## Allocations and foreign currency

Open-item accounting: an `allocations` row links a *source* (receipt, credit note, write-off,
supplier payment, supplier credit note) to a *target* (invoice, refund). Each side carries its rand
value at its own rate. For the last part of a document, the remaining rand balance is used, so
nothing is left in cents. The difference between the two rand values is the realised exchange
difference, posted at allocation time.

## Security model

See the [security hardening checklist](../admin/security-hardening.md). In code:

- `api/deps.py` `require(permission)`: session cookie → user, CSRF check on unsafe methods, MFA and
  forced-password-change gates, and the role permission. Every route declares one; tests enumerate
  the routes (including FastAPI's nested `_IncludedRouter` objects) to enforce it.
- `security/crypto.py`: AES-256-GCM `EncryptedText` column type with key ids, for key rotation.
- `web.py`: the SPA is served from a precomputed file map; request paths are never joined onto disk paths.

## Frontend

React 18, TypeScript, Vite, Tailwind, TanStack Query and Recharts. `lib/api.ts` sends the CSRF token
and reacts to 401 and MFA/password states. `components/ResourcePage.tsx` provides list, form, add,
edit and delete pages for simple master data; documents, payments, banking, payroll and VAT have
their own pages. The guides are bundled with `import.meta.glob` from `docs/`.
