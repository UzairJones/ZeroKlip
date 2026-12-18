"""Validation of South African identifiers.

Validators return None when the value is acceptable, or a message. They are
deliberately strict only where the format is certain (ID numbers, VAT numbers,
CIPC registration numbers) and lenient elsewhere.
"""
from __future__ import annotations

import re
from datetime import date


def luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        number = int(char)
        if index % 2 == 1:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def id_number_problem(value: str) -> str | None:
    """13-digit SA ID: YYMMDD SSSS C A Z, Luhn check digit last."""
    value = value.strip()
    if not re.fullmatch(r"\d{13}", value):
        return "A South African ID number has 13 digits"
    if id_number_birth_date(value) is None:
        return "The first six digits of the ID number are not a valid date of birth"
    if value[10] not in "01":
        return "The citizenship digit (11th) must be 0 or 1"
    if not luhn_ok(value):
        return "The ID number's check digit is wrong (Luhn check failed)"
    return None


def id_number_birth_date(value: str, today: date | None = None) -> date | None:
    today = today or date.today()
    try:
        yy, mm, dd = int(value[0:2]), int(value[2:4]), int(value[4:6])
        century = 2000 if 2000 + yy <= today.year else 1900
        return date(century + yy, mm, dd)
    except (ValueError, IndexError):
        return None


def id_number_gender(value: str) -> str:
    return "F" if int(value[6:10]) < 5000 else "M"


def vat_number_problem(value: str) -> str | None:
    value = value.strip()
    if not re.fullmatch(r"4\d{9}", value):
        return "A South African VAT number has 10 digits and starts with 4"
    return None


def tax_number_problem(value: str) -> str | None:
    value = value.strip()
    if not re.fullmatch(r"\d{10}", value):
        return "A SARS income tax reference number has 10 digits"
    return None


def company_registration_problem(value: str) -> str | None:
    """CIPC format YYYY/NNNNNN/NN, e.g. 2019/123456/07 for a private company."""
    value = value.strip()
    if not re.fullmatch(r"(19|20)\d{2}/\d{6}/\d{2}", value):
        return "Use the CIPC format YYYY/NNNNNN/NN (e.g. 2019/123456/07)"
    return None


def paye_reference_problem(value: str) -> str | None:
    value = value.strip()
    if not re.fullmatch(r"7\d{9}", value):
        return "A PAYE reference number has 10 digits and starts with 7"
    return None


def branch_code_problem(value: str) -> str | None:
    if not re.fullmatch(r"\d{6}", value.strip()):
        return "A branch code has 6 digits"
    return None


def bank_account_problem(value: str) -> str | None:
    if not re.fullmatch(r"\d{6,16}", value.strip()):
        return "A bank account number has 6 to 16 digits"
    return None


EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")


def email_problem(value: str) -> str | None:
    if len(value) > 200 or not EMAIL_RE.match(value.strip()):
        return "Enter a valid email address"
    return None
