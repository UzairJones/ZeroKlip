# Suppliers, purchase orders, supplier invoices and payments

## Suppliers

**Purchases > Suppliers > Add.** Useful fields:

- **VAT number**: a supplier invoice over R5 000 with VAT must show the supplier's VAT number.
  The VAT201 page warns you when a supplier with VAT invoices over R5 000 has none on record.
- **Default expense account**: for example *5010 Cloud hosting* for AWS, *6090 Internet and
  telephone* for Vodacom. New supplier invoice lines use it.
- **Bank details**: stored encrypted. Only people allowed to post payments can reveal the full
  number, and each reveal is recorded in the audit trail. Check changes to supplier bank details
  by phone before paying: changed banking details are the most common payment fraud in South Africa.
- **Currency**: USD for suppliers such as AWS, Microsoft or Google Cloud that bill in dollars.

## Purchase orders (optional)

**Purchases > Purchase orders > New** records what you ordered. Orders are numbered (PO00001) and
never posted. When the supplier's tax invoice arrives, open the order and **Convert to supplier
invoice**.

## Supplier invoices

**Purchases > Supplier invoices > New** for every tax invoice you receive:

1. Choose the supplier and enter the **supplier's invoice number** as the reference. The same
   number cannot be captured twice for the same supplier.
2. Enter the invoice date (the date on the supplier's document).
3. One line per expense type: choose the account (for example *6140 Rent*) and the VAT code.
4. Tick **I hold a valid tax invoice** only if you have the supplier's tax invoice. Input VAT
   may be claimed only when you hold a valid tax invoice (VAT Act s16(2)).
5. **Attach the PDF** of the supplier's invoice after saving. SARS can ask for it for five years.
6. **Save and post**.

| Account | Debit | Credit |
|---|---|---|
| Expense/asset account per line | amount excl. VAT | |
| 2210 VAT input | VAT (claimable codes) | |
| 2000 Trade payables (supplier) | | total incl. VAT |

### Choosing the VAT code

| Situation | Code |
|---|---|
| Normal South African purchase with VAT (rent, software, fibre, accounting fees) | **P15** |
| Capital goods with VAT: laptops, servers, furniture, vehicles | **PC15** (VAT201 field 14) |
| VAT on imported goods paid to SARS Customs (on the SAD500/customs release) | **PIM** or **PIMC** (capital) |
| Zero-rated purchases: fuel, municipal property rates, international flights | **PZ0** |
| No VAT: a supplier who is not a VAT vendor, bank interest, life cover | **PE** |
| VAT charged but not claimable (s17(2)): entertainment, passenger vehicles, club fees | **PNC15**: the VAT is added to the expense |

**Foreign cloud services.** Foreign suppliers of electronic services (AWS, Microsoft, Google...)
are registered for South African VAT and charge 15% on their invoices to South African businesses.
Use **P15** and capture the invoice in **USD** with the exchange rate; the VAT is claimed in rand.

## Supplier credit notes

From the supplier invoice choose **Credit note** (or **Purchases > Supplier credit notes > New**),
link it to the invoice, enter the reason and post. It is allocated to the invoice automatically.

## Paying suppliers

**Purchases > Supplier payments > Payment to supplier**:

1. Choose the supplier, the bank account and the payment date.
2. Allocate the payment to the invoices you are paying (or **Auto-allocate**).
3. **Save draft** if someone else must approve it, or **Save and post**.

With **segregation of duties** on (Company settings), the person who captured a payment cannot
post it. A second person reviews the draft (supplier, amount, invoices, banking details) and posts
it. This is the main control against payment fraud.

After posting, **Remittance advice** gives a PDF to send to the supplier showing which invoices
were paid.

Make the actual EFT in your online banking; then match the bank statement line to the payment
(see [Banking](06-banking.md)).

### Paying a foreign supplier

For a USD invoice paid by EFT or by company credit card, enter the payment in dollars and the
**rand amount** that left the bank (or was charged to the card). The difference from the invoice's
rand value is posted as a realised exchange gain or loss.

If you pay AWS with the company credit card, choose the **Company credit card** bank account as the
paying account; pay the card from the current account later with a transfer.

## Supplier statements and creditors age analysis

Open a supplier to see what you owe them (**Open items**) and a **Statement** to reconcile with the
statement they send you. **Reports > Aged payables** lists what is owed to each supplier by age.
Its total must equal *2000 Trade payables*.
