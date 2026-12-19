# VAT and the VAT201 return

The standard VAT rate is **15%** (unchanged by the 2025 and 2026 Budgets). Companies account for VAT
on the **invoice basis**: VAT is declared in the period of the invoice, not when it is paid.

## VAT codes

Every document line, cashbook line and VAT-bearing journal line carries a VAT code, and each code
maps to a VAT201 field:

| Code | Use for | VAT201 |
|---|---|---|
| S15 | Standard-rated sales | 1 (incl. VAT) and 4 (VAT) |
| SC15 | Sale of capital goods (e.g. an old laptop) | 1A and 4A |
| Z0 | Zero-rated supplies, including services exported to non-residents (s11(2)) | 2 |
| ZX0 | Goods exported from South Africa (keep customs proof) | 2A |
| E | Exempt supplies and non-supplies (e.g. interest received) | 3 |
| BDR | A written-off debt that is later recovered | 12 |
| ADJO | Other output tax adjustments (VAT only, e.g. debit notes issued) | 12 |
| CIUO | Change in use: business goods taken for private or exempt use | 10 and 11 |
| IMS | Imported services used for non-taxable purposes (s7(1)(c)) | 12 |
| P15 | Standard-rated purchases (not capital) | 15 |
| PC15 | Capital goods and services bought | 14 |
| PIM / PIMC | VAT paid to SARS Customs on imported goods / capital goods | 15A / 14A |
| PZ0 | Zero-rated purchases (fuel, municipal rates, international flights) | none |
| PE | Purchases with no VAT | none |
| PNC15 | VAT that may not be claimed (s17(2): entertainment, passenger vehicles) | none: VAT is part of the cost |
| ADJI | Other input tax adjustments (VAT only, e.g. debit notes received) | 18 |
| CIUI | Change in use: goods applied to taxable use | 16 |

Never change the rate of a code that has been used; create a new code instead, so earlier returns
stay correct.

## How the return is built

**Tax (SARS) > VAT201 returns** shows the return laid out like the SARS form, for the period that
follows from your VAT category. The page opens on the latest period that has ended and is not yet
submitted.

- Fields **1**, **1A** and **10** hold the consideration **including** VAT; fields **4**, **4A** and
  **11** hold the VAT in it. SARS calculates them as field × 15/115. The app uses the VAT actually
  charged on your invoices (rounded per line) and warns if the two differ by more than R1.
- Fields **2**, **2A** and **3** hold the value of zero-rated, exported and exempt supplies.
- Fields **14** to **18** hold the input VAT you may deduct.
- **Credit notes**: by default the app follows the SARS guide (GEN-ELEC-04-G01). Credit notes you
  **issue** are deducted in **field 18**; credit notes you **receive** are declared in **field 12**.
  If your tax practitioner prefers to net credit notes against the original fields, change *Credit
  notes on the VAT201* under Company settings. Field 20 is the same either way.
- **Bad debts** written off are claimed in **field 17**.
- **Field 20** = total output tax (13) − total input tax (19). A negative amount is a refund.

The page also:

- compares field 20 with the movement on the VAT accounts in the period (they must agree);
- warns about supplier invoices marked as having **no valid tax invoice**, and about supplier invoices
  over R5 000 from suppliers without a VAT number on record;
- lists every VAT entry with the fields it went to (**Detail CSV** for your working papers).

## Monthly or bi-monthly routine

1. Make sure every sales and purchase document for the period is posted, the bank is reconciled, and
   supplier tax invoices are attached.
2. Open the period on **VAT201 returns** and read the warnings.
3. **Prepare** saves a snapshot of the figures.
4. Submit the VAT201 on **SARS eFiling** using these figures, and pay.
5. Back in the app, **Mark as submitted** with the SARS payment reference (PRN). This:
   - locks VAT for the period, so nothing with VAT, and no journal or entry touching a VAT account,
     can be dated on or before the period end;
   - posts a journal moving the period's output and input VAT into **2220 VAT control (SARS)**.
6. Record the payment to SARS as a **cashbook payment** to *2220 VAT control*, or the refund as a
   cashbook receipt.

**Deadlines.** eFiling returns and payments are due on the **last business day of the month after
the period**. Manual (branch) submissions are due by the **25th**. The compliance calendar lists them.

## Corrections

Once a return is submitted:

- a late supplier invoice can be **dated in the current period**: the VAT Act lets you claim input
  tax in a later period, within five years;
- a mistake on an issued invoice is corrected with a **credit note** in the current period;
- if SARS asks for the return itself to be corrected, an administrator can **Re-open** it, with a
  reason that is recorded. This reverses the VAT control transfer and unlocks the period. Correct the
  entries, then submit and mark it again.

## Registration and categories

- Compulsory registration once taxable supplies exceed **R2.3 million** in 12 months (from 1 April
  2026); voluntary from **R120 000**.
- Category C (monthly) is compulsory when taxable supplies exceed R30 million a year.
- Keep VAT records (tax invoices, credit notes, customs documents, VAT201s) for **five years** after
  the return was submitted.
