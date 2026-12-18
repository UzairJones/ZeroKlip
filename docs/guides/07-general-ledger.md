# Chart of accounts, journals, budgets, cost centres and currencies

## The chart of accounts

Accounts have a **code**, a **type** (asset, liability, equity, income, expense) and a **category**
that decides where they appear in the financial statements.

| Codes | Group | Examples |
|---|---|---|
| 1000-1099 | Bank and cash | 1000 Business current account, 1050 Petty cash |
| 1100-1499 | Current assets | 1100 Trade receivables (control), 1200 Inventory, 1450 Provisional tax paid |
| 1500-1799 | Non-current assets | 1500 Computer equipment cost, 1505 its accumulated depreciation |
| 2000-2499 | Current liabilities | 2000 Trade payables (control), 2110 PAYE, 2200/2210/2220 VAT |
| 2600-2799 | Non-current liabilities | 2600 Bank loan, 2650 Loan from director |
| 3000-3999 | Equity | 3000 Share capital, 3100 Retained earnings, 3900 Opening balance suspense |
| 4000-4999 | Income | 4000 Software subscriptions, 4010 Professional services, 4520 Exchange differences |
| 5000-5999 | Cost of sales | 5010 Cloud hosting and infrastructure |
| 6000-7999 | Expenses | 6140 Rent, 6160 Salaries, 7000 Interest paid |
| 8000 | Income tax | 8000 Income tax expense |

**System accounts** (marked *system*) are used by the posting rules, for example the customer
and supplier control accounts, the three VAT accounts, the payroll liabilities and retained
earnings. You can rename them but not delete them or change their type.

Accounts with transactions cannot be deleted: deactivate them. You can change an account's category
(for reporting) but not its type once it has been used.

**Not deductible for income tax**: tick this on accounts such as *6280 Fines and penalties* and
*6270 Donations*. The income tax estimate adds them back.

## General journals

**Accounting > General journals** is for entries that are not invoices, payments or banking:
accruals, prepayments, reclassifications, corrections, depreciation adjustments, dividends declared.

- Debits must equal credits. The journal shows the difference while you type.
- Choosing a **VAT code** on a line makes the amount VAT-inclusive; the VAT is split out to the VAT
  account when posted, and appears on the VAT201.
- The **customer and supplier control accounts cannot be used in journals**: change them through
  invoices, credit notes and payments so the age analyses stay right.
- **Bookkeepers** can save journals as drafts; an **accountant** posts them. With segregation of
  duties on, the poster must be a different person from the capturer.
- A posted journal cannot be edited: **Reverse** it and post a corrected one.

Examples:

| Purpose | Debit | Credit |
|---|---|---|
| Accrue December's audit fee | 6000 Accounting and audit fees | 2050 Accrued expenses |
| Annual insurance paid in advance, monthly release | 6080 Insurance | 1160 Prepaid expenses |
| Dividend declared (and 20% dividends tax withheld) | 3200 Dividends declared | 2310 Dividends tax payable, and the shareholders' payable |
| Income tax provision at year-end | 8000 Income tax expense | 2300 Income tax payable |

## The general ledger

**Accounting > General ledger** lists every posted transaction (journal number, date, source,
reference). Click one to see its lines. Filter by account to follow an account's history, or use
**Reports > General ledger detail** for running balances.

Posted transactions are **append-only**: the database itself refuses to change or delete them.
A correction is always a new, reversing transaction, which keeps a complete audit trail.

## Cost centres

**Accounting > Cost centres** creates optional tags such as `SW` Software, `CONS` Consulting,
`OPS` Operations. Choose them on document, cashbook and journal lines, then run the **income
statement for one cost centre** under Reports.

## Budgets

**Accounting > Budgets > New budget** for a financial year. Enter monthly amounts per income and
expense account (**fill** copies the first month across the year), then **Save**. Compare under
**Reports > Budget vs actual** for any range of periods. Favourable variances are positive.

## Currencies and exchange rates

**Accounting > Currencies and rates**: the rand is the base currency. Record rates (rand per unit
of foreign currency) for the dates of your foreign transactions, from your bank or another source
you can show SARS. Documents use the latest rate on or before their date unless you type one.

### Month-end revaluation

At month-end or year-end, **Accounting > Currency revaluation** restates open foreign-currency
invoices and payments at the closing rate (IFRS for SMEs section 30). Enter the closing rates,
**Preview**, then **Post revaluation**. The adjustment goes to *4525 Unrealised exchange
differences* and is reversed automatically the next day, so documents keep their original rates.
