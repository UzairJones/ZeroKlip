# Opening balances (take-on)

When you start using the system part-way through the company's life, the books must begin with
the balances at your **take-on date**, usually the last day of the month before you start (for
example 28 February 2026 if you start on 1 March 2026).

Get these from your previous system or the last audited financial statements:

- a **trial balance** at the take-on date;
- a list of **unpaid customer invoices** (and unallocated customer payments);
- a list of **unpaid supplier invoices**;
- **stock** quantities and costs (if you keep stock);
- the **fixed asset register** (cost and accumulated depreciation per asset);
- **loan statements** (balance owed per loan).

## How the pieces fit

Everything is balanced against **3900 Opening balance suspense**:

1. The trial balance journal posts every balance-sheet account **except** customer and supplier
   control accounts (1100 and 2000). The difference goes to 3900.
2. Each open customer invoice is captured as an opening-balance invoice, which posts
   *Dr Trade receivables, Cr 3900* (no VAT, no income).
3. Each open supplier invoice is captured as an opening-balance supplier invoice
   (*Dr 3900, Cr Trade payables*).

When everything is in, **3900 must be nil**. If it is not, something is missing or was entered twice.

## Step 1: make sure the period exists

The take-on date must be inside a financial year. If you start on 1 March 2026, your take-on date
28 February 2026 is in the previous year: create it under **Accounting > Periods and year-end >
Create next year** (or ask an administrator to create the year containing that date).

## Step 2: the trial balance journal

Go to **Accounting > General journals > Opening balances**.

1. Date: your take-on date.
2. Enter one line per balance-sheet account with its debit or credit balance: bank accounts,
   inventory, fixed asset cost, accumulated depreciation (credit), VAT, PAYE and other payables,
   loans, share capital, retained earnings.
3. Do **not** enter 1100 Trade receivables or 2000 Trade payables (the app will not let you).
4. Do **not** enter income and expense accounts: at the start of a year they are nil, and
   prior years' profit is already in retained earnings.
5. Put the balancing figure on **3900 Opening balance suspense**.
6. Save and post. (Opening-balance journals carry no VAT codes.)

**Retained earnings.** Enter the accumulated profit (credit) or loss (debit) at the take-on date
on 3100 Retained earnings.

## Step 3: customers' open invoices

For each unpaid customer invoice, go to **Sales > Tax invoices > New**:

1. Choose the customer (add customers first under Sales > Customers).
2. Use the **original invoice date** and put the original invoice number in *Reference*.
3. Tick **Opening balance (take-on)**.
4. One line: description "Opening balance - invoice 1234", quantity 1, price = the amount still
   owed (including VAT).
5. Save and post.

The VAT on these invoices was already declared in your previous system, so opening-balance
documents carry no VAT and no income: they only move money between 1100 and 3900.

Customer payments received but not yet allocated: capture an opening-balance **credit note**
the same way.

Foreign-currency customers: capture the invoice in their currency with the exchange rate used in
the previous system, so the rand value agrees with your trial balance.

## Step 4: suppliers' open invoices

Same as above under **Purchases > Supplier invoices > New**, ticking **Opening balance**. Use the
supplier's invoice number as the reference (it must be unique per supplier).

## Step 5: stock

If you sell stock items, leave **1200 Inventory out of the trial balance journal**. Instead, for each
item go to **Items and stock > Adjust** and enter:

- the quantity on hand (positive);
- the unit cost;
- the take-on date;
- **Offset account: 3900 Opening balance suspense**.

Each adjustment posts *Dr Inventory, Cr 3900*, so the inventory value and the item quantities are
created together and agree with each other.

## Step 6: fixed assets

1. The cost and accumulated depreciation totals are in the trial balance journal (1500/1505 etc.).
2. Add each asset under **Assets and loans > Fixed assets** with its original cost and acquisition
   date, and enter **Depreciation before take-on** (accumulated depreciation at the take-on date)
   and **Wear-and-tear claimed before take-on** (the tax allowances already claimed).
3. Depreciation then continues from the take-on date.

## Step 7: loans

The loan balances are in the trial balance journal (for example 2600 Bank loan). For each loan,
create it under **Assets and loans > Loans** and choose that **same ledger account**, or create one
account per loan before the journal so each loan's balance is separately visible.

## Step 8: check

1. **Reports > Trial balance** at the take-on date must match the old trial balance.
2. **Accounting > General ledger**, account 3900, must show a nil balance.
3. **Reports > Aged receivables / payables** must match your old age analyses.
4. **Banking > Reconciliation**: reconcile each bank account at the take-on date so later
   reconciliations start from the right balance.

Then lock the take-on period (**Accounting > Periods and year-end**) so nobody changes it by accident.
