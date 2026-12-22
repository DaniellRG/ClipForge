#!/usr/bin/env bash
# Universal Linux package: the PyInstaller bundle that build-deb.sh left in dist/ClipForgeStudio plus install.sh.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\([^"]*\)"/\1/p' "$ROOT/backend/app/version.py")"
STAGE_ROOT="$ROOT/build/linux-tarball"
STAGE="$STAGE_ROOT/ClipForgeStudio-linux"

if [[ -z "$VERSION" || ! -x "$ROOT/dist/ClipForgeStudio/ClipForgeStudio" ]]; then
  echo "Run packaging/linux/build-deb.sh first (needs the app version and dist/ClipForgeStudio)." >&2
  exit 1
fi
rm -rf "$STAGE_ROOT"
install -d "$STAGE/app"
cp -a "$ROOT/dist/ClipForgeStudio/." "$STAGE/app/"
install -m 0755 "$ROOT/packaging/linux/install.sh" "$STAGE/install.sh"
install -m 0644 "$ROOT/packaging/linux/clipforge-studio.desktop" "$STAGE/clipforge-studio.desktop"
install -m 0644 "$ROOT/packaging/assets/clipforge.png" "$STAGE/clipforge-studio.png"
install -m 0644 "$ROOT/THIRD-PARTY-NOTICES.md" "$STAGE/THIRD-PARTY-NOTICES.md"

OUTPUT="$ROOT/dist/ClipForgeStudio-${VERSION}-linux-x86_64.tar.gz"
tar -C "$STAGE_ROOT" -czf "$OUTPUT" ClipForgeStudio-linux
echo "Built $OUTPUT"
