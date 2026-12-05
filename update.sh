#!/usr/bin/env sh
# update.sh: la política de dueñez, en un script que sólo consulta y compara.
#
# Sin --apply (S16): consulta la última versión publicada, la compara con la
# instalada y reporta — no descarga, no extrae, no ejecuta, no escribe. Con
# --apply (Fase 3): baja el asset del release con su digest, los verifica y
# deja la escritura en install.sh del árbol extraído.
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
# S36: los hosts de assets de GitHub, sólo cuando el declarado es github.com.
GITHUB_ASSET_HOSTS="codeload.github.com objects.githubusercontent.com release-assets.githubusercontent.com"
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
    printf "Sólo https://, sin userinfo, con redirects acotados (--max-redirs\n"
    printf '3) y destino verificado contra la lista de hosts, tope de tamaño. El\n'
    printf 'path es el de este repo: el espejo cambia el host, no el repo.\n\n'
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
# OWNER_SOURCE deja rastro de quién decidió (S39: el override del entorno
# completa el apply con --force cuando el marcador no lo declara).
check_owner() {
    OWNER=""
    OWNER_SOURCE="marker"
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
        OWNER_SOURCE="env"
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
# Endpoints aceptados: la última release estable y un tag concreto. El segundo
# existe para poder probar un prerelease, que /releases/latest nunca devuelve;
# el tag pasa por la misma forma estricta que se exige en la respuesta.
releases_path_ok() {
    case "$1" in
        "/repos/$REPO_PATH/releases/latest") return 0 ;;
        "/repos/$REPO_PATH/releases/tags/"*)
            tag="${1#/repos/$REPO_PATH/releases/tags/}"
            [ -n "$tag" ] || return 1
            case "$tag" in *[!A-Za-z0-9._+~-]*) return 1 ;; esac
            return 0
            ;;
    esac
    return 1
}

# ¿La URL declarada nombra un tag concreto en vez de la última release?
explicit_tag_url() {
    case "${URL:-}" in
        */releases/tags/*) return 0 ;;
    esac
    return 1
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
    if [ -z "$host" ] || ! releases_path_ok "$path"; then
        die "la URL declarada no es un endpoint de releases de este repo: \"$url\";
  tiene que ser .../repos/$REPO_PATH/releases/latest o .../releases/tags/<tag>"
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

# El host declarado, tal como está escrito (con "api." si lo tiene): la API
# se valida contra él; el asset usa el host sin "api.".
declared_host() {
    host="${URL#https://}"
    host="${host%%/*}"
    printf '%s\n' "$host"
}

# R-blocker 1: la API valida contra el host TAL COMO FUE DECLARADO y el path
# exacto — NO contra la lista de assets (con los defaults el host declarado
# es api.github.com, que no está en esa lista: todo --check/--apply moría con
# exit 6 antes de comparar versiones). La API no sigue redirects
# (--max-redirs 0), así que esto sólo correría si algún día se siguió uno.
api_redirect_allowed() {
    url="$1"
    case "$url" in
        https://*) ;;
        *) return 1 ;;
    esac
    case "$url" in *"@"*) return 1 ;; esac
    authority="${url#https://}"
    case "$authority" in */*) effective_path="/${authority#*/}" ;; *) return 1 ;; esac
    effective_host="${authority%%/*}"
    [ "$effective_host" = "$(declared_host)" ] || return 1
    releases_path_ok "$effective_path" || return 1
    return 0
}

# S35: se baja el asset del release, no el archive del tag (GitHub redirige
# el archive a codeload y la regla de "200 y sin redirects" lo hacía
# inalcanzable). Plantilla fija con el tag ya validado (forma
# v?<n>.<n>.<n>[-sufijo acotado], sin /, espacios ni =): la ruta no puede
# escaparse.
asset_url() {
    TARBALL_URL="https://$(mirror_host)/$REPO_PATH/releases/download/$TAG/selene-$TAG.tar.gz"
    DIGEST_URL="$TARBALL_URL.sha256"
}

# S36-corr: la descarga del asset usa SU PROPIA lista: el host sin "api." y,
# sólo si el declarado es api.github.com, los hosts de assets de GitHub. Un
# espejo propio no los hereda.
asset_hosts_allowed() {
    declared="$(declared_host)"
    case "$declared" in
        api.github.com)
            printf '%s\n' "github.com"
            for allowed in $GITHUB_ASSET_HOSTS; do
                printf '%s\n' "$allowed"
            done
            ;;
        *)
            printf '%s\n' "$declared"
            ;;
    esac
}

