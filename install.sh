#!/usr/bin/env bash
# Installs, updates or removes CloudTray for the current user.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
APP="$DATA/cloudtray"
VENV="$APP/venv"
BIN="$HOME/.local/bin/cloudtray"
AUTOSTART="$CONF/autostart/cloudtray.desktop"
LAUNCHER="$DATA/applications/cloudtray.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/cloudtray.svg"
# Qt keeps plugins in a different place on each distribution
PLUGINS=()
for f in /usr/lib/qt6/plugins/kf6/*/cloudtray_*.so /usr/lib64/qt6/plugins/kf6/*/cloudtray_*.so \
         /usr/lib/*/qt6/plugins/kf6/*/cloudtray_*.so; do
  [ -e "$f" ] && PLUGINS+=("$f")
done

UNINSTALL=0 PURGE=0 YES=0 DEPS=1 PLUGIN=1 START=1

# Messages follow the language chosen inside CloudTray and, if none, the system language (English or Spanish).
LANGCODE=en
chosen="$(tr -d '[:space:]' 2>/dev/null < "$CONF/cloudtray/language" || true)"
case "$chosen" in
  es|en) LANGCODE="$chosen" ;;
  *) case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in es*|ES*) LANGCODE=es ;; esac ;;
esac
T() { if [ "$LANGCODE" = es ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }  # T "english" "español"

usage() {
  if [ "$LANGCODE" = es ]; then
    cat <<'EOF'
Uso: ./install.sh [opciones]        (para actualizar, ejecútalo otra vez)

  --uninstall   quita CloudTray (tus carpetas, tu configuración y la nube no se tocan)
  --purge       con --uninstall, borra además la configuración de CloudTray
  --yes         responde que sí a todo
  --no-deps     no instala paquetes del sistema
  --no-plugin   no instala el menú ni los iconos de Dolphin
  --no-start    no abre la aplicación al terminar
EOF
  else
    cat <<'EOF'
Usage: ./install.sh [options]        (to update, run it again)

  --uninstall   removes CloudTray (your folders, your settings and the cloud are not touched)
  --purge       with --uninstall, also deletes CloudTray's settings
  --yes         answers yes to everything
  --no-deps     does not install system packages
  --no-plugin   does not install the Dolphin menu and icons
  --no-start    does not open the application when done
EOF
  fi
}

for arg in "$@"; do
  case "$arg" in
    --uninstall) UNINSTALL=1 ;;
    --purge) PURGE=1 ;;
    --yes|-y) YES=1 ;;
    --no-deps) DEPS=0 ;;
    --no-plugin) PLUGIN=0 ;;
    --no-start) START=0 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "$(T "Unknown option: $arg" "Opción desconocida: $arg")"; usage; exit 2 ;;
  esac
done

say()  { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m !\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m x\033[0m %s\n' "$*" >&2; exit 1; }

ask() {  # ask "question" -> 0 for yes
  [ "$YES" = 1 ] && return 0
  [ -t 0 ] || return 1
  local answer
  read -r -p "$1 $(T "[Y/n]" "[S/n]") " answer
  [[ -z "$answer" || "$answer" =~ ^[sSyY] ]]
}

stop_tray() {  # only the tray of this installation
  pkill -f "^$VENV/bin/python[0-9.]* .*cloudtray" 2>/dev/null || true
}

[ "$(id -u)" != 0 ] || die "$(T "Run it as your own user, without sudo." "Ejecútalo con tu usuario, sin sudo.")"

# ------------------------------------------------------------------ uninstall
if [ "$UNINSTALL" = 1 ]; then
  ask "$(T "Remove CloudTray? Its mounts, syncs and backups will stop." "¿Quitar CloudTray? Se detienen sus montajes, sincronizaciones y respaldos.")" || exit 0
  stop_tray
  if [ -x "$BIN" ]; then
    say "$(T "Removing the services" "Quitando los servicios")"
    "$VENV/bin/python" - <<'EOF' || warn "$(T "Not every service could be removed" "No se pudieron quitar todos los servicios")"
from cloudtray import backup, config, integration, units
for job in backup.load():
    units._systemctl("disable", "--now", job.timer)
    for name in (job.timer, job.unit):
        try:
            import os
            os.remove(f"{config.SYSTEMD_DIR}/{name}")
        except OSError:
            pass
units.uninstall(config.load())
integration.uninstall()
EOF
  fi
  if [ ${#PLUGINS[@]} -gt 0 ]; then
    if ask "$(T "Also remove the Dolphin menu and icons? (asks for your password)" "¿Quitar también el menú y los iconos de Dolphin? (pide tu contraseña)")"; then
      sudo rm -f "${PLUGINS[@]}"
    fi
  fi
  rm -f "$BIN" "$AUTOSTART" "$LAUNCHER" "$ICON" "$DATA"/icons/hicolor/scalable/emblems/cloudtray-*.svg
  rm -rf "$VENV"
  rmdir "$APP" 2>/dev/null || true
  if [ "$PURGE" = 1 ] && ask "$(T "Delete the settings and logs of CloudTray?" "¿Borrar la configuración y los registros de CloudTray?")"; then
    rm -rf "$CONF/cloudtray" "$HOME/.local/state/cloudtray" "$HOME/.cache/cloudtray"
  fi
  say "$(T "CloudTray was removed. Your folders and your files in the cloud are untouched." "CloudTray se quitó. Tus carpetas y tus archivos en la nube siguen intactos.")"
  echo "$(T "Your rclone logins are kept; remove them with: rclone config" "Los inicios de sesión de rclone se conservan; se borran con: rclone config")"
  exit 0
fi

# ------------------------------------------------------------------ install
[ -f "$SRC/pyproject.toml" ] || die "$(T "Run install.sh from the CloudTray folder." "Ejecuta install.sh desde la carpeta de CloudTray.")"
command -v systemctl >/dev/null || die "$(T "CloudTray needs systemd." "CloudTray necesita systemd.")"

if command -v pacman >/dev/null; then
  PM=pacman PACKAGES=(rclone fuse3 python-pyqt6 qt6-svg)
elif command -v apt-get >/dev/null; then
  PM=apt PACKAGES=(rclone fuse3 python3-venv python3-pyqt6 python3-pyqt6.qtsvg)
elif command -v dnf >/dev/null; then
  PM=dnf PACKAGES=(rclone fuse3 python3-pyqt6 qt6-qtsvg)
else
  PM=other PACKAGES=()
fi

installed() {
  case "$PM" in
    pacman) pacman -Qq "$1" >/dev/null 2>&1 ;;
    apt) dpkg -s "$1" >/dev/null 2>&1 ;;
    dnf) rpm -q "$1" >/dev/null 2>&1 ;;
    *) return 0 ;;
  esac
}

