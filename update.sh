#!/usr/bin/env sh
# update.sh: la política de dueñez, en un script que sólo consulta y compara.
#
# Fase 1 (S16): no descarga el árbol, no extrae, no ejecuta nada y no escribe
# el prefijo: consulta la última versión publicada, la compara con la
# instalada y reporta. Instalar sigue siendo trabajo de install.sh.
#
# Dueño del árbol, sin parsear JSON (S17): un escáner de texto sobre JSON
# tiene una familia infinita de bypasses.
#     SHELL_UPDATE_OWNER → línea "owner=" de $PREFIX/.selene-install → self

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/prefix.sh
. "$HERE/scripts/prefix.sh"

PREFIX="${SELENE_PREFIX:-${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/selene}"
MARKER=".selene-install"
# El único repositorio cuyos releases se ofrecen (el path completo fija el
# repo; el espejo cambia el host, no el repo).
REPO_PATH="MrUse77/Selene-Shell"
DEFAULT_URL="https://api.github.com/repos/$REPO_PATH/releases/latest"

die() { printf 'error: %s\n' "$*" >&2; exit 2; }   # configuración inválida
fail() { printf 'error: %s\n' "$*" >&2; exit 4; }  # no se pudo determinar
info() { printf '  %s\n' "$*"; }

