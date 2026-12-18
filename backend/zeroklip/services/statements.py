"""Bank statement parsing: CSV (any South African bank's export), OFX and QIF.

CSV columns are detected from the header row (date, description, amount or
debit/credit, balance, reference) and can be mapped by hand. Amount text such
as "R 1 234,56", "(50.00)", "50.00 Dr" is understood. Nothing here executes or
expands file content: OFX/QIF are read with plain patterns, not an XML parser.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

DATE_FORMATS = ("%Y/%m/%d", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%Y%m%d", "%d.%m.%Y",
                "%d/%m/%y", "%d %b %y")
HEADERS = {
    "date": ("date", "transaction date", "posting date", "value date", "trans date", "posted date", "datum"),
    "description": ("description", "details", "narrative", "transaction description", "transaction details",
                    "memo", "beskrywing", "payee", "description 1"),
    "amount": ("amount", "transaction amount", "value", "amount (zar)", "bedrag"),
    "debit": ("debit", "debits", "money out", "withdrawal", "withdrawals", "debit amount", "out"),
    "credit": ("credit", "credits", "money in", "deposit", "deposits", "credit amount", "in"),
    "balance": ("balance", "running balance", "closing balance", "saldo", "available balance"),
    "reference": ("reference", "ref", "cheque number", "cheque no", "reference number", "description 2"),
}
MAX_LINES = 20000


@dataclass
class ParsedLine:
    line_date: date
    description: str
    amount: Decimal
    reference: str | None = None
    balance: Decimal | None = None
    fit_id: str | None = None


class StatementError(ValueError):
    pass


def decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise StatementError("The file is not text")


def parse_amount(text: str | None) -> Decimal | None:
    if text is None:
        return None
    value = str(text).strip()
    if not value:
        return None
    negative = False
    upper = value.upper()
    if upper.endswith("DR") or upper.endswith(" D"):
        negative, value = True, value[:-2]
    elif upper.endswith("CR") or upper.endswith(" C"):
        value = value[:-2]
    value = value.replace("ZAR", "").replace("R", "").replace(" ", "").replace(" ", "").strip()
    if value.startswith("(") and value.endswith(")"):
        negative, value = True, value[1:-1]
    if value.endswith("-"):
        negative, value = True, value[:-1]
    if value.startswith("-"):
        negative, value = (not negative), value[1:]
    elif value.startswith("+"):
        value = value[1:]
    if "," in value and "." in value:
        value = value.replace(",", "")  # 1,234.56
    elif "," in value:
        head, _, tail = value.rpartition(",")
        value = f"{head.replace(',', '')}.{tail}" if len(tail) in (1, 2) else value.replace(",", "")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise StatementError(f"Not an amount: {text!r}") from None
    number = number.quantize(Decimal("0.01"))
    return -number if negative else number


def parse_date(text: str, fmt: str | None = None) -> date:
    value = str(text).strip()[:30]
    formats = (fmt,) if fmt else DATE_FORMATS
    for candidate in formats:
        try:
            return datetime.strptime(value, candidate).date()
        except (ValueError, TypeError):
            continue
    raise StatementError(f"Not a date: {text!r} (expected e.g. 2026/12/18 or 18/12/2026)")


def _find_column(header: list[str], names: tuple[str, ...]) -> int | None:
    lowered = [h.strip().lower() for h in header]
    for name in names:
        if name in lowered:
            return lowered.index(name)
    return None


def detect_columns(header: list[str]) -> dict[str, int | None]:
    return {key: _find_column(header, names) for key, names in HEADERS.items()}


def read_rows(text: str) -> list[list[str]]:
    """Rows from the header line on (banks often put account details above the table)."""
    lines = text.splitlines()
    start = 0
    for index, raw in enumerate(lines[:20]):
        lowered = raw.lower()
        if any(name in lowered for name in HEADERS["date"]) and any(sep in raw for sep in ",;\t|"):
            start = index
            break
    body = "\n".join(lines[start:])
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines[start:start + 25]), delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(body), dialect) if any(cell.strip() for cell in row)]


def preview_csv(content: bytes) -> dict:
    rows = read_rows(decode(content))
    header_index = 0
    for index, row in enumerate(rows[:15]):
        if detect_columns(row)["date"] is not None:
            header_index = index
            break
    header = rows[header_index] if rows else []
    return {"header_row": header_index, "header": header, "columns": detect_columns(header),
            "sample": rows[header_index + 1:header_index + 6]}


def parse_csv(content: bytes, mapping: dict | None = None) -> list[ParsedLine]:
    mapping = mapping or {}
    rows = read_rows(decode(content))
    info = preview_csv(content)
    header_index = mapping.get("header_row", info["header_row"])
    columns = dict(info["columns"])
    for key in HEADERS:
        if mapping.get(key) is not None:
            columns[key] = int(mapping[key])
    if columns["date"] is None:
        raise StatementError("Could not find the date column; map the columns by hand")
    if columns["amount"] is None and columns["debit"] is None and columns["credit"] is None:
        raise StatementError("Could not find an amount (or debit/credit) column; map the columns by hand")
    if columns["description"] is None:
        raise StatementError("Could not find the description column; map the columns by hand")
    invert = bool(mapping.get("invert"))
    fmt = mapping.get("date_format") or None
    result = []
    for row in rows[header_index + 1:]:
        if len(result) >= MAX_LINES:
            raise StatementError(f"More than {MAX_LINES} lines; split the file")

        def cell(key):
            index = columns.get(key)
            return row[index] if index is not None and index < len(row) else None

        raw_date = cell("date")
        if not raw_date or not raw_date.strip():
            continue
        try:
            line_date = parse_date(raw_date, fmt)
        except StatementError:
            continue  # footer/summary rows
        if columns["amount"] is not None:
            amount = parse_amount(cell("amount"))
        else:
            debit = parse_amount(cell("debit")) or Decimal(0)
            credit = parse_amount(cell("credit")) or Decimal(0)
            amount = abs(credit) - abs(debit)
        if amount is None or amount == 0:
            continue
        if invert:
            amount = -amount
        description = " ".join((cell("description") or "").split())[:300] or "(no description)"
        reference = (cell("reference") or "").strip()[:100] or None
        balance = parse_amount(cell("balance")) if columns["balance"] is not None else None
        result.append(ParsedLine(line_date, description, amount, reference, balance))
    return result


_OFX_TXN = re.compile(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", re.S | re.I)


def _ofx_tag(block: str, tag: str) -> str | None:
    match = re.search(rf"<{tag}>([^<\r\n]*)", block, re.I)
    return match.group(1).strip() if match else None


def parse_ofx(content: bytes) -> list[ParsedLine]:
    text = decode(content)
    result = []
    for block in _OFX_TXN.findall(text)[:MAX_LINES]:
        posted = _ofx_tag(block, "DTPOSTED")
        amount = _ofx_tag(block, "TRNAMT")
        if not posted or not amount:
            continue
        line_date = parse_date(posted[:8], "%Y%m%d")
        description = " ".join(filter(None, (_ofx_tag(block, "NAME"), _ofx_tag(block, "MEMO")))) or "(no description)"
        reference = _ofx_tag(block, "CHECKNUM") or _ofx_tag(block, "REFNUM")
        result.append(ParsedLine(line_date, description[:300], parse_amount(amount), reference,
                                 fit_id=_ofx_tag(block, "FITID")))
    if not result:
        raise StatementError("No transactions found in the OFX file")
    return result


def parse_qif(content: bytes, date_format: str | None = None) -> list[ParsedLine]:
    text = decode(content)
    result: list[ParsedLine] = []
    record: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("!"):
            continue
        if line == "^":
            if "D" in record and ("T" in record or "U" in record):
                description = " ".join(filter(None, (record.get("P"), record.get("M")))) or "(no description)"
                result.append(ParsedLine(parse_date(record["D"].replace("'", "/"), date_format), description[:300],
                                         parse_amount(record.get("T") or record.get("U")), record.get("N")))
            record = {}
            if len(result) >= MAX_LINES:
                break
            continue
        record[line[0]] = line[1:].strip()
    if not result:
        raise StatementError("No transactions found in the QIF file")
    return result


def fingerprints(lines: list[ParsedLine]) -> list[str]:
    """Stable ids for de-duplication; identical same-day lines are told apart by their order."""
    seen: dict[str, int] = {}
    result = []
    for line in lines:
        if line.fit_id:
            result.append("ofx:" + hashlib.sha256(line.fit_id.encode()).hexdigest()[:60])
            continue
        key = f"{line.line_date.isoformat()}|{line.amount}|{line.description.lower()}|{line.reference or ''}"
        seen[key] = seen.get(key, 0) + 1
        result.append(hashlib.sha256(f"{key}#{seen[key]}".encode()).hexdigest())
    return result
