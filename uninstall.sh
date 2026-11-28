#!/usr/bin/env bash
# Desinstala Selene del directorio de configuración de Quickshell.
#
# No toca nada más: ni el proceso en ejecución, ni la config de Hyprland, ni
# los backups de instalaciones previas (los nombra para que decidas).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/prefix.sh
source "$HERE/scripts/prefix.sh"

PREFIX="${SELENE_PREFIX:-${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/selene}"
DRY_RUN=0

die() { printf 'error: %s\n' "$*" >&2; exit 2; }

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help)
            printf 'uso: %s [--dry-run]\n\n' "$(basename "$0")"
            printf 'Elimina la instalación de Selene y respeta tus backups: los deja\n'
            printf 'como están. Prefijo por defecto:\n  %s\n' "$PREFIX"
            exit 0
            ;;
        *) printf 'error: argumento desconocido: %s\n' "$arg" >&2; exit 2 ;;
    esac
done

# ---- Prefijo ----
# Este script hace rm -rf: el prefijo se valida y normaliza como en install.sh.
PREFIX="$(validate_prefix "$PREFIX" "$HOME")" || exit 2

if [ ! -d "$PREFIX" ]; then
    printf 'No hay nada instalado en %s\n' "$PREFIX"
    exit 0
fi

# No se borra un directorio que no instaló este proyecto.
if [ ! -f "$PREFIX/shell.qml" ]; then
    die "no parece una instalación de Selene (falta shell.qml): $PREFIX"
fi

if [ "$DRY_RUN" = 1 ]; then
    printf 'Se eliminaría: %s\n' "$PREFIX"
    exit 0
fi

rm -rf "$PREFIX"
printf 'Eliminado: %s\n' "$PREFIX"

parent="$(dirname "$PREFIX")"
name="$(basename "$PREFIX")"

# Los backups quedan a propósito: son la única copia de una config anterior.
for backup in "$parent"/*"$name".bak.*; do
    [ -d "$backup" ] && printf 'Backup conservado: %s\n' "$backup"
done

# Un staging huérfano sólo aparece si un instalador murió sin poder limpiarlo
# (SIGKILL). Se informa, no se borra.
for staging in "$parent"/*"$name".new.*; do
    [ -d "$staging" ] && printf 'Staging huérfano (revisar y borrar a mano): %s\n' "$staging"
done

printf '\nSi la shell corre ahora, cerrala vos: este script no mata procesos.\n'
