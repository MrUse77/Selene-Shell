# Selene — la shell de MoonArch

Shell de escritorio para Quickshell/QML sobre Hyprland. Selene usa la paleta
MoonArch activa y una identidad visual propia basada en cápsulas, tarjetas,
glow tenue, fase lunar y las curvas de animación del compositor.

## Instalación

Requisitos:

- **Quickshell 0.3.2 o superior** (`quickshell` o `quickshell-git`). La shell se
  apoya en APIs que cambian entre versiones, así que el instalador rechaza
  versiones anteriores en vez de fallar raro después.
- **Hyprland** con su IPC disponible.
- Servicios que la shell consume: PipeWire + WirePlumber (audio), UPower
  (batería), `bluetoothctl` (bluetooth), `hyprctl` (workspaces y foco).

### Instalador

```bash
./install.sh
```

Instala el árbol de runtime como configuración de Quickshell en
`${XDG_CONFIG_HOME:-~/.config}/quickshell/selene`, que es de donde la lee
`qs -c selene`.

**Preserva `shell.json`**: una reinstalación reemplaza código, nunca tus
preferencias. El árbol anterior queda completo en `selene.bak.<fecha>.<pid>/`
(con sufijo `-1`, `-2`… si el mismo proceso instaló dos veces en el mismo
segundo). Si el árbol vivo desapareció a mitad de una activación, la config se
recupera del backup más reciente por fecha, no del que ordena último por nombre.

**Identifica la instalación con un marcador**: además del árbol, deja
`.selene-install` (nombre, versión y fecha) en el prefijo. Ese archivo es lo que
el instalador exige antes de mover un prefijo existente y lo que el
desinstalador exige antes de borrar: ninguno de los dos actúa sobre un
directorio que no lo tenga, aunque adentro haya un `shell.qml`. Para reemplazar
un árbol anterior a ese marcador hay que pasar `--force`, y se respalda igual.

Dos instalaciones simultáneas no se pisan: la segunda sale con un error que
nombra la instalación en curso (`flock` sobre `selene.lock`).

El destino se puede cambiar con `SELENE_PREFIX=/ruta/absoluta`; el instalador y
el desinstalador rechazan rutas relativas, `$HOME`, `/` y cualquier ruta que
contenga al `$HOME`, y el desinstalador sólo borra un directorio que tenga el
marcador de Selene.

Después, para arrancarla:

```bash
qs -c selene
```

y para que arranque con Hyprland, en `~/.config/hypr/hyprland.conf`:

```
exec-once = qs -c selene
```

### Desinstalar

```bash
./uninstall.sh --dry-run   # muestra qué eliminaría
./uninstall.sh             # elimina el árbol, conserva los backups
./uninstall.sh --force     # borra aunque falte el marcador (instalación vieja)
```

`--force` es un borrado, no una reinstalación: no deja respaldo del árbol que
elimina. Si querés conservarlo, movelo vos antes.

No mata el proceso de la shell ni toca tu config de Hyprland, a propósito.

### Desarrollo

Para probar un checkout sin instalarlo, se corre en el lugar:

```bash
qs --path .
```

Esa instancia convive con la instalada: cada una tiene su propia superficie. Si
corrés las dos a la vez vas a ver dos barras.

## Inicio e IPC

Hyprland inicia una única instancia con:

```sh
qs -c selene
```

Entradas IPC públicas:

```sh
qs -c selene ipc call selene openApps       # aplicaciones + selector de modo
qs -c selene ipc call selene openWindows    # ventanas activas
qs -c selene ipc call selene openRun        # ejecutar comando sin shell implícito
qs -c selene ipc call selene openThemes     # temas MoonArch validados
qs -c selene ipc call selene togglePower    # menú de sesión
qs -c selene ipc call selene toggleDashboard
qs -c selene ipc call selene themeReload
qs -c selene ipc call selene dnd
qs -c selene ipc call selene clearNotifs
```

`toggleLauncher` se conserva como alias IPC compatible, pero las integraciones
nuevas deben abrir el modo concreto.

## Atajos migrados desde Rofi

