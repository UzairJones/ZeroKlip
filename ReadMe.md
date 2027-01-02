# ZeroKlip

Free, open-source, self-hosted accounting for South African small businesses: sales, purchases,
banking, stock, fixed assets, loans, payroll, VAT and income tax in one double-entry ledger, run in
your web browser, as a Windows desktop app or as an Android app. Documents are captured and then posted, periods are locked at month-end, and every
module reports through one general ledger, the way desktop accounting packages work.

It follows South African rules out of the box (SARS VAT201, PAYE/UIF/SDL/ETI, the Tax Administration
Act, the Companies Act and POPIA), and you host it yourself, so your books stay on your own server.
Download it, set up your company, and use it for your own business.

**Stack:** Python 3.11 · FastAPI · SQLAlchemy 2 + Alembic · SQL database (SQLite, or PostgreSQL) ·
React 18 + TypeScript + Vite + Tailwind.

## What it does

| Area | Features |
|---|---|
| **General ledger** | South African chart of accounts (IFRS for SMEs), VAT-aware journals, opening balances, 12 periods per year with locking and year-end close, cost centres, budgets, multi-currency with revaluation |
| **Sales (debtors)** | Customers, quotations, VAT Act s20 tax invoices (gapless numbering, PDF, email), s21 credit notes, bad-debt write-offs, recurring invoices, receipts and refunds with allocation, statements, debtors age analysis |
| **Purchases (creditors)** | Suppliers, purchase orders, supplier invoices with valid-tax-invoice control and duplicate checks, credit notes, payments with maker-checker approval, remittance advices, creditors age analysis |
| **Banking** | Bank, card and petty-cash accounts, cashbook, transfers, CSV/OFX/QIF statement import, auto-matching, bank rules, reconciliation |
| **Inventory** | Services and stock items, weighted average cost, cost of sales, stock adjustments, valuation |
| **Fixed assets** | Register, monthly straight-line or reducing-balance depreciation, disposals, SARS section 11(e) wear-and-tear schedule (IN47 periods, R7 000 small items) |
| **Loans and liabilities** | Loans payable and receivable, amortisation schedules, drawdowns, repayments, interest, current portion, connected parties |
| **Payroll** | Employees, SARS-coded pay items, PAYE (2026 and 2027 tables, rebates, medical credits, retirement cap, bonuses), UIF, SDL, ETI, payslips (BCEA s33), payroll journal, EMP201, IRP5/EMP501 data |
| **Tax** | VAT201 return with SARS field mapping, checks and period locking; income tax estimate (27% / SBC) for IRP6 and ITR14; compliance calendar with SA public holidays |
| **Reports** | Trial balance, income statement, balance sheet, cash flow, general ledger, age analyses, sales and purchase analyses, expense trends, budget vs actual, asset register, stock valuation, loans; CSV and print |
| **POPIA** | Field encryption of ID, tax and bank numbers; masking; data subject requests; security compromise register; subject export; retention-aware anonymisation |
| **Security** | Roles, MFA, lockout, CSRF, segregation of duties, append-only ledger enforced by database triggers, hash-chained audit trail, strict CSP |

## Three ways to run it

| | Desktop app | Android app | Web version |
|---|---|---|---|
| **For** | One person on one Windows computer | One person on one phone or tablet | Several people, or access from other devices |
| **Set-up** | Start it and fill in one form: no Python, no commands | The same | Python and a few commands, on a computer or server you run |
| **Your books** | On that computer, in your Windows profile | In the app, on that device | On your server |

All three are the same program with the same books, so you can start with one and take your books to another later.

