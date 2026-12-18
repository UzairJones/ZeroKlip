# Security policy

ZeroKlip holds financial and personal information, so security reports are welcome.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem. Use GitHub's private
vulnerability reporting instead: on the repository page, open **Security > Report a
vulnerability**. Include what you found, how to reproduce it, and the version or commit.

You should get a reply within a week. Once a fix is released, the report can be made public.

## Supported versions

Only the latest release on the default branch receives fixes.

## Running it safely

See [docs/admin/security-hardening.md](docs/admin/security-hardening.md): serve it over HTTPS,
keep `data.key` (or `ZEROKLIP_DATA_KEY`) secret and backed up separately from the database, and
keep the server and its dependencies up to date.
