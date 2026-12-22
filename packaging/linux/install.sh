#!/bin/sh
# ClipForge Studio universal Linux installer. Installs for the current user only (no root):
#   app       ~/.local/opt/clipforge-studio
#   command   ~/.local/bin/clipforge-studio
#   menu      ~/.local/share/applications/clipforge-studio.desktop
# Usage: sh install.sh [--prefix DIR] [--quiet] [--uninstall]
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
PREFIX="$HOME/.local/opt/clipforge-studio"
BIN="$HOME/.local/bin"
QUIET=0
UNINSTALL=0

while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX="$2"; shift 2 ;;
    --quiet) QUIET=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
done

say() { [ "$QUIET" -eq 1 ] || echo "$@"; }
refresh_menu() {
  update-desktop-database -q "$DATA/applications" 2>/dev/null || true
  gtk-update-icon-cache -q -t -f "$DATA/icons/hicolor" 2>/dev/null || true
}

if [ "$UNINSTALL" -eq 1 ]; then
  rm -rf "$PREFIX"
  rm -f "$BIN/clipforge-studio" "$DATA/applications/clipforge-studio.desktop" \
    "$DATA/icons/hicolor/512x512/apps/clipforge-studio.png"
  refresh_menu
  say "ClipForge Studio se desinstaló. Tus proyectos en ~/ClipForgeStudioData no se tocaron."
  exit 0
fi

if [ ! -x "$HERE/app/ClipForgeStudio" ]; then
  echo "No se encontró la app junto a este instalador ($HERE/app)." >&2
  exit 1
fi

# Copy next to the target first, then swap, so a failed copy never leaves a half-installed app.
mkdir -p "$(dirname "$PREFIX")"
rm -rf "$PREFIX.new" "$PREFIX.old"
cp -a "$HERE/app/." "$PREFIX.new/"
echo "1" > "$PREFIX.new/.clipforge-tarball"
if [ -d "$PREFIX" ]; then mv "$PREFIX" "$PREFIX.old"; fi
mv "$PREFIX.new" "$PREFIX"
rm -rf "$PREFIX.old"

mkdir -p "$BIN" "$DATA/applications" "$DATA/icons/hicolor/512x512/apps"
printf '#!/bin/sh\nexec "%s/ClipForgeStudio" "$@"\n' "$PREFIX" > "$BIN/clipforge-studio"
chmod 0755 "$BIN/clipforge-studio"
cp "$HERE/clipforge-studio.png" "$DATA/icons/hicolor/512x512/apps/clipforge-studio.png"
sed "s|^Exec=.*|Exec=\"$PREFIX/ClipForgeStudio\"|" "$HERE/clipforge-studio.desktop" > "$DATA/applications/clipforge-studio.desktop"
refresh_menu

say "ClipForge Studio quedó instalado en $PREFIX."
say "Abrilo desde el menú de aplicaciones o con: clipforge-studio"
missing=""
command -v ffmpeg >/dev/null 2>&1 || missing="ffmpeg"
for lib in libwebkit2gtk-4.1.so.0 libgtk-3.so.0 libgirepository-1.0.so.1; do
  if ! (ldconfig -p 2>/dev/null | grep -q "$lib"); then missing="$missing $lib"; fi
done
if [ -n "$missing" ]; then
  say ""
  say "Faltan componentes del sistema:$missing"
  say "  Arch / Manjaro:   sudo pacman -S --needed ffmpeg gtk3 webkit2gtk-4.1 gobject-introspection-runtime"
  say "  Fedora:           sudo dnf install ffmpeg-free gtk3 webkit2gtk4.1"
  say "  Ubuntu / Debian:  sudo apt install ffmpeg libgtk-3-0 libwebkit2gtk-4.1-0"
fi
case ":$PATH:" in *":$BIN:"*) ;; *) say "Nota: $BIN no está en tu PATH; el menú de aplicaciones igual funciona." ;; esac
