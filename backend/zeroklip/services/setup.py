"""Creating a company database: reference data, the company record, the first admin."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from zeroklip.errors import Conflict, Invalid
from zeroklip.models import (
    Account,
    AssetCategory,
    BankAccount,
    Company,
    Currency,
    PayItem,
    TaxCode,
    User,
)
from zeroklip.security.passwords import hash_password, password_problem
from zeroklip.seed import data
from zeroklip.services import numbering, periods
from zeroklip.services.audit import Actor, record


def seed_reference_data(db: Session, with_bank_accounts: bool = True) -> None:
    if db.execute(select(TaxCode.id)).first() is None:
        for order, (code, field, name, rate, direction, tax_only, claimable, description) in enumerate(data.TAX_CODES):
            db.add(TaxCode(code=code, vat201_field=field, name=name, rate=Decimal(rate), direction=direction,
                           tax_only=tax_only, claimable=claimable, description=description,
                           is_system=True, sort_order=order))
        db.flush()
    codes = {t.code: t.id for t in db.execute(select(TaxCode)).scalars()}

    if db.execute(select(Currency.code)).first() is None:
        for code, name, symbol in data.CURRENCIES:
            db.add(Currency(code=code, name=name, symbol=symbol))
        db.flush()

    if db.execute(select(Account.id)).first() is None:
        for code, name, typ, sub, key, tax, non_deductible in data.ACCOUNTS:
            db.add(Account(code=code, name=name, account_type=typ, sub_type=sub, system_key=key,
                           is_system=key is not None, default_tax_code_id=codes.get(tax) if tax else None,
                           tax_non_deductible=non_deductible))
        db.flush()
    accounts = {a.code: a for a in db.execute(select(Account)).scalars()}
    by_key = {a.system_key: a for a in accounts.values() if a.system_key}

    if db.execute(select(PayItem.id)).first() is None:
        for (code, name, kind, sars, pct, uif, sdl, retirement, medical, annual, account_key,
             liability_key) in data.PAY_ITEMS:
            db.add(PayItem(code=code, name=name, kind=kind, sars_code=sars, taxable_percent=Decimal(pct),
                           uif=uif, sdl=sdl, retirement_fund=retirement, medical_aid=medical,
                           annual_payment=annual,
                           account_id=by_key[account_key].id if account_key else None,
                           liability_account_id=by_key[liability_key].id if liability_key else None,
                           is_system=True))
        db.flush()

    if db.execute(select(AssetCategory.id)).first() is None:
        depreciation = by_key["DEPRECIATION"].id
        for name, cost, accumulated, method, months, rate, sars_years in data.ASSET_CATEGORIES:
            db.add(AssetCategory(name=name, asset_account_id=accounts[cost].id,
                                 accumulated_account_id=accounts[accumulated].id,
                                 expense_account_id=depreciation, method=method, useful_life_months=months,
                                 reducing_rate=data.dec(rate), tax_write_off_years=sars_years))
        db.flush()

    if with_bank_accounts and db.execute(select(BankAccount.id)).first() is None:
        for name, code, kind in data.SAMPLE_BANK_ACCOUNTS:
            db.add(BankAccount(name=name, account_id=accounts[code].id, account_type=kind))
        db.flush()

    numbering.ensure_sequences(db)


def create_company(db: Session, *, legal_name: str, financial_year_end_month: int = 2,
                   vat_registered: bool = True, vat_number: str | None = None,
                   vat_category: str = "B", **fields) -> Company:
    if db.get(Company, 1) is not None:
        raise Conflict("This database already has a company")
    if not legal_name or len(legal_name.strip()) < 3:
        raise Invalid("Enter the company's legal name")
    if not 1 <= financial_year_end_month <= 12:
        raise Invalid("The financial year-end month must be 1-12")
    company = Company(id=1, legal_name=legal_name.strip(), financial_year_end_month=financial_year_end_month,
                      vat_registered=vat_registered, vat_number=vat_number, vat_category=vat_category,
                      extra_public_holidays=[], **fields)
    db.add(company)
    db.flush()
    first_bank = db.execute(select(BankAccount).order_by(BankAccount.id)).scalars().first()
    if first_bank:
        company.default_bank_account_id = first_bank.id
    return company


def create_user(db: Session, actor: Actor, *, email: str, full_name: str, role: str, password: str,
                must_change_password: bool = True) -> User:
    from zeroklip.security.rbac import ROLES

    email = email.strip().lower()
    if role not in ROLES:
        raise Invalid(f"Unknown role {role}")
    if db.execute(select(User.id).where(User.email == email)).first():
        raise Conflict("A user with that email already exists")
    problem = password_problem(password, email, full_name)
    if problem:
        raise Invalid(problem)
    user = User(email=email, full_name=full_name.strip(), role=role, password_hash=hash_password(password),
                must_change_password=must_change_password)
    db.add(user)
    db.flush()
    record(db, actor, "create", "user", user.id, f"Created user {email} with role {role}")
    return user


def initialize(db: Session, *, company: dict, admin_email: str, admin_name: str, admin_password: str,
               start_date: date | None = None) -> tuple[Company, User]:
    seed_reference_data(db)
    created = create_company(db, **company)
    periods.create_year(db, start_date or date.today(), created.financial_year_end_month)
    actor = Actor.system("setup")
    admin = create_user(db, actor, email=admin_email, full_name=admin_name, role="admin",
                        password=admin_password, must_change_password=False)
    record(db, actor, "create", "company", created.id, f"Set up company {created.legal_name}")
    return created, admin
