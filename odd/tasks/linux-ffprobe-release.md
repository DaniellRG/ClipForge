# Feature: Linux FFprobe compatibility release
Objective: publish the Linux FFprobe environment fix so the CachyOS user can update, then integrate the release candidate into `main`.
Branch: `fix/linux-child-env` → `main` · Delivery: `ask-on-risk` · Runner: focused Python test plus Ubuntu/Arch GitHub Actions smoke checks.

## Specs

### S1 — Fix system FFmpeg subprocesses on Linux without changing Windows
The user asked: “mira en linux, arregla en todo en windows y linux todo que todo”. The screenshot reports `/usr/bin/ffprobe` cannot load `libxml2.so.2`. Restore the original system library path for subprocesses only in frozen Linux builds, so the distro FFmpeg does not inherit PyInstaller's bundled library path. Keep Windows behavior unchanged. Check: `backend/tests/test_child_env.py`; Arch CI imports a media file through the installed app and requires its import job to finish successfully.

### S2 — Publish the correction for CachyOS
The user asked: “Sí, publica esa corrección en GitHub para poder actualizarlo en CachyOS.” The user also previously said: “si dale, publica la 1.0.15 y pasala a main”. Publish the Linux 1.0.15 packages, then integrate the correction and release metadata into `main`. Check: Linux release assets exist, universal tarball installer smoke passes on Arch, and the pushed `main` README/version point to the published package.

## Tasks

- T1 — S1; inline; in progress; existing child environment fix and cross-platform tests; commit `b9cf6ad`.
- T2 — S2; inline; in progress; prepare 1.0.15 release metadata, package, and publish after native review and verification.
- T3 — S2; inline; pending; merge the verified release candidate into `main` after Linux CI succeeds.

## Log

### L1 — User request
“Sí, publica esa corrección en GitHub para poder actualizarlo en CachyOS.”

### L2 — Findings
`main` is at v1.0.14. The Linux fix in `fix/linux-child-env` restores `LD_LIBRARY_PATH_ORIG` for child processes only when the app is frozen on Linux; the Windows guard is unchanged. The branch also adds an Arch import smoke check. Release metadata initially still pointed at 1.0.14.

### L3 — Release preparation
Updated the version to 1.0.15, Linux README package URLs, and the changelog; added `release-notes/1.0.15.md`. The focused child environment test passed (4 tests). Native review, independent verification, Linux CI build/Arch smoke, release publication, and main integration remain pending.
