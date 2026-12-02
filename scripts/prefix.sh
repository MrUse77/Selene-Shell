# Guardas de daño compartidas por install.sh y uninstall.sh.
#
# Los dos escriben y borran recursivamente dentro de $PREFIX, así que un
# prefijo relativo, el HOME, un ancestro del HOME o una ruta con `//`, `/.` o
# `..` que esquive una comparación literal terminan en pérdida de datos.
#
# `validate_prefix` imprime la ruta normalizada y devuelve 0; si el prefijo no
# es seguro imprime el motivo por stderr y devuelve 1. La normalización va
# después del chequeo de absoluta a propósito: `realpath -m` convertiría una
# ruta relativa en absoluta y la guarda dejaría de tener sentido.

validate_prefix() {
    local prefix="$1"
    local home="$2"

    case "$prefix" in
        /*) ;;
        *)
            printf 'error: SELENE_PREFIX debe ser una ruta absoluta: %s\n' "$prefix" >&2
            return 1
            ;;
    esac

    prefix="$(realpath -m -- "$prefix")"
    # El HOME también se normaliza: si es un symlink (o tiene `..`), comparar el
    # prefijo canónico contra la forma cruda del HOME deja pasar
    # SELENE_PREFIX=$HOME y el instalador mueve el HOME entero a un backup.
    home="$(realpath -m -- "$home")"

    if [ "$prefix" = "/" ]; then
        printf 'error: SELENE_PREFIX no puede ser /: se borraría el sistema\n' >&2
        return 1
    fi

    if [ "$prefix" = "$home" ]; then
        printf 'error: SELENE_PREFIX no puede ser el HOME (%s)\n' "$home" >&2
        return 1
    fi

    # Ningún prefijo puede contener al HOME: $HOME/.. también es un borrado.
    case "$home" in
        "$prefix"/*)
            printf 'error: SELENE_PREFIX contiene al HOME (%s ⊃ %s)\n' "$prefix" "$home" >&2
            return 1
            ;;
    esac

    printf '%s\n' "$prefix"
}

# `is_selene_tree` responde si un directorio es una instalación de Selene.
#
# La heurística vieja era "existe shell.qml": un directorio ajeno donde el
# usuario apunte con SELENE_PREFIX se borraba entero, y un prefijo mal tipeado
# se movía a un backup. Ahora el árbol lo dice un marcador que escribe el
# instalador, y `--force` es la salida explícita cuando hace falta operar sobre
# un prefijo que no lo tiene.

is_selene_tree() {
    local dir="$1"

    [ -f "$dir/.selene-install" ] || return 1
    grep -qx 'name=selene' "$dir/.selene-install" 2>/dev/null
}
