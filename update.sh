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
fail6() { printf 'error: %s\n' "$*" >&2; exit 6; } # --apply: descarga o URL
die7() { printf 'error: %s\n' "$*" >&2; exit 7; }  # --apply: archivo inválido
info() { printf '  %s\n' "$*"; }

usage() {
    printf 'uso: %s [--check] [--apply] [--apply --dry-run]\n\n' "$(basename "$0")"
    printf 'Consulta la última versión publicada y la compara con la instalada.\n'
    printf 'No descarga el árbol, no extrae, no ejecuta ni escribe el prefijo:\n'
    printf 'instalar sigue siendo trabajo de install.sh.\n\n'
    printf 'Modos:\n'
    printf '  --check (default)  consulta y compara; reporta, no toca nada\n'
    printf '  --apply            descarga el tarball del release, lo verifica y\n'
    printf '                     deja la escritura en install.sh de ese árbol\n'
    printf '  --dry-run          con --apply: informa lo que haría, sin bajar ni\n'
    printf '                     extraer nada\n\n'
    printf 'Dueño del árbol: SHELL_UPDATE_OWNER → "owner=" de %s → self\n' "$MARKER"
    printf 'Sin marcador no se sabe quién manda: se lo trata como de la edición\n'
    printf '(exit 3); un marcador sin clave owner es viejo y es self (S24).\n\n'
    printf 'URL de releases: SHELL_UPDATE_URL →\n  %s\n' "$DEFAULT_URL"
    printf "Sólo https://, sin userinfo y sin redirects (--proto '=https',\n"
    printf '%s\n' '--max-redirs 0, tope de tamaño): un 302 no se sigue. El path'
    printf 'es el de este repo: el espejo cambia el host, no el repo.\n\n'
    printf 'Exit codes: 0 al día/aplicado · 2 configuración inválida · 3 dueño\n'
    printf 'edition denegado · 4 no se pudo determinar · 5 hay versión nueva ·\n'
    printf '6 descarga o URL · 7 archivo inválido o VERSION que no coincide ·\n'
    printf '8 falló install.sh · 9 instalada adelante · prefijo: %s\n\n' "$PREFIX"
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
# El host que sirve los archivos: GitHub tiene la API en api.github.com y los
# tarballs en github.com; un espejo sirve los dos en el mismo host, así que al
# host declarado sólo se le quita el prefijo "api." si lo tiene.
mirror_host() {
    host="${URL#https://}"
    host="${host%%/*}"
    case "$host" in
        api.*) host="${host#api.}" ;;
    esac
    printf '%s\n' "$host"
}

# S28: la ruta del tarball sale de una plantilla fija con el tag ya validado
# (forma v?<n>.<n>.<n>[-sufijo acotado], sin /, espacios ni =): no puede
# escaparse. La garantía documentada es "sin redirects + plantilla fija + tag
# validado" — no una "expectativa independiente", que fue una promesa falsa
# cuando se implementó comparando la misma expresión dos veces.
tarball_url() {
    TARBALL_URL="https://$(mirror_host)/$REPO_PATH/archive/refs/tags/$TAG.tar.gz"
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
    case "$v" in *-*)
        V_SUFFIX="${v#*-}"
        # S28: el sufijo entra en la URL del tarball (plantilla fija): sin /,
        # espacios, ?, #, = ni bytes raros. Un tag que no cumple es respuesta
        # inválida (exit 4), no una descarga.
        case "$V_SUFFIX" in *[!A-Za-z0-9._+~-]*) return 1 ;; esac
        v="${v%%-*}"
        ;;
    esac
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

