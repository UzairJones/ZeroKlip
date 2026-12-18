# Getting started

This guide takes you from a freshly installed system to one that is ready to capture
transactions. Allow about an hour. (Installing the software itself is in
[admin/installation.md](../admin/installation.md).)

## 1. Sign in

Open the address your administrator gave you (for example `https://finance.example.co.za`)
and sign in with your email address and password.

- After **five wrong passwords** the account is locked for 15 minutes.
- A user created by an administrator signs in with a **temporary password** and must choose a
  new one immediately.
- Passwords need at least 12 characters with a mix of upper case, lower case, digits and symbols
  (or 20+ characters).
- If the company requires two-step verification (MFA), you will be asked to set it up with an
  authenticator app on your phone before you can continue.

### Finding your way around

- **Left menu.** Each area (Sales, Purchases, Banking, Accounting, Payroll and so on) folds
  open when you click it, and only one is open at a time so the menu stays short. The area of
  the page you are on opens by itself and its icon turns amber.
- **Find a page.** Type in the box at the top of the menu, or press **Ctrl+K** (or **/**)
  anywhere, then press **Enter** to open the first match. It understands everyday words too:
  `debtors`, `bills`, `paye`, `recon` or `trial balance` all find the right page.
- **New.** The **New** button at the top right starts a tax invoice, quotation, receipt,
  supplier invoice or supplier payment from any page. The dashboard has the same shortcuts.
- **Light or dark.** The sun/moon button at the top right switches between the light theme,
  the dark theme, or *Match my device* (follows Windows, macOS or your phone's setting). The
  choice is remembered on that browser. Printouts and PDFs are always on white paper.
- **Your account.** Click your name at the top right for **My account and MFA**, the guides,
  and **Sign out**.
- The line at the top of each page (for example *Sales > Tax invoices*) shows where you are;
  click the house icon to return to the dashboard.

## 2. Company settings

Go to **Administration > Company settings** and complete every section. These details are
printed on tax invoices, statements and payslips, and they drive the VAT periods and SARS deadlines.

| Section | What to enter | Why it matters |
|---|---|---|
| Company details | Registered name exactly as at CIPC, trading name, CIPC registration number (format `2021/123456/07`), incorporation date, physical address, contact details, financial year-end month | A tax invoice must show the supplier's name and address. The incorporation date sets the CIPC annual return deadline. |
| SARS registrations | Income tax reference, VAT number (10 digits starting with 4), VAT category, PAYE/SDL/UIF references, whether you are liable for SDL, small business corporation status | The VAT number goes on every tax invoice; the category decides your VAT201 periods. |
| POPIA Information Officer | Name and contact details of the Information Officer (by default the head of the company) and any deputies | Required by POPIA; shown to data subjects who ask for their information. |
| Invoices and statements | Bank account to print on invoices, payment terms text, footer | Customers need your banking details and terms. |
| Controls and security | Segregation of duties, required MFA, retention period | See [Users, roles and security](17-users-and-security.md). |
| Outgoing email | Your mail server (SMTP) | Needed to email invoices, statements and payslips from the app. |

**VAT category.** SARS tells you your category when you register:

| Category | Tax period |
|---|---|
| A | Two months, ending January, March, May, July, September, November |
| B | Two months, ending February, April, June, August, October, December |
| C | Monthly (compulsory when taxable supplies exceed R30 million a year) |
| D | Six months, ending February and August (farmers) |
| E | Twelve months, ending on the year-end |
| F | Four months, ending February, June and October |

**Must you register for VAT?** From 1 April 2026 registration is compulsory once taxable
supplies exceed **R2.3 million** in any 12 months (it was R1 million), and voluntary registration
is possible from **R120 000**. If the company is not registered, untick *Registered for VAT*:
the app then refuses to charge VAT on sales.

**Financial year-end.** The default is the end of February, the same as the SARS tax year.
You can change it only before anything has been posted.

## 3. Users

Go to **Administration > Users and roles** and add each person with the role they need:

| Role | Typical person |
|---|---|
| Administrator | The director or owner (keep at least one) |
| Accountant | Your accountant or financial manager |
| Bookkeeper | The person who captures invoices, payments and banking |
| Payroll administrator | Whoever runs payroll (sees ID and bank numbers) |
| Management (read-only) | Directors who want reports |
| Auditor (read-only) | External auditor or tax practitioner |

Give the temporary password to the person securely (not in the same email as the address).

## 4. Financial year and periods

The first financial year is created when the system is set up. Check it under
**Accounting > Periods and year-end**. Each year has 12 monthly periods. You will lock each
period after its month-end (see the [month-end checklist](15-month-end-and-year-end.md)).

## 5. Bank accounts

Four accounts are created for you: *Business current account*, *Call/savings account*,
*Petty cash* and *Company credit card*. Under **Banking > Bank accounts**:

1. Rename them to match reality (for example *FNB Business Cheque 6201...*).
2. Choose the bank; the universal branch code is filled in for the main South African banks.
3. Enter the account number (stored encrypted and shown masked).
4. Add more accounts with **Add**: each gets its own ledger account automatically.
5. Choose the bank account to print on invoices under Company settings.

## 6. Chart of accounts

Look through **Accounting > Chart of accounts**. It is designed for a South African software and
cloud services company reporting under IFRS for SMEs. Add accounts you need (for example
*6035 Penetration testing tools*) and deactivate ones you will never use. Accounts marked
*system* (customer and supplier control, VAT, PAYE, retained earnings...) are used by the
posting rules: you can rename them but not delete them.

See [the general ledger guide](07-general-ledger.md) for the numbering scheme.

## 7. Items

Under **Items and stock**, add what you sell so invoices fill themselves in. For
example:

- `SUB` Software subscription (monthly), service, R4 500, income account 4000, VAT code S15
- `CONSULT` Consulting, per hour, R1 350, income account 4010, VAT code S15

## 8. Opening balances

If the company has traded before, bring in the balances on your start date. Follow
[Opening balances](02-opening-balances.md) step by step.

## 9. Try it with demo data (optional)

On a test installation an administrator can run `zeroklip demo` to load four months of example
transactions (invoices, a USD customer, AWS bills in dollars, payroll, a bank loan, a laptop asset,
a bank statement). Never load the demo into the real company.

## Where to go next

- Capture your first invoice: [Sales](03-sales.md)
- Record money received: [Receipts and debtors](04-receipts-and-debtors.md)
- Import your bank statement: [Banking](06-banking.md)
