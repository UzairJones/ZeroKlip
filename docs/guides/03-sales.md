# Customers, quotes, tax invoices and credit notes

## Customers

**Sales > Customers > Add.** Leave *Code* blank to number customers automatically (C0001...).

- **VAT number**: needed on the tax invoice if the customer is a VAT vendor. The app checks the
  format (10 digits starting with 4).
- **Currency**: choose USD, EUR, GBP... for foreign customers. Their invoices, receipts and
  statements are then in that currency; the ledger is kept in rand.
- **Default VAT code**: `S15` for South African customers; `Z0` for services exported to
  non-residents (see [VAT](12-vat.md)).
- **Payment terms**: days to the due date (default 30).

Customers with invoices or payments cannot be deleted (records must be kept for at least five
years); deactivate them instead. Click a customer to see their open items and statement.

## Quotations

**Sales > Quotations > New.** Quotes are numbered (QUO00001...) but never posted to the ledger.
Mark them *accepted* or *declined*; **Convert to invoice** copies an accepted quote into a draft
tax invoice.

## Tax invoices

**Sales > Tax invoices > New**:

1. Choose the customer and the date. The due date follows the customer's payment terms unless
   you set one.
2. Add lines: choosing an item fills in the description, price, income account and VAT code.
   Prices are excluding VAT unless you tick **Prices include VAT**.
3. **Save draft** keeps it editable and unnumbered. **Save and post** gives it the next number
   (INV00001, INV00002...), posts it to the ledger and locks it.

What posting does:

| Account | Debit | Credit |
|---|---|---|
| 1100 Trade receivables (customer) | total incl. VAT | |
| Income account per line | | amount excl. VAT |
| 2200 VAT output | | VAT |

Stock items also post *Dr Cost of sales, Cr Inventory* at the weighted average cost.

### What makes it a valid tax invoice

Section 20 of the VAT Act sets out what a tax invoice must contain. The PDF the app produces for a
VAT-registered company includes everything required for a **full tax invoice**:

- the words **Tax Invoice**;
- your company's name, address and VAT registration number;
- the customer's name, address and (if registered) VAT number;
- a **serial number** and the date of issue: numbers are gapless and allocated only at posting;
- a description of the goods or services and the quantity;
- the value excluding VAT, the VAT and the total;
- for foreign-currency invoices, the exchange rate and the rand equivalents.

| Value of the supply (incl. VAT) | Document needed |
|---|---|
| R50 or less | No tax invoice needed (a till slip is enough for the buyer) |
| More than R50, up to R5 000 | An abridged tax invoice is enough (recipient details not needed) |
| More than R5 000, and every zero-rated supply | A full tax invoice |

The app always issues full tax invoices, which are valid at every value.

**Posted invoices cannot be changed or deleted.** That is a legal and audit requirement:
correct a mistake with a credit note, then issue a new invoice.

### Emailing and PDFs

**PDF** opens the tax invoice; **Email** sends it from your company mail server (set up under
Company settings). Drafts are marked "DRAFT - NOT A VALID TAX DOCUMENT".

### Attachments

Attach the customer's purchase order or the signed contract to the invoice (PDF, image, CSV,
XLSX, DOCX up to 10 MB). Attachments on posted documents cannot be deleted.

## Credit notes

Use a credit note when you reduce an amount already invoiced: goods returned, a discount agreed
after the invoice, an overcharge, a cancelled service.

From the invoice choose **Credit note**: the lines are copied into a draft credit note linked to
the invoice. Adjust the quantities or prices, enter the **reason** (it is printed, as section 21
of the VAT Act requires) and post. The credit note is allocated to the invoice automatically.

## Bad debt write-off

When a customer cannot pay (liquidation, untraceable, prescribed debt), open the invoice and choose
**Write off**. The outstanding amount moves to *6260 Bad debts* and the VAT in it is claimed back in
**VAT201 field 17**. This applies because companies account for VAT on the invoice basis. If the
customer pays later, record a cashbook receipt to *6260 Bad debts* with VAT code **BDR** (the
VAT is declared again in field 12).

## Recurring invoices

**Sales > Recurring invoices** handles subscriptions such as monthly software licences or retainers:

1. **New recurring invoice**: name, customer, frequency (weekly, monthly, quarterly, annually),
   next invoice date, optional end date, lines.
2. Every hour (and when you click **Run now**) invoices that are due are created as **drafts** for
   review, or posted straight away if *Post automatically* is ticked. Automatic posting is not
   available when segregation of duties is on.

## Foreign-currency customers

For a customer in USD:

1. Record the exchange rate under **Accounting > Currencies and rates** (rand per dollar on the
   invoice date), or type it on the invoice.
2. The invoice is in dollars; the ledger records the rand value at that rate.
3. When the customer pays, the difference between the rand value at the invoice rate and what
   reached the bank is posted automatically as a **realised exchange gain or loss** (4520).

Services supplied to a non-resident customer who is outside South Africa are usually zero-rated
under section 11(2) of the VAT Act (code `Z0`, VAT201 field 2). Check the conditions with your
tax practitioner, and keep the contract that shows the customer is a non-resident.