install_packages() {
  local auto=()
  case "$PM" in
    pacman) [ "$YES" = 1 ] && auto=(--noconfirm); sudo pacman -S --needed "${auto[@]}" "$@" ;;
    apt) [ "$YES" = 1 ] && auto=(-y); sudo apt-get install "${auto[@]}" "$@" ;;
    dnf) [ "$YES" = 1 ] && auto=(-y); sudo dnf install "${auto[@]}" "$@" ;;
  esac
}

if [ "$DEPS" = 1 ]; then
  missing=()
  for p in "${PACKAGES[@]}"; do installed "$p" || missing+=("$p"); done
  if [ "$PM" = other ]; then
    warn "$(T "Unknown distribution: install rclone, fuse3 and PyQt6 (with QtSvg) yourself." "Distribución no reconocida: instala rclone, fuse3 y PyQt6 (con QtSvg) por tu cuenta.")"
  elif [ ${#missing[@]} -gt 0 ]; then
    say "$(T "Missing packages: ${missing[*]}" "Faltan paquetes: ${missing[*]}")"
    ask "$(T "Install them now? (asks for your password)" "¿Instalarlos ahora? (pide tu contraseña)")" || die "$(T "CloudTray does not work without them." "Sin ellos CloudTray no funciona.")"
    install_packages "${missing[@]}"
  fi
  [ "$PM" = pacman ] || warn "$(T "CloudTray has only been tested on Arch/CachyOS." "CloudTray solo se ha probado en Arch/CachyOS.")"
fi

command -v python3 >/dev/null || die "$(T "Python 3 is missing." "Falta Python 3.")"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "$(T "Python 3.11 or newer is needed." "Se necesita Python 3.11 o superior.")"
python3 -c 'import PyQt6.QtWidgets, PyQt6.QtSvg' 2>/dev/null || die "$(T "PyQt6 with QtSvg is missing." "Falta PyQt6 con QtSvg.")"
command -v rclone >/dev/null || die "$(T "rclone is missing." "Falta rclone.")"

rclone_version() { rclone version | sed -n '1s/^rclone v\([0-9]*\.[0-9]*\).*/\1/p'; }
too_old() { [ -n "$1" ] && [ "$(printf '1.66\n%s\n' "$1" | sort -V | head -n1)" != 1.66 ]; }

official_rclone() {  # the .deb or .rpm published by rclone.org, checked against its SHA256SUMS
  local kind="$1" dir file
  dir="$(mktemp -d)"
  file="$(CT_LANG="$LANGCODE" python3 - "$dir" "$kind" <<'EOF'
import hashlib, os, platform, sys, urllib.request
folder, kind = sys.argv[1], sys.argv[2]
arch = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "installer"}), timeout=120).read()
version = get("https://downloads.rclone.org/version.txt").decode().split()[-1]
name = f"rclone-{version}-linux-{arch}.{kind}"
data = get(f"https://downloads.rclone.org/{version}/{name}")
sums = get(f"https://downloads.rclone.org/{version}/SHA256SUMS").decode()
if f"{hashlib.sha256(data).hexdigest()}  {name}" not in sums:
    sys.exit("la descarga no coincide con su suma de verificación" if os.environ.get("CT_LANG") == "es"
             else "the download does not match its checksum")
