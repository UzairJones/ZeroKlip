# Items and inventory

**Items and stock** holds what you sell and buy.

| Type | Use for | Stock tracked? |
|---|---|---|
| Service | Subscriptions, consulting hours, support contracts | No |
| Non-stock item | Goods you buy for a specific customer and resell at once | No |
| Stock item | Hardware you keep on the shelf (for example security keys) | Yes |

Each item has a default selling price (excluding VAT), purchase price, income and expense accounts
and VAT codes, so invoice lines fill themselves in.

## How stock is valued

Stock items use **weighted average cost**:

- a **supplier invoice** for a stock item debits *1200 Inventory* (not an expense), adds the
  quantity and recalculates the average cost;
- a **sales invoice** removes the quantity and posts *Dr Cost of sales, Cr Inventory* at the
  average cost;
- a **sales credit note** (goods returned) puts the quantity back at the current average cost;
- a **supplier credit note** (goods returned to the supplier) removes the quantity at the credit
  note's value.

You cannot sell more than you have unless you allow negative stock under Company settings.

## Stock counts and adjustments

Count stock at least at year-end. For differences, use **Adjust** on the item:

- a positive quantity adds stock (at the cost you enter, or the average cost);
- a negative quantity writes stock off at the average cost.

The offset account defaults to *5050 Stock adjustments and write-offs*. Use *3900 Opening balance
suspense* only for take-on stock. **History** shows every movement with the running quantity.

## Checking

**Reports > Stock valuation** lists quantity × average cost per item and compares the total with
the *1200 Inventory* ledger balance. They must agree; a difference means a journal was posted
directly to 1200.
