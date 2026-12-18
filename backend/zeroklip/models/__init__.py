"""All ORM models; importing this package registers every table on Base.metadata."""
from zeroklip.db.base import Base
from zeroklip.models.assets import AssetCategory, DepreciationEntry, DepreciationRun, FixedAsset
from zeroklip.models.banking import (
    BankAccount,
    BankRule,
    CashbookEntry,
    CashbookLine,
    Reconciliation,
    ReconciliationItem,
    StatementImport,
    StatementLine,
)
from zeroklip.models.core import Attachment, AuditHead, AuditLog, Company, NumberSequence, User, UserSession
from zeroklip.models.documents import Allocation, Document, DocumentLine, Payment, RecurringInvoice
from zeroklip.models.items import Item, StockMovement
from zeroklip.models.ledger import (
    Account,
    Budget,
    BudgetLine,
    CostCentre,
    Currency,
    ExchangeRate,
    FiscalYear,
    GLLine,
    GLTransaction,
    JournalEntry,
    JournalLine,
    Period,
    TaxAdjustment,
    TaxCode,
    VatEntry,
    VatReturn,
)
from zeroklip.models.loans import Loan, LoanTransaction
from zeroklip.models.parties import Customer, Supplier
from zeroklip.models.payroll import Employee, EmployeePayItem, PayItem, PayrollRun, Payslip, PayslipLine
from zeroklip.models.privacy import DataSubjectRequest, SecurityIncident

__all__ = [
    "Base", "Account", "AssetCategory", "Attachment", "AuditHead", "AuditLog", "BankAccount", "BankRule",
    "Budget", "BudgetLine", "CashbookEntry", "CashbookLine", "Company", "CostCentre", "Currency",
    "Customer", "DataSubjectRequest", "DepreciationEntry", "DepreciationRun", "Document",
    "DocumentLine", "Employee", "EmployeePayItem", "ExchangeRate", "FiscalYear", "FixedAsset",
    "GLLine", "GLTransaction", "Item", "JournalEntry", "JournalLine", "Loan", "LoanTransaction",
    "NumberSequence", "PayItem", "Payment", "PayrollRun", "Payslip", "PayslipLine", "Period",
    "Reconciliation", "ReconciliationItem", "RecurringInvoice", "SecurityIncident",
    "StatementImport", "StatementLine", "StockMovement", "Supplier", "TaxAdjustment", "TaxCode",
    "User", "UserSession", "VatEntry", "VatReturn", "Allocation",
]