cmd_apply() {
    use_prefix
    check_owner
    resolve_url
    installed_version
    fetch_tag "$URL"

    if [ -n "$P_SUFFIX" ]; then
        printf 'El último release (%s) es una prerelease: no se aplica (misma política\n' "$TAG"
        printf 'que el aviso de versión).\n'
        exit 0
    fi

    # S27: la comparación contra la instalada va antes de descargar. Nunca se
    # degrada ni se reinstala por reinstalar.
    compare_published_installed
    case "$CMP" in
        igual)
            printf 'Selene %s: ya está al día (último release: %s); no se descarga nada.\n' "$INSTALLED" "$TAG"
            exit 0
            ;;
        menor)
            printf 'Selene %s ya está en una versión posterior al último release (%s):\n' "$INSTALLED" "$TAG" >&2
            printf '  el árbol no se degrada nunca; para volver atrás, reinstalá a mano\n' >&2
            exit 9
            ;;
        mayor) ;;
    esac

    tarball_url

    if [ "$DRY_RUN" = 1 ]; then
        printf 'Se aplicaría (dry-run):\n'
        info "tarball: $TARBALL_URL"
        info "tag: $TAG (instalada: $INSTALLED)"
        info "después: SELENE_PREFIX=$PREFIX bash <árbol extraído>/install.sh"
        exit 0
    fi

    # S29: dos temporales distintos. El tarball y las listas del script viven
    # en el scratch; la extracción, en el otro. Un miembro del tarball llamado
    # como un archivo scratch ya no puede chocar con la redirección propia
    # (la ruta de ejecución de código que ya se reprodujo).
    scratch="$(mktemp -d)" || fail6 "no se pudo crear el directorio scratch"
    extract="$(mktemp -d)" || fail6 "no se pudo crear el directorio de extracción"
    trap 'rm -rf "$scratch" "$extract"' EXIT

    # S28: igual que el API, la descarga exige 200 — curl -f no falla en 3xx
    # y un 302 con cuerpo gzip válido se extraería.
    code="$(curl -fsS --proto '=https' --max-redirs 0 --max-filesize 52428800 --max-time 60 -w '%{http_code}' -o "$scratch/tarball.tar.gz" "$TARBALL_URL" 2>/dev/null)" \
        || fail6 "no se pudo descargar $TARBALL_URL (curl salió con $?)"
    [ "$code" = "200" ] || fail6 "la descarga de $TARBALL_URL no es 200 (código $code): un redirect no se usa y no se extrae nada"
    if ! tar -tzf "$scratch/tarball.tar.gz" > "$scratch/miembros.list" 2>/dev/null; then
        fail6 "el tarball de $TARBALL_URL no se pudo leer (¿descarga corrupta?)"
    fi
    if ! tar -tvzf "$scratch/tarball.tar.gz" > "$scratch/tipos.list" 2>/dev/null; then
        fail6 "el tarball de $TARBALL_URL no se pudo listar (¿descarga corrupta?)"
    fi

    # S30: miembros absolutos, con ".." o symlinks (cualquiera) no se extraen.
    while IFS= read -r member; do
        [ -n "$member" ] || continue
        case "$member" in
            /*) die7 "el tarball de $TARBALL_URL trae una ruta absoluta ($member): no se extrae nada" ;;
            ..|../*|*/..|*/../*) die7 "el tarball de $TARBALL_URL trepa con \"..\" ($member): no se extrae nada" ;;
        esac
    done < "$scratch/miembros.list"
    while IFS= read -r listing; do
        [ -n "$listing" ] || continue
        perms="${listing%% *}"
        case "$perms" in
            l*) die7 "el tarball de $TARBALL_URL trae un symlink (${listing#"$perms" }): no se extraen links" ;;
        esac
    done < "$scratch/tipos.list"

    if ! tar --no-same-owner --no-same-permissions -xzf "$scratch/tarball.tar.gz" -C "$extract"; then
        fail6 "el tarball de $TARBALL_URL no se pudo extraer (¿descarga corrupta?)"
    fi

    # S30: el árbol es un directorio real, no un symlink, y su ruta queda bajo
    # el temporal de extracción.
    find "$extract" -mindepth 1 -maxdepth 1 -type d > "$scratch/dirs.list"
    tree=""
    while IFS= read -r entry; do
        [ -n "$entry" ] || continue
        if [ -z "$tree" ]; then
            tree="$entry"
        else
            tree="$extract"
            break
        fi
    done < "$scratch/dirs.list"
    [ -n "$tree" ] || tree="$extract"
    if [ -L "$tree" ]; then
        die7 "la raíz del tarball es un symlink ($tree): no se instala nada"
    fi
    extract_real="$(realpath -m -- "$extract")"
    tree_real="$(realpath -m -- "$tree")"
    case "$tree_real" in
        "$extract_real"|"$extract_real"/*) ;;
        *) die7 "el árbol extraído sale del temporal ($tree): no se instala nada" ;;
    esac

    if [ ! -f "$tree/VERSION" ] || [ -L "$tree/VERSION" ]; then
        die7 "el tarball de $TARBALL_URL no trae un VERSION propio"
    fi
    tar_version="$(tr -d ' \t\r\n' < "$tree/VERSION")"
    tar_version="${tar_version#v}"
    tag_norm="${TAG#v}"
    if [ "$tar_version" != "$tag_norm" ]; then
        # S31: el tarball tiene que ser el release (release.yml garantiza esa
        # coincidencia al publicar).
        die7 "el VERSION del tarball ($tar_version) no coincide con el tag ($TAG): el artefacto no es el que dice ser"
    fi
    if [ -L "$tree/install.sh" ] || [ ! -f "$tree/install.sh" ]; then
        die7 "el install.sh del tarball no es un archivo propio"
    fi

    printf 'Selene: aplicando %s (instalada: %s) con install.sh del árbol extraído.\n' "$TAG" "$INSTALLED"
    if SELENE_PREFIX="$PREFIX" bash "$tree/install.sh"; then
        # S32: el éxito se prueba. El exit 0 del hijo no es evidencia.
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
