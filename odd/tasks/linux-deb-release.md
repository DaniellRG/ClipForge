# Feature: Linux `.deb` distribution
Objective: build and publish a Linux desktop package users can install from the terminal, while leaving `main` unchanged.
Branch: `feat/desktop-release` · Delivery: `ask-on-risk` · Runner: Ubuntu 24.04 GitHub Actions build and package smoke checks.

## Specs

### S1 — Build an installable Linux package
The user asked: “prepara el paquete .deb para Linux”. Build a `.deb` for the supported Ubuntu/Debian desktop dependencies, install the application launcher and desktop entry, and make the package uninstallable through the system package manager. Check: Linux package build succeeds; inspect package metadata and contents; install it in a clean Ubuntu environment and confirm the launcher and application files are installed.

### S2 — Publish terminal installation instructions
The user asked: “súbelo a GitHub para instalarlo desde la terminal”. Publish the Linux package in the `DaniellRG/ClipForge` GitHub repository and provide commands that download and install the exact package. Preserve the existing `main` branch. Use a Linux prerelease so the existing Windows updater’s stable-release feed does not point Windows users at a release without a Windows installer. Check: GitHub release asset exists and the documented URL matches it.

## Tasks

- T1 — S1; inline; in progress; package prerequisites now include GTK/PyGObject build dependencies; build verification is pending CI.
- T2 — S1-S2; inline; in progress; added a tag-triggered Ubuntu 24.04 build, package inspection/install smoke check, prerelease publishing and terminal install instructions.
- T3 — S2; inline; pending; push the feature branch, trigger the Linux prerelease build, verify its result and asset, and confirm `main` is unchanged.

## Log

### L1 — Original request
“prepara el paquete .deb para Linux y súbelo a GitHub para instalarlo desde la terminal”

### L2 — Initial findings
The current branch is `feat/desktop-release`; `main` remains at its existing upstream commit. The repository has a Linux package build script, but local Ubuntu 26.04 in WSL cannot complete `apt-get update` in this environment. The GitHub CLI session is authenticated as `DaniellRG`, and the latest stable release is v1.0.2. A prerelease tag `linux-v1.0.2` avoids changing the stable release feed used by the Windows updater.

### L3 — Implementation
Updated the Debian build dependencies and venv to expose the system GTK bindings, added a GitHub Actions workflow that builds and installs the package on Ubuntu 24.04 before creating a Linux prerelease, and replaced the README Linux instructions with terminal download/install commands. Local verification so far: Python modules compile, shell scripts pass `bash -n`, and `git diff --check` passes. Full `.deb` build/install validation remains pending in CI.
