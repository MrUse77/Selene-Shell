#!/usr/bin/env sh
# Política de dueñez y actualización de Selene, junto a install.sh y
# uninstall.sh.
#
# update.sh es el único punto de entrada de una actualización de la shell.
# Tiene dos modos, y el default es el seguro:
#
#   --check (también sin argumentos)
#       averigua el último release por URL, lo compara contra la versión
#       instalada en el prefijo y reporta. No descarga el árbol, no ejecuta
#       nada, no escribe nada.
#   --apply [--dry-run]
#       trae el tarball del release a un temporal, verifica la URL y el
#       VERSION de adentro, y le pasa la escritura del prefijo a install.sh
#       del árbol extraído. Este script nunca escribe el prefijo: el único
#       escritor sigue siendo install.sh, que preserva shell.json.
#
# Dueño del árbol, en la misma cadena que el resto del repo:
#
#     SHELL_UPDATE_OWNER → shell.json ("updateOwner") → self
#
#   self     el dueño es el usuario: la actualización procede (default de
#            siempre: nadie que no configure nada ve una diferencia).
#   edition  el árbol pertenece a la edición de MoonArch: no se actualiza por
#            su cuenta, se actualiza instalando una edición nueva. La negativa
#            es previa y barata: no hay red ni consulta de URL.
#
# El dueño se declara en el shell.json del prefijo instalado, que es el mismo
# archivo que lee la shell: nada de leer la config de otro producto.

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/prefix.sh
. "$HERE/scripts/prefix.sh"

PREFIX="${SELENE_PREFIX:-${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/selene}"
SETTINGS="$PREFIX/shell.json"
MARKER=".selene-install"

# Sólo lee, pero el prefijo se valida y normaliza igual que en los hermanos:
# es la misma variable y el mismo diagnóstico. Va después del portón de
# política: la denegación de un árbol de la edición es previa a todo.
use_prefix() {
    PREFIX="$(validate_prefix "$PREFIX" "$HOME")" || exit 2
    SETTINGS="$PREFIX/shell.json"
}

# Este es el único repositorio cuyos releases se ofrecen. El criterio es el de
# VersionLogic.js: el prefijo fija esquema, host y repo, y no un "contiene".
REPO_PATH="MrUse77/Selene-Shell"
DEFAULT_URL="https://api.github.com/repos/$REPO_PATH/releases/latest"

die() { printf 'error: %s\n' "$*" >&2; exit 2; }   # uso o prefijo inválido
fail() { printf 'error: %s\n' "$*" >&2; exit 4; }  # no se pudo determinar
info() { printf '  %s\n' "$*"; }

usage() {
    printf 'uso: %s [--check] [--apply] [--apply --dry-run]\n\n' "$(basename "$0")"
    printf 'Punto de entrada único de una actualización de Selene. Decide si el árbol\n'
    printf 'se puede actualizar según quién es su dueño, y en --apply deja la\n'
    printf 'escritura del prefijo en install.sh.\n\n'
    printf 'Modos:\n'
    printf '  --check (default)  consulta el último release y lo compara contra la\n'
    printf '                     versión instalada; reporta y no toca nada\n'
    printf '  --apply            descarga el tarball del release, verifica la URL y\n'
    printf '                     el VERSION de adentro, e invoca el install.sh de\n'
    printf '                     ese árbol\n'
    printf '  --dry-run          con --apply: informa lo que haría, sin descargar\n'
    printf '                     ni extraer\n\n'
    printf 'Dueño del árbol: SHELL_UPDATE_OWNER → shell.json ("updateOwner") → self\n'
    printf '  self      la actualización procede (el default de siempre)\n'
    printf '  edition   árbol de la edición de MoonArch: se niega con exit 3,\n'
    printf '            sin red; se actualiza instalando una edición nueva\n\n'
    printf 'URL de releases: SHELL_UPDATE_URL → shell.json ("updateUrl") →\n'
    printf '  %s\n' "$DEFAULT_URL"
    printf 'Sólo https://, y el path tiene que ser el de este repo: un espejo puede\n'
    printf 'cambiar el host, no el repo.\n\n'
    printf 'Exit codes:\n'
    printf '  0  --check: al día (o instalada adelante del release, o prerelease no\n'
    printf '     ofrecida) · --apply: aplicado, o plan del dry-run informado\n'
    printf '  2  uso o prefijo inválido\n'
    printf '  3  dueño edition: actualización denegada\n'
    printf '  4  no se pudo determinar (red, timeout, respuesta inválida, URL\n'
    printf '     inválida, prefijo sin versión)\n'
    printf '  5  --check: hay versión nueva\n'
    printf '  6  --apply: descarga o verificación de URL falló\n'
    printf '  7  --apply: el VERSION del tarball no coincide con el tag\n'
    printf '  8  --apply: falló install.sh\n'
    printf '  9  --apply: la versión instalada ya es posterior al último release;\n'
    printf '     el árbol no se degrada nunca\n\n'
    printf 'Prefijo por defecto:\n  %s\n' "$PREFIX"
    exit 0
}