| Atajo | Selene |
| --- | --- |
| `SUPER+M` | Apps; `Tab`/`Shift+Tab`, `Ctrl+1…4` o las cápsulas cambian entre Apps, Active Apps, Run y Themes |
| `SUPER+Tab` | buscador de ventanas Hyprland activas; enfoca la elegida |
| `SUPER+R` | runner con argumentos separados por comillas/escapes y errores visibles |
| `SUPER+SHIFT+X` | Lock/Sleep inmediatos; Log out/Reboot/Shutdown piden confirmación |
| `SUPER+SHIFT+T` | selector buscable de IDs que `moonarch theme --list` valida dinámicamente |

El prefijo `=` activa la calculadora desde el launcher unificado; `Enter` copia
el resultado mediante `wl-copy`. Selene es el único dueño del escritorio: barra,
lanzador, notificaciones, OSD, menú de sesión y dashboard salen de este proceso,
y el stack que cumplía esos roles antes —Waybar, Rofi, Eww y Dunst— ya no está
en el repositorio de dotfiles.

## Actualizaciones

El contador de la barra abre una consola propia, sin terminal externa. Ejecuta
`paru -Syu --noconfirm --sudo /usr/bin/pkexec` por defecto, muestra stdout/stderr en vivo,
informa el código
de salida y permite cancelar el proceso. **`--noconfirm` no pide confirmación
antes de instalar las actualizaciones.** Se puede reemplazar el comando con
`SHELL_UPDATES_COMMAND` o la clave `updatesCommand` de `shell.json`.

Los pasos privilegiados usan `pkexec`: el agente de polkit del sistema pide la
contraseña y Selene no la lee ni la almacena. Hace falta un agente de polkit
activo en la sesión.

El historial se limpia al cerrar la consola cuando la corrida ya terminó. Si el
proceso sigue corriendo, la salida se conserva y reabrir la consola la muestra;
y el resultado que llega con la consola cerrada también se conserva, porque un
resultado que todavía no viste no se descarta. La consola no es una terminal
interactiva y no escribe en stdin.

Cancelar no termina la transacción privilegiada: el proceso que Selene rastrea
muere, pero los pasos que corren como root pueden sobrevivir. Cuando eso puede
pasar, la consola lo dice y nombra con qué verificarlo.

### Aviso de versión

Al arrancar, y después una vez por día cuando hay respuesta, Selene consulta la
última release en `api.github.com` y muestra el aviso en el dashboard. Si el
chequeo falla no se anuncia nada y se reintenta cada 30 minutos: un corte de red
no deja el aviso viejo en pantalla ni espera 24 h para recuperarse.

Ese chequeo hace una request a un tercero y se puede **apagar** con la clave
`updateCheck` de `shell.json` (`false`) o con `SHELL_UPDATE_CHECK=0`. Sin la
clave, el default es `true`. Un tag con sufijo (`v0.2.0-rc1`) se publica como
prerelease y nunca se ofrece como actualización, y el link de descarga sólo se
abre si es una URL de este repositorio.

El release no sale si la suite del árbol tagueado no pasa: `release.yml` llama a
`ci.yml` (job `verificar`) y publica recién cuando esa verificación termina en
verde — un commit con el CI rojo no genera release ni asset.

### Dueño del árbol y `update.sh`

Con un solo dueño del árbol, el ciclo completo vuelve a ser nuestro —
instalar, actualizar, desinstalar — y `update.sh` es el único punto de
entrada de la actualización. Dos modos, y el default es el seguro:

```bash
./update.sh                     # --check: consulta y compara; reporta, no toca nada
./update.sh --apply             # descarga el tarball del release y actualiza
./update.sh --apply --dry-run   # informa lo que haría, sin bajar ni extraer
```

El dueño del árbol **no se declara en `shell.json`** (ninguna clave de
política vive en ese archivo): sale de la cadena
**`SHELL_UPDATE_OWNER` → línea `owner=` del marcador `.selene-install` →
`self`**. En el marcador son dos claves con dos preguntas: `name=selene`
responde «¿este árbol es de Selene?» (adoptabilidad) y `owner=self|edition`
responde «¿quién manda?» (política). Sin marcador no se sabe quién manda:
`update.sh` lo trata como de la edición (exit `3`, sin red; la salida es
reinstalar con `install.sh`, que deja el marcador). Un marcador viejo **sin
clave `owner`** lo escribió nuestro instalador: es `self`. Un valor presente
que no sea exactamente `self` o `edition` —venga del entorno o del
marcador— es un error de configuración (exit `2`): un typo no habilita
actualizaciones en silencio.

