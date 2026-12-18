# Bank accounts, cashbook, statement import and reconciliation

## How money moves through the books

| What happened | Where to capture it |
|---|---|
| A customer paid you | Sales > Receipts (so it settles their invoices) |
| You paid a supplier | Purchases > Supplier payments |
| Bank charges, interest, SARS payments, sundry income, petty cash | Banking > Cashbook |
| Money moved between your own accounts | Banking > Bank accounts > Transfer between accounts |
| Salaries, PAYE/UIF/SDL | Payroll run > Pay net salaries / Record EMP201 payment |
| Loan drawdowns and instalments | Loans > Open > Record a transaction |

## Cashbook

**Banking > Cashbook > New entry**:

- **Type**: *Payment* (money out) or *Receipt* (money in).
- **Lines**: account, description, VAT code, and the amount **including VAT** as it appears on the
  bank statement. The VAT is split out when the entry is posted.
- One entry can have several lines, like a Pastel cashbook batch (for example a card statement with
  fuel, parking and software).

Examples:

| Transaction | Account | VAT code |
|---|---|---|
| Monthly bank fee R385 | 6020 Bank charges | P15 |
| Interest on call account | 4500 Interest received | E |
| VAT payment to SARS | 2220 VAT control (SARS) | none |
| Provisional tax payment | 1450 SARS - provisional tax paid | none |
| Municipal account | 6230 Water and electricity (P15) and 6240 Rates (PZ0) | |
| Dividend paid | 3200 Dividends declared, and 2310 Dividends tax payable for the 20% withheld | none |

Posted entries cannot be changed: **Reverse** them (with a reason) and capture them again.

## Importing bank statements

Most South African online banking sites let you download transactions as **CSV**, **OFX**
(Money/Quicken) or **QIF**. OFX is the most reliable because each transaction has a unique bank ID.

**Banking > Bank statements**:

1. Choose the bank account and click **Import statement**.
2. For CSV, check the detected columns (date, description, amount or debit/credit, balance). Lines
   above the header (account number, statement period) are skipped. Amounts such as `R 1 234,56`,
   `(50.00)` and `50.00 Dr` are understood. Tick **Flip signs** for card exports that show purchases
   as positive numbers.
3. **Import**. Lines already imported are skipped, so overlapping downloads are safe.

### Matching

Each unmatched line shows a **suggestion**:

- **Match**: the books have an entry with the same amount within 10 days (a receipt, payment,
  cashbook entry...). **Auto-match** accepts every line with exactly one candidate.
- **Rule**: a bank rule matches the description.

For each line choose:

- **Match**: pick the ledger entry it corresponds to;
- **Book**: create and post a cashbook entry straight from the line (choose account and VAT code);
- **Ignore**: for lines that need no entry (for example a line you captured in another way).

Customer receipts and supplier payments should be captured under Sales or Purchases first, so
they settle invoices. Then match them here.

### Bank rules

**Banking > Bank rules**: "if the description contains `MONTHLY ACCOUNT FEE`, book it to *6020 Bank
charges* with *P15*". **Apply bank rules** books every unmatched line that a rule covers. Lower
priority numbers are tried first.

## Reconciliation

Reconcile every bank account at least monthly, to the bank statement's closing balance.

**Banking > Reconciliation**:

1. Choose the account; enter the **statement date** and the **closing balance on the statement**.
   For a credit card, enter the amount owed as a negative number.
2. Ledger entries already matched to statement lines are ticked automatically.
3. Tick the other entries that appear on the statement.
4. When **Difference** is R0.00, **Complete**.

What is left unticked is your list of outstanding items (deposits not yet cleared, payments not
yet presented). It carries forward to the next reconciliation. The summary shows:

`ledger balance - outstanding deposits + outstanding payments = statement balance`

Completed reconciliations are locked; only the latest one can be undone, by an accountant.
Export each one to CSV for your month-end file.

If you cannot get to nil:

- capture missing bank charges or interest from the statement (the import makes this easy);
- look for amounts entered twice, or with digits swapped (a difference divisible by 9);
- check the previous reconciliation's balance (the opening balance shown).
