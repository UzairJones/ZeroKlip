"""Items (products and services) and stock."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from zeroklip.api.common import Code, LongText, Model, Name, PriceIn, QuantityIn
from zeroklip.api.deps import Ctx, require
from zeroklip.errors import Conflict, Invalid, NotFound
from zeroklip.models import DocumentLine, Item, StockMovement
from zeroklip.models.items import ITEM_TYPES
from zeroklip.services import inventory
from zeroklip.services.audit import record

router = APIRouter(tags=["items"])


class ItemIn(BaseModel):
    code: Code
    name: Name
    description: LongText | None = None
    item_type: str = Field(default="SERVICE")
    unit: str = Field(default="each", max_length=20)
    sales_price: PriceIn = Decimal(0)
    purchase_price: PriceIn = Decimal(0)
    income_account_id: int | None = None
    expense_account_id: int | None = None
    sales_tax_code_id: int | None = None
    purchase_tax_code_id: int | None = None
    reorder_level: QuantityIn | None = None
    is_active: bool = True


class ItemOut(Model):
    id: int
    code: str
    name: str
    description: str | None
    item_type: str
    unit: str
    sales_price: Decimal
    purchase_price: Decimal
    income_account_id: int | None
    expense_account_id: int | None
    sales_tax_code_id: int | None
    purchase_tax_code_id: int | None
    quantity_on_hand: Decimal
    average_cost: Decimal
    reorder_level: Decimal | None
    is_active: bool


class AdjustIn(BaseModel):
    quantity: QuantityIn
    adjustment_date: date
    reason: str = Field(min_length=5, max_length=200)
    unit_cost: PriceIn | None = None
    account_id: int | None = None


class MovementOut(Model):
    id: int
    movement_date: date
    quantity: Decimal
    unit_cost: Decimal
    value: Decimal
    balance_quantity: Decimal
    source_type: str
    reference: str | None
    created_at: datetime


@router.get("/items", response_model=list[ItemOut])
def list_items(ctx: Ctx = Depends(require("inventory:read")), q: str | None = Query(default=None, max_length=100),
               include_inactive: bool = False):
    query = select(Item).order_by(Item.code)
    if not include_inactive:
        query = query.where(Item.is_active.is_(True))
    if q:
        query = query.where(or_(Item.code.ilike(f"%{q}%"), Item.name.ilike(f"%{q}%")))
    return ctx.db.execute(query).scalars().all()


@router.post("/items", response_model=ItemOut, status_code=201)
def create_item(body: ItemIn, ctx: Ctx = Depends(require("inventory:write"))):
    if body.item_type not in ITEM_TYPES:
        raise Invalid(f"Item type must be one of {', '.join(ITEM_TYPES)}")
    if ctx.db.execute(select(Item.id).where(Item.code == body.code)).first():
        raise Conflict("That item code already exists")
    item = Item(**body.model_dump())
    ctx.db.add(item)
    ctx.db.flush()
    record(ctx.db, ctx.actor, "create", "item", item.id, f"Created item {item.code}")
    ctx.db.commit()
    return item


@router.put("/items/{item_id}", response_model=ItemOut)
def update_item(item_id: int, body: ItemIn, ctx: Ctx = Depends(require("inventory:write"))):
    item = ctx.db.get(Item, item_id)
    if item is None:
        raise NotFound("Item not found")
    if body.item_type != item.item_type and (item.quantity_on_hand or ctx.db.execute(
            select(StockMovement.id).where(StockMovement.item_id == item.id).limit(1)).first()):
        raise Conflict("The item type cannot change once stock has moved")
    if body.code != item.code and ctx.db.execute(select(Item.id).where(Item.code == body.code)).first():
        raise Conflict("That item code already exists")
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    record(ctx.db, ctx.actor, "update", "item", item.id, f"Updated item {item.code}")
    ctx.db.commit()
    return item


@router.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int, ctx: Ctx = Depends(require("inventory:write"))):
    item = ctx.db.get(Item, item_id)
    if item is None:
        raise NotFound("Item not found")
    if ctx.db.execute(select(DocumentLine.id).where(DocumentLine.item_id == item.id).limit(1)).first():
        raise Conflict("This item is used on documents; deactivate it instead")
    record(ctx.db, ctx.actor, "delete", "item", item.id, f"Deleted item {item.code}")
    ctx.db.delete(item)
    ctx.db.commit()


@router.post("/items/{item_id}/adjust", response_model=MovementOut)
def adjust(item_id: int, body: AdjustIn, ctx: Ctx = Depends(require("inventory:write"))):
    movement = inventory.adjust(ctx.db, ctx.actor, item_id, body.quantity, body.adjustment_date, body.reason,
                                body.unit_cost, body.account_id)
    ctx.db.commit()
    return movement


@router.get("/items/{item_id}/movements", response_model=list[MovementOut])
def movements(item_id: int, ctx: Ctx = Depends(require("inventory:read"))):
    return ctx.db.execute(select(StockMovement).where(StockMovement.item_id == item_id)
                          .order_by(StockMovement.movement_date.desc(), StockMovement.id.desc())).scalars().all()