# Primer valor string de la clave en el archivo, o nada si no está o no es
# string. El archivo es el mismo JSON que parsea Settings.qml, así que acá
# alcanza con reconocer `"clave": "valor"`: lo que no matchea (null, un
# booleano, JSON roto) es "ausente" y cae en el default.
settings_body() {
    tr '\n\r\t' '   ' 2>/dev/null < "$1"
}

setting_string() {
    [ -f "$1" ] || return 0
    body="$(settings_body "$1")" || return 0
    printf '%s' "$body" | sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -n 1
}

# Versión con forma v?<n>.<n>.<n>[-sufijo]: la deja partida en V_MAJOR,
# V_MINOR, V_PATCH y V_SUFFIX. El sufijo no participa de la comparación
# (igual que VersionLogic.parse): 0.2.0-rc1 y 0.2.0 son la misma terna.
parse_version() {
    V_SUFFIX=""
    v="${1#v}"
    case "$v" in
        *-*)
            V_SUFFIX="${v#*-}"
            v="${v%%-*}"
            ;;
    esac
    case "$v" in
        ""|*[!0-9.]*) return 1 ;;
    esac
    old_ifs=$IFS
    IFS=.
    set -- $v
    IFS=$old_ifs
    [ "$#" -eq 3 ] || return 1
    for part in "$1" "$2" "$3"; do
        case "$part" in
            ""|*[!0-9]*) return 1 ;;
        esac
    done
    V_MAJOR="$1"
    V_MINOR="$2"
    V_PATCH="$3"
}

# Dueño del árbol: entorno → setting → self. Un valor desconocido del entorno
# se dice y cae al default; del archivo, no: ahí el portón falla cerrado (S10).
# Con edition se niega acá, antes de resolver URL ni nada: la negación es
# previa y no toca la red.
check_owner() {
    if [ -n "${SHELL_UPDATE_OWNER:-}" ]; then
        owner="$SHELL_UPDATE_OWNER"
    else
        owner_from_settings
        owner="${OWNER:-}"
    fi
    [ -n "$owner" ] || owner="self"
    case "$owner" in
        self) ;;
        edition)
            printf 'Selene: este árbol es de la edición (owner "edition").\n'
            printf 'No se actualiza por su cuenta: para actualizarlo, instalá una edición\n'
            printf 'nueva de MoonArch; esa edición trae esta shell actualizada.\n'
            exit 3
            ;;
        *)
            printf 'aviso: el dueño declarado ("%s") no es "self" ni "edition"; se usa el default "self"\n' "$owner" >&2
            ;;
    esac
}