host_allowed() {
    # $1: URL efectiva del redirect. Exigir https sin userinfo y host en la
    # lista (el userinfo ya se rechaza al declarar, y acá se re-verifica).
    url="$1"
    case "$url" in
        https://*) ;;
        *) return 1 ;;
    esac
    case "$url" in *"@"*) return 1 ;; esac
    authority="${url#https://}"
    host="${authority%%/*}"
    while IFS= read -r allowed; do
        [ -n "$allowed" ] || continue
        [ "$host" = "$allowed" ] && return 0
    done <<EOF
$(asset_hosts_allowed)
EOF
    return 1
}

# S36: hasta 3 redirects (GitHub redirige los assets) con destino verificado,
# y 200 exigido en el destino. El cuerpo va al archivo con -o; el código y la
# URL efectiva, a stdout.
download_release_file() {
    out="$(curl -fsSL --max-redirs 3 --max-filesize 52428800 --max-time 60 -w '\n%{http_code} %{url_effective}' -o "$2" "$1" 2>/dev/null)" \
        || fail6 "no se pudo descargar $1 (curl salió con $?)"
    # R-verificador: se valida CADA salto, no sólo el último (declarado →
    # 302 a un host fuera de la lista → 302 de vuelta al declarado se
    # detecta igual: el host fuera de la lista fue contactado).
    last_code=""
    while IFS= read -r hop; do
        [ -n "$hop" ] || continue
        code="${hop%% *}"
        effective="${hop#* }"
        case "$effective" in
            https://*) ;;
            *) fail6 "la descarga de $1 terminó en una URL que no es https ($effective)" ;;
        esac
        case "$effective" in *"@"*) fail6 "la URL efectiva trae userinfo ($effective)" ;; esac
        host_allowed "$effective" || fail6 "el redirect de la descarga terminó en un host no permitido ($effective)"
        last_code="$code"
    done <<EOF