**Un marcador corrupto es un error de configuración, no una declaración de
dueño — y las dos puertas se niegan igual: `update.sh` con exit `2` y sin
red; `install.sh` aun con `--force`.** Es corrupto un marcador que exista y
no sea un archivo regular — **cualquier symlink cuenta** (a `/dev/null`,
roto, o a un archivo con un marcador válido: no se sigue el enlace), igual
que un directorio o un FIFO —; que no declare `name=selene` (falta, BOM, o
CRLF que rompen la línea); que declare `owner=` más de una vez; que tenga
una línea de dueño que no parsea como `owner=<valor no vacío>` (`owner=`
vacía, `owner =` con espacio, `OWNER=` en mayúsculas, `xowner=` disfrazada,
tab, CR, `=` en el valor, bytes no-ASCII); o que tenga comentarios o
anotaciones que contengan `owner`: **el marcador es un archivo `clave=valor`
estricto, sin comentarios** — una línea `# owner=edition to lock` lo vuelve
corrupto, porque el escaneo ve `owner` aunque la línea esté comentada y
preferimos fallar a adivinar. La corrupción se detecta siempre, con entorno
o sin él. `update.sh` termina con:

```text
error: el marcador … declara owner más de una vez: reescribí la línea, no la agregues
```

y `install.sh` se niega con el mismo diagnóstico. Para cambiar de dueño,
**reescribí la línea, no la agregues**: un
`echo owner=edition >> .selene-install` deja dos claves y produce ese error.
La recuperación es explícita: **reescribí la línea** —dejá una única
`owner=self` o `owner=edition`— o **reinstalá con `install.sh`**, que
redeclara `owner=self`. **Borrar el marcador no restaura las
actualizaciones**: sin marcador el árbol se trata como de la edición (exit
`3`); también funciona `uninstall.sh`, que sólo exige la presencia del
marcador y borra el árbol completo.

La URL de releases sale de `SHELL_UPDATE_URL` o, por defecto, del endpoint de
este repo (`repos/MrUse77/Selene-Shell/releases/latest`): un espejo puede
cambiar el host, no el repo — el mismo criterio de prefijo confiable que el
aviso de versión. Las dos descargas corren con `--proto '=https'`, tope de
tamaño y rechazan userinfo (`@` antes del host). La **consulta del API no
sigue ningún redirect** (`--max-redirs 0`) y exige una respuesta `200` al
host declarado: un 302 —aun con cuerpo JSON— no se usa. La **descarga del
asset sí permite hasta 3 redirects** (GitHub los usa para sus assets), pero
se verifica la **URL efectiva de cada salto** contra una lista de hosts: el
host declarado y, sólo si el declarado es `api.github.com`, los hosts de
assets de GitHub (`codeload.github.com`,
`objects.githubusercontent.com`,
`release-assets.githubusercontent.com`). Un espejo propio no hereda esos
hosts. Y el destino final también tiene que responder `200`: un 302 con
cuerpo gzip válido no se extrae.
El tag sale del campo
`tag_name` (parseo acotado, sin `jq`), tiene que tener forma `v<n>.<n>.<n>`
con sufijo opcional —con el sufijo acotado, porque entra en la URL del
tarball— y los componentes acotados a nueve dígitos antes de comparar; una
prerelease publicada nunca se ofrece ni se aplica, igual que en el aviso de
versión, pero la estable sí reemplaza a su propio rc (instalada `X.Y.Z-rc`
con publicado `X.Y.Z` → hay versión nueva). La versión instalada sale del
`VERSION` del árbol y, si falta, del `version=` del marcador
`.selene-install`; sin ninguna de las dos, el prefijo no es una instalación
de Selene y se dice.

