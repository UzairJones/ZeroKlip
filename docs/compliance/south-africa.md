# South African compliance

This document maps the laws that apply to a South African company's finances to what the system does, and to
what remains the company's (or its practitioners') responsibility. It reflects the law and SARS
figures as checked on **18 December 2026**. It is guidance for using the software, not legal or tax
advice: confirm with a registered tax practitioner and your auditor or accounting officer.

## Summary

| Law / authority | Main obligations | What the system does | What you still do |
|---|---|---|---|
| **Value-Added Tax Act 89 of 1991** (SARS) | Charge 15% VAT; issue valid tax invoices and credit notes; claim input VAT only with valid documents; submit the VAT201 per tax period; keep records | VAT codes mapped to VAT201 fields; full tax invoices with all s20(4) particulars and gapless serial numbers; s21 credit notes with reasons; VAT201 calculation with checks; VAT lock after submission; due dates | Register when required (R2.3m from 1 April 2026); submit on eFiling and pay; keep supplier tax invoices; decide zero-rating and apportionment questions |
| **Tax Administration Act 28 of 2011** (SARS) | Keep records for 5 years from the return; in South Africa (if electronic, unless SARS authorises otherwise); produce them on request | Append-only ledger; attachments for source documents; audit trail; retention rules that block deletion; data stored where you deploy it | Host in South Africa (see below); keep backups for the full period; respond to SARS requests |
| **Income Tax Act 58 of 1962** | Company tax (27% / SBC table); provisional tax (IRP6); ITR14; PAYE and employees' tax (Fourth Schedule); wear-and-tear allowances | Tax computation estimate; s11(e) schedule with IN47 periods; PAYE with current tables, rebates, retirement cap, medical credits, annual payments; IRP6 and ITR14 deadlines | File IRP6, ITR14, EMP201, EMP501; confirm SBC status and tax adjustments |
| **Skills Development Levies Act** | 1% SDL if payroll is over R500 000 a year | SDL per payslip when liable; EMP201 totals | Register for SDL; tick *SDL liable* |
| **Unemployment Insurance Act / UI Contributions Act** | 1% + 1% UIF up to R17 712 a month; declarations | UIF per payslip with the ceiling; EMP201 totals | uFiling declarations to the Department of Employment and Labour |
| **Employment Tax Incentive Act** | Optional ETI for qualifying young employees | ETI calculation (2025 bands) reducing EMP201 PAYE | Check eligibility (age, wage, not a connected person...) |
| **Basic Conditions of Employment Act 75 of 1997** | Payslip particulars (s33); keep records 3 years (s31) | PDF payslips with the s33 particulars; employee records kept | Contracts, leave, working hours |
| **Compensation for Occupational Injuries and Diseases Act** | Register; Return of Earnings by 31 May | Deadline in the compliance calendar; payroll totals for the return | Submit on CF Online; pay the assessment |
| **Companies Act 71 of 2008** (CIPC) | Accounting records (s28) kept 7 years (s24); annual financial statements within 6 months (s30); annual return; beneficial ownership; s45 financial assistance | Full double-entry records; IFRS for SMEs statements; locked periods; asset and loan registers; connected-party flag; annual return deadline | Approve the AFS; audit or independent review as required; file the annual return and BO register; board resolutions for s45 loans |
| **Protection of Personal Information Act 4 of 2013** (Information Regulator) | 8 conditions for lawful processing; security safeguards (s19); breach notification (s22); data subject rights (s23-25); Information Officer (s55); cross-border limits (s72) | Encryption of special identifiers; masking; least-privilege roles; MFA; audit logging; subject export; anonymisation after retention; request and breach registers | Register the Information Officer; PAIA manual; operator agreements; staff training; notify the Regulator and people affected |
| **Promotion of Access to Information Act 2 of 2000** | PAIA manual (s51); answer requests within 30 days | Request register with due dates | Publish the PAIA manual |
| **Electronic Communications and Transactions Act 25 of 2002** | Electronic records and signatures are valid if their integrity is assured | Hash-chained audit trail; append-only ledger; SHA-256 of every attachment | Keep the records accessible for the retention period |

## VAT in detail

- **Rate**: 15% (the proposed increases in the 2025 Budget were withdrawn).
- **Registration**: compulsory once taxable supplies exceed **R2.3 million** in any 12 months (from
  1 April 2026; previously R1 million); voluntary from **R120 000** (previously R50 000). Apply
  within 21 business days of exceeding the threshold.
- **Basis**: companies use the invoice basis.
- **Tax invoices** (s20): above R5 000, and for any zero-rated supply, a full tax invoice; R50 to
  R5 000, an abridged tax invoice; R50 or less, none (a till slip suffices). The app always issues
  full tax invoices.
- **Credit and debit notes** (s21): must state "credit note", both parties' details, the amount, the
  VAT, the reason and the original supply.
- **Input tax** (s16(2), s17(2)): only with a valid tax invoice in hand; never on entertainment or
  passenger vehicles (code PNC15).
- **Imported services** (s7(1)(c)): VAT payable by the recipient when used for non-taxable purposes
  (code IMS). Foreign electronic-service suppliers (cloud providers) register and charge SA VAT
  themselves.
