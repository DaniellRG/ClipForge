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

# The desktop stack (GTK, WebKitGTK and everything they link to) must come from the user's distro. Copies from the
# Ubuntu build machine shadow newer system libraries: on Arch, WebKit's libavif then misses a libsharpyuv symbol and
# the app cannot start. Drop every library in that closure, plus the C++ runtime, from the bundle.
LIBDIR="$(dirname "$(ldconfig -p | awk '/libwebkit2gtk-4\.1\.so\.0 /{print $NF; exit}')")"
SYSTEM_LIBS="$(ldd "$LIBDIR/libwebkit2gtk-4.1.so.0" "$LIBDIR/libgtk-3.so.0" | awk '/=>/{print $1}' | sort -u)"
removed=0
for lib in $SYSTEM_LIBS libwebkit2gtk-4.1.so.0 libjavascriptcoregtk-4.1.so.0 libgtk-3.so.0 libgdk-3.so.0 \
           libstdc++.so.6 libgcc_s.so.1; do
  for found in "$STAGE/app/_internal/$lib" "$STAGE/app/$lib"; do
    if [[ -e "$found" ]]; then rm -f "$found"; removed=$((removed + 1)); echo "system library left to the distro: $lib"; fi
  done
done
echo "Removed $removed bundled system libraries"
install -m 0755 "$ROOT/packaging/linux/install.sh" "$STAGE/install.sh"
install -m 0644 "$ROOT/packaging/linux/clipforge-studio.desktop" "$STAGE/clipforge-studio.desktop"
install -m 0644 "$ROOT/packaging/assets/clipforge.png" "$STAGE/clipforge-studio.png"
install -m 0644 "$ROOT/THIRD-PARTY-NOTICES.md" "$STAGE/THIRD-PARTY-NOTICES.md"

OUTPUT="$ROOT/dist/ClipForgeStudio-${VERSION}-linux-x86_64.tar.gz"
tar -C "$STAGE_ROOT" -czf "$OUTPUT" ClipForgeStudio-linux
echo "Built $OUTPUT"
