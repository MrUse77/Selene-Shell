#!/usr/bin/env sh
# update.sh: la política de dueñez, en un script que sólo consulta y compara.
#
# Fase 1 (S16): no descarga el árbol, no extrae, no ejecuta ni escribe el
# prefijo: consulta la última versión publicada, la compara con la instalada
# y reporta; instalar sigue siendo trabajo de install.sh.
#
# Dueño del árbol, sin parsear JSON (S17): un escáner de texto sobre JSON
# tiene una familia infinita de bypasses.
#     SHELL_UPDATE_OWNER → "owner=" del marcador → self
#     Sin marcador: edición (S23); marcador sin owner: self (S24).

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/prefix.sh
. "$HERE/scripts/prefix.sh"

PREFIX="${SELENE_PREFIX:-${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/selene}"
MARKER=".selene-install"
REPO_PATH="MrUse77/Selene-Shell"
DEFAULT_URL="https://api.github.com/repos/$REPO_PATH/releases/latest"

die() { printf 'error: %s\n' "$*" >&2; exit 2; }   # configuración inválida
fail() { printf 'error: %s\n' "$*" >&2; exit 4; }  # no se pudo determinar

usage() {
    printf 'uso: %s [--check]\n\n' "$(basename "$0")"
    printf 'Consulta la última versión publicada y la compara con la instalada.\n'
    printf 'No descarga el árbol, no extrae, no ejecuta ni escribe el prefijo:\n'
    printf 'instalar sigue siendo trabajo de install.sh.\n\n'
    printf 'Dueño del árbol: SHELL_UPDATE_OWNER → "owner=" de %s → self\n' "$MARKER"
    printf 'Sin marcador no se sabe quién manda: se lo trata como de la edición\n'
    printf '(exit 3); un marcador sin clave owner es viejo y es self (S24).\n\n'
    printf 'URL de releases: SHELL_UPDATE_URL →\n  %s\n' "$DEFAULT_URL"
    printf "Sólo https://, sin userinfo y sin redirects (--proto '=https',\n"
    printf '%s\n' '--max-redirs 0, tope de tamaño): un 302 no se sigue. El path'
    printf 'es el de este repo: el espejo cambia el host, no el repo.\n\n'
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

# Valida el marcador y deja OWNER (vacío si la clave owner no está). Un
# marcador corrupto es un error de configuración, no una declaración de dueño:
# falta la línea name=selene; una línea de dueño que no parsea como
# owner=<valor no vacío> —vacía, con espacios, tab, CR, "=", en mayúsculas,
# con la clave disfrazada o sin "=" (R4-001)—; o la clave owner duplicada.
# Diagnóstico idéntico en las dos puertas: se recupera editando el marcador
# (una línea name=selene y una owner=self|edition) o borrarlo.
marker_validate() {
    [ -r "$1" ] || die "el marcador $1 existe pero no se puede leer: sin declaración de dueño legible no se actúa; dejá una línea name=selene y una owner=self|edition, o borralo"
    name_ok=0
    hits=0
    owner=""
    owner_line=""
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in
            name=selene) name_ok=1 ;;
        esac
        lower="$(printf '%s' "$line" | tr '[:upper:]' '[:lower:]')"
        case "$lower" in *"owner"*) ;; *) continue ;; esac
        case "$line" in
            owner=?*) hits=$((hits + 1)); owner="${line#*=}"; owner_line="$line" ;;
            *) die "el marcador $1 tiene una línea de dueño mal formada ($line): dejá una línea owner=self|edition o borralo" ;;
        esac
    done < "$1"
    [ "$name_ok" -eq 1 ] || die "el marcador $1 no declara name=selene (¿CRLF o BOM?): dejá esa línea y una owner=self|edition, o borralo"
    [ "$hits" -le 1 ] || die "el marcador $1 declara owner más de una vez: reescribí la línea, no la agregues"
    if [ "$hits" -eq 1 ]; then
        if printf '%s' "$owner" | LC_ALL=C grep -q '[^!-~=]'; then
            die "el marcador $1 tiene una línea de dueño mal formada ($owner_line): el valor no puede tener espacios, tab, CR ni bytes no-ASCII; dejá una línea owner=self|edition o borralo"
        fi
        case "$owner" in
            *=*) die "el marcador $1 tiene una línea de dueño mal formada ($owner_line): el valor no puede contener =; dejá una línea owner=self|edition o borralo" ;;
        esac
        # R5: el enum es parte de la declaración, junto a la sintaxis y antes
        # de cualquier override del entorno: un valor que no sea exactamente
        # self o edition es corrupto, con el mismo diagnóstico en las dos
        # puertas (sin escape --force en install).
        case "$owner" in
            self|edition) ;;
            *) die "el marcador $1 declara owner \"$owner\": sólo \"self\" o \"edition\" son válidos; dejá una línea owner=self|edition o borralo" ;;
        esac
    fi
    OWNER="$owner"
}