**`--apply` nunca degrada ni reinstala por reinstalar**: la comparación
contra la instalada va **antes** de descargar — si lo instalado ya es el
último release, sale sin bajar nada, y si está adelante del release no toca
nada (exit `9`). Sólo con un release posterior baja el **asset del
release** y su digest, desde una **plantilla fija** con el tag ya validado
(`…/releases/download/<tag>/selene-<tag>.tar.gz` y su `.sha256`, que
`release.yml` publica con el mismo conjunto de archivos que instala
`install.sh`) — la ruta no puede escaparse.

Los redirects **sí se permiten** (GitHub los usa para sus assets), acotados
a 3 saltos y con el **destino verificado**: la URL efectiva tiene que tener
el host declarado o, si el declarado es `github.com`, uno de los hosts de
assets de GitHub (`codeload.github.com`,
`objects.githubusercontent.com`,
`release-assets.githubusercontent.com`). Un espejo propio no hereda esos
hosts: su redirect a codeload termina en un host no permitido. El digest se
baja por el mismo camino y se **verifica antes de extraer**: si no coincide
con el publicado, no se instala (exit `7`). El `VERSION` interno del
tarball se sigue exigiendo, pero como consistencia — la garantía es el
digest publicado por el release, no un dato que el propio tarball declara.

La extracción tiene sus cinturones: **dos temporales distintos** — el
tarball y las listas del script viven en uno, la extracción en otro, así
que un miembro del tarball que se llame como un archivo scratch del script
no puede chocar con la redirección propia (la colisión que escribió afuera
ya se reprodujo una vez); es una **capa de defensa en profundidad**, no una
garantía que se pueda probar por sí sola: la que bloquea el repro es el
filtro de tipos. El archivo se **lista antes de extraer** y se aborta si
trae rutas absolutas, `..` o **miembros especiales de cualquier tipo**:
symlinks, FIFOs, dispositivos, hardlinks y cualquier otro tipo que no sea
archivo o directorio. Se extrae con `--no-same-owner --no-same-permissions`,
y el árbol detectado tiene que ser un directorio real con su ruta bajo el
temporal (cinturón: los symlinks ya están prohibidos en el archivo).

**El tarball tiene que ser el release**: el `VERSION` de adentro tiene que
coincidir con el tag o no se instala (es la misma garantía que
`release.yml` da al publicar). Y **el éxito se prueba contra un árbol
mínimo**: después de que el `install.sh` del árbol extraído termine en 0 —
es él quien escribe el prefijo, que preserva tu `shell.json` — se relee el
`VERSION` del prefijo y se exige el tag, y se cruza contra las rutas que la
shell necesita para arrancar (`shell.qml`, `Components`, `Modules`,
`Services`, `shell.json`, `VERSION`) y el marcador; un install.sh que vacía
el prefijo y escribe el tag no reporta éxito. Si el dueño lo decidió el
**entorno** (`SHELL_UPDATE_OWNER=self`) y el marcador no declara
`owner=edition`, el `install.sh` del release corre con `--force` y el
override termina; si el marcador declara `edition`, no se fuerza y el
install.sh se niega (exit `8`). El temporal se borra al terminar.

Exit codes:

| Código | Significado |
| --- | --- |
| `0` | al día, prerelease no ofrecida, o `--apply` terminado (y el `--dry-run` que informa lo que haría) |
| `2` | configuración inválida (dueño, URL o prefijo) |
| `3` | dueño `edition`: actualización denegada |
| `4` | no se pudo determinar (red, timeout, respuesta sin estado 200, respuesta inválida, prefijo sin versión) |
| `5` | hay versión nueva (`--check`) |
| `6` | descarga o URL (también en `--check`, si el redirect de la consulta cae fuera de la lista de hosts) |
| `7` | `--apply`: archivo inválido o `VERSION` que no coincide con el tag |
| `8` | `--apply`: falló `install.sh` |
| `9` | `--apply`: la versión instalada ya es posterior al último release; no se degrada |

El contrato entre repos: la edición declara su dueñez en el marcador
(`owner=edition` en `.selene-install`) — un estado que ya nadie produce pero
que el código conserva por completitud —, el instalador deja el marcador y
lo exige antes de escribir, y `VERSION` es la fuente de verdad del release
publicado. Selene nunca lee la configuración de otro producto para decidir.
No confundir con `updatesCommand` (el comando del sistema que corre la
consola de actualizaciones de la barra) ni con `updateCheck` (el aviso de
versión).

