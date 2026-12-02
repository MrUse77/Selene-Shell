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
#
# El último componente del prefijo se conserva tal cual: un symlink en ese
# lugar ES el prefijo, y las guardas (marcador, `--force`, lock, backup) tienen
# que verlo en vez de escribir a través del enlace. El padre se normaliza
# completo, así que symlinks y `..` de los ancestros se resuelven igual que
# antes y un prefijo como `/opt/foo/../bar` sigue siendo válido. El único
# componente que no se conserva literal es `.` o `..`: ahí no hay nombre que
# preservar y se resuelve la ruta entera, así que `/home/..` cae en `/` y lo
# rechaza la guarda de raíz en vez de quedar como último componente.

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

    # Colapsar `/` y `/.` finales para que `basename` no devuelva `` ni `.`.
    while :; do
        case "$prefix" in
            /) break ;;
            /.) prefix="/" ;;
            */) prefix="${prefix%/}" ;;
            */.) prefix="${prefix%/.}" ;;
            *) break ;;
        esac
    done

    if [ "$prefix" != "/" ]; then
        local parent base
        parent="$(dirname -- "$prefix")"
        base="$(basename -- "$prefix")"
        case "$base" in
            .|..)
                # El último componente no es un nombre que preservar: resolver la
                # ruta entera, como antes del cambio, para que `/home/..` caiga en
                # `/` y lo rechace la guarda de raíz. Rechazar todo `..` era un
                # cambio de comportamiento: `/opt/foo/../bar` ya no funcionaba.
                prefix="$(realpath -m -- "$prefix")"
                ;;
            *)
                parent="$(realpath -m -- "$parent")"
                # Join sin duplicar la raíz: `realpath` de `/` es `/`, así que
                # sumarle `/` y el nombre daba `//data`, y `//data` no matchea el
                # chequeo que rechaza un prefijo que contiene al HOME.
                if [ "$parent" = "/" ]; then
                    prefix="/$base"
                else
                    prefix="$parent/$base"
                fi
                ;;
        esac
    fi

    # El HOME también se normaliza: si es un symlink (o tiene `..`), comparar el
    # prefijo canónico contra la forma cruda del HOME deja pasar
    # SELENE_PREFIX=$HOME y el instalador mueve el HOME entero a un backup.
    home="$(realpath -m -- "$home")"

    # Las guardas miran el prefijo literal y también su destino si es un symlink.
    # Sin esto, `SELENE_PREFIX=$HOME` con el HOME enlazado se comparaba contra el
    # HOME canónico, la igualdad no coincidía y `--force` movía o borraba el
    # enlace del HOME en vez de rechazarlo.
    local check
    for check in "$prefix" "$(realpath -m -- "$prefix")"; do
        if [ "$check" = "/" ]; then
            printf 'error: SELENE_PREFIX no puede ser /: se borraría el sistema\n' >&2
            return 1
        fi

        if [ "$check" = "$home" ]; then
            printf 'error: SELENE_PREFIX no puede ser el HOME (%s)\n' "$home" >&2
            return 1
        fi

        # Ningún prefijo puede contener al HOME: $HOME/.. también es un borrado.
        case "$home" in
            "$check"/*)
                printf 'error: SELENE_PREFIX contiene al HOME (%s ⊃ %s)\n' "$check" "$home" >&2
                return 1
                ;;
        esac
    done

    printf '%s\n' "$prefix"
}

# `is_selene_tree` responde si un directorio es una instalación de Selene.
#
# La heurística vieja era "existe shell.qml": un directorio ajeno donde el
# usuario apunte con SELENE_PREFIX se borraba entero, y un prefijo mal tipeado
# se movía a un backup. Ahora el árbol lo dice un marcador que escribe el
# instalador, y `--force` es la salida explícita cuando hace falta operar sobre
# un prefijo que no lo tiene.
#
# El marcador no va fijo acá: usa el `MARKER` de quien llama (los dos scripts
# lo definen) con `.selene-install` como default. Si el nombre viviera
# duplicado, un cambio de `MARKER` haría que el instalador escribiera un
# marcador que su propia guarda rechaza.

is_selene_tree() {
    local dir="$1"
    local marker="${MARKER:-.selene-install}"

    [ -f "$dir/$marker" ] || return 1
    grep -qx 'name=selene' "$dir/$marker" 2>/dev/null
}