# Dueño declarado en el archivo, con el portón fallando cerrado: si el archivo
# existe y no se puede leer, o si updateOwner declara algo que no es
# exactamente self o edition, es un error de configuración (exit 2, sin red, sin
# tocar el prefijo): un typo no puede habilitar actualizaciones en silencio.
# Ausente, null, o un JSON sin la clave: sin declaración, y el default es self.
owner_from_settings() {
    OWNER=""
    [ -e "$SETTINGS" ] || return 0
    if ! body="$(settings_body "$SETTINGS")"; then
        die "no se pudo leer $SETTINGS; sin una declaración de dueño confiable no se actualiza nada"
    fi
    value="$(printf '%s' "$body" | sed -n 's/.*"updateOwner"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    if [ -n "$value" ]; then
        case "$value" in
            self|edition)
                OWNER="$value"
                ;;
            *)
                die "shell.json declara updateOwner \"$value\": sólo \"self\" o \"edition\" son válidos"
                ;;
        esac
        return 0
    fi
    if printf '%s' "$body" | grep -q '"updateOwner"'; then
        if ! printf '%s' "$body" | grep -q '"updateOwner"[[:space:]]*:[[:space:]]*null'; then
            die "shell.json declara updateOwner con un valor que no es \"self\" ni \"edition\" ni null"
        fi
    fi
}

# URL de releases: entorno → setting → default. La validación es la misma idea
# de isTrustedReleaseUrl: el path completo fija el repo, así que un espejo
# puede cambiar el host, no el repo. Deja URL o bad_url.
resolve_url() {
    url="${SHELL_UPDATE_URL:-}"
    [ -n "$url" ] || url="$(setting_string "$SETTINGS" updateUrl)"
    [ -n "$url" ] || url="$DEFAULT_URL"
    rest="${url#https://}"
    if [ "$rest" = "$url" ]; then
        bad_url="$url"
        return 1
    fi
    host="${rest%%/*}"
    case "$host" in
        *@*)
            # userinfo: https://github.com@evil.tld/... se lee como GitHub y
            # conecta a otro lado. Se rechaza antes de cualquier conexión.
            bad_url="$url"
            return 1
            ;;
    esac
    path="${rest#"$host"}"
    if [ -z "$host" ] || [ "$path" != "/repos/$REPO_PATH/releases/latest" ]; then
        bad_url="$url"
        return 1
    fi
    URL="$url"
}

# El host que sirve los archivos: GitHub tiene la API en api.github.com y los
# tarballs en github.com; un espejo propio sirve los dos en el mismo host, así
# que al host declarado sólo se le quita el prefijo "api." si lo tiene.
mirror_host() {
    host="${URL#https://}"
    host="${host%%/*}"
    case "$host" in
        api.*) host="${host#api.}" ;;
    esac
    printf '%s\n' "$host"
}

# Versión instalada en el prefijo: primero el VERSION del árbol, y si falta, la
# que dejó anotada el instalador en el marcador. Sin ninguna, el prefijo no es
# una instalación de Selene y se dice. Deja INSTALLED e I_MAJOR/I_MINOR/I_PATCH.
installed_version() {
    version=""
    if [ -f "$PREFIX/VERSION" ]; then
        version="$(tr -d ' \t\r\n' < "$PREFIX/VERSION")"
    fi
    if [ -z "$version" ] && [ -f "$PREFIX/$MARKER" ]; then
        version="$(sed -n 's/^version=//p' "$PREFIX/$MARKER" | head -n 1)"
        version="$(printf '%s' "$version" | tr -d ' \t\r\n')"
    fi
    [ -n "$version" ] || fail "no se pudo determinar la versión instalada en $PREFIX: falta VERSION y el version= de $MARKER; el prefijo no parece una instalación de Selene"
    parse_version "$version" || fail "la versión instalada (\"$version\") no tiene forma v?<n>.<n>.<n>[-sufijo]"
    INSTALLED="$version"
    I_MAJOR="$V_MAJOR"
    I_MINOR="$V_MINOR"
    I_PATCH="$V_PATCH"
    I_SUFFIX="$V_SUFFIX"
}

