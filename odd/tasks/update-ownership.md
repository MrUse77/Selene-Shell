# update.sh: la política de dueñez, en un script

`update.sh` junto a `install.sh` y `uninstall.sh`. Decide **si** Selene puede
actualizarse según quién es dueño del árbol; averigua la última versión
publicada por URL y, con `--apply`, deja la escritura del prefijo en el
`install.sh` del árbol descargado. No inventa un segundo camino de escritura.

## Specs

S1. **El artefacto.** `update.sh` en la raíz del repo, ejecutable, al lado de
    `install.sh` y `uninstall.sh`. Corre con `sh`. Es el único punto de entrada
    de una actualización de la shell; cualquier cosa que reemplace el árbol pasa
    por acá.

S2. **La clave.** `shell.json` admite `updateOwner` con valores `self` y
    `edition`. **Ausente = `self`.** Cadena de resolución igual que el resto del
    repo: `SHELL_UPDATE_OWNER` (entorno) → `shell.json.updateOwner` → `self`. Un
    valor desconocido se trata como el default y se dice, no se adivina.

S3. **Dueño `edition`: se niega.** `update.sh` sale sin tocar nada, imprime que
    el árbol pertenece a la edición, y dice cómo se actualiza (una edición
    nueva). No ofrece alternativas que no existen ni sugiere `--force`. Exit
    code propio y estable: `3`. La negativa es previa y barata: con dueño
    `edition` no hay red ni consulta de URL, en ninguno de los dos modos.

S4. **Consulta por URL y compara contra lo instalado.** `update.sh` tiene dos
    modos, y el default es el seguro.

    **`--check` (también sin argumentos):** obtiene el último tag publicado
    desde una URL declarable y lo compara con la versión instalada:
    - URL: `SHELL_UPDATE_URL` → `shell.json.updateUrl` → default
      `https://api.github.com/repos/MrUse77/Selene-Shell/releases/latest`.
      Sólo se acepta `https://`; cualquier otro esquema es un error de
      configuración, no una descarga.
    - Se consulta con `curl -fsSL --max-time 8` (mismo patrón que
      `Services/UpdateCheck.qml:58`).
    - El tag se extrae del campo `tag_name` sin `jq`: parseo acotado y
      estricto, y si el valor no tiene forma `v?<n>.<n>.<n>[-sufijo]` se trata
      como respuesta inválida.
    - Versión instalada: `$PREFIX/VERSION`; si falta, el `version=` del
      marcador `.selene-install`; si tampoco hay, es un prefijo no-Selene y se
      dice.
    - Comparación por componentes numéricos, no `sort -V` a secas, para que un
      sufijo de prerelease no se confunda con una estable.
    - `update.sh` **no** aplica nada: informa. Instalar sigue siendo trabajo
      de `install.sh`.

    **`--apply`:** mismo portón de política primero (con dueño `edition` sigue
    negándose con exit `3`, sin red). Después:
    1. Averigua el tag objetivo por la misma URL declarable.
    2. Descarga el tarball del release a un directorio temporal
       (`mktemp -d`): `https://github.com/MrUse77/Selene-Shell/archive/refs/tags/<tag>.tar.gz`.
    3. **Verifica antes de extraer**: sólo `https://`, y el prefijo del
       host+ruta tiene que ser el esperado (mismo criterio que
       `isTrustedReleaseUrl` del lado QML: prefijo de URL confiable, no un
       chequeo de "contiene").
    4. Extrae en el temporal y comprueba que el `VERSION` de adentro coincida
       con el tag. Si no coincide, aborta: es exactamente lo que
       `release.yml` garantiza al publicar, así que un desacuerdo significa
       que el artefacto no es el que dice ser.
    5. Compara contra la versión instalada con la misma comparación por
       componentes de `--check` y **nunca se reemplaza hacia atrás**: si la
       instalada ya es el último release, sale `0` sin descargar nada; si la
       instalada está adelante del último release, no se degrada el árbol y
       sale `9`; sólo si el release es posterior sigue el flujo.
    6. Invoca `install.sh` del árbol extraído pasándole `SELENE_PREFIX`, y
       **borra el temporal**. `update.sh` nunca escribe el prefijo: el único
       escritor sigue siendo `install.sh`.
    7. Exit codes nuevos para `--apply`: `6` = descarga o verificación de URL
       falló; `7` = el `VERSION` del tarball no coincide con el tag; `8` =
       falló `install.sh`; `9` = la versión instalada ya es posterior al
       último release (no se degrada nunca). Sin dependencias nuevas: `curl`
       y `tar` ya se usan en el ecosistema del repo.
    8. `--apply --dry-run` informa lo que haría, sin descargar ni extraer.