> Estado: esta política vive en la rama `feat/update-ownership`, que
> **no se integra** en `main` hasta que el acuerdo de dueñez con MoonArch se decida.

## Identidad

El nombre que muestra el dashboard, el locale del calendario y las tipografías
salen de la cadena del patrón: **entorno → `shell.json` → valor del sistema**.
Sin configurar nada el resultado es el de siempre: el usuario del sistema, el
locale del sistema y las dos Nerd Fonts por defecto.

| Qué | Entorno | `shell.json` | Default |
| --- | --- | --- | --- |
| Nombre mostrado | `SHELL_DISPLAY_NAME` | `displayName` | `$USER` |
| Locale del calendario | `SHELL_LOCALE` | `locale` | locale del sistema |
| Tipografía | `SHELL_FONT` | `fontFamily` | `Hack Nerd Font` |
| Tipografía mono | `SHELL_MONO_FONT` | `monoFamily` | `CaskaydiaMono Nerd Font` |

## Theming MoonArch

`Services/Theme.qml` deriva tokens desde
`~/.local/share/moonarch/themes/current/waybar.css` y `ghostty.conf`, con
fallback integrado. El selector no duplica la lógica de cambio: Selene lista y
aplica mediante el comando de temas resuelto (`SHELL_THEME_COMMAND` →
`MOONARCH_THEME_COMMAND` → `themeCommand` de `shell.json` → default
`~/.local/bin/moonarch theme`) con los flags propios al final
(`--list|--apply ID`). El comando se parte como línea de comandos sin shell
(comillas y escapes soportados): un path con espacios va entre comillas. El
proveedor mantiene validación, swap atómico, reload
y rollback. Tras aplicar, Selene recarga los tokens inmediatamente; el poll de
archivos queda como respaldo.

## Íconos del launcher

El launcher no toma los íconos de aplicación del tema de íconos activo: los
resuelve `Services/AppIcon.qml`, que indexa con un solo `find` los íconos que
cada aplicación publica en `hicolor` y en `pixmaps` (según `XDG_DATA_HOME` y
`XDG_DATA_DIRS`, exports de Flatpak incluidos) y le entrega la ruta absoluta a
`IconImage`. La prioridad es SVG escalable, después el raster de mayor tamaño y
al final los simbólicos monocromo. Si la aplicación no publica ícono propio se
conserva el ícono del tema y, como último recurso, `application-x-executable`.
El índice se refresca al abrir el launcher, como mucho una vez por minuto.

## Rollback

Waybar, Rofi, Eww y Dunst ya no están en el repositorio: su configuración se
eliminó y el instalador dejó de ofrecer sus paquetes. Volver atrás es una
operación de Git, no un cambio de binding:

1. `git revert` del squash que integró la migración en `MoonArch`, para recuperar
   las cuatro configuraciones y las entradas del instalador;
2. reinstalar los paquetes que necesites (`paru -S waybar rofi dunst`), porque el
   instalador ya no los incluye;
3. quitar `qs -c selene` del autostart de Hyprland y recargar la sesión.

El selector sin argumentos **delega en Selene** (`qs -c selene ipc call selene
openThemes`): no abre una UI propia, y si Quickshell no está corriendo falla con
un mensaje que nombra `--list` y `--apply`. Esos dos modos, más la forma
posicional, siguen funcionando sin Selene.

## Estructura

```text
shell.qml               composición por pantalla + IPC
Services/               Theme, Anim, estado y coordinación global de overlays
Components/             Card, Capsule, MoonDisc y controles compartidos
Modules/Bar/             barra Selene
Modules/Launcher/        Apps, Active Apps, Run, Themes y calculadora
Modules/PowerMenu/       acciones de sesión y confirmaciones destructivas
Modules/Dashboard/       control center
Modules/Notifications/   servidor e historial freedesktop
Modules/Osd/             OSD de volumen
```

## Contribuir

Flujo, tipos de commit, labels y las cuatro verificaciones que corre el CI:
**[CONTRIBUTING.md](CONTRIBUTING.md)**. Para reportar, hay formularios en
`.github/ISSUE_TEMPLATE/` con el componente real que corresponda.
