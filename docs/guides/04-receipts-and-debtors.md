# Receipts, allocations, statements and debtors

## Recording money received

**Sales > Receipts and refunds > Receipt from customer** (or **Receive payment** on an invoice):

1. Choose the customer, the bank account and the date the money reached the bank.
2. Enter the amount and the reference exactly as on the bank statement (it helps matching).
3. Allocate it: type the amount against each invoice, double-click an amount to allocate it
   in full, or click **Auto-allocate (oldest first)**.
4. **Save and post**.

Posting does *Dr Bank, Cr Trade receivables*, and each allocation reduces what is outstanding on
that invoice.

An amount you do not allocate stays **unallocated** (on account). Allocate it later from the
receipt (**Allocate the unallocated amount**). It also appears as a credit on the customer's
statement and age analysis.

### Foreign-currency receipts

For a USD customer enter the **amount in dollars** and the **rand amount that went through the
bank** (from the bank statement or the bank's advice). The app posts the exchange difference
automatically when you allocate. The allocation list on the receipt shows it.

### Refunds

If you pay money back to a customer (an overpayment, a credit note refunded), use **Refund to
customer** and allocate it against the credit note or the unallocated receipt.

### A payment bounced or was captured wrongly

Open the receipt and choose **Reverse** with the reason. Allocations are removed and a mirror entry
is posted on today's date. The invoice becomes outstanding again.

## Allocating a credit note to another invoice

Credit notes linked to an invoice are allocated automatically. If a credit note still has an
unallocated amount (it was not linked, or it was bigger than the invoice), open it: an
**Allocate** panel lists the customer's open invoices. Enter the amounts and click **Allocate**.

To undo an allocation, open the receipt or document and click **Remove** next to it. Any exchange
difference it created is reversed.

## Statements

Open the customer (**Sales > Customers**, click the name) and choose **Statement**:

- pick the date range: the statement shows the opening balance, every invoice, credit note,
  payment and reversal in the range with a running balance, and an age analysis of what is
  outstanding at the end date;
- **PDF** for a printable statement with your banking details;
- **Email** to send it;
- **CSV** for a spreadsheet.

Foreign customers' statements are in their currency.

## Debtors age analysis

**Reports > Aged receivables** lists what each customer owes, in rand, split into *Current*,
*31-60*, *61-90*, *91-120* and *120+ days*. Age by invoice date (the default, as Pastel does) or
by due date: set this under Company settings.

The report checks itself: the total must equal the balance of *1100 Trade receivables*. If it
does not, a warning is shown (usually a journal posted to the control account in an old system,
or unposted opening balances).

## Following up

- The dashboard shows overdue invoices and the total overdue.
- Filter **Sales > Tax invoices** with **Unpaid only** for a collection list.
- Email statements monthly to customers with overdue balances.
- Charging interest on overdue accounts is subject to the National Credit Act and your terms of
  trade; record it as a normal invoice to an interest income account if it applies.