S5. **Un solo escritor.** En `--check`, `update.sh` no escribe el árbol ni
    descarga nada: reporta. En `--apply` tampoco es la excepción: el tarball
    va a un temporal, se verifica y la escritura del prefijo la hace el
    `install.sh` de ese árbol, que preserva `shell.json` como siempre.

S6. **No lee config ajena.** Nada de `~/.config/moonarch/*`. Un producto leyendo
    la config de otro es el acoplamiento que este contrato evita; el dueño se
    declara en `shell.json`.

S7. **Verificable sin la máquina objetivo.** Contratos Python que afirman la
    política, los exit codes y los mensajes, más un harness que **ejecuta** el
    script en un `mktemp -d` contra un servidor falso local (TLS con
    certificado propio y `python3 -m http.server` en un puerto efímero,
    sirviendo el JSON del release y un tarball preparado): cubre los exit
    codes de los dos modos sin red real — al día, versión nueva, divergencia,
    prerelease, `edition` sin red, URL no confiable rechazada, respuesta
    inválida, prefijo sin versión, descarga fallida y `VERSION` del tarball
    que no coincide.

S8. **Documentado.** README con el contrato entre repos: `updateOwner`,
    `updateUrl`, `.selene-install` como declaración de dueñez, `VERSION` como
    fuente de verdad por release, y que esta rama **no se integra** hasta que
    se decida.

S9. **Sin cambio para nadie.** El default `self` es el comportamiento actual:
    nadie que no configure nada ve una diferencia.

## Tasks

- T1 — `update.sh` con la cadena de política, los dos dueños, los dos modos y
  los exit codes 0/2/3/4/5 (y 6/7/8 en `--apply`).
- T2 — `tests/test_update_contracts.py`: contratos + harness de ejecución en
  sandbox con servidor falso.
- T3 — `shell.json` con `updateOwner` y `updateUrl` en `null`.
- T4 — README: la sección del contrato entre repos.

## Log

- L1 (pedido del usuario, verbatim): «Habria que hacer un update.sh en todo caso» y
  «Va, para el checkout como seria?».
- L2: decisión del usuario sobre el origen de los bytes — «Sólo la política,
  comando declarable»: `update.sh` no descarga, delega en `updateCommand`. El
  checkout por git queda como una implementación posible de ese comando, no como
  camino propio.
- L3: pedido del agente de MoonArch — que Selene respete al dueño declarado
  (`selene_owner`, `self`/`edition`) y exponga un punto de entrada único. Se
  acepta la política; el detonante sigue viviendo en el archivo de la edición y
  se materializa en `shell.json`, que es el nuestro.
- L4: el mantenedor pidió construir esto **en una rama aparte, sin integrar**.
- L5: corrección del mantenedor — el origen del dato es una URL consultada con
  `curl -fsSL --max-time 8` y comparada contra la versión instalada en el
  prefijo, en lugar del comando declarable: `update.sh` reporta y no ejecuta
  nada.
- L6: el mantenedor pidió el tarball como modo explícito (`--apply`), con
  verificación de URL y de `VERSION` antes de extraer; el default (`--check`)
  sólo averigua.
- L7: el mantenedor corrigió el atajo "--apply no compara contra la instalada":
  `--apply` compara contra la instalada con la misma comparación de `--check` y
  **no degrada nunca** — instalada igual al último release, exit `0` sin
  descargar; instalada adelante, exit `9` con el prefijo intacto.
