"""Stock items: quantity on hand and weighted average cost (perpetual inventory)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from zeroklip.errors import Invalid, NotFound
from zeroklip.models import Item, StockMovement
from zeroklip.money import ZERO, money, quantize
from zeroklip.services import posting
from zeroklip.services.audit import Actor, record
from zeroklip.services.company import get_company, system_account


def stock_out(db: Session, item: Item, quantity: Decimal, on: date, source_type: str, source_id: int | None,
              reference: str | None) -> tuple[Decimal, StockMovement]:
    """Issue stock at the current average cost; returns (value, movement)."""
    if quantity <= 0:
        raise Invalid("Stock quantity must be positive")
    company = get_company(db)
    if not company.allow_negative_stock and quantity > item.quantity_on_hand:
        raise Invalid(f"Only {item.quantity_on_hand.normalize()} of {item.code} in stock "
                      f"({quantity.normalize()} needed). Allow negative stock in Settings, or receive stock first.")
    unit_cost = item.average_cost or ZERO
    value = money(quantity * unit_cost)
    item.quantity_on_hand = item.quantity_on_hand - quantity
    movement = StockMovement(item_id=item.id, movement_date=on, quantity=-quantity, unit_cost=unit_cost,
                             value=-value, balance_quantity=item.quantity_on_hand, source_type=source_type,
                             source_id=source_id, reference=reference)
    db.add(movement)
    db.flush()
    return value, movement


def stock_in(db: Session, item: Item, quantity: Decimal, value: Decimal, on: date, source_type: str,
             source_id: int | None, reference: str | None) -> StockMovement:
    if quantity <= 0:
        raise Invalid("Stock quantity must be positive")
    old_qty = item.quantity_on_hand
    new_qty = old_qty + quantity
    if old_qty <= 0 or new_qty <= 0:
        average = value / quantity
    else:
        average = (old_qty * (item.average_cost or ZERO) + value) / new_qty
    item.average_cost = quantize(average, 4)
    item.quantity_on_hand = new_qty
    movement = StockMovement(item_id=item.id, movement_date=on, quantity=quantity,
                             unit_cost=quantize(value / quantity, 4), value=money(value),
                             balance_quantity=new_qty, source_type=source_type, source_id=source_id,
                             reference=reference)
    db.add(movement)
    db.flush()
    return movement


def adjust(db: Session, actor: Actor, item_id: int, quantity: Decimal, on: date, reason: str,
           unit_cost: Decimal | None = None, account_id: int | None = None) -> StockMovement:
    """Stock count adjustment: + found/received without invoice, - damaged/lost/counted short."""
    item = db.get(Item, item_id)
    if item is None or item.item_type != "STOCK":
        raise NotFound("Stock item not found")
    if quantity == 0:
        raise Invalid("Enter a quantity to add (+) or remove (-)")
    inventory = system_account(db, "INVENTORY").id
    adjustment = account_id or system_account(db, "STOCK_ADJUSTMENT").id
    draft = posting.Draft()
    if quantity > 0:
        cost = unit_cost if unit_cost is not None else item.average_cost
        value = money(quantity * cost)
        movement = stock_in(db, item, quantity, value, on, "adjustment", None, reason[:60])
        draft.debit(inventory, value, description=f"Stock adjustment {item.code}")
        draft.credit(adjustment, value, description=f"Stock adjustment {item.code}: {reason}")
    else:
        value, movement = stock_out(db, item, -quantity, on, "adjustment", None, reason[:60])
        draft.debit(adjustment, value, description=f"Stock adjustment {item.code}: {reason}")
        draft.credit(inventory, value, description=f"Stock adjustment {item.code}")
    if draft.lines:
        txn = posting.post(db, actor, txn_date=on, source_type="stock_adjustment", source_id=movement.id,
                           description=f"Stock adjustment {item.code}: {reason}"[:300], lines=draft.lines,
                           reference=item.code)
        movement.gl_transaction_id = txn.id
    record(db, actor, "adjust", "item", item.id, f"Adjusted stock of {item.code} by {quantity.normalize()}",
           {"reason": reason})
    return movement
