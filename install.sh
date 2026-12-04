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
FORCE=0
MARKER=".selene-install"

# Lo único que la shell necesita en runtime. Tests, diseño y documentación
# quedan afuera a propósito: no se instalan en el equipo del usuario.
# El ciclo completo viaja con la instalación: sin estos, una máquina con
# Selene instalada no tiene con qué actualizarse ni desinstalarse, y
# update.sh/uninstall.sh sourcean scripts/prefix.sh desde su propio dir.
RUNTIME_PATHS=(shell.qml Components Modules Services shell.json VERSION
               update.sh uninstall.sh scripts)

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
info() { printf '  %s\n' "$*"; }

# Valida el marcador y deja OWNER (vacío si la clave owner no está). Un
# marcador corrupto es un error de configuración, no una declaración de dueño:
# falta la línea name=selene; una línea de dueño que no parsea como
# owner=<valor no vacío> —vacía, con espacios, tab, CR, "=", en mayúsculas,
# con la clave disfrazada o sin "=" (R4-001)—; o la clave owner duplicada. El diagnóstico es el
# mismo en install.sh y update.sh: la recuperación es editar el marcador (una
# línea name=selene y una owner=self|edition) o borrarlo. En install.sh esto
# va antes de la rama de prefijo ajeno: un marcador roto no puede autorizar
# un reemplazo, ni siquiera con --force.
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

for arg in "$@"; do
    case "$arg" in
        --force) FORCE=1 ;;
        -h|--help)
            printf 'uso: %s [--force]\n\n' "$(basename "$0")"
            printf 'Instala Selene y preserva tu shell.json.\n\n'
            printf '  --force   reemplaza un prefijo existente aunque no tenga el marcador\n'
            printf '            de Selene (%s). El árbol anterior se respalda antes.\n\n' "$MARKER"
            printf 'Prefijo por defecto:\n  %s\n' "$PREFIX"
            exit 0
            ;;
        *) printf 'error: argumento desconocido: %s\n' "$arg" >&2; exit 2 ;;
    esac
done

# ---- Prefijo ----
PREFIX="$(validate_prefix "$PREFIX" "$HOME")" || exit 1

# ---- Marcador corrupto: error de configuración, antes de cualquier rama ----
# Un marcador corrupto no autoriza a nadie, ni siquiera con --force: hoy la
# rama de prefijo ajeno con --force reemplazaba un árbol cuyo marcador no era
# un archivo regular, contradiciendo el contrato. Un symlink tampoco es un
# archivo regular —aunque apunte a un marcador válido, y aunque esté roto—.
# El diagnóstico es el mismo que el de update.sh.
if { [ -e "$PREFIX/$MARKER" ] || [ -L "$PREFIX/$MARKER" ]; }; then
    if [ -L "$PREFIX/$MARKER" ] || ! [ -f "$PREFIX/$MARKER" ]; then
        die "el marcador $PREFIX/$MARKER existe pero no es un archivo regular (¿symlink, directorio, FIFO?): dejá un archivo regular con una línea name=selene y una owner=self|edition, o borralo"
    fi
    marker_validate "$PREFIX/$MARKER"
fi

# Un prefijo ocupado sólo se reemplaza si el marcador acredita que es nuestro.
# `shell.qml` no alcanza: cualquier directorio puede tener uno. Un symlink
# también es un prefijo ocupado, aunque esté roto y `-e` no lo vea: la
# activación lo corre con `-e` || `-L` y la puerta tiene que coincidir.
if { [ -e "$PREFIX" ] || [ -L "$PREFIX" ]; } && ! is_selene_tree "$PREFIX"; then
    if [ "$FORCE" = 1 ]; then
        info "prefijo sin marcador; --force: se respalda y se reemplaza"
    else
        die "el prefijo existe y no es una instalación de Selene (falta $MARKER): $PREFIX
  Si es una instalación vieja tuya o un árbol que querés reemplazar:
    SELENE_PREFIX=\"$PREFIX\" $0 --force
  Si no querés tocar ese directorio, elegí otro prefijo:
    SELENE_PREFIX=/otra/ruta $0"
    fi
fi

# Adoptabilidad y política son preguntas distintas (Fase 2): `name=selene`
# acredita que el árbol es de Selene, pero `owner=edition` declara que manda
# la edición. Nuestro instalador no lo adopta, igual que ante la ausencia del
# marcador. Un marcador sin clave owner es viejo: lo escribió este script.
if is_selene_tree "$PREFIX"; then
    case "${OWNER:-}" in
        ""|self) ;;
        *)
            if [ "$FORCE" = 1 ]; then
                info "el marcador declara owner=$OWNER; --force: se respalda y se reemplaza"
            else
                die "el árbol pertenece a la edición (owner=$OWNER): no se adopta: $PREFIX
  Si igual querés reemplazarlo:
    SELENE_PREFIX=\"$PREFIX\" $0 --force"
            fi
            ;;
    esac
