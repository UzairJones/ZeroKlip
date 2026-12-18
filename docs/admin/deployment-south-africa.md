# Deploying in South Africa

## Why the server should be in South Africa

- SARS's electronic record-keeping rules (Government Notice 787 under the Tax Administration Act)
  require electronic records to be kept at a place **physically in South Africa** unless a senior
  SARS official authorises another location.
- POPIA section 72 restricts transferring personal information (employees, customers' contact
  people) outside South Africa.
- A data centre with UPS and generators keeps the system available through **load-shedding**,
  which an office server does not.

Suitable locations include:

- **AWS af-south-1 (Cape Town)**: EC2 for the app, optional RDS PostgreSQL, S3 in af-south-1 for
  backups;
- **Microsoft Azure South Africa West (Cape Town)** or **South Africa North (Johannesburg)**;
- a **South African hosting provider** with local data centres (for example xneelo, which is based
  in Cape Town, or similar).

Keep **backups in South Africa** too (for example an S3 bucket in af-south-1 or a second SA
provider), and check where your email service stores data.

## Reference set-up (Ubuntu 24.04 LTS)

A small VM (2 vCPU, 2 GB RAM, encrypted disk) is plenty for one company.

### 1. System user and code

```bash
sudo adduser --system --group --home /opt/zeroklip zeroklip
sudo mkdir -p /var/lib/zeroklip && sudo chown zeroklip:zeroklip /var/lib/zeroklip && sudo chmod 700 /var/lib/zeroklip
# copy the repository to /opt/zeroklip (git clone or rsync), then:
cd /opt/zeroklip/backend
sudo -u zeroklip python3 -m venv .venv
sudo -u zeroklip .venv/bin/pip install -r requirements.txt
```

Build the web app on a build machine (`npm ci && npm run build`) and copy `frontend/dist`, or install
Node.js on the server and build there.

### 2. Environment file

`/etc/zeroklip.env` (owner root, mode 600):

```ini
ZEROKLIP_DATA_DIR=/var/lib/zeroklip
ZEROKLIP_DATA_KEY=<output of: python -m zeroklip generate-key>
ZEROKLIP_TRUSTED_PROXIES=127.0.0.1
ZEROKLIP_HOST=127.0.0.1
ZEROKLIP_PORT=8000
```

### 3. Create the company

```bash
sudo -u zeroklip bash -c 'set -a; source /etc/zeroklip.env; set +a; \
  cd /opt/zeroklip/backend && .venv/bin/python -m zeroklip init --company "Example Trading (Pty) Ltd" \
  --admin-email you@example.co.za --admin-name "Your Name" --vat-number 4xxxxxxxxx'
```

### 4. systemd service

`/etc/systemd/system/zeroklip.service`:

```ini
[Unit]
Description=ZeroKlip
After=network-online.target

[Service]
User=zeroklip
Group=zeroklip
WorkingDirectory=/opt/zeroklip/backend
EnvironmentFile=/etc/zeroklip.env
ExecStart=/opt/zeroklip/backend/.venv/bin/python -m zeroklip serve
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/zeroklip
CapabilityBoundingSet=
LockPersonality=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now zeroklip
```

### 5. HTTPS reverse proxy

With **Caddy** (automatic TLS certificates), `/etc/caddy/Caddyfile`:

```
finance.example.co.za {
    encode gzip
    reverse_proxy 127.0.0.1:8000
}
```

With **nginx**, proxy to `127.0.0.1:8000`, obtain a certificate (certbot), redirect HTTP to HTTPS
and pass `X-Forwarded-For`. The app itself sends HSTS, CSP and the other security headers.

### 6. Firewall

```bash
sudo ufw default deny incoming
sudo ufw allow 22/tcp     # restrict to your office/VPN IPs if you can
sudo ufw allow 80,443/tcp
sudo ufw enable
```

Consider allowing HTTPS only from your office IP or a VPN: the system is for a handful of users.

### 7. Backups

`/etc/cron.d/zeroklip-backup`:

```
30 1 * * * zeroklip bash -c 'set -a; . /etc/zeroklip.env; set +a; /opt/zeroklip/backend/.venv/bin/python -m zeroklip backup --out /var/lib/zeroklip/backups && /opt/zeroklip/backend/.venv/bin/python -m zeroklip verify-audit'
```

Copy `/var/lib/zeroklip/backups` off the server daily (for example `aws s3 sync` to an encrypted,
versioned bucket in af-south-1 with object lock). Keep year-end backups for at least seven years.
See [backup and restore](backup-and-restore.md).

## PostgreSQL instead of SQLite

For several concurrent users or managed backups, use PostgreSQL (for example Amazon RDS in
af-south-1, encrypted, automated backups on) and set `ZEROKLIP_DATABASE_URL`. You can then run more than
one server process; set `ZEROKLIP_SCHEDULER=false` and run `zeroklip run-recurring` from cron once an hour.

## After deployment

- Sign in, complete Company settings and enable **Require MFA**.
- Check `https://your-host/api/docs` returns the web app, not API documentation (docs are off).
- Run `python -m zeroklip verify-audit` and a test restore.
- Record the server, provider and backup location in your POPIA records and PAIA manual.
