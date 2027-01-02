# ZeroKlip for Android

This folder turns ZeroKlip into an Android app: the same engine (`backend/`) and the same pages (`frontend/`), without a server.
How to install and use it is in [docs/admin/android.md](../docs/admin/android.md).

## How it works

| Part | Where | What it does |
|---|---|---|
| The engine | `backend/zeroklip`, unchanged | Runs inside the app with Python 3.11, through [Chaquopy](https://chaquo.com/chaquopy) |
| The phone's side of it | `app/src/main/python` | Answers the pages' requests without a network port, keeps the sign-in cookie, makes and restores backups, and replaces the `cryptography` package with Android's own AES |
| The pages | `frontend/`, built with `npm run android` | Made for the web view of phones from 2019 (Chromium 74) |
| The first page | `app/src/main/pages` | New books, or books from a backup, and what a web view needs to behave like a browser |
| The app around them | `app/src/main/java` | The window, files, sharing, printing, the back button and the screen lock. Besides Chaquopy it only uses AndroidX Webkit, to keep the web view off the internet. It works without Google's or Huawei's services |

The web view only ever shows the app's own pages, under `https://zeroklip.invalid/`, a name that can't exist on the internet. Everything it asks
for is answered inside the app (`Pages.kt`).

## Build it

You need Python 3.11, Node.js 20 or newer, JDK 17, and the Android SDK with platform 37.2, build tools 36 and the NDK. For the two parts written in Rust
you also need [Rust](https://rustup.rs) with `rustup target add aarch64-linux-android armv7-linux-androideabi x86_64-linux-android`.

```bash
py -3.11 android/wheels.py                     # the Python packages, checked against their SHA-256 (about 5 minutes)
cd frontend && npm ci && npm run android       # the pages
cd ../android && ./gradlew :app:assembleDebug  # the app
```

Add `-Pcomputer` to the last command for a virtual phone on a computer.

## Test it

`backend/tests/test_phone.py` tests the phone's side of the engine on a computer: set-up, sign-in, who may take books off the phone, and moving books
between a phone and a computer in both directions.

## Release it

Raise `versionCode` and `versionName` in `app/build.gradle.kts`, and run `android\release.ps1`. It tests, builds, checks what the finished file may do, and puts
it in `android/release/<version>`.

Releases are signed with a key that is not in this repository. Its place is in `android/keystore.properties`, which git ignores:

```properties
storeFile=C\:/Users/you/your-key/your-key.p12
storePassword=...
keyAlias=...
```

Phones only accept an update that is signed with the same key, so keep two copies of it. Without that file, the app is signed with the test key of your computer.
The certificate of the releases on GitHub has this SHA-256 fingerprint:

```
F0:37:D2:DA:2D:6A:D4:C8:38:80:5B:16:E2:AD:65:40:C6:38:0E:71:F5:D0:D0:D8:2D:40:80:32:84:69:12:55
```