# Último tag publicado en la URL declarada, con el patrón de
# Services/UpdateCheck.qml. Lo deja en TAG y su terna en P_*, o termina con 4:
# un fallo de red, una respuesta sin tag_name o un tag con otra forma son "no
# se pudo determinar", nunca "actualizá".
fetch_tag() {
    # --proto '=https' también acá: la URL declarada es https-only, y un 302
    # del API no puede terminar conectándose por otro esquema.
    payload="$(curl -fsSL --proto '=https' --max-time 8 -H 'Accept: application/vnd.github+json' "$1" 2>/dev/null)" \
        || fail "no se pudo consultar $1 (curl salió con $?)"
    [ -n "$payload" ] || fail "la respuesta de $1 está vacía"
    tag="$(printf '%s\n' "$payload" | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    [ -n "$tag" ] || fail "la respuesta de $1 no tiene un tag_name"
    parse_version "$tag" || fail "el tag_name de la respuesta (\"$tag\") no tiene forma v?<n>.<n>.<n>[-sufijo]"
    TAG="$tag"
    P_MAJOR="$V_MAJOR"
    P_MINOR="$V_MINOR"
    P_PATCH="$V_PATCH"
    P_SUFFIX="$V_SUFFIX"
}

# Comparación por componentes numéricos (no sort -V a secas): deja CMP en
# mayor|menor|igual entre la terna publicada y la instalada. Una prerelease
# publicada no se ofrece por política, no por orden lexicográfico. Y la
# estable reemplaza a su propio rc: la terna iguala con el sufijo ignorado
# (igual que VersionLogic.parse), pero una instalada X.Y.Z-sufijo con una
# publicada X.Y.Z estable es una versión nueva, no "al día".
compare_published_installed() {
    CMP=igual
    for pair in "$P_MAJOR $I_MAJOR" "$P_MINOR $I_MINOR" "$P_PATCH $I_PATCH"; do
        set -- $pair
        if [ "$1" -gt "$2" ]; then CMP=mayor; return 0; fi
        if [ "$1" -lt "$2" ]; then CMP=menor; return 0; fi
    done
    if [ "$CMP" = igual ] && [ -n "$I_SUFFIX" ] && [ -z "$P_SUFFIX" ]; then
        CMP=mayor
    fi
}

# Arma la URL del tarball y la verifica ANTES de descargar y de extraer. La
# expectativa se recomputea desde la URL declarada (esquema + host + repo),
# no se reusa la URL construida: si el tag o el host terminaran en otro lado,
# el chequeo falla. Y con --max-redirs 0 no hay redirects, así que el host con
# el que se conecta curl es el declarado: el chequeo no puede ser tautológico.
tarball_url() {
    TARBALL_URL="https://$(mirror_host)/$REPO_PATH/archive/refs/tags/$TAG.tar.gz"
    expected="https://$(mirror_host)/$REPO_PATH/archive/refs/tags/$TAG.tar.gz"
    [ "$TARBALL_URL" = "$expected" ] || return 1
}

