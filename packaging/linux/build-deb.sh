#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\([^"]*\)"/\1/p' "$ROOT/backend/app/version.py")"
ARCH="$(dpkg --print-architecture)"
VENV="$ROOT/.venv-linux-build"
BUILD="$ROOT/build/linux-deb"
APPDIR="$BUILD/root"

if [[ -z "$VERSION" ]]; then
  echo "Could not read app version" >&2
  exit 1
fi
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev build-essential patchelf \
  pkg-config libcairo2-dev libgirepository1.0-dev python3-gi python3-gi-cairo \
  libgtk-3-0 libwebkit2gtk-4.1-0 libgirepository-1.0-1 gir1.2-gtk-3.0 gir1.2-webkit2-4.1 \
  ffmpeg dpkg-dev

python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --upgrade pip
# Argos Translate depends on Stanza/Torch. Use the official CPU wheel so a desktop editor does not bundle CUDA runtimes.
"$VENV/bin/pip" install --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple "torch==2.14.0"
"$VENV/bin/pip" install -r "$ROOT/requirements-linux.txt"
# Debian's python3-setuptools strips the libraries pkg_resources vendors (platformdirs, jaraco, ...), so the frozen
# app died at start-up in pyi_rth_pkgres. A PyPI setuptools inside the venv ships them.
"$VENV/bin/pip" install --upgrade "setuptools>=70,<81" platformdirs

cd "$ROOT"
"$VENV/bin/pyinstaller" --noconfirm --clean --onedir --name ClipForgeStudio \
  --paths "$ROOT/backend" --add-data "$ROOT/backend/app/static:app/static" \
  --add-data "$ROOT/backend/app/models:app/models" --add-data "$ROOT/packaging/assets/clipforge.png:packaging/assets" \
  --add-data "$ROOT/THIRD-PARTY-NOTICES.md:." --hidden-import app.desktop --hidden-import app.main \
  --hidden-import app.updates --hidden-import app.version --hidden-import app.av_stub --hidden-import app.argos_compat --hidden-import app.packs --hidden-import app.giphy \
  --hidden-import webview --hidden-import webview.platforms.gtk --collect-all flask --collect-all waitress \
  --collect-all numpy --collect-all cv2 --collect-all faster_whisper --collect-all ctranslate2 \
  --collect-all yt_dlp --collect-all argostranslate backend/desktop_entry.py

rm -rf "$APPDIR"
install -d "$APPDIR/opt/clipforge-studio" "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" \
  "$APPDIR/usr/share/icons/hicolor/512x512/apps" "$APPDIR/DEBIAN"
cp -a "$ROOT/dist/ClipForgeStudio/." "$APPDIR/opt/clipforge-studio/"
install -m 0644 "$ROOT/packaging/assets/clipforge.png" "$APPDIR/usr/share/icons/hicolor/512x512/apps/clipforge-studio.png"
install -m 0644 "$ROOT/packaging/linux/clipforge-studio.desktop" "$APPDIR/usr/share/applications/clipforge-studio.desktop"
install -m 0755 "$ROOT/packaging/linux/clipforge-studio-launcher" "$APPDIR/usr/bin/clipforge-studio"
sed "s/@VERSION@/$VERSION/; s/@ARCH@/$ARCH/" "$ROOT/packaging/linux/control.in" > "$APPDIR/DEBIAN/control"
sed "s/@VERSION@/$VERSION/" "$ROOT/packaging/linux/postinst.in" > "$APPDIR/DEBIAN/postinst"
chmod 0755 "$APPDIR/DEBIAN/postinst"

OUTPUT="$ROOT/dist/ClipForgeStudio_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$APPDIR" "$OUTPUT"
echo "Built $OUTPUT"
