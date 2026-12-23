# Pillow security build for Termux

This repository pins Pillow to the immutable upstream security-fix commit:

- Upstream repository: https://github.com/python-pillow/Pillow
- Fix commit: `f1d7ae17507a9131ee5f7599dd045a6ef4d40e08`
- Upstream fix: https://github.com/python-pillow/Pillow/pull/10641
- Advisory: https://github.com/advisories/GHSA-rr9w-vmjp-9cg9

The fix addresses the signed 32-bit `INT32_MIN / -1` and `INT32_MIN % -1` overflow in Pillow ImageMath. The project includes direct regression tests for both operations.

## Why not install the current Termux binary package?

The current official Termux `python-pillow` build recipe pins Pillow 13.0.0, which is within the affected range in the advisory. Do not treat that package as the patched build until the Termux recipe moves to a fixed upstream release/commit.

## Termux build prerequisites

Pillow's official Android/Termux build instructions list Python, the NDK sysroot, Clang, Make, and libjpeg-turbo. This application also accepts WebP images, so libwebp is included. zlib is needed for PNG support.

On a Termux installation where these packages are not already present, the documented prerequisite command is:

```bash
pkg install -y python ndk-sysroot clang make libjpeg-turbo libwebp zlib
```

Do not run this command as part of an unattended bridge task: it installs packages and requires the device owner's approval.

## Build the pinned source

From the repository root, after prerequisites are available:

```bash
python -m pip install --no-cache-dir -r requirements.txt -c constraints-ci.txt
```

The requirements file pins the exact upstream commit; it does not track a moving branch or an unverified third-party wheel.

## Verify the build and security regression

Run the focused regression module:

```bash
python -m unittest discover -s tests -p 'test_pillow_cve_2026_137940.py' -v
```

It checks both upstream overflow operations and verifies the Game Vision input path rejects a crafted TIFF before pixel decoding.

Then run the complete project test suite using the repository's documented CI workflow. A successful Linux CI build is not proof of Android ARM64 compatibility; a device-native Termux build and test run must still be recorded before this dependency is declared device-validated.

## Current validation boundary

- Python 3.12, 3.13, and 3.14 are checked in GitHub Actions.
- The exact upstream source commit is immutable and auditable.
- Android/Termux ARM64 runtime validation is still required.
- No Termux package installation, Bridge V2 restart, launcher edit, or Bridge V3 deployment is performed by this document.
