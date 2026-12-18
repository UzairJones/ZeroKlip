# Fixed assets, depreciation and SARS wear-and-tear

## Buying an asset

1. Capture the supplier's tax invoice under **Purchases > Supplier invoices** with the line on the
   asset's **cost account** (for example *1500 Computer equipment - cost*) and VAT code **PC15**
   (capital goods, VAT201 field 14).
2. Add the asset under **Assets and loans > Fixed assets > Add**: description, category, acquisition
   date, cost excluding VAT, serial number and location. Attach the invoice under **Details**.

Small items: SARS lets you deduct an item costing **less than R7 000** in full in the year you buy
it (Interpretation Note 47). You can still capitalise it in the accounts; the wear-and-tear schedule
writes it off for tax.

## Categories

**Assets and loans > Asset categories** sets per class of asset the cost and accumulated
depreciation accounts, the accounting method and life, and the **SARS write-off period**:

| Category | Accounting life (default) | SARS IN47 period |
|---|---|---|
| Computers - laptops and desktops | 36 months | 3 years |
| Computers - servers and network equipment | 60 months | 5 years |
| Computer software | 24 months | 2 years |
| Office furniture and fittings | 72 months | 6 years |
| Office equipment - electronic | 36 months | 3 years |
| Office equipment - mechanical | 60 months | 5 years |
| Cellular phones | 24 months | 2 years |
| Motor vehicles - passenger | 60 months | 5 years |
| Leasehold improvements | 60 months | s11(g): over the lease period (confirm with your tax practitioner) |

Check the periods against the current issue of SARS Interpretation Note 47 before you rely on them.
The accounting life should reflect how long the company actually uses the asset (IFRS for SMEs
section 17); it may differ from the SARS period.

## Monthly depreciation

**Assets and loans > Depreciation**: choose the month, check the preview and **Post depreciation**.

- **Straight-line**: (cost − residual value) ÷ useful life, per month.
- **Reducing balance**: book value × rate ÷ 12, per month.
- The first month is pro-rated by days from the acquisition (or depreciation start) date.
- Months that were missed are caught up in the next run; a month cannot be posted twice.
- Posting debits *6060 Depreciation* and credits each category's accumulated depreciation account.

## Disposing of an asset

When an asset is sold, scrapped or stolen, choose **Dispose**:

1. Enter the date and the selling price (excluding VAT).
2. Depreciation is brought up to the disposal date; the cost and accumulated depreciation are
   removed; the **book value** goes to *4600 Profit/(loss) on disposal of assets*.
3. Invoice the buyer separately (**Sales > Tax invoices**) with the line on *4600* and VAT code
   **SC15** (VAT201 field 1A). Account 4600 then shows the profit or loss on the sale.

## SARS wear-and-tear schedule

**Depreciation > SARS wear-and-tear schedule** lists, for a year of assessment:

- the tax value at the start of the year;
- the **section 11(e) allowance**: cost ÷ write-off years, **apportioned by the months the asset
  was in use** in the year; small items in full in the year of acquisition;
- the closing tax value, the accounting book value and the **temporary difference** (for
  deferred tax);
- on disposal, the **recoupment** (selling price above tax value, s8(4)(a)) or the **scrapping
  allowance** (below, s11(o)).

These totals feed the [income tax estimate](13-income-tax.md).

## Year-end

- Run depreciation for the last month.
- Check the asset register against the physical assets (and update locations).
- Compare **Reports > Fixed asset register** totals with the cost and accumulated depreciation
  accounts in the trial balance.