# Valor presente ≠ exactamente self/edition: error de configuración (exit 2,
# sin red); un typo no habilita actualizaciones. Sin marcador, edición (S23);
# marcador sin owner, self (S24). La corrupción se detecta siempre (R3-001):
# si el marcador existe se valida primero; después se resuelve el valor, con
# el entorno ganando sobre el marcador y decidiendo si no hay marcador.
check_owner() {
    if { [ -e "$PREFIX/$MARKER" ] || [ -L "$PREFIX/$MARKER" ]; }; then
        if [ -L "$PREFIX/$MARKER" ] || ! [ -f "$PREFIX/$MARKER" ]; then
            # Fase 3: un symlink no es un archivo regular —aunque apunte a un
            # marcador válido, y aunque esté roto—: el marcador es corrupto.
            die "el marcador $PREFIX/$MARKER existe pero no es un archivo regular (¿symlink, directorio, FIFO?): dejá un archivo regular con una línea name=selene y una owner=self|edition, o borralo"
        fi
        marker_validate "$PREFIX/$MARKER"
    elif [ -z "${SHELL_UPDATE_OWNER:-}" ]; then
        printf 'Selene: sin %s no se sabe quién manda; se lo trata como de la edición.\n' "$MARKER"
        printf 'La salida es reinstalar con install.sh, que deja el marcador.\n'
        exit 3
    fi
    if [ -n "${SHELL_UPDATE_OWNER:-}" ]; then
        owner="$SHELL_UPDATE_OWNER"
    else
        owner="${OWNER:-}"
    fi
    [ -n "$owner" ] || owner="self"   # marcador sin owner: marcador viejo, es self
    case "$owner" in
        self) ;;
        edition)
            printf 'Selene: este árbol es de la edición (owner "edition"): no se\n'
            printf 'actualiza por su cuenta; la salida es una edición nueva de MoonArch.\n'
            exit 3
            ;;
        *) die "el dueño declarado (\"$owner\") no es \"self\" ni \"edition\"" ;;
    esac
}
# URL de releases: entorno → default; https, sin userinfo y path del repo.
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
# El prefijo se valida igual que en los hermanos, antes del portón: un
# prefijo inválido es error de configuración; ambas cosas son locales.
use_prefix() {
    PREFIX="$(validate_prefix "$PREFIX" "$HOME")" || exit 2
    MARKER_PATH="$PREFIX/$MARKER"
}
# Versión v?<n>.<n>.<n>[-sufijo], componentes acotados a nueve dígitos (S19):
# un 99999999999999999999 no puede hacer fallar la aritmética de [ y reportar
# "al día" en silencio. Deja V_MAJOR/V_MINOR/V_PATCH/V_SUFFIX; el sufijo no
# compara, pero la estable reemplaza a su rc.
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
# Versión instalada: primero el VERSION del árbol; si falta, la del marcador.
# Sin ninguna, el prefijo no es de Selene y se dice. Deja INSTALLED y I_*.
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
# Último tag publicado, patrón de Services/UpdateCheck.qml: deja en TAG y
# P_*, o termina con 4 — red, respuesta sin tag_name o tag raro no son
# "actualizá". curl -f no falla en 3xx, así que el código HTTP se verifica:
# un 302 —aun con cuerpo JSON— no se usa.
fetch_tag() {
    payload="$(curl -fsS --proto '=https' --max-redirs 0 --max-filesize 52428800 --max-time 8 -w '\n%{http_code}' -H 'Accept: application/vnd.github+json' "$1" 2>/dev/null)" \
        || fail "no se pudo consultar $1 (curl salió con $?)"
    code="${payload##*
}"
    payload="${payload%
*}"
    [ "$code" = "200" ] || fail "la respuesta de $1 no es 200 (código $code): un redirect no se sigue ni se usa"
    [ -n "$payload" ] || fail "la respuesta de $1 está vacía"
    tag="$(printf '%s\n' "$payload" | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    [ -n "$tag" ] || fail "la respuesta de $1 no tiene un tag_name"
    parse_version "$tag" || fail "el tag_name de la respuesta (\"$tag\") no tiene forma v?<n>.<n>.<n>[-sufijo]"
    TAG="$tag"
    P_MAJOR="$V_MAJOR"; P_MINOR="$V_MINOR"; P_PATCH="$V_PATCH"; P_SUFFIX="$V_SUFFIX"
}
# Comparación por componentes numéricos: deja CMP en mayor|menor|igual. Una
# prerelease publicada no se ofrece por política; la estable reemplaza a su
# propio rc (terna igualada con el sufijo ignorado es una versión nueva).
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
    use_prefix
    check_owner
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
            printf '  el que escribe el árbol sigue siendo install.sh\n'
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
