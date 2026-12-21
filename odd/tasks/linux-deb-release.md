# Feature: Linux `.deb` distribution
Objective: build and publish a Linux desktop package users can install from the terminal, while leaving `main` unchanged.
Branch: `feat/desktop-release` · Delivery: `ask-on-risk` · Runner: Ubuntu 24.04 GitHub Actions build and package smoke checks.

## Specs

### S1 — Build an installable Linux package while preserving Windows
The user asked: “prepara el paquete .deb para Linux”. The user clarified: “ojo yo quiero que sea compatible con las 2 plataforma tanto windows como linux”. Build a `.deb` for the supported Ubuntu/Debian desktop dependencies, install the application launcher and desktop entry, and make the package uninstallable through the system package manager. Keep the Windows installer/build path working. Check: Linux package build succeeds; inspect package metadata and contents; install it in a clean Ubuntu environment and confirm the launcher and application files are installed; preserve the existing Windows installer configuration and Windows WebView2 path.

### S2 — Publish terminal installation instructions
The user asked: “súbelo a GitHub para instalarlo desde la terminal”. Publish the Linux package in the `DaniellRG/ClipForge` GitHub repository and provide commands that download and install the exact package. Preserve the existing `main` branch. Use a Linux prerelease so the existing Windows updater’s stable-release feed does not point Windows users at a release without a Windows installer. Check: GitHub release asset exists and the documented URL matches it.

## Tasks

- T1 — S1; inline; complete; CPU-only Torch `2.14.0` is pinned before AI requirements in both Linux setup paths; the package size guard is active; commits `146ae0b`, `e8960ac`.
- T2 — S1-S2; inline; complete; GitHub Actions built a 355,966,360-byte `.deb`, installed it on Ubuntu 24.04, and passed the launcher/package smoke checks; commits `e4adb34`, `e8960ac`.
- T3 — S2; inline; complete; prerelease `linux-v1.0.2-build2` published the matching package asset; `main` remains unchanged; commit `e8960ac`.

## Log

### L1 — Original request
“prepara el paquete .deb para Linux y súbelo a GitHub para instalarlo desde la terminal”

### L2 — Initial findings
The current branch is `feat/desktop-release`; `main` remains at its existing upstream commit. The repository has a Linux package build script, but local Ubuntu 26.04 in WSL cannot complete `apt-get update` in this environment. The GitHub CLI session is authenticated as `DaniellRG`, and the latest stable release is v1.0.2. A prerelease tag `linux-v1.0.2` avoids changing the stable release feed used by the Windows updater.

### L3 — Implementation
Updated the Debian build dependencies and venv to expose the system GTK bindings, added a GitHub Actions workflow that builds and installs the package on Ubuntu 24.04 before creating a Linux prerelease, and replaced the README Linux instructions with terminal download/install commands. Local verification so far: Python modules compile, shell scripts pass `bash -n`, and `git diff --check` passes. Full `.deb` build/install validation remains pending in CI.

### L4 — Verification blocker
After native review approval, the independent verifier could not create scratch copies: both attempts failed because Windows `tar.exe` reported a damaged archive. It ran no probes, so S1 and S2 remain unverified. Do not publish until independent verification and the Ubuntu package build/install check complete.

### L5 — User platform clarification and correction
The user said: “ojo yo quiero que sea compatible con las 2 plataforma tanto windows como linux”. Verified the existing Windows Inno Setup configuration and the platform-specific WebView2/GTK selection. The verifier confirmed the scripts are stored as non-executable Git files; changed the workflow to run `bash packaging/linux/build-deb.sh` and the README fallback to run `bash run-linux.sh`. The Windows mutex test was blocked because the installed ClipForge Studio process was already running and held its named mutex; the other seven desktop tests passed.

### L6 — First CI build findings
The Ubuntu runner successfully built a 2,666,119,254-byte `.deb`, but installation failed because `apt-get install` received `dist/file.deb` instead of `./dist/file.deb`. Build logs showed `requirements-ai.txt` resolved default PyTorch plus CUDA packages through Argos/Stanza. Preinstall the official CPU-only Torch wheel, reject packages larger than 1 GiB, and use a new prerelease tag `linux-v1.0.2-build2` because the first tag already exists remotely.

### L7 — Retry published
Pinned the available CPU-only `torch==2.14.0` wheel in both Linux setup paths. Independent structural verification confirmed the package workflow, local apt path, size guard, release tag, and preserved Windows installer/platform startup. GitHub Actions run `50882993446` passed all steps, including Ubuntu package installation. Published `ClipForgeStudio_1.0.2_amd64.deb` (355,966,360 bytes; SHA-256 `e77cf0d1206cb425a93bda5b6bd1645eb97b61e665f12744d7dc881cd7dfb7aa`) at `https://github.com/DaniellRG/ClipForge/releases/download/linux-v1.0.2-build2/ClipForgeStudio_1.0.2_amd64.deb`. Branch `feat/desktop-release` is pushed; `main` and `origin/main` remain at `31b11b910703548f351924f7b6dcd6fd4ab423ae`.
