# Payroll: PAYE, UIF, SDL, ETI, EMP201 and IRP5

Payroll is monthly. The figures below are for the **2027 tax year (1 March 2026 - 28 February
2027)** and were checked against SARS on 18 December 2026. The app refuses to run payroll for a tax
year whose tables have not been loaded, rather than use old figures. See
[updating the tax tables](../admin/updating-tax-tables.md).

## Who can see what

Payroll data is personal information under POPIA. Only the **Payroll administrator** and
**Administrator** roles can capture payroll. ID numbers, tax numbers and bank account numbers are
**encrypted** in the database and shown masked; **Show ID, tax and bank numbers** reveals them to
those roles and is recorded in the audit trail. Accountants and auditors see payroll totals.
The payroll journal in the general ledger has totals only, never individual salaries.

## Employees

**Payroll > Employees > Add employee**:

- **SA ID number**: checked with the Luhn check digit; the date of birth is taken from it. The age
  at the end of the tax year decides the rebates (65 and older, 75 and older).
- **Tax number**: the employee's SARS income tax reference.
- **Basic salary per month** and **ordinary hours per month** (173.33 for a 40-hour week).
- **Medical aid members**: the number of members on the employee's medical scheme (main member plus
  dependants), for the medical scheme fees tax credit.
- **Recurring monthly pay items**: pension or provident fund contributions, retirement annuity,
  medical aid contribution, travel allowance, employer contributions.
- **Not a UIF contributor**: for employees not covered by UIF (for example someone working fewer
  than 24 hours a month).
- **ETI**: tick only if the employee qualifies for the Employment Tax Incentive (see below).

Do not delete people who leave: enter the **termination date**. Their records must be kept, and
payroll stops including them after that date.

## Pay items and SARS codes

**Payroll > Pay items** lists every earning, fringe benefit, deduction and employer contribution
with its IRP5 source code:

| Item | SARS code | Notes |
|---|---|---|
| Basic salary | 3601 | |
| Overtime | 3607 | |
| Bonus (annual payment) | 3605 | Taxed with the annual-payment method |
| Commission | 3606 | UIF flag off by default: check the current UIF definition |
| Travel allowance | 3701 | 80% taxable (20% if at least 80% business travel is proven) |
| Other taxable allowance | 3713 | |
| Medical aid paid by the employer | 3810 | Taxable fringe benefit; counts for the medical credit |
| Employer retirement contribution | 3817 | Taxable fringe benefit; deductible within the 27.5% cap |
| Pension / provident fund (employee) | 4001 / 4003 | Deductible within the cap |
| Retirement annuity through payroll | 4006 | Deductible within the cap |
| Medical aid (employee) | 4005 | |

The **UIF** and **SDL** flags say which items count for each. They are set to the usual treatment;
check them against current SARS and Department of Employment and Labour guidance, because the UIF
definition of remuneration was amended in 2024.

## Running payroll

1. **Payroll > Payroll runs > New payroll**: month, year and pay date. Payslips are created for
   everyone employed in that month: basic salary (pro-rated by calendar days for people who start or
   leave during the month) plus their recurring items.
2. Click a payslip to add one-off items (bonus, overtime, commission) or change hours, then **Save and
   recalculate**.
3. Check the totals, then **Finalise and post**. This posts the payroll journal and locks the payslips.
4. **Payslip** opens each employee's PDF payslip. It contains the particulars in section 33 of the
   Basic Conditions of Employment Act: employer's name and address, employee's name and occupation,
   the period, earnings, each deduction, net pay, and employer contributions.
5. Pay salaries in your online banking, then **Pay net salaries** to record it (one cashbook payment
   to *2100 Salaries payable*).
6. Submit the EMP201 on eFiling and pay SARS, then **Record EMP201 payment**.

### How PAYE is calculated

The app uses SARS's monthly (annualised) method:

1. **Monthly taxable remuneration** = taxable earnings + taxable fringe benefits + 80% of the travel
   allowance.
2. **Retirement fund contributions** (employee and employer) are deducted up to **27.5%** of
   remuneration, capped at **R350 000 a year** (R29 166.67 a month).
3. The result × 12 is taxed with the tax table, less the **rebates**:

