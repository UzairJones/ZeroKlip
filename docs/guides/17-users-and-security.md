# Users, roles and security

## Roles

| Permission | Admin | Accountant | Bookkeeper | Payroll | Management | Auditor |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Read finance data and reports | ✓ | ✓ | ✓ | | ✓ | ✓ |
| Capture and post invoices, payments, banking | ✓ | ✓ | ✓ | | | |
| Capture journals | ✓ | ✓ | ✓ (drafts) | | | |
| Post journals, lock periods, close years, chart of accounts | ✓ | ✓ | | | | |
| Fixed assets, loans, budgets | ✓ | ✓ | read | | read | read |
| VAT201 prepare and mark submitted | ✓ | ✓ | read | | read | read |
| Company settings | ✓ | ✓ (not security) | read | read | read | read |
| Payroll capture and posting | ✓ | | | ✓ | | |
| Payroll totals | ✓ | ✓ | | ✓ | | ✓ |
| Reveal employee ID, tax and bank numbers | ✓ | | | ✓ | | |
| Reveal supplier and company bank account numbers | ✓ | ✓ | ✓ | | | |
| Users, security settings, re-open years and VAT returns | ✓ | | | | | |
| POPIA registers | ✓ | | | | | ✓ (read) |
| Audit trail | ✓ | ✓ | | | | ✓ |

Every page and every API call checks the permission on the server; hiding a button is only a
convenience. An automated test checks that no API route is left without a permission.

Rules for administrators:

- You cannot change your own role or deactivate yourself.
- At least one active administrator must remain.
- Changing a user's role or deactivating them signs them out everywhere immediately.

## Segregation of duties (maker-checker)

Under **Company settings > Controls and security**, **segregation of duties** means the person who
**captured** an invoice, payment, cashbook entry, journal or payroll run cannot **post** it: a second
user must. Whoever **last changed** a draft counts as its preparer, so an approver who edits a draft
(for example the amount or the supplier) can no longer post it themselves: someone else must check the
changed version. Use it as soon as two people work in the system. It is the main defence against payment
fraud and errors.

## Passwords and sign-in

- At least 12 characters, mixing character types (or 20+ characters); passwords containing your name
  or email are refused, and so are well-known passwords dressed up with numbers and symbols
  (`P@ssw0rd2026!`, `Welcome@12345`, `Qwerty123456!`). Passwords are stored as salted bcrypt hashes.
- Five wrong passwords lock the account for 15 minutes; there is also a limit per IP address.
- The error message is the same whether the email exists or not.
- Sessions end after **30 minutes of inactivity** and after **12 hours** at most.
- Changing your password signs out all your other sessions.
- New users and password resets use a temporary password that must be changed at first sign-in.

## Two-step verification (MFA)

Your name (top right) > **My account and MFA > Start set-up**: scan the QR code with an authenticator app (Microsoft
Authenticator, Google Authenticator, 1Password...), enter the 6-digit code, and MFA is on. From then
on, sign-in asks for a code. A code cannot be used twice.

Administrators can make MFA **compulsory** for everyone (Company settings). If someone loses their
phone, an administrator uses **Reset MFA** on the user.

## The audit trail

**Administration > Audit trail** records every sign-in (and failed attempt), every save, post,
reversal, allocation, export, attachment, settings change and reveal of sensitive data, with the
user, IP address and time (SAST).

Each entry contains a hash of the previous entry. **Verify integrity** recalculates the whole chain:
if anyone altered or deleted an entry directly in the database, it reports where. The database also
refuses updates and deletions on the audit log and on posted ledger entries.

## Protecting the system

- Keep the server and the browser up to date.
- Use HTTPS only (see the [deployment guide](../admin/deployment-south-africa.md)).
- Back up daily and keep the encryption key separate from the backups.
- Review users quarterly: deactivate people who have left and remove roles people no longer need.
- Check the audit trail for unusual activity (failed sign-ins, reveals, exports).
- Supplier bank detail changes: confirm by phone with a known contact before paying.
