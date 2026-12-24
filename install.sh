#!/bin/sh
# Install Ducat for the current user (menu entry, icon, `ducat` command). No root needed.
#   ./install.sh            install or update
#   ./install.sh --uninstall
set -eu

APP_ID=io.github.crimsonmac.Ducat
repo="$(cd "$(dirname "$0")" && pwd)"
data_home="${XDG_DATA_HOME:-${HOME:?}/.local/share}"
config_home="${XDG_CONFIG_HOME:-${HOME:?}/.config}"
app_dir="${HOME:?}/.local/lib/ducat"
bin_dir="${HOME:?}/.local/bin"
apps_dir="$data_home/applications"
icon_dir="$data_home/icons/hicolor/scalable/apps"

refresh_menu() {
    if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true; fi
    if command -v update-desktop-database >/dev/null; then update-desktop-database -q "$apps_dir" 2>/dev/null || true; fi
}

if [ "${1:-}" = "--uninstall" ]; then
    rm -rf "${app_dir:?}/ducat" "${app_dir:?}/bin"
    rmdir "${app_dir:?}" 2>/dev/null || true
    rm -f "${bin_dir:?}/ducat"
    rm -f "${apps_dir:?}/${APP_ID:?}.desktop"
    rm -f "${icon_dir:?}/${APP_ID:?}.svg"
    rm -f "${config_home:?}/autostart/${APP_ID:?}.desktop"
    refresh_menu
    echo "Removed. Your settings and mission history stay in ~/.config/ducat and ~/.local/share/ducat."
    exit 0
fi

if ! command -v python3 >/dev/null || ! python3 -c "import sys; sys.exit(sys.version_info < (3, 10))"; then
    echo "Ducat needs Python 3.10 or later."
    exit 1
fi
if ! python3 -c "import PyQt6.QtWidgets, PyQt6.QtNetwork, PyQt6.QtSvg" 2>/dev/null; then
    echo "Ducat needs PyQt6. Install it with:"
    if command -v pacman >/dev/null; then echo "  sudo pacman -S --needed python-pyqt6 qt6-svg"
    elif command -v apt >/dev/null; then echo "  sudo apt install python3-pyqt6 python3-pyqt6.qtsvg"
    elif command -v dnf >/dev/null; then echo "  sudo dnf install python3-pyqt6"
    else echo "  your package manager (the package is usually called python3-pyqt6)"
    fi
    echo "Then run ./install.sh again."
    exit 1
fi

mkdir -p "$app_dir" "$bin_dir" "$apps_dir" "$icon_dir"
rm -rf "${app_dir:?}/ducat" "${app_dir:?}/bin"
cp -r "$repo/ducat" "$repo/bin" "$app_dir/"
python3 -m compileall -qf "$app_dir/ducat" || true
chmod +x "$app_dir/bin/ducat"
ln -sf "$app_dir/bin/ducat" "$bin_dir/ducat"
install -m644 "$repo/ducat/resources/$APP_ID.svg" "$icon_dir/$APP_ID.svg"
sed "s|@EXEC@|\"$bin_dir/ducat\"|" "$repo/packaging/linux/$APP_ID.desktop" > "$apps_dir/$APP_ID.desktop"
refresh_menu

echo "Installed. Start Ducat from the app menu, or run: ducat"
case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) echo "Note: $bin_dir is not in your PATH, so the command only works as $bin_dir/ducat." ;;
esac
