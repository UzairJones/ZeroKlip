# POPIA tools

The Protection of Personal Information Act (POPIA) applies to the personal information
The company holds about customers' contact people, suppliers, employees and users of this system.
Under POPIA, companies (juristic persons) are also data subjects. The app supports the
**Information Officer**; the legal duties stay with the company. See also
[compliance/south-africa.md](../compliance/south-africa.md).

## What the app does to protect personal information (s19)

- **Encryption at rest** of ID numbers, passport numbers, tax numbers and bank account numbers
  (AES-256-GCM, key held outside the database).
- **Masking**: those fields are shown as `••••1234`; revealing them needs a specific permission and
  is logged.
- **Least privilege**: payroll data is visible only to the payroll and administrator roles.
- **MFA**, account lockout, short sessions, secure cookies and a strict content security policy.
- **Audit trail** of every sign-in, view of sensitive data, export and change, kept in a tamper-evident hash chain.
- The audit trail records **which fields** changed, not the personal values, so anonymising a
  person later does not leave their details in the log.
- Ledger descriptions use document numbers rather than names.

## Data subject requests (s23-s25)

**Administration > POPIA > Data subject requests** is the register of requests to:

- **access** the information held (s23);
- **correct** it (s24);
- **delete** it (s24);
- **object** to processing (s11(3)).

Record who asked, when, whether their identity was verified, and what you did. Requests are due
**30 days** after receipt (the PAIA timeline). Overdue requests are flagged.

**Export** (on the customer, supplier or retention screen) produces a JSON file of everything held
about that person or organisation: their details, documents, payments or payslips. Give it to them
after verifying their identity.

**Corrections**: edit the customer, supplier or employee record.

## Deletion and retention (s14)

Records cannot simply be deleted on request while the law requires you to keep them:

- the Tax Administration Act (s29) requires records for **five years** from the date the relevant
  return was submitted;
- the Companies Act (s24) requires company records for **seven years**;
- the BCEA (s31) requires employee records for **three years** after the last entry.

The **retention period** under Company settings (default 7 years) sets when personal information
may be anonymised. **POPIA > Retention and anonymisation** lists inactive customers, suppliers and
employees with their last activity and the date they must be kept until. When that date has passed,
**Anonymise** permanently removes names, contact details, ID numbers and bank details, and
replaces the name with "Anonymised customer C0007". Amounts and document numbers stay, so the books
still balance.

Until then, if someone objects, **restrict processing**: deactivate the record and note the request.

## Security compromises (s22)

If there are reasonable grounds to believe personal information was accessed or acquired by an
unauthorised person:

1. Log it under **POPIA > Security compromises**: what happened, what information, how many people,
   severity.
2. Notify the **Information Regulator** through its eServices portal as soon as reasonably possible,
   and record the date and reference.
3. Notify the affected people in writing (unless law enforcement asks you to delay) and record the date.
4. Record containment and remediation, then close the incident.

**Audit trail > Verify integrity** checks that the log has not been altered; a broken chain is itself
a reason to investigate.

## Other Information Officer duties (outside the app)

- Register the Information Officer (and deputies) on the Information Regulator's eServices portal.
- Keep a **PAIA manual** (Promotion of Access to Information Act s51) describing the records held.
- Train staff who handle personal information.
- Have operator agreements (s21) with service providers who process personal information for you,
  for example your hosting provider and payroll bureau.
- Keep personal information in South Africa where possible (see the
  [deployment guide](../admin/deployment-south-africa.md)). Cross-border transfers are limited by s72.