- **[Download the desktop app](https://github.com/UzairJones/ZeroKlip/releases/latest)**: choose the file ending in `setup.exe`. The
  [desktop app guide](docs/admin/desktop.md) is about installing, backing up and building it.
- **[Download the Android app](https://github.com/UzairJones/ZeroKlip/releases?q=android)**: open this on your phone, and choose the file ending in
  `.apk`. It needs Android 7 or newer and no Google services, so it also runs on Huawei phones. The [Android guide](docs/admin/android.md) has
  each step, and explains how to move your books and back them up.

The rest of this page is about the web version.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer, only to rebuild the web app (a built copy is included in `frontend/dist`)
- Windows, Linux or macOS. SQLite needs nothing extra; PostgreSQL is optional.

## Quick start

```bash
# backend
cd backend
python -m venv .venv
.venv\Scripts\activate                 # Linux: source .venv/bin/activate
pip install -r requirements.txt

# web app (optional: frontend/dist already holds a built copy)
cd ../frontend
npm install
npm run build

# create the company and the administrator, then run
cd ../backend
python -m zeroklip init --company "Your Company (Pty) Ltd" --admin-email you@example.co.za --admin-name "Your Name" --vat-number 4xxxxxxxxx
set ZEROKLIP_COOKIE_SECURE=false            # local http only; PowerShell: $env:ZEROKLIP_COOKIE_SECURE="false"
python -m zeroklip serve              # http://127.0.0.1:8000
```

`init` asks you to choose the administrator's password (or reads it from `ZEROKLIP_ADMIN_PASSWORD`).
Leave out `--vat-number` (and add `--not-vat-registered`) if the business is not registered for VAT.
Run `python -m zeroklip --help` for every command.

To explore with sample data on a **test** installation: `python -m zeroklip demo`. It loads a few
months of books for a fictional company. Do not load it into your real company.

For a server that other people use (HTTPS, backups, a service that starts on boot), follow
[deploying in South Africa](docs/admin/deployment-south-africa.md) and
[security hardening](docs/admin/security-hardening.md).

## Making it yours

- **Company details, logo text and invoice wording** live in the app under *Administration >
  Company settings*: nothing in the code is tied to one business.
- **Colours** are in [frontend/tailwind.config.js](frontend/tailwind.config.js) (the `brand` ramps and
  the role colours). The logo is [frontend/src/assets/logo-light.svg](frontend/src/assets/logo-light.svg) (with
  [logo-dark.svg](frontend/src/assets/logo-dark.svg) for dark backgrounds), the wordmark is in
  [frontend/src/components/Brand.tsx](frontend/src/components/Brand.tsx), and the
  browser icon is [frontend/public/favicon.svg](frontend/public/favicon.svg). Run `npm run build`
  afterwards.
- **Chart of accounts, VAT codes and pay items** are seeded on `init` and can be changed in the app.

## Guides

Everything is documented in [docs/](docs/README.md), and the same guides are in the app under
**Guides** in the left menu:

- **Users**: [getting started](docs/guides/01-getting-started.md), [opening balances](docs/guides/02-opening-balances.md),
  [sales](docs/guides/03-sales.md), [receipts](docs/guides/04-receipts-and-debtors.md), [purchases](docs/guides/05-purchases.md),
  [banking](docs/guides/06-banking.md), [ledger](docs/guides/07-general-ledger.md), [inventory](docs/guides/08-inventory.md),
  [fixed assets](docs/guides/09-fixed-assets.md), [loans](docs/guides/10-loans.md), [payroll](docs/guides/11-payroll.md),
  [VAT](docs/guides/12-vat.md), [income tax](docs/guides/13-income-tax.md), [reports](docs/guides/14-reports.md),
  [month-end and year-end](docs/guides/15-month-end-and-year-end.md), [POPIA](docs/guides/16-privacy-popia.md),
  [users and security](docs/guides/17-users-and-security.md)
- **Compliance**: [South African laws and how the system supports them](docs/compliance/south-africa.md)
- **Administrators**: [installation](docs/admin/installation.md), [desktop app](docs/admin/desktop.md), [Android app](docs/admin/android.md),
  [configuration](docs/admin/configuration.md),
  [deploying in South Africa](docs/admin/deployment-south-africa.md), [backup and restore](docs/admin/backup-and-restore.md),
  [updating tax tables](docs/admin/updating-tax-tables.md), [security hardening](docs/admin/security-hardening.md)
- **Developers**: [architecture](docs/developer/architecture.md), [API and tests](docs/developer/api-and-tests.md)

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

## Disclaimer

This software is provided as is, without warranty of any kind (see [LICENSE](LICENSE)). It is not
tax, accounting or legal advice, and the authors are not responsible for your returns, payroll or
filings.

Tax figures were checked against SARS on 18 December 2026 (2026 and 2027 tax years). Update the
tables after every February Budget ([how](docs/admin/updating-tax-tables.md)), and confirm filings
with a registered tax practitioner. Host the system in South Africa: SARS requires electronic
records to be kept in the Republic unless it authorises otherwise.

## Contributing and security

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Please report
security problems privately as described in [SECURITY.md](SECURITY.md), not in a public issue.

## Licence

Copyright 2026 Uzair Jones. Licensed under the [Apache License 2.0](LICENSE).
