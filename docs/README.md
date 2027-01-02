# ZeroKlip guides

ZeroKlip is an open-source accounting system: a double-entry general ledger
with customers (debtors), suppliers (creditors), banking, stock, fixed assets, loans, payroll,
VAT and income tax, built for South African companies and close corporations. It works the way
users of desktop accounting packages expect (documents are captured, then posted; periods are locked at month-end),
in a web browser, in a window of its own on Windows, or on an Android phone.

These guides are also inside the app under **Guides** in the left menu.

## Start here

1. [Getting started](guides/01-getting-started.md): first sign-in, company settings, users, VAT and bank accounts.
2. [Opening balances (take-on)](guides/02-opening-balances.md): bring in balances from your previous system or spreadsheets.
3. [Month-end and year-end checklists](guides/15-month-end-and-year-end.md): the routine that keeps the books right.

## User guides

| Area | Guide |
|---|---|
| Selling | [Customers, quotes, tax invoices and credit notes](guides/03-sales.md) |
| Getting paid | [Receipts, allocations, statements and debtors](guides/04-receipts-and-debtors.md) |
| Buying | [Suppliers, purchase orders, supplier invoices and payments](guides/05-purchases.md) |
| Bank | [Bank accounts, cashbook, statement import and reconciliation](guides/06-banking.md) |
| Ledger | [Chart of accounts, journals, budgets, cost centres and currencies](guides/07-general-ledger.md) |
| Stock | [Items and inventory](guides/08-inventory.md) |
| Assets | [Fixed assets, depreciation and SARS wear-and-tear](guides/09-fixed-assets.md) |
| Debt | [Loans and other liabilities](guides/10-loans.md) |
| People | [Payroll: PAYE, UIF, SDL, ETI, EMP201 and IRP5](guides/11-payroll.md) |
| SARS | [VAT and the VAT201 return](guides/12-vat.md) |
| SARS | [Income tax, provisional tax (IRP6) and the ITR14](guides/13-income-tax.md) |
| Results | [Reports and financial statements](guides/14-reports.md) |
| Routine | [Month-end and year-end](guides/15-month-end-and-year-end.md) |
| Privacy | [POPIA tools](guides/16-privacy-popia.md) |
| Access | [Users, roles and security](guides/17-users-and-security.md) |

## South African compliance

- [How the system supports South African law](compliance/south-africa.md): VAT Act, Tax
  Administration Act, Income Tax Act, Companies Act, POPIA, PAIA, BCEA, UIF, SDL and COIDA,
  what the app does for each, and what stays your responsibility.

## Administrators

- [Installation](admin/installation.md)
- [Desktop app for Windows](admin/desktop.md)
- [Android app](admin/android.md)
- [Configuration (environment variables)](admin/configuration.md)
- [Deploying in South Africa](admin/deployment-south-africa.md)
- [Backup and restore](admin/backup-and-restore.md)
- [Updating the SARS tax tables each February](admin/updating-tax-tables.md)
- [Security hardening checklist](admin/security-hardening.md)

## Developers

- [Architecture and posting rules](developer/architecture.md)
- [API and tests](developer/api-and-tests.md)

> **Important.** The app applies the SARS tables and rules in force for the 2026 and 2027 tax
> years (checked 18 December 2026). Tax law changes every year. Confirm figures with SARS or a
> registered tax practitioner before you file, and update the tables after each February Budget.
