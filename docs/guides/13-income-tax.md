# Income tax, provisional tax (IRP6) and the ITR14

A South African company (Pty) Ltd pays income tax on its taxable income for each **year of assessment**
(its financial year). The rate is **27%** for years of assessment ending between 1 April 2026 and
31 March 2027. A company that qualifies as a **small business corporation** (section 12E: natural
person shareholders only, gross income up to R20 million, and other conditions) pays on a sliding
scale instead:

| Taxable income (R), years ending 1 Apr 2026 - 31 Mar 2027 | Tax |
|---|---|
| up to 99 000 | 0% |
| 99 001 - 365 000 | 7% of the amount above 99 000 |
| 365 001 - 550 000 | 18 620 + 21% of the amount above 365 000 |
| above 550 000 | 57 470 + 27% of the amount above 550 000 |

Tick *Qualifies as a small business corporation* under Company settings only after your tax
practitioner has confirmed it.

## The income tax estimate

**Tax (SARS) > Income tax estimate** builds the tax computation for a financial year:

| Line | Source |
|---|---|
| Profit before tax | Income statement |
| + accounting depreciation | Depreciation accounts |
| + non-deductible expenses | Accounts ticked *Not deductible for income tax* (fines, donations...) |
| − accounting profit / + loss on asset disposals | Account 4600 |
| − wear-and-tear allowances (s11(e)) | [Fixed assets](09-fixed-assets.md) tax schedule |
| + recoupments, − scrapping allowances | Tax schedule (disposals) |
| ± tax adjustments | Entered on the page (see below) |
| − assessed loss brought forward | Company settings |
| = taxable income × rate | Normal tax |
| − provisional tax paid | Debits to 1450 within the year and the following seven months |
| = estimated balance payable / refundable | |

**Tax adjustments** are for items the accounts cannot show by themselves, for example:

- the part of section 18A donations above the 10% limit;
- legal fees of a capital nature;
- prepaid expenses limited by section 23H;
- a section 11(j) doubtful debt allowance;
- exempt dividends received.

Enter them with **+** to add back and **−** to deduct.

The estimate is a working paper, not a filed return. Review it with your tax practitioner.

## Provisional tax (IRP6)

Companies are provisional taxpayers. For a **February year-end**:

| Payment | Due | Amount |
|---|---|---|
| 1st | end of August | at least half of the estimated tax for the year |
| 2nd | end of February (year-end) | the estimated tax for the year less the 1st payment |
| 3rd (optional top-up) | end of September (7 months after year-end) | to avoid interest on the balance |

Each date moves to the previous business day if it falls on a weekend or public holiday. The
compliance calendar lists them. Underestimating the second payment can attract penalties under
paragraph 20 of the Fourth Schedule; base it on a careful estimate.

Record each provisional payment as a **cashbook payment** to *1450 SARS - provisional tax paid*.

## Year-end tax entries

After the year-end, with your accountant:

1. **Current tax**: *Dr 8000 Income tax expense, Cr 2300 Income tax payable* for the year's tax.
2. Clear the provisional payments: *Dr 2300, Cr 1450*.
3. **Deferred tax** (IFRS for SMEs section 29): use the temporary differences in the wear-and-tear
   schedule (book value vs tax value of assets) and other differences; post to 1700/2700 and 8000.

## The ITR14

Submit the **ITR14** with the annual financial statements within **12 months after the financial
year-end** on eFiling. Use the income statement, balance sheet, the tax computation from the estimate,
and the asset schedule. Keep the working papers for at least five years after submission.

## Dividends tax

When the company declares a dividend, withhold **dividends tax (20%)** unless the shareholder is
exempt (for example a South African company). Pay it to SARS by the end of the month after the
dividend is paid, with a DTR01 return. In the books: *Dr 3200 Dividends declared, Cr 2310 Dividends
tax payable* (the withheld part) and *Cr* the shareholder (the net amount).
