# Android app

The Android app is ZeroKlip on a phone or tablet. It has every feature of the other versions, and it suits
one person who keeps the books on that device. Your books are in the app and nowhere else: there is no
account, no cloud and no server, and it also works without a connection.

Choose the [web version](installation.md) instead if several people work in the books, or if you want to
reach the same books from a phone and a computer. Books in the Android app and in the
[desktop app](desktop.md) are separate, and don't keep each other up to date.

## What it needs

- Android 7 or newer, on a phone or tablet with an ARM processor (nearly all of them), and about 100 MB of free space.
- *Android System WebView* (or *Chrome*) 74 or newer. Phones update it through their app store. If yours is
  older, ZeroKlip says so when it starts.
- No Google services, so it also runs on **Huawei and Honor** phones with EMUI, HarmonyOS 2 to 4 or MagicOS. It does
  not run on HarmonyOS 5 (also called HarmonyOS NEXT), which can't run Android apps at all.

## Install

1. Download `ZeroKlip-android-<version>.apk` from the [releases page](https://github.com/UzairJones/ZeroKlip/releases) on
   the phone itself, and open it. Some browsers first ask whether you want to keep this type of file.
2. Android asks whether this browser or file manager may install apps. Allow it, then choose **Install**. On an older phone, go
   back first, and open the file again if nothing happens. You can switch it off again afterwards.
3. Your phone may warn that it doesn't know the app, because it isn't from an app store. If the file came from that page, install
   it anyway. The release notes list its SHA-256 checksum.
4. **On a Huawei phone**, *Pure mode* may stop the installation. Switch it off under **Settings > System & updates > Pure mode**
   (on some phones **Settings > Security > Pure mode**), install ZeroKlip, and switch it on again if you like.

The app can use the internet only because ZeroKlip can [email documents](../guides/03-sales.md) through your own mail server. It
asks for no other permission.

## Start, or bring your books

The first start gives you two choices:

- **Start new books** asks for your company and your sign-in. Then **save the encryption key** when it offers to, somewhere other
  than this phone.
- **Bring my books from a backup** puts books from another phone or a computer here. It needs the backup and the encryption key that
  belongs to it, and checks both before it changes anything.

## Move your books

A backup works in every version of ZeroKlip. Take the backup and the key to the other device, and then work on only one of them: changes
made on both can't be put together again.

- **From the desktop app to a phone:** in the desktop app, choose **File > Back up now** and **File > Save a copy of the encryption
  key**. Put both files on the phone, and choose **Bring my books from a backup** at the first start.
- **From a phone to the desktop app:** under **Administration > This phone**, choose **Back up now** and **Save the key**. On the computer,
  follow [Restore](desktop.md#restore-or-a-forgotten-password).
- **On a phone that already has books:** make a backup of those first if you need them. Then clear the app under **Android settings > Apps >
  ZeroKlip > Storage > Clear data**, which deletes the books on the phone, and open ZeroKlip again.

Send the key another way than the backup. Whoever has both can read everything.

## Back up

**Administration > This phone > Back up now** writes one zip file with the database and the attachments, to a place that you choose: the
phone's own storage, a memory card, or a drive app. Do it at least weekly and at every month-end, and keep a copy away from the
phone. The dashboard reminds you when the last backup is more than two weeks old.

If the phone is lost, or you remove the app, so is everything that was only on it. Android's own backup to Google or Huawei leaves
ZeroKlip out on purpose, because books with ID and bank numbers don't belong there.

## A forgotten password

Choose **Forgotten your password?** on the sign-in page. ZeroKlip asks for the screen lock of the phone, and then lets you choose a new
password. So everybody who can unlock the phone can open the books: use a screen lock that only you know. It is noted in the audit trail.

## Update

Install the newer APK over the old one. Your books stay. The app doesn't look for updates itself: **Administration > This phone > Source and
updates** opens the releases page. Android only accepts an update that was signed with the same key as the app you have, so a copy by
someone else can't replace it.

The SARS tax tables are part of the app. After the Budget in February you need a newer version for the payroll of the new tax year, which starts on
1 March. Until you have it, payroll refuses to run for that year, rather than use the old figures.

## How it stays private

- The books are in the app's own folder, which other apps can't open, and which Android encrypts together with the rest of the phone. ID, tax
  and bank numbers are encrypted again with the key of ZeroKlip.
- Nothing listens on the network. The pages get their answers inside the app, and the sign-in is kept where the pages can't read it.
- Documents leave the app only when you share, save, print or email them.
- Signing in, roles, two-step verification, lockout and the audit trail all work as in the web version.

## Build it yourself

See [android/README.md](https://github.com/UzairJones/ZeroKlip/blob/main/android/README.md).

Tested on virtual phones with Android 7, 10, 11, 12 and 16, with and without Google services. It was not tested on a real Huawei phone.
