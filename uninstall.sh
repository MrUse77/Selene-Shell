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
FORCE=0
MARKER=".selene-install"

die() { printf 'error: %s\n' "$*" >&2; exit 2; }

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --force) FORCE=1 ;;
        -h|--help)
            printf 'uso: %s [--dry-run] [--force]\n\n' "$(basename "$0")"
            printf 'Elimina la instalación de Selene y respeta tus backups: los deja\n'
            printf 'como están. Sólo borra un árbol que tenga el marcador %s.\n\n' "$MARKER"
            printf '  --dry-run   informa qué se borraría, sin borrar nada\n'
            printf '  --force     borra aunque falte el marcador (instalación vieja\n'
            printf '              o árbol que sabés que es de Selene). No deja respaldo:\n'
            printf '              es un borrado, no una reinstalación\n\n'
            printf 'Prefijo por defecto:\n  %s\n' "$PREFIX"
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

# No se borra un directorio que no instaló este proyecto. La prueba es el
# marcador que escribe install.sh: `shell.qml` sola la tiene cualquier cosa.
if ! is_selene_tree "$PREFIX"; then
    if [ "$DRY_RUN" = 1 ]; then
        printf 'aviso: %s no tiene marcador de Selene; sólo se informa\n' "$PREFIX" >&2
    elif [ "$FORCE" = 1 ]; then
        printf 'aviso: %s no tiene marcador de Selene; --force: se borra igual\n' "$PREFIX" >&2
    else
        die "no parece una instalación de Selene (falta $MARKER): $PREFIX
  Para ver qué se borraría sin tocar nada:
    $0 --dry-run
  Si sabés que ese árbol es de Selene, borralo igual con:
    $0 --force"
    fi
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