cmd_check() {
    check_owner
    use_prefix
    if ! resolve_url; then
        fail "la URL declarada no es válida: \"$bad_url\"; tiene que ser https://<host>/repos/$REPO_PATH/releases/latest"
    fi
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
            printf '  Para aplicala:\n    %s --apply\n' "$0"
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

cmd_apply() {
    check_owner
    use_prefix
    if ! resolve_url; then
        printf 'error: la URL declarada no es confiable: "%s"\n' "$bad_url" >&2
        printf '  Tiene que ser https://<host>/repos/%s/releases/latest\n' "$REPO_PATH" >&2
        exit 6
    fi
    installed_version
    fetch_tag "$URL"

    if [ -n "$P_SUFFIX" ]; then
        printf 'El último release (%s) es una prerelease: no se aplica (misma política\n' "$TAG"
        printf 'que el aviso de versión).\n'
        exit 0
    fi

    # Nunca hacia atrás: la comparación contra la instalada es la misma de
    # --check. Si lo instalado ya es el último release, no se baja ni se
    # reemplaza nada; si está adelante (edición o build local), se degradar el
    # árbol no es una actualización y tampoco.
    compare_published_installed
    case "$CMP" in
        igual)
            printf 'Selene %s: ya está al día (último release: %s); no se descarga nada.\n' "$INSTALLED" "$TAG"
            exit 0
            ;;
        menor)
            printf 'Selene %s ya está en una versión posterior al último release (%s):\n' "$INSTALLED" "$TAG" >&2
            printf '  el árbol no se degrada nunca; para volver atrás, reinstalá a mano\n' >&2
            printf '  con el checkout de la versión que quieras.\n' >&2
            exit 9
            ;;
        mayor) ;;
    esac

    if ! tarball_url; then
        printf 'error: la URL del tarball no es confiable: %s\n' "$TARBALL_URL" >&2
        exit 6
    fi

    if [ "$DRY_RUN" = 1 ]; then
        printf 'Se aplicaría (dry-run):\n'
        info "tarball: $TARBALL_URL"
        info "tag: $TAG (instalada: $INSTALLED)"
        info "después: SELENE_PREFIX=$PREFIX bash <árbol extraído>/install.sh"
        exit 0
    fi

    tmp="$(mktemp -d)" || {
        printf 'error: no se pudo crear el directorio temporal\n' >&2
        exit 6
    }
    trap 'rm -rf "$tmp"' EXIT

    # Sin -L: con --max-redirs 0 y --proto '=https' un 302 no se sigue, así
    # que el host con el que se conecta curl es el verificado, y el tope de
    # tamaño acota el artefacto.
    if ! curl -fsS --proto '=https' --max-redirs 0 --max-filesize 52428800 --max-time 60 -o "$tmp/tarball.tar.gz" "$TARBALL_URL" 2>/dev/null; then
        printf 'error: no se pudo descargar %s\n' "$TARBALL_URL" >&2
        exit 6
    fi

    # Antes de extraer: listar el archivo y abortar si algún miembro es
    # absoluto o trepa con "..". La lista no muestra el destino de los
    # symlinks, así que el contenido se vuelve a acotar al detectar el árbol.
    if ! tar -tzf "$tmp/tarball.tar.gz" > "$tmp/miembros.list" 2>/dev/null; then
        printf 'error: el tarball de %s no se pudo leer\n' "$TARBALL_URL" >&2
        exit 6
    fi
    while IFS= read -r member; do
        [ -n "$member" ] || continue
        case "$member" in
            /*)
                printf 'error: el tarball trae una ruta absoluta (%s)\n' "$member" >&2
                exit 6
                ;;
            ..|../*|*/..|*/../*)
                printf 'error: el tarball trepa con ".." (%s)\n' "$member" >&2
                exit 6
                ;;
        esac
    done < "$tmp/miembros.list"

    # --no-same-owner --no-same-permissions: el tarball no trae dueños ni
    # permisos privilegiados a este temporal.
    if ! tar --no-same-owner --no-same-permissions -xzf "$tmp/tarball.tar.gz" -C "$tmp"; then
        printf 'error: el tarball de %s no se pudo extraer (¿descarga corrupta?)\n' "$TARBALL_URL" >&2
        exit 6
    fi

    # Los archives de GitHub meten todo bajo un directorio raíz. Con
    # find -type d los symlinks no cuentan como directorios: un symlink
    # absoluto del tarball no define el árbol. Si hay un solo directorio real,
    # ese es el árbol; si no hay ninguno (o hay varios), el árbol es el
    # temporal mismo.
    find "$tmp" -mindepth 1 -maxdepth 1 -type d > "$tmp/dirs.list"
    tree=""
    while IFS= read -r entry; do
        [ -n "$entry" ] || continue
        if [ -z "$tree" ]; then
            tree="$entry"
        else
            tree="$tmp"
            break
        fi
    done < "$tmp/dirs.list"
    [ -n "$tree" ] || tree="$tmp"

    # La detección no puede salir del temporal: hoy [ -d ] seguía un symlink
    # absoluto y se leían y ejecutaban VERSION e install.sh de afuera.
    if [ -L "$tree" ]; then
        printf 'error: la raíz del tarball es un symlink (%s)\n' "$tree" >&2
        exit 6
    fi
    tmp_real="$(realpath -m -- "$tmp")"
    tree_real="$(realpath -m -- "$tree")"
    case "$tree_real" in
        "$tmp_real"|"$tmp_real"/*) ;;
        *)
            printf 'error: el árbol extraído sale del temporal (%s)\n' "$tree" >&2
            exit 6
            ;;
    esac

    if [ ! -f "$tree/VERSION" ] || [ -L "$tree/VERSION" ]; then
        printf 'error: el tarball de %s no trae un VERSION propio\n' "$TARBALL_URL" >&2
        exit 7
    fi
    tar_version="$(tr -d ' \t\r\n' < "$tree/VERSION")"
    tar_version="${tar_version#v}"
    tag_norm="${TAG#v}"
    if [ "$tar_version" != "$tag_norm" ]; then
        printf 'error: el VERSION del tarball (%s) no coincide con el tag (%s):\n' "$tar_version" "$TAG" >&2
        printf '  el artefacto no es el que dice ser. release.yml garantiza esa coincidencia\n' >&2
        printf '  al publicar; sin ella, no se instala nada.\n' >&2
        exit 7
    fi
    if [ -L "$tree/install.sh" ] || [ ! -f "$tree/install.sh" ]; then
        printf 'error: el install.sh del tarball no es un archivo propio\n' >&2
        exit 7
    fi

    printf 'Selene: aplicando %s (instalada: %s) con install.sh del árbol extraído.\n' "$TAG" "$INSTALLED"
    if SELENE_PREFIX="$PREFIX" bash "$tree/install.sh"; then
        # El éxito se prueba, no se asume: releer el VERSION del prefijo y
        # exigir el tag aplicado. Un install.sh que sale 0 sin instalar no
        # puede imprimir "Listo".
        applied="$(tr -d ' \t\r\n' < "$PREFIX/VERSION" 2>/dev/null)" || applied=""
        applied="${applied#v}"
        if [ "$applied" != "$tag_norm" ]; then
            printf 'error: install.sh salió 0 pero el prefijo quedó en "%s" (se esperaba %s)\n' "${applied:-sin VERSION}" "$tag_norm" >&2
            exit 8
        fi
        printf 'Listo: Selene actualizada a %s.\n' "$tag_norm"
        exit 0
    fi
    printf 'error: install.sh del árbol extraído falló; el prefijo quedó según su\n' >&2
    printf '  propio staging y respaldos.\n' >&2
    exit 8
}

MODE="check"
DRY_RUN=0
mode_arg=""
for arg in "$@"; do
    case "$arg" in
        --check|--apply)
            if [ -n "$mode_arg" ] && [ "$mode_arg" != "$arg" ]; then
                die "elegí un solo modo: --check o --apply"
            fi
            mode_arg="$arg"
            ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage ;;
        *) printf 'error: argumento desconocido: %s\n' "$arg" >&2; exit 2 ;;
    esac
done

if [ "$DRY_RUN" = 1 ] && [ "$mode_arg" != "--apply" ]; then
    die "--dry-run sólo tiene sentido con --apply"
fi

if [ "$mode_arg" = "--apply" ]; then
    cmd_apply
else
    cmd_check
fi
