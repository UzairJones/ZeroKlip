from __future__ import annotations

from sqlalchemy.orm import Session

from zeroklip.errors import NotFound
from zeroklip.models import Account, Company


def get_company(db: Session) -> Company:
    company = db.get(Company, 1)
    if company is None:
        raise NotFound("The company has not been set up yet - run `zeroklip init`")
    return company


def system_account(db: Session, key: str) -> Account:
    from sqlalchemy import select

    account = db.execute(select(Account).where(Account.system_key == key)).scalar_one_or_none()
    if account is None:
        raise NotFound(f"System account {key} is missing from the chart of accounts")
    return account


def extra_holidays(company: Company) -> tuple[str, ...]:
    return tuple(str(x) for x in (company.extra_public_holidays or []))
