#!/usr/bin/env bash
# Instala Selene en el directorio de configuración de Quickshell, que es de
# donde lo lee `qs -c selene`.
#
# El árbol queda bajo control del instalador y la config del usuario
# (`shell.json`) se preserva: una actualización reemplaza código, nunca
# preferencias. Eso es lo que el clon manual en ~/.config/quickshell no hacía.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/prefix.sh
source "$HERE/scripts/prefix.sh"

REPO_DIR="$HERE"
PREFIX="${SELENE_PREFIX:-${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/selene}"
MIN_QUICKSHELL="0.3.2"

# Lo único que la shell necesita en runtime. Tests, diseño y documentación
# quedan afuera a propósito: no se instalan en el equipo del usuario.
RUNTIME_PATHS=(shell.qml Components Modules Services shell.json VERSION)

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
info() { printf '  %s\n' "$*"; }

# ---- Prefijo ----
PREFIX="$(validate_prefix "$PREFIX" "$HOME")" || exit 1

# ---- Requisitos ----
command -v quickshell >/dev/null 2>&1 \
    || die "no se encontró 'quickshell' en PATH (paquete 'quickshell' o 'quickshell-git')"

version="$(quickshell --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
[ -n "$version" ] || die "no se pudo leer la versión de quickshell"

# sort -V ordena por versión: si el mínimo queda primero, el instalado alcanza.
if [ "$(printf '%s\n%s\n' "$MIN_QUICKSHELL" "$version" | sort -V | head -1)" != "$MIN_QUICKSHELL" ]; then
    die "quickshell $version es anterior al mínimo soportado ($MIN_QUICKSHELL)"
fi

for path in "${RUNTIME_PATHS[@]}"; do
    [ -e "$REPO_DIR/$path" ] || die "falta '$path' en el repo; ¿estás corriendo el script desde el checkout?"
done

printf 'Selene → %s\n' "$PREFIX"
info "quickshell $version (mínimo $MIN_QUICKSHELL)"

# ---- Árbol nuevo en staging ----
# Se arma completo al costado y recién después se activa: si algo falla a mitad
# de la copia, la instalación que está en uso queda intacta.
staging="${PREFIX}.new.$$"
backup=""
# El trap no sólo limpia: si la activación quedó a mitad de camino y el árbol
# vivo desapareció, devuelve el backup a su lugar.
trap 'rm -rf "$staging"; if [ -n "$backup" ] && [ -d "$backup" ] && [ ! -e "$PREFIX" ]; then mv "$backup" "$PREFIX"; fi' EXIT

rm -rf "$staging"
mkdir -p "$staging"

for path in "${RUNTIME_PATHS[@]}"; do
    cp -R "$REPO_DIR/$path" "$staging/"
done

# `shell.json` es config del usuario: si existe, entra encima del default.
# `-P` conserva un symlink (dotfiles, stow) en vez de materializarlo.
config_source=""
if [ -L "$PREFIX/shell.json" ] || [ -f "$PREFIX/shell.json" ]; then
    config_source="$PREFIX/shell.json"
else
    # Sin árbol vivo (por ejemplo, un SIGKILL a mitad de la activación) la única
    # copia de la config está en el backup más reciente.
    candidates=("${PREFIX}".bak.*/shell.json)
    if [ "${#candidates[@]}" -gt 0 ] && [ -e "${candidates[0]}" ]; then
        config_source="$(printf '%s\n' "${candidates[@]}" | sort | tail -1)"
    fi
fi

if [ -n "$config_source" ]; then
    cp -P "$config_source" "$staging/shell.json"
    info "config del usuario preservada (shell.json)"
fi

# ---- Activación ----
if [ -d "$PREFIX" ]; then
    # El pid evita que dos instalaciones concurrentes elijan el mismo backup; el
    # contador cubre dos corridas del mismo proceso dentro del mismo segundo.
    backup_base="${PREFIX}.bak.$(date +%Y%m%d-%H%M%S).$$"
    backup="$backup_base"
    suffix=1
    while [ -e "$backup" ]; do
        backup="${backup_base}-${suffix}"
        suffix=$((suffix + 1))
    done
    mv "$PREFIX" "$backup"
    info "árbol previo movido a $backup"
fi

mv "$staging" "$PREFIX"
trap - EXIT

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
printf '\nListo. Para arrancar la shell:\n'
printf '  qs -c selene\n\n'
printf 'Para que arranque con Hyprland, en %s/hypr/hyprland.conf:\n' "$config_home"
printf '  exec-once = qs -c selene\n'