$out
EOF
    [ "$last_code" = "200" ] || fail6 "la descarga de $1 respondió $last_code en el último salto (máximo 3 redirects)"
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
    out="$(curl -fsSL --max-redirs 3 --max-filesize 52428800 --max-time 8 -w '\n%{http_code}\n%{url_effective}' -H 'Accept: application/vnd.github+json' "$1" 2>/dev/null)" \
        || fail "no se pudo consultar $1 (curl salió con $?)"
    code="$(printf '%s\n' "$out" | tail -n 2 | head -n 1)"
    effective="$(printf '%s\n' "$out" | tail -n 1)"
    payload="$(printf '%s\n' "$out" | sed -e '$d' -e '$d')"
    [ "$code" = "200" ] || fail "la respuesta de $1 no es 200 (código $code)"
    api_redirect_allowed "$effective" || fail6 "el redirect de $1 terminó en un host no permitido ($effective)"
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
    # S39-corr: un prefijo sin marcador no se adopta por entorno (S23 se
    # mantiene en --apply): la salida es reinstalar con install.sh.
    if ! { [ -e "$PREFIX/$MARKER" ] || [ -L "$PREFIX/$MARKER" ]; }; then
        printf 'Selene: sin %s no se sabe quién manda; un prefijo sin marcador\n' "$MARKER"
        printf 'no se adopta por entorno. La salida es reinstalar con install.sh.\n'
        exit 3
    fi
    resolve_url
    installed_version
    fetch_tag "$URL"

    # Un prerelease no se ofrece solo (cuando la URL es /releases/latest), pero
    # si el que llama nombró ese tag explícitamente, lo está pidiendo: aplicarlo
    # es la forma de probar un release candidate antes de promover a estable.
    if [ -n "$P_SUFFIX" ] && ! explicit_tag_url; then
        printf 'El último release (%s) es una prerelease: no se aplica (misma política\n' "$TAG"
        printf 'que el aviso de versión). Para aplicarlo, apuntá SHELL_UPDATE_URL al\n'
        printf 'tag concreto: .../releases/tags/%s\n' "$TAG"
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

    asset_url

    if [ "$DRY_RUN" = 1 ]; then
        printf 'Se aplicaría (dry-run):\n'
        info "asset: $TARBALL_URL"
        info "digest: $DIGEST_URL"
        info "tag: $TAG (instalada: $INSTALLED)"
        info "después: SELENE_PREFIX=$PREFIX bash <árbol extraído>/install.sh"
        exit 0
    fi

    # S29: dos temporales distintos. El tarball y las listas del script viven
    # en el scratch; la extracción, en el otro. Es una capa de defensa en
    # profundidad, no una garantía que se pueda probar por sí sola: la que
    # bloquea el repro de la colisión de scratch es el filtro de tipos (los
    # symlinks ya están prohibidos).
    scratch="$(mktemp -d)" || fail6 "no se pudo crear el directorio scratch"
    extract="$(mktemp -d)" || fail6 "no se pudo crear el directorio de extracción"
    trap 'rm -rf "$scratch" "$extract"' EXIT

    # S37: el digest es la garantía de integridad (publicado por el release,
    # no declarado por el propio tarball): se baja y se verifica antes de
    # extraer. El VERSION interno se sigue exigiendo, como consistencia.
    download_release_file "$TARBALL_URL" "$scratch/tarball.tar.gz"
    download_release_file "$DIGEST_URL" "$scratch/digest.sha256"
    if ! command -v sha256sum >/dev/null 2>&1; then
        fail "no se encontró sha256sum: no se puede verificar el digest del release"
    fi
    expected="$(sed -n 's/^\([0-9a-fA-F]\{64\}\).*/\1/p' "$scratch/digest.sha256" | head -n 1)"
    [ -n "$expected" ] || die7 "el digest de $TARBALL_URL no tiene la forma esperada (hash de 64 hex): no se extrae nada"
    actual="$(sha256sum "$scratch/tarball.tar.gz" | sed -n 's/^\([0-9a-fA-F]\{64\}\).*/\1/p')"
    [ "$actual" = "$expected" ] || die7 "el digest del tarball ($actual) no coincide con el publicado ($expected): el archivo no es el que dice ser"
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
        # S40-corr: default-deny — sólo archivos (-) y directorios (d); todo
        # otro typeflag (symlink, FIFO, dispositivo, hardlink, socket,
        # desconocido) aborta la extracción.
        type="typeflag desconocido"
        case "$perms" in
            -*) ;;
            d*) ;;
            l*) type="symlink" ;;
            p*) type="FIFO" ;;
            c*) type="dispositivo de caracteres" ;;
            b*) type="dispositivo de bloques" ;;
            h*) type="hardlink" ;;
            s*) type="socket" ;;
        esac
        case "$perms" in
            -*) ;;
            d*) ;;
            *) die7 "el tarball de $TARBALL_URL trae un miembro especial ($type: ${listing#"$perms" }): sólo archivos y directorios se extraen" ;;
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
    # Cinturón, no una verificación que corra: el filtro de arriba ya prohibió
    # los symlinks del archivo, así que find -type d nunca devuelve un link y
    # la ruta no puede salir del temporal.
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

    # S39-corr: el --force del override aplica sólo cuando el marcador NO
    # declara owner (o declara self) — nunca cuando declara edition (el
    # mensaje tiene que decir la verdad: el marcador la declara). Y un
    # prefijo sin marcador no se adopta por entorno (se deniega arriba).
    install_args=""
    if [ "${SHELL_UPDATE_OWNER:-}" != "" ] && [ "$owner" = self ] \
            && [ "${OWNER:-}" != edition ]; then
        install_args="--force"
        info "el override del entorno redeclara el dueño: install.sh corre con --force"
    fi
    printf 'Selene: aplicando %s (instalada: %s) con install.sh del árbol extraído.\n' "$TAG" "$INSTALLED"
    if SELENE_PREFIX="$PREFIX" bash "$tree/install.sh" $install_args; then
        # S32: el éxito se prueba. El exit 0 del hijo no es evidencia.
        applied="$(tr -d ' \t\r\n' < "$PREFIX/VERSION" 2>/dev/null)" || applied=""
        applied="${applied#v}"
        if [ "$applied" != "$tag_norm" ]; then
            printf 'error: install.sh salió 0 pero el prefijo quedó en "%s" (se esperaba %s)\n' "${applied:-sin VERSION}" "$tag_norm" >&2
            exit 8
        fi
        # S38-corr: el éxito se prueba contra un árbol mínimo cruzando las
        # rutas que la shell necesita para arrancar (las mismas que
        # RUNTIME_PATHS de install.sh), no tres nombres elegidos a mano.
        for required in shell.qml shell.json VERSION Components Modules Services; do
            if [ ! -e "$PREFIX/$required" ]; then
                printf 'error: install.sh salió 0 pero el árbol quedó incompleto (falta %s)\n' "$required" >&2
                exit 8
            fi
        done
        if [ ! -f "$PREFIX/$MARKER" ]; then
            printf 'error: install.sh salió 0 pero el árbol quedó incompleto (falta %s)\n' "$MARKER" >&2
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
