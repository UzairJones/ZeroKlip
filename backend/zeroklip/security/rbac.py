"""Roles and permissions (least privilege, segregation of duties).

Every API route declares the permission it needs; tests check that no route is
left without one.
"""
from __future__ import annotations

MODULES = ("ledger", "sales", "purchases", "banking", "inventory", "assets", "loans", "budgets",
           "payroll", "tax", "reports", "settings", "privacy", "audit")

PERMISSIONS = {
    "dashboard:read",
    "ledger:read", "ledger:write", "ledger:post", "ledger:admin",
    "sales:read", "sales:write", "sales:post",
    "purchases:read", "purchases:write", "purchases:post",
    "banking:read", "banking:write", "banking:post", "banking:reconcile",
    "inventory:read", "inventory:write",
    "assets:read", "assets:write", "assets:post",
    "loans:read", "loans:write", "loans:post",
    "budgets:read", "budgets:write",
    "payroll:read", "payroll:write", "payroll:post", "payroll:sensitive",
    "tax:read", "tax:write", "tax:submit",
    "reports:read",
    "settings:read", "settings:write",
    "users:manage",
    "privacy:read", "privacy:write",
    "audit:read",
}

_READ_ALL = {p for p in PERMISSIONS if p.endswith(":read")}

ROLES: dict[str, dict] = {
    "admin": {
        "label": "Administrator",
        "description": "Everything, including users, security settings and POPIA tools.",
        "permissions": set(PERMISSIONS),
    },
    "accountant": {
        "label": "Accountant",
        "description": "All accounting: posting, journals, period close, VAT returns, assets, loans, budgets. "
                       "Sees payroll totals but not employee ID or bank numbers.",
        "permissions": (_READ_ALL | {
            "ledger:write", "ledger:post", "ledger:admin",
            "sales:write", "sales:post", "purchases:write", "purchases:post",
            "banking:write", "banking:post", "banking:reconcile", "inventory:write",
            "assets:write", "assets:post", "loans:write", "loans:post", "budgets:write",
            "tax:write", "tax:submit", "settings:write",
        }) - {"privacy:read"},
    },
    "bookkeeper": {
        "label": "Bookkeeper",
        "description": "Captures and posts day-to-day documents and banking. Journals stay drafts "
                       "for an accountant to post; no period close or settings.",
        "permissions": {
            "dashboard:read", "ledger:read", "ledger:write",
            "sales:read", "sales:write", "sales:post",
            "purchases:read", "purchases:write", "purchases:post",
            "banking:read", "banking:write", "banking:post", "banking:reconcile",
            "inventory:read", "inventory:write", "assets:read", "loans:read", "budgets:read",
            "tax:read", "reports:read", "settings:read",
        },
    },
    "payroll": {
        "label": "Payroll administrator",
        "description": "Employees, payroll runs, payslips, EMP201 and IRP5 data, including sensitive fields.",
        "permissions": {
            "dashboard:read", "payroll:read", "payroll:write", "payroll:post", "payroll:sensitive",
            "settings:read",
        },
    },
    "viewer": {
        "label": "Management (read-only)",
        "description": "Reads finance data and reports. No payroll detail, audit log or POPIA registers.",
        "permissions": _READ_ALL - {"payroll:read", "audit:read", "privacy:read"},
    },
    "auditor": {
        "label": "Auditor (read-only)",
        "description": "Reads everything including the audit log and payroll (masked sensitive fields).",
        "permissions": set(_READ_ALL),
    },
}


def permissions_for(role: str) -> set[str]:
    return set(ROLES.get(role, {}).get("permissions", set()))


def has_permission(role: str, permission: str) -> bool:
    if permission not in PERMISSIONS:
        raise ValueError(f"unknown permission {permission}")
    return permission in permissions_for(role)
