# Backup and restore

Financial records must be kept for at least five years after each tax return and seven years for
company records. Backups are part of keeping them.

## What to back up

| Item | Where | How |
|---|---|---|
| Database | `<data dir>/finance.db` (SQLite) or PostgreSQL | `zeroklip backup`, or `pg_dump` |
| Attachments (source documents) | `<data dir>/attachments/` | included in `zeroklip backup` |
| Encryption key | `ZEROKLIP_DATA_KEY` or `<data dir>/data.key` | **separately**, e.g. a password manager or a sealed envelope in the safe |
| Configuration | `/etc/zeroklip.env` | with the key, not with the data |

## SQLite: the backup command

```bash
python -m zeroklip backup --out /var/lib/zeroklip/backups
```

This writes `zeroklip-backup-YYYYMMDD-HHMMSS.zip` containing a **consistent online copy** of the
database (SQLite's backup API, safe while the server is running) and all attachments. The key is
deliberately not included.

Schedule it daily (cron or Windows Task Scheduler) and copy the zip files off the server, to storage
in South Africa. Suggested rotation: daily for 30 days, month-ends for a year, year-ends for 7 years.

In the [desktop app](desktop.md), use **File > Back up now** instead.

## PostgreSQL

```bash
pg_dump --format=custom --file zeroklip-$(date +%F).dump "postgresql://zeroklip@db.internal:5432/zeroklip"
tar czf attachments-$(date +%F).tgz -C /var/lib/zeroklip attachments
```

Or use your database service's automated, encrypted backups and point-in-time recovery.

## Restore (SQLite)

1. Stop the service (`sudo systemctl stop zeroklip`).
2. Make sure the same encryption key is configured.
3. Run:

   ```bash
   python -m zeroklip restore /path/to/zeroklip-backup-20261218-013000.zip
   ```

   The current database is kept next to it as `finance.before-restore-<time>.db`; the backup's
   database and attachments are put in place, migrations are applied, and the triggers that keep the
   ledger and audit trail append-only are installed again (so a copy that lost them can't be used to
   edit posted entries). The restore then checks the audit trail: if it is broken, it says so and exits
   with code 2. Don't use such a backup until you know why.
4. Start the service and sign in.

## Test your backups

Every quarter, restore the latest backup on a test machine (with `ZEROKLIP_DATA_DIR` pointing to an
empty folder), sign in and run the trial balance. A backup that has never been restored is not a
backup.