- **Exports**: services to non-residents can be zero-rated under s11(2) (code Z0, field 2); goods
  exported under s11(1)(a) (code ZX0, field 2A) with customs proof.
- **VAT201**: due on the last business day of the following month on eFiling (25th for manual
  submissions). See the [VAT guide](../guides/12-vat.md).
- **E-invoicing**: SARS has consulted on modernising VAT with e-invoicing. It was not in force when
  this was written. Watch for SARS announcements; the app's structured invoice data makes a future
  export straightforward.

## PAYE and payroll figures (2027 tax year)

| Item | Value | Source |
|---|---|---|
| Primary / secondary / tertiary rebate | R17 820 / R9 765 / R3 249 | SARS rates of tax for individuals |
| Tax thresholds (<65 / 65-74 / 75+) | R99 000 / R153 250 / R171 300 | SARS |
| Top marginal rate | 45% above R1 878 600 | SARS |
| Medical scheme fees tax credit | R376 / R376 / R254 per month | SARS |
| Retirement fund deduction | 27.5% of remuneration, max R350 000 a year | Income Tax Act s11F |
| UIF | 1% + 1% on up to R17 712 a month | SARS UIF page |
| SDL | 1% if payroll > R500 000 a year | SARS SDL page |
| ETI | Bands from 1 April 2025 (see payroll guide) | SARS ETI page |
| National minimum wage | R30.23 an hour from 2 March 2026 | Budget 2026 FAQ |

## Company income tax (years ending 1 April 2026 - 31 March 2027)

27% for companies; small business corporations: 0% to R99 000, 7% to R365 000, R18 620 + 21% to
R550 000, R57 470 + 27% above. See the [income tax guide](../guides/13-income-tax.md).

## Record keeping and where the data lives

- **Retention**: at least **five years** from the date the relevant return was submitted (Tax
  Administration Act s29), **seven years** for company records (Companies Act s24), and three years
  for employment records (BCEA s31). The app's retention setting defaults to seven years and blocks
  anonymisation before then. Posted transactions can never be deleted.
- **Electronic records kept in South Africa.** The rules on electronic record-keeping under the Tax
  Administration Act (Government Notice 787 of 2012, rule 4.1) require electronic records to be kept
  at a place physically located in South Africa unless a senior SARS official authorises otherwise.
  The system stores everything (database, attachments, backups) wherever you deploy it, so
  **deploy it in South Africa**. AWS af-south-1 (Cape Town), Microsoft Azure South Africa North /
  West, and South African hosting providers all qualify. The
  [deployment guide](../admin/deployment-south-africa.md) covers this.
- **POPIA s72** also restricts sending personal information outside South Africa. Hosting locally
  avoids the question for this system's data. Check where your email provider and backup storage
  keep data.

## The compliance calendar

**Tax > Compliance calendar** lists, from your settings:

| Obligation | Rule used |
|---|---|
| VAT201 return and payment | last business day of the month after each tax period (by category) |
| EMP201 | 7th of the following month, or the last business day before it |
| EMP501 interim / annual | 31 October / 31 May |
| IRP6 provisional tax | end of month 6, year-end, and optional third 6 (or 7 for February) months after |
| ITR14 | 12 months after year-end |
| CIPC annual return | 30 business days after the incorporation anniversary |
| COIDA Return of Earnings | 31 May |

Dates that fall on a weekend or public holiday move to the previous business day. The built-in South
African public holidays include the Sunday-to-Monday rule; add once-off holidays (such as election
days) under Company settings. Completed VAT returns and EMP201 payments are marked *done*.

## Keeping the system compliant every year

After each **February Budget speech**:

1. Add the new tax year's PAYE brackets, rebates, thresholds, medical credits and SBC table to
   `backend/zeroklip/sa/tax_tables.py` ([how](../admin/updating-tax-tables.md)).
2. Check the UIF ceiling, SDL threshold, ETI bands, VAT rate and registration thresholds.
3. Check SARS Interpretation Note 47 for changes to write-off periods.
4. Run the automated tests (`pytest`), which check that every tax table is internally consistent.

## Sources

- SARS, *Rates of tax for individuals*: sars.gov.za/tax-rates/income-tax/rates-of-tax-for-individuals/
- SARS, *Companies, trusts and small business corporations*: sars.gov.za/tax-rates/income-tax/companies-trusts-and-small-business-corporations-sbc/
- SARS, *Medical tax credit rates*: sars.gov.za/tax-rates/medical-tax-credit-rates/
- SARS, *Unemployment Insurance Fund*, *Skills Development Levy*, *Employment Tax Incentive*, *Pay-As-You-Earn* pages
- SARS, *Budget 2026 frequently asked questions*
- SARS, *Guide to completing the Value-Added Tax (VAT201) return* (GEN-ELEC-04-G01)
- SARS, *Tax invoices*; Binding General Ruling (VAT) 27
- Government Notice 787 of 2012 (electronic record keeping), Tax Administration Act s29-s30
- National Treasury, *2026 Budget Review* (VAT registration thresholds)
- Information Regulator (South Africa): inforegulator.org.za (Information Officer registration, s22 notifications)