with open(f"{folder}/{name}", "wb") as f:
    f.write(data)
print(f"{folder}/{name}")
EOF
)" || return 1
  chmod 755 "$dir"
  install_packages "$file"
  rm -rf "$dir"
}

version="$(rclone_version)"
if too_old "$version"; then
  warn "$(T "Your distribution ships rclone $version and CloudTray needs 1.66 or newer." "Tu distribución trae rclone $version y CloudTray necesita 1.66 o superior.")"
  kind=""
  [ "$PM" = apt ] && kind=deb
  [ "$PM" = dnf ] && kind=rpm
  if [ -n "$kind" ] && [ "$DEPS" = 1 ] && ask "$(T "Install the official rclone from rclone.org? (asks for your password)" "¿Instalar el rclone oficial de rclone.org? (pide tu contraseña)")"; then
    official_rclone "$kind" || die "$(T "Could not install it. Do it by hand: https://rclone.org/install/" "No se pudo instalar. Hazlo a mano: https://rclone.org/install/")"
    hash -r
    version="$(rclone_version)"
  fi
  too_old "$version" && die "$(T "rclone 1.66 or newer is needed: https://rclone.org/install/" "Se necesita rclone 1.66 o superior: https://rclone.org/install/")"
fi

say "$(T "Installing CloudTray" "Instalando CloudTray")"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --quiet --disable-pip-version-check --force-reinstall --no-deps "$SRC"
mkdir -p "$(dirname "$BIN")" "$(dirname "$AUTOSTART")" "$(dirname "$LAUNCHER")" "$(dirname "$ICON")"
ln -sfn "$VENV/bin/cloudtray" "$BIN"
sed "s|^Exec=.*|Exec=$BIN|" "$SRC/packaging/cloudtray.desktop" > "$AUTOSTART"
cp "$AUTOSTART" "$LAUNCHER"
cp "$SRC/cloudtray/assets/cloudtray.svg" "$ICON"

if [ "$PLUGIN" = 1 ] && command -v dolphin >/dev/null; then
  if ask "$(T "Install the Dolphin menu and icons? (it compiles and asks for your password)" "¿Instalar el menú y los iconos de Dolphin? (compila y pide tu contraseña)")"; then
    case "$PM" in
      pacman) BUILD=(base-devel qt6-base kio) ;;
      apt) BUILD=(g++ make qt6-base-dev libkf6kio-dev libkf6coreaddons-dev) ;;
      dnf) BUILD=(gcc-c++ make qt6-qtbase-devel kf6-kio-devel kf6-kcoreaddons-devel) ;;
      *) BUILD=() ;;
    esac
    need=()
    for p in "${BUILD[@]}"; do installed "$p" || { [ "$PM" = pacman ] && pacman -Qg "$p" >/dev/null 2>&1; } || need+=("$p"); done
    [ ${#need[@]} -eq 0 ] || install_packages "${need[@]}" || warn "$(T "Could not install the packages needed to build it" "No se pudieron instalar los paquetes para compilar")"
    say "$(T "Building the Dolphin plugin" "Compilando el plugin de Dolphin")"
    if make -C "$SRC/plugin" clean all >/dev/null && sudo make -C "$SRC/plugin" install; then
      "$BIN" install-integration >/dev/null
      echo "$(T "Close Dolphin and open it again to see the menu." "Cierra Dolphin y vuelve a abrirlo para ver el menú.")"
    else
      warn "$(T "Could not install the plugin. The application works the same; see plugin/README.md" "No se pudo instalar el plugin. La aplicación funciona igual; mira plugin/README.md")"
    fi
  fi
fi

if [ -f "$CONF/cloudtray/config.toml" ]; then
  say "$(T "Updating the services of your clouds" "Actualizando los servicios de tus nubes")"
  "$BIN" install-units >/dev/null || warn "$(T "Check your clouds from the panel" "Revisa tus nubes desde el panel")"
fi

if [ "$START" = 1 ] && [ -n "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]; then
  stop_tray
  sleep 1
  setsid -f "$BIN" >/dev/null 2>&1
  say "$(T "Done. CloudTray is in the system tray." "Listo. CloudTray está en la bandeja del sistema.")"
else
  say "$(T "Done. Open it with: $BIN" "Listo. Ábrelo con: $BIN")"
fi
