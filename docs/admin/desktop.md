# Desktop app for Windows

The desktop app is ZeroKlip in a window of its own. It has every feature of the web version, and it
suits one person keeping the books on one computer. Nothing else needs to be installed: no Python, no
database and no commands.

Choose the [web version](installation.md) instead if several people work in the books, or if you want
to reach them from other devices.

## Install and start

1. Download `ZeroKlip-<version>-setup.exe` from the
   [latest release](https://github.com/UzairJones/ZeroKlip/releases/latest) and run it. It installs for your
   Windows account only, so it does not ask for an administrator password. (Or download
   `ZeroKlip-<version>-windows.zip`, unpack it anywhere and start `ZeroKlip.exe`.)
2. Windows may say that it *protected your PC*, because the program is not signed with a paid
   certificate. If the file came from that page, choose **More info > Run anyway**. The release notes list each
   file's SHA-256 checksum, so you can check it with `Get-FileHash` in PowerShell.
3. The first start asks for your company and your sign-in. This replaces the `init` command.
4. **Save the encryption key** when it offers to, somewhere other than this computer.

It needs Windows 10 or 11 with the Microsoft Edge WebView2 Runtime. Windows 11 and up-to-date copies of
Windows 10 already have it; if yours does not, ZeroKlip tells you where to get it.

## Where your books are

Everything is in `%LOCALAPPDATA%\ZeroKlip` (**File > Open the data folder**):

| Item | What it is |
|---|---|
| `finance.db` | The database |
| `attachments\` | Source documents you attached |
| `data.key` | The encryption key for ID, tax and bank numbers |
| `backups\` | Automatic backups, made before a new version upgrades the database |
| `logs\desktop.log` | What to look at when something goes wrong |

The folder belongs to your Windows account and stays on this computer: other people who sign in to
Windows with their own account have their own, separate books. Uninstalling ZeroKlip leaves it in place.
Don't move it into OneDrive, Dropbox or a network folder, because syncing damages an open database.

## Back up

- **File > Back up now** writes one zip file with the database and the attachments. Do it at least
  weekly and at every month-end, and keep a copy on another drive.
- **File > Save a copy of the encryption key** saves the key. Do this once, and keep it apart from the
  backups. A backup never contains the key.

If the computer is lost, so is everything that was only on it. Turn on BitLocker (or device encryption)
too: the database file itself is not encrypted, only the sensitive numbers in it.

## Restore, or a forgotten password

`zeroklip-cli.exe`, in the same folder as `ZeroKlip.exe`, has the commands of the web version and works on
the desktop app's books. **Close ZeroKlip first**, then open a terminal:

```powershell
cd "$env:LOCALAPPDATA\Programs\ZeroKlip"
.\zeroklip-cli.exe restore "D:\Backups\zeroklip-backup-20261218-0130.zip"
.\zeroklip-cli.exe reset-password --email you@example.co.za
.\zeroklip-cli.exe verify-audit
```

To move to a new computer, install ZeroKlip there, put your saved key in `%LOCALAPPDATA%\ZeroKlip` with
the name `data.key`, restore the backup, and then start ZeroKlip.

## Move to a server later

The books are the same in both versions. Make a backup, then follow
[deploying in South Africa](deployment-south-africa.md), use your saved key as `data.key` on the server
and [restore](backup-and-restore.md) the backup there instead of running `init`.

## How it stays private

The app runs a small web server for its own window. That server listens on `127.0.0.1` only, so no other
computer can reach it, and it refuses requests made under any other name. Signing in, roles, two-step
verification, lockout and the audit trail all work as in the web version. Links to other websites open in
your normal browser.

## Build it yourself

On Windows, with Python 3.11 or newer:

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1
```

The result is in `desktop\dist`. The installer is made only if [Inno Setup](https://jrsoftware.org/isinfo.php)
is installed. To run the app from the source code without building it:

```powershell
desktop\.venv\Scripts\activate       # made by build.ps1
cd backend
python -m zeroklip.desktop
```

Run from source, it uses the same data folder as the installed app. Set `ZEROKLIP_DATA_DIR` to an empty
folder to try things without touching your real books. The other [settings](configuration.md) work too,
except the address, secure-cookie, proxy and API-documentation ones, which are fixed.

Only Windows is packaged and tested. The code has no Windows-only requirement, so
`python -m zeroklip.desktop` may also work on macOS and Linux with the system libraries that
[pywebview](https://pywebview.flowrl.com/guide/installation.html) needs.