fi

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

# ---- Exclusión mutua ----
# Dos instalaciones concurrentes competían por la activación: la que perdía el
# `mv` final metía su staging DENTRO del árbol de la otra y aun así reportaba
# éxito. El lock serializa la parte destructiva y la guarda de abajo convierte
# cualquier carrera restante en un error en vez de un árbol anidado.
LOCK="${PREFIX}.lock"
command -v flock >/dev/null 2>&1 || die "hace falta 'flock' (paquete 'util-linux')"
mkdir -p "$(dirname "$LOCK")"
# Abrir con `>` truncaría un lock que ya existía; `>>` lo crea sin pisar
# contenido previo. Y si hay un symlink, abrirlo escribiría fuera del prefijo
# (el truncado caería en su destino): se rechaza en vez de seguir el enlace.
if [ -L "$LOCK" ]; then
    die "el lock $LOCK es un symlink: abrirlo escribiría fuera del prefijo
  Elegí otro prefijo:
    SELENE_PREFIX=/otra/ruta $0"
fi
exec 9>>"$LOCK"
if ! flock -n 9; then
    die "ya hay otra instalación de Selene en curso sobre $PREFIX
  Esperá a que termine y volvé a intentar."
fi

# ---- Árbol nuevo en staging ----
# Se arma completo al costado y recién después se activa: si algo falla a mitad
# de la copia, la instalación que está en uso queda intacta.
staging="${PREFIX}.new.$$"
backup=""
# El trap no sólo limpia: si la activación quedó a mitad de camino y el árbol
# vivo desapareció, devuelve el backup a su lugar.
trap 'rm -rf "$staging"; if [ -n "$backup" ] && { [ -e "$backup" ] || [ -L "$backup" ]; } && [ ! -e "$PREFIX" ]; then mv "$backup" "$PREFIX"; fi' EXIT

rm -rf "$staging"
mkdir -p "$staging"

for path in "${RUNTIME_PATHS[@]}"; do
    cp -R "$REPO_DIR/$path" "$staging/"
done

# El marcador es lo que `uninstall.sh` exige antes de borrar y lo que este
# script exige antes de mover un prefijo existente. La línea owner=self
# declara quién manda (Fase 2): un árbol que instalamos nosotros es nuestro.
{
    printf 'name=selene\n'
    printf 'version=%s\n' "$(cat "$REPO_DIR/VERSION" 2>/dev/null || printf 'desconocida')"
    printf 'installed_at=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || printf 'desconocido')"
    printf 'owner=self\n'
} > "$staging/$MARKER"

# `shell.json` es config del usuario: si existe, entra encima del default.
# `-P` conserva un symlink (dotfiles, stow) en vez de materializarlo.
config_source=""
if [ -L "$PREFIX/shell.json" ] || [ -f "$PREFIX/shell.json" ]; then
    config_source="$PREFIX/shell.json"
else
    # Sin árbol vivo (por ejemplo, un SIGKILL a mitad de la activación) la única
    # copia de la config está en el backup más reciente.
    #
    # "Más reciente" es mtime, no orden alfabético: dentro del mismo segundo el
    # sufijo del pid rompe el orden por nombre (`.99` ordena después de
    # `.1234`), y ordenar por nombre restauraba la config más vieja justo
    # cuando el árbol vivo ya no estaba. Se recorre todo: cortar en el primer
    # candidato descartaba los demás por un symlink roto en el más viejo.
    newest=""
    for candidate in "${PREFIX}".bak.*; do
        [ -d "$candidate" ] || continue
        [ -f "$candidate/shell.json" ] || continue
        if [ -z "$newest" ] || [ "$candidate" -nt "$newest" ]; then
            newest="$candidate"
        fi
    done
    if [ -n "$newest" ]; then
        config_source="$newest/shell.json"
    fi
fi

if [ -n "$config_source" ]; then
    cp -P "$config_source" "$staging/shell.json"
    info "config del usuario preservada (shell.json)"
fi

# ---- Activación ----
# El prefijo previo puede no ser un directorio: un archivo o un symlink suelto
# en esa ruta también hay que correrlo antes de poner el árbol nuevo, o el
# `mv` final falla con un diagnóstico que no es el problema. `-L` cubre el
# symlink roto, donde `-e` no alcanza.
if [ -e "$PREFIX" ] || [ -L "$PREFIX" ]; then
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

if [ -e "$PREFIX" ]; then
    die "el prefijo reapareció durante la activación: $PREFIX
  Alguien escribió ahí mientras corría esta instalación. Revisá ese directorio y volvé a intentar."
fi

mv "$staging" "$PREFIX"
trap - EXIT

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
printf '\nListo. Para arrancar la shell:\n'
printf '  qs -c selene\n\n'
printf 'Para que arranque con Hyprland, en %s/hypr/hyprland.conf:\n' "$config_home"
printf '  exec-once = qs -c selene\n'
