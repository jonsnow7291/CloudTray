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

usage() {
  cat <<'EOF'
Uso: ./install.sh [opciones]        (para actualizar, ejecútalo otra vez)

  --uninstall   quita CloudTray (tus carpetas, tu configuración y la nube no se tocan)
  --purge       con --uninstall, borra además la configuración de CloudTray
  --yes         responde que sí a todo
  --no-deps     no instala paquetes del sistema
  --no-plugin   no instala el menú ni los iconos de Dolphin
  --no-start    no abre la aplicación al terminar
EOF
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
    *) echo "Opción desconocida: $arg"; usage; exit 2 ;;
  esac
done

say()  { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m !\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m x\033[0m %s\n' "$*" >&2; exit 1; }

ask() {  # ask "question" -> 0 for yes
  [ "$YES" = 1 ] && return 0
  [ -t 0 ] || return 1
  local answer
  read -r -p "$1 [S/n] " answer
  [[ -z "$answer" || "$answer" =~ ^[sSyY] ]]
}

stop_tray() {  # only the tray of this installation
  pkill -f "^$VENV/bin/python[0-9.]* .*cloudtray" 2>/dev/null || true
}

[ "$(id -u)" != 0 ] || die "Ejecútalo con tu usuario, sin sudo."

# ------------------------------------------------------------------ uninstall
if [ "$UNINSTALL" = 1 ]; then
  ask "¿Quitar CloudTray? Se detienen sus montajes, sincronizaciones y respaldos." || exit 0
  stop_tray
  if [ -x "$BIN" ]; then
    say "Quitando los servicios"
    "$VENV/bin/python" - <<'EOF' || warn "No se pudieron quitar todos los servicios"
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
    if ask "¿Quitar también el menú y los iconos de Dolphin? (pide tu contraseña)"; then
      sudo rm -f "${PLUGINS[@]}"
    fi
  fi
  rm -f "$BIN" "$AUTOSTART" "$LAUNCHER" "$ICON" "$DATA"/icons/hicolor/scalable/emblems/cloudtray-*.svg
  rm -rf "$VENV"
  rmdir "$APP" 2>/dev/null || true
  if [ "$PURGE" = 1 ] && ask "¿Borrar la configuración y los registros de CloudTray?"; then
    rm -rf "$CONF/cloudtray" "$HOME/.local/state/cloudtray" "$HOME/.cache/cloudtray"
  fi
  say "CloudTray se quitó. Tus carpetas y tus archivos en la nube siguen intactos."
  echo "Los inicios de sesión de rclone se conservan; se borran con: rclone config"
  exit 0
fi

# ------------------------------------------------------------------ install
[ -f "$SRC/pyproject.toml" ] || die "Ejecuta install.sh desde la carpeta de CloudTray."
command -v systemctl >/dev/null || die "CloudTray necesita systemd."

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
    warn "Distribución no reconocida: instala rclone, fuse3 y PyQt6 (con QtSvg) por tu cuenta."
  elif [ ${#missing[@]} -gt 0 ]; then
    say "Faltan paquetes: ${missing[*]}"
    ask "¿Instalarlos ahora? (pide tu contraseña)" || die "Sin ellos CloudTray no funciona."
    install_packages "${missing[@]}"
  fi
  [ "$PM" = pacman ] || warn "CloudTray solo se ha probado en Arch/CachyOS."
fi

command -v python3 >/dev/null || die "Falta Python 3."
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Se necesita Python 3.11 o superior."
python3 -c 'import PyQt6.QtWidgets, PyQt6.QtSvg' 2>/dev/null || die "Falta PyQt6 con QtSvg."
command -v rclone >/dev/null || die "Falta rclone."

rclone_version() { rclone version | sed -n '1s/^rclone v\([0-9]*\.[0-9]*\).*/\1/p'; }
too_old() { [ -n "$1" ] && [ "$(printf '1.66\n%s\n' "$1" | sort -V | head -n1)" != 1.66 ]; }

official_rclone() {  # the .deb or .rpm published by rclone.org, checked against its SHA256SUMS
  local kind="$1" dir file
  dir="$(mktemp -d)"
  file="$(python3 - "$dir" "$kind" <<'EOF'
import hashlib, platform, sys, urllib.request
folder, kind = sys.argv[1], sys.argv[2]
arch = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "installer"}), timeout=120).read()
version = get("https://downloads.rclone.org/version.txt").decode().split()[-1]
name = f"rclone-{version}-linux-{arch}.{kind}"
data = get(f"https://downloads.rclone.org/{version}/{name}")
sums = get(f"https://downloads.rclone.org/{version}/SHA256SUMS").decode()
if f"{hashlib.sha256(data).hexdigest()}  {name}" not in sums:
    sys.exit("la descarga no coincide con su suma de verificación")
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
  warn "Tu distribución trae rclone $version y CloudTray necesita 1.66 o superior."
  kind=""
  [ "$PM" = apt ] && kind=deb
  [ "$PM" = dnf ] && kind=rpm
  if [ -n "$kind" ] && [ "$DEPS" = 1 ] && ask "¿Instalar el rclone oficial de rclone.org? (pide tu contraseña)"; then
    official_rclone "$kind" || die "No se pudo instalar. Hazlo a mano: https://rclone.org/install/"
    hash -r
    version="$(rclone_version)"
  fi
  too_old "$version" && die "Se necesita rclone 1.66 o superior: https://rclone.org/install/"
fi

say "Instalando CloudTray"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --quiet --disable-pip-version-check --force-reinstall --no-deps "$SRC"
mkdir -p "$(dirname "$BIN")" "$(dirname "$AUTOSTART")" "$(dirname "$LAUNCHER")" "$(dirname "$ICON")"
ln -sfn "$VENV/bin/cloudtray" "$BIN"
sed "s|^Exec=.*|Exec=$BIN|" "$SRC/packaging/cloudtray.desktop" > "$AUTOSTART"
cp "$AUTOSTART" "$LAUNCHER"
cp "$SRC/cloudtray/assets/cloudtray.svg" "$ICON"

if [ "$PLUGIN" = 1 ] && command -v dolphin >/dev/null; then
  if ask "¿Instalar el menú y los iconos de Dolphin? (compila y pide tu contraseña)"; then
    case "$PM" in
      pacman) BUILD=(base-devel qt6-base kio) ;;
      apt) BUILD=(g++ make qt6-base-dev libkf6kio-dev libkf6coreaddons-dev) ;;
      dnf) BUILD=(gcc-c++ make qt6-qtbase-devel kf6-kio-devel kf6-kcoreaddons-devel) ;;
      *) BUILD=() ;;
    esac
    need=()
    for p in "${BUILD[@]}"; do installed "$p" || { [ "$PM" = pacman ] && pacman -Qg "$p" >/dev/null 2>&1; } || need+=("$p"); done
    [ ${#need[@]} -eq 0 ] || install_packages "${need[@]}" || warn "No se pudieron instalar los paquetes para compilar"
    say "Compilando el plugin de Dolphin"
    if make -C "$SRC/plugin" clean all >/dev/null && sudo make -C "$SRC/plugin" install; then
      "$BIN" install-integration >/dev/null
      echo "Cierra Dolphin y vuelve a abrirlo para ver el menú."
    else
      warn "No se pudo instalar el plugin. La aplicación funciona igual; mira plugin/README.md"
    fi
  fi
fi

if [ -f "$CONF/cloudtray/config.toml" ]; then
  say "Actualizando los servicios de tus nubes"
  "$BIN" install-units >/dev/null || warn "Revisa tus nubes desde el panel"
fi

if [ "$START" = 1 ] && [ -n "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]; then
  stop_tray
  sleep 1
  setsid -f "$BIN" >/dev/null 2>&1
  say "Listo. CloudTray está en la bandeja del sistema."
else
  say "Listo. Ábrelo con: $BIN"
fi
