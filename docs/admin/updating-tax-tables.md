# Updating the SARS tax tables each February

The Minister of Finance announces next year's tax tables in the **Budget speech in February**. They
apply from **1 March**. The tables live in one file, `backend/zeroklip/sa/tax_tables.py`, so that
every figure has a source and a test. Payroll refuses to run for a tax year that is not in the file,
rather than silently using last year's figures.

## Steps

1. Open SARS's pages after the Budget:
   - *Rates of tax for individuals*: brackets, rebates and thresholds;
   - *Medical tax credit rates*;
   - *Companies, trusts and small business corporations*: company rate and the SBC table;
   - the UIF, SDL and ETI pages (these change less often).
2. Add an entry to `TAX_YEARS`. Tax years are named by the year they **end** in (the year from
   1 March 2027 to 29 February 2028 is `2028`):

   ```python
   2028: TaxYear(
       year=2028,
       brackets=(
           Bracket(D("0"), D("0"), D("18")),
           Bracket(D("<upper of first bracket>"), D("<tax at that point>"), D("26")),
           # ... one Bracket per row of the SARS table:
           # Bracket(lower bound, base tax, marginal rate)
       ),
       primary_rebate=D("..."),
       secondary_rebate=D("..."),
       tertiary_rebate=D("..."),
       thresholds=(D("..."), D("..."), D("...")),
       medical_credit_main=D("..."),
       medical_credit_additional=D("..."),
       sbc_brackets=(
           Bracket(D("0"), D("0"), D("0")),
           # ...
       ),
   ),
   ```

   Each bracket's `lower` is the amount the SARS table says "above", and `base_tax` is the rand amount
   in "R x + y% of taxable income above z".
3. If they changed, update `UIF_MONTHLY_CEILING`, `SDL_EXEMPTION_THRESHOLD`, `VAT_STANDARD_RATE`, the
   VAT registration thresholds, the ETI bands (and `services/payroll.py` `eti_amount` if the formula
   changes), and `NATIONAL_MINIMUM_WAGE_HOURLY`.
4. Run the tests:

   ```bash
   cd backend && python -m pytest tests/test_sa_rules.py
   ```

   They check that every bracket continues the previous one and that the thresholds follow from the
   rebates. A typing mistake in a table shows up here.
5. Add or update a PAYE example in `tests/test_payroll.py` using a SARS example or a hand calculation.
6. Deploy (restart the service). The guides in `docs/` mention the current figures: update them too.

## VAT rate changes

If the VAT rate changes, **do not edit the existing VAT codes**. Add new codes (for example `S16`) with
the new rate from the effective date, deactivate the old ones after the transition, and let both
appear on the VAT201 for the transition period. Changing a used code's rate is blocked for this reason.
