# Loans and other liabilities

## Loans

**Assets and loans > Loans** keeps a register of:

- **money the company borrowed** (*we borrowed*): bank term loans, vehicle finance, loans from
  directors or shareholders;
- **money the company lent** (*we lent*): loans to directors, employees or other companies.

Each loan has its **own ledger account** (created automatically in 2601-2699 or 1301-1399, or
choose an existing one), so the register always agrees with the balance sheet.

### Setting up a loan

**Add**: name, lender, principal, interest rate (% per year), start date, term in months, the bank
account it runs through. Leave *Instalment* blank to calculate an equal monthly instalment
(annuity). Tick **Connected party** for directors and shareholders: these must be disclosed in the
annual financial statements.

**Open > Amortisation schedule** shows the projected instalments, split into interest and capital,
month by month.

### Recording transactions

**Open > Record a transaction**:

| Type | Use when | Posting (loan we borrowed) |
|---|---|---|
| Drawdown | The bank paid out the loan | Dr Bank, Cr Loan |
| Repayment | You paid an instalment | Dr Loan (capital), Dr Interest paid (interest part), Cr Bank |
| Interest charged | The bank debited interest to the loan account | Dr Interest paid, Cr Loan |
| Fee | The bank debited a fee to the loan | Dr Interest paid, Cr Loan |

Two ways to handle interest (follow your bank statement):

1. **Interest debited to the loan** (most South African bank loans): record *Interest charged*
   monthly from the loan statement, and record repayments with interest = 0.
2. **Interest paid with each instalment**: record repayments with the interest portion filled
   in. **Suggest interest** calculates daily interest on the ledger balance for the period
   (365-day year).

For a loan the company made, the entries are mirrored (interest is income).

When the balance reaches nil after a repayment the loan is marked **settled**.

### Prime-linked loans

When the prime rate changes, edit the loan's interest rate. The schedule is a projection; the
ledger always uses the actual transactions.

### Current and non-current portions

The loans list and **Reports > Loans and borrowings** show how much capital falls due within the
next 12 months. In the annual financial statements present that part as a current liability. The
balance sheet in the app keeps the whole loan under non-current liabilities, so ask your
accountant to reclassify it with a year-end journal.

### Directors' loans: South African points to watch

- A loan **from** a director to the company is common and is often interest-free. Section 7C of
  the Income Tax Act deals with low- or no-interest loans made to trusts and to companies connected
  to those trusts; if a trust is part of the company's ownership, ask your tax practitioner whether
  it applies.
- A loan **to** a director needs a special resolution and solvency/liquidity test under section 45
  of the Companies Act, and may create a fringe benefit (low or no interest) for the director.

## Other liabilities

| Liability | Where it comes from | How it is cleared |
|---|---|---|
| Trade payables (2000) | Supplier invoices | Supplier payments |
| PAYE, UIF, SDL (2110-2130) | Payroll runs | EMP201 payment |
| Net salaries payable (2100) | Payroll runs | Pay net salaries |
| VAT (2200/2210 to 2220) | Invoices, VAT201 submission | Cashbook payment to 2220 |
| Income tax payable (2300) | Year-end tax journal | Provisional tax and ITR14 payments |
| Accrued expenses (2050) | Month-end journals | Reverse next month or match to invoices |
| Credit card (2060) | Card purchases (cashbook payments from the card account) | Transfer from the current account |
| Deferred revenue (2400) | Annual subscriptions invoiced in advance | Monthly journal to income |

The balance sheet groups these under current and non-current liabilities.