| 2027 tax year | Amount |
|---|---|
| Primary rebate | R17 820 |
| Secondary rebate (65 and older) | R9 765 |
| Tertiary rebate (75 and older) | R3 249 |
| Tax threshold under 65 / 65-74 / 75+ | R99 000 / R153 250 / R171 300 |

| Taxable income (R) | Tax |
|---|---|
| up to 245 100 | 18% |
| 245 101 - 383 100 | 44 118 + 26% above 245 100 |
| 383 101 - 530 200 | 79 998 + 31% above 383 100 |
| 530 201 - 695 800 | 125 599 + 36% above 530 200 |
| 695 801 - 887 000 | 185 215 + 39% above 695 800 |
| 887 001 - 1 878 600 | 259 783 + 41% above 887 000 |
| above 1 878 600 | 666 339 + 45% above 1 878 600 |

4. The annual tax ÷ 12 is the monthly PAYE.
5. **Bonuses** (annual payments) are taxed in the month paid: tax on (annual equivalent + bonus) minus
   tax on the annual equivalent.
6. The **medical scheme fees tax credit** is deducted: R376 a month for the member, R376 for the
   first dependant, R254 for each further dependant (2027).

*Worked example.* Basic salary R62 000, pension R4 650, medical aid R5 700 for two members:
taxable R57 350 a month → R688 200 a year → tax R125 599 + 36% × R158 000 = R182 479, less the
primary rebate R17 820 = R164 659 → R13 721.58 a month, less the R752 medical credit = **R12 969.58**.

### UIF

1% from the employee and 1% from the employer, on remuneration up to **R17 712 a month**
(maximum R177.12 each).

### SDL

The **skills development levy** is 1% of remuneration, paid by the employer, if the total payroll is
expected to exceed **R500 000 a year**. Tick *Liable for SDL* under Company settings when it is.

### Employment Tax Incentive (ETI)

From 1 April 2025, for qualifying employees aged **18 to 29** earning less than **R7 500** a month
(and at least the minimum wage, R30.23 an hour from 2 March 2026):

| Monthly remuneration | First 12 months | Second 12 months |
|---|---|---|
| under R2 500 | 60% of remuneration | 30% of remuneration |
| R2 500 - R5 499.99 | R1 500 | R750 |
| R5 500 - R7 499.99 | R1 500 − 75% × (remuneration − R5 500) | R750 − 37.5% × (remuneration − R5 500) |

For fewer than 160 hours a month, remuneration is grossed up to 160 hours to find the band and the
result is scaled back. The ETI reduces the PAYE paid over on the EMP201 (never below nil; any excess
is shown as carried forward). The ETI scheme ends on 28 February 2029.

**Minimum wage.** The ETI Act (s4) allows no incentive for a month in which the employee earned less
than the minimum wage. ZeroKlip checks the month's pay per hour (pay ÷ hours worked, or the employee's
normal monthly hours) against the national minimum wage in force at the end of the month, and claims
no ETI below it; the payslip's details say why. If a sectoral determination or bargaining council sets
a higher minimum for your industry, that higher figure applies: untick **ETI** for employees paid below
it.

## EMP201

Each payroll run shows its **EMP201**: PAYE, UIF (employee + employer), SDL and ETI, and the total
payable, **due by the 7th of the following month** (earlier if the 7th is a weekend or public
holiday). The compliance calendar lists every EMP201 deadline.

**Record EMP201 payment** posts: *Dr PAYE, UIF and SDL payable, Cr Bank, Cr ETI received (4800)*.

## EMP501 and IRP5 certificates

**Payroll > IRP5 / EMP501 data** totals every employee's payroll per SARS source code for a tax year
(3601, 3605, 3699 gross, 3810, 4001, 4005, 4102 PAYE, 4116 medical credit, 4141 UIF, 4142 SDL, 4149
total). Use it to complete the EMP501 reconciliation and IRP5/IT3(a) certificates on e@syFile or
eFiling:

- **interim** reconciliation (March to August) by **31 October**;
- **annual** reconciliation (March to February) by **31 May**.

Export to CSV for your working papers.

## Other employer obligations

- **UIF declarations** to the Department of Employment and Labour (uFiling) when employees join or leave.
- **COIDA**: register with the Compensation Fund and submit the Return of Earnings by **31 May** each year.
- Keep employee records for at least **three years** after the last entry (BCEA s31), and payroll
  tax records for at least **five years** (Tax Administration Act).
