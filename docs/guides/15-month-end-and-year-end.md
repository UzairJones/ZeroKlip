# Month-end and year-end

## Month-end checklist

Do this in the first week of each month for the month just ended.

**Capture**

- [ ] All customer invoices and credit notes for the month are **posted** (the dashboard counts drafts).
- [ ] Recurring invoices have run (**Sales > Recurring invoices > Run now**) and the drafts are posted.
- [ ] All supplier invoices received are captured, with the PDF attached and *valid tax invoice* ticked.
- [ ] Payroll is finalised; net salaries and (by the 7th) the EMP201 are recorded as paid.

**Bank**

- [ ] Import each bank, card and savings statement; match or book every line; nothing is left unmatched.
- [ ] **Reconcile** each bank account to the statement's closing balance (difference R0.00) and export the CSV.

**Adjust**

- [ ] **Depreciation** for the month is posted.
- [ ] Loan interest and fees from the loan statements are recorded.
- [ ] Accruals and prepayments are journalised (and last month's accruals reversed).
- [ ] For foreign customers/suppliers, post the **currency revaluation** at the month-end rate (at
      least at year-end).

**Review**

- [ ] **Aged receivables** and **aged payables** agree with their control accounts. Follow up overdue customers.
- [ ] **Trial balance** balances; 3900 Opening balance suspense is nil.
- [ ] Read the **income statement** against the **budget**; investigate surprises.
- [ ] If it is a VAT month-end: complete the [VAT201 routine](12-vat.md).

**Lock**

- [ ] **Accounting > Periods and year-end**: lock the month so it cannot be changed by accident.

## Year-end checklist

In addition to the month-end checklist for the last month:

**Before closing**

- [ ] Count **stock** and post adjustments; compare the stock valuation with 1200 Inventory.
- [ ] Verify the **fixed asset register** physically; dispose of assets no longer held.
- [ ] Review **debtors** for bad debts: write off irrecoverable ones (VAT claimed in field 17).
- [ ] Obtain **loan statements** at year-end and agree each loan's balance; note the current portion.
- [ ] Agree VAT, PAYE, UIF and SDL balances with SARS statements of account.
- [ ] Post the **currency revaluation** at the year-end rate.
- [ ] Accrue year-end expenses (audit fee, bonuses, leave pay where applicable).
- [ ] Prepare the **income tax estimate**; post current tax and deferred tax with your accountant.

**Close**

- [ ] Export the trial balance, income statement, balance sheet, cash flow, asset register, age
      analyses and audit trail to CSV/PDF and file them with the annual financial statements.
- [ ] **Close the year** under *Periods and year-end*. All its periods are locked and the next year is
      created if it does not exist. No closing journal is needed: profit carries into retained
      earnings automatically.
- [ ] If your auditor proposes adjustments later, an administrator can re-open the year, unlock the
      last period, post the journals, lock and close again. Every step is recorded in the audit trail.

**After year-end (deadlines)**

| What | When (February year-end) |
|---|---|
| EMP501 annual reconciliation and IRP5s | by 31 May |
| COIDA Return of Earnings | by 31 May |
| Annual financial statements approved | within 6 months (Companies Act) |
| 3rd provisional tax payment (optional) | end of September |
| ITR14 | within 12 months of year-end |
| CIPC annual return | within 30 business days after the incorporation anniversary |

The **compliance calendar** (Tax > Compliance calendar) works these dates out from your settings.

**Keep the records**

- [ ] Run `zeroklip backup` and store the backup off-site, with the encryption key kept separately.
      See [backup and restore](../admin/backup-and-restore.md).
