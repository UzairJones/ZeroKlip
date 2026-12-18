# Security hardening checklist

## Built in

| Control | Detail |
|---|---|
| Authentication | bcrypt (cost 12) with SHA-256 pre-hash; 12+ character policy; common-password and name checks |
| Brute force | 5 failures lock the account for 15 minutes; rate limits on sign-in (per IP) and MFA codes (per user); the same answer, taking the same time, for unknown users |
| MFA | TOTP (RFC 6238), replay-protected; can be made compulsory |
| Sessions | Random 256-bit token in an HttpOnly, Secure, SameSite=Strict cookie; only its SHA-256 is stored; 30-minute idle and 12-hour absolute expiry; password or role changes revoke all sessions |
| CSRF | Per-session token required in `X-CSRF-Token` for every change |
| Authorisation | Role-based permissions checked on every route; an automated test fails if a route has none |
| Segregation of duties | Optional maker-checker on every posting |
| Data protection | AES-256-GCM field encryption for ID, tax and bank numbers and the SMTP password; masking; audited reveals |
| Integrity | Database triggers make the ledger, VAT entries and audit log append-only; hash-chained audit log with `verify-audit` |
| Input handling | Pydantic validation with lengths and decimal places; ORM-bound SQL only; CSV export neutralises spreadsheet formulas; statement parsers do not use XML parsers |
| Uploads | Type decided from file signatures (PDF, PNG, JPEG, WEBP, CSV, TXT, XLSX, DOCX); size limits; random storage names outside the web root; downloads always as attachments |
| HTTP | CSP without inline scripts or styles (`default-src 'self'`), frame-ancestors none, nosniff, no-referrer, HSTS, `no-store` on API responses, no Server header, request size limit (413) |
| Exposure | OpenAPI docs off by default; static files served from a fixed list (no path traversal) |

## Your checklist

- [ ] Server in South Africa, disk encrypted, OS patched automatically (`unattended-upgrades`).
- [ ] HTTPS only (Caddy or nginx with TLS 1.2+); `ZEROKLIP_COOKIE_SECURE` left at `true`.
- [ ] App listening on 127.0.0.1 behind the proxy; `ZEROKLIP_TRUSTED_PROXIES=127.0.0.1`.
- [ ] Firewall allows only 443 (and SSH from known IPs); consider an office/VPN allow-list.
- [ ] `ZEROKLIP_DATA_KEY` in a root-only environment file or secrets manager; key backed up offline.
- [ ] Data directory owned by the service user, mode 700.
- [ ] **Require MFA** on, **segregation of duties** on once two people use the system.
- [ ] Each person has their own account; no shared logins; leavers deactivated the same day.
- [ ] Daily backups copied off-site (in South Africa) and a restore tested each quarter.
- [ ] `verify-audit` run daily (cron) with alerts on failure.
- [ ] Review the audit trail monthly for failed sign-ins, reveals and exports.
- [ ] Keep dependencies current: `pip install -r requirements.txt --upgrade` in a test copy, run
      the tests, then deploy; `npm audit` for the web app build.
- [ ] Record security incidents in the POPIA register and notify the Information Regulator when required.