usage() {
    printf 'uso: %s [--check]\n\n' "$(basename "$0")"
    printf 'Consulta la última versión publicada y la compara con la instalada.\n'
    printf 'No descarga el árbol, no extrae, no ejecuta nada y no escribe el prefijo:\n'
    printf 'instalar sigue siendo trabajo de install.sh.\n\n'
    printf 'Dueño del árbol: SHELL_UPDATE_OWNER → "owner=" de %s → self\n' "$MARKER"
    printf '  edition   árbol de la edición de MoonArch: se niega con exit 3, sin red\n\n'
    printf 'URL de releases: SHELL_UPDATE_URL →\n  %s\n' "$DEFAULT_URL"
    printf "Sólo https://, sin userinfo y sin redirects (--proto '=https',\n"
    printf '%s\n' '--max-redirs 0, tope de tamaño): un 302 no se sigue. El'
    printf 'path tiene que ser el de este repo: el espejo cambia el host, no el repo.\n\n'
    printf 'Exit codes: 0 al día (o divergencia declarada, o prerelease no ofrecida)\n'
    printf '· 2 configuración inválida · 3 dueño edition denegado · 4 no se pudo\n'
    printf 'determinar · 5 hay versión nueva · prefijo por defecto: %s\n\n' "$PREFIX"
    exit 0
}
# El marcador se parte por "=" con read -r, sin regex: imprime el valor de la
# clave pedida, o nada si no está.
marker_value() {
    [ -f "$2" ] || return 0
    while IFS= read -r line || [ -n "$line" ]; do
        key="${line%%=*}"; value="${line#*=}"
        if [ "$line" != "$key" ] && [ "$key" = "$1" ]; then
            printf '%s\n' "$value"
            return 0
        fi
    done < "$2"
}
# Un valor presente que no sea exactamente self o edition es un error de
# configuración (exit 2, sin red): un typo no habilita actualizaciones. Con
# edition la negación es previa y barata: no hay red.
check_owner() {
    if [ -n "${SHELL_UPDATE_OWNER:-}" ]; then
        owner="$SHELL_UPDATE_OWNER"
    else
        if [ -e "$PREFIX/$MARKER" ] && ! [ -r "$PREFIX/$MARKER" ]; then
            die "no se pudo leer $PREFIX/$MARKER; sin declaración de dueño confiable no se consulta"
        fi
        owner="$(marker_value owner "$PREFIX/$MARKER")" || die "no se pudo leer $PREFIX/$MARKER"
    fi
    [ -n "$owner" ] || return 0   # sin declaración: el default es self
    case "$owner" in
        self) ;;
        edition)
            printf 'Selene: este árbol es de la edición (owner "edition").\n'
            printf 'No se actualiza por su cuenta: para actualizarlo, instalá una edición\n'
            printf 'nueva de MoonArch; esa edición trae esta shell actualizada.\n'
            exit 3
            ;;
        *) die "el dueño declarado (\"$owner\") no es \"self\" ni \"edition\"" ;;
    esac
}
# URL de releases: entorno → default; https, sin userinfo y path completo del
# repo (un @ en el host conecta a otro lado). Termina con 2.
resolve_url() {
    url="${SHELL_UPDATE_URL:-}"
    [ -n "$url" ] || url="$DEFAULT_URL"
    rest="${url#https://}"
    [ "$rest" != "$url" ] || die "la URL declarada no es válida: \"$url\"; tiene que ser https://<host>/repos/$REPO_PATH/releases/latest"
    host="${rest%%/*}"
    case "$host" in *@*) die "la URL declarada trae userinfo (\"$host\"): se rechaza antes de cualquier conexión" ;; esac
    path="${rest#"$host"}"
    if [ -z "$host" ] || [ "$path" != "/repos/$REPO_PATH/releases/latest" ]; then
        die "la URL declarada no es el endpoint de releases de este repo: \"$url\""
    fi
    URL="$url"
}
# Sólo lee, pero el prefijo se valida igual que en los hermanos; va después
# del portón de política: la denegación de la edición es previa.
use_prefix() {
    PREFIX="$(validate_prefix "$PREFIX" "$HOME")" || exit 2
    MARKER_PATH="$PREFIX/$MARKER"
}
# Versión v?<n>.<n>.<n>[-sufijo], componentes acotados a nueve dígitos (S19):
# un 99999999999999999999 no puede hacer fallar la aritmética de [ en silencio
# y reportar "al día". Deja V_MAJOR/V_MINOR/V_PATCH/V_SUFFIX; el sufijo no
# participa de la comparación, pero la estable reemplaza a su propio rc.
parse_version() {
    V_SUFFIX=""; v="${1#v}"
    case "$v" in *-*) V_SUFFIX="${v#*-}"; v="${v%%-*}" ;; esac
    case "$v" in ""|*[!0-9.]*) return 1 ;; esac
    old_ifs=$IFS; IFS=.; set -- $v; IFS=$old_ifs
    [ "$#" -eq 3 ] || return 1
    for part in "$1" "$2" "$3"; do
        case "$part" in ""|*[!0-9]*) return 1 ;; esac
        [ "${#part}" -le 9 ] || return 1
    done
    V_MAJOR="$1"; V_MINOR="$2"; V_PATCH="$3"
}
# Versión instalada: primero el VERSION del árbol; si falta, la que anotó el
# instalador en el marcador. Sin ninguna, el prefijo no es de Selene y se
# dice. Deja INSTALLED e I_MAJOR/I_MINOR/I_PATCH/I_SUFFIX.
installed_version() {
    version=""
    [ -f "$PREFIX/VERSION" ] && version="$(tr -d ' \t\r\n' < "$PREFIX/VERSION")"
    if [ -z "$version" ] && [ -f "$MARKER_PATH" ]; then
        version="$(marker_value version "$MARKER_PATH" | tr -d ' \t\r\n')"
    fi
    [ -n "$version" ] || fail "no se pudo determinar la versión instalada en $PREFIX: falta VERSION y el version= de $MARKER; el prefijo no parece una instalación de Selene"
    parse_version "$version" || fail "la versión instalada (\"$version\") no tiene forma v?<n>.<n>.<n>[-sufijo]"
    INSTALLED="$version"
    I_MAJOR="$V_MAJOR"; I_MINOR="$V_MINOR"; I_PATCH="$V_PATCH"; I_SUFFIX="$V_SUFFIX"
}
# Último tag publicado, con el patrón de Services/UpdateCheck.qml. Lo deja
# en TAG y su terna en P_*, o termina con 4: un fallo de red, una respuesta
# sin tag_name o un tag con otra forma son "no se pudo determinar".
fetch_tag() {
    payload="$(curl -fsS --proto '=https' --max-redirs 0 --max-filesize 52428800 --max-time 8 -H 'Accept: application/vnd.github+json' "$1" 2>/dev/null)" \
        || fail "no se pudo consultar $1 (curl salió con $?)"
    [ -n "$payload" ] || fail "la respuesta de $1 está vacía"
    tag="$(printf '%s\n' "$payload" | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    [ -n "$tag" ] || fail "la respuesta de $1 no tiene un tag_name"
    parse_version "$tag" || fail "el tag_name de la respuesta (\"$tag\") no tiene forma v?<n>.<n>.<n>[-sufijo]"
    TAG="$tag"
    P_MAJOR="$V_MAJOR"; P_MINOR="$V_MINOR"; P_PATCH="$V_PATCH"; P_SUFFIX="$V_SUFFIX"
}
# Comparación por componentes numéricos: deja CMP en mayor|menor|igual. Una
# prerelease publicada no se ofrece por política. Y la estable reemplaza a su
# propio rc: la terna iguala con el sufijo ignorado, pero una instalada
# X.Y.Z-sufijo con una publicada X.Y.Z estable es una versión nueva.
compare_published_installed() {
    CMP=igual
    for pair in "$P_MAJOR $I_MAJOR" "$P_MINOR $I_MINOR" "$P_PATCH $I_PATCH"; do
        set -- $pair
        [ "$1" -gt "$2" ] && { CMP=mayor; return 0; }
        [ "$1" -lt "$2" ] && { CMP=menor; return 0; }
    done
    if [ "$CMP" = igual ] && [ -n "$I_SUFFIX" ] && [ -z "$P_SUFFIX" ]; then
        CMP=mayor
    fi
}

cmd_check() {
    check_owner
    use_prefix
    resolve_url
    installed_version
    fetch_tag "$URL"
    if [ -n "$P_SUFFIX" ]; then
        printf 'El último release (%s) es una prerelease: no se ofrece como actualización\n' "$TAG"
        printf '(misma política que el aviso de versión).\n'
        exit 0
    fi
    compare_published_installed
    case "$CMP" in
        mayor)
            printf 'Selene %s: hay versión nueva, %s.\n' "$INSTALLED" "$TAG"
            printf '  Para aplicala, actualizá el checkout y corré install.sh:\n'
            info "el que escribe el árbol sigue siendo install.sh"
            exit 5
            ;;
        menor)
            printf 'Selene %s está adelante del último release (%s): divergencia declarada\n' "$INSTALLED" "$TAG"
            printf '(edición o build local), no es un error.\n'
            exit 0
            ;;
        *)
            printf 'Selene %s: ya está al día (último release: %s).\n' "$INSTALLED" "$TAG"
            exit 0
            ;;
    esac
}

for arg in "$@"; do
    case "$arg" in
        --check) ;;
        -h|--help) usage ;;
        *) printf 'error: argumento desconocido: %s\n' "$arg" >&2; exit 2 ;;
    esac
done

cmd_check
