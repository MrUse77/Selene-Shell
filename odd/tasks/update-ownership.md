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

S2. **La clave.** `[supersede: S17 (Fase 1) reemplaza esta cadena —
    `updateOwner` ya no existe en `shell.json`; el dueño sale del entorno o del
    marcador.]` `shell.json` admite `updateOwner` con valores `self` y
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

S8. **Documentado.** `[supersede: S17 (Fase 1) reemplaza las claves de esta
    spec — `updateOwner` y `updateUrl` ya no existen; el README documenta el
    contrato con el marcador y el entorno.]` README con el contrato entre
    repos: `updateOwner`, `updateUrl`, `.selene-install` como declaración de
    dueñez, `VERSION` como fuente de verdad por release, y que esta rama **no
    se integra** hasta que se decida.

S9. **Sin cambio para nadie.** El default `self` es el comportamiento actual:
    nadie que no configure nada ve una diferencia.

## Rework tras la verificación independiente

S10. **El portón falla cerrado.** `shell.json` ausente → `self` (estado válido). Pero
     si el archivo existe y no se puede leer, o si `updateOwner` no es exactamente
     `self` o `edition`, es un error de configuración: exit `2`, sin red y sin
     tocar el prefijo. Un typo no puede habilitar actualizaciones en silencio. El
     parseo tiene que tolerar JSON formateado en varias líneas —valor en línea
     aparte del nombre— porque hoy un `sed` línea por línea lo lee como ausente.

S11. **Sin redirecciones y sin userinfo.** Las descargas usan
     `curl --proto '=https' --max-redirs 0` con tope de tamaño. Una URL con
     userinfo (`@` antes del host) se rechaza: `https://github.com@evil.tld/...`
     se lee como GitHub y conecta a otro lado. La URL del tarball se valida contra
     una expectativa construida de forma independiente y se descarga sin seguir
     redirects, así el chequeo no puede ser tautológico.

S12. **La extracción no sale del temporal.** Antes de extraer, listar el archivo y
     abortar si algún miembro es absoluto o contiene `..`. Extraer con
     `--no-same-owner --no-same-permissions`. El árbol detectado no puede ser un
     symlink, y su ruta real tiene que quedar bajo el temporal: hoy `[ -d ]` sigue
     un symlink absoluto y termina ejecutando un `install.sh` que no estaba en el
     tarball.

S13. **El éxito se prueba, no se asume.** Después de que `install.sh` sale 0, releer
     `$PREFIX/VERSION` y exigir que sea el tag aplicado. Si no coincide, exit `8`
     con un mensaje que diga qué quedó instalado. Hoy imprime «Listo: Selene
     actualizada» con el exit 0 del hijo como única evidencia.

S14. **rc → final sí actualiza.** Instalada `X.Y.Z-sufijo` con publicado `X.Y.Z`
     estable: hay versión nueva (exit `5` en check, `--apply` procede). Hoy la
     terna se compara sin el sufijo y el estable nunca reemplaza a su propio rc.

S15. **Los tests no pueden ser garantías falsas.** El caso «edition no sale a la
     red» apunta al servidor del harness y prueba cero hits —hoy apunta a una URL
     inválida y su «sin red» no puede observar nada—; las claves de `shell.json`
     se exigen presentes, no `None` por ausencia; y el camino de exit `8` se
     ejercita.

## Tasks

- T1 — `update.sh` con la cadena de política, los dos dueños, los dos modos y
  los exit codes 0/2/3/4/5 (y 6/7/8 en `--apply`).
- T2 — `tests/test_update_contracts.py`: contratos + harness de ejecución en
  sandbox con servidor falso.
- T3 — `shell.json` con `updateOwner` y `updateUrl` en `null`.
- T4 — README: la sección del contrato entre repos.
- T5 — S10: portón que falla cerrado y parseo que tolera JSON multilínea.
- T6 — S11/S12: sin redirects ni userinfo; extracción acotada y árbol bajo el temporal.
- T7 — S13/S14: éxito verificado por relectura; rc → final actualiza.
- T8 — S15: convertir las tres garantías falsas en pruebas de comportamiento.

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
- L8: review nativo (`review-c8181db1830fd1fe`) encontró 1 CRITICAL (rc → final nunca
  actualiza) y el verificador independiente encontró tres defectos más que el
  review no corroboró: el portón de dueñez falla abierto con JSON multilínea o
  archivo ilegible, la verificación de la URL del tarball es tautológica y `curl -L`
  sigue redirects entre hosts, y la detección del árbol sigue un symlink absoluto
  fuera del temporal ejecutando un `install.sh` ajeno. Además el mensaje de éxito
  miente. La lineage se abandonó por disposición del operador y se abre un review
  nuevo sobre el candidato corregido.
- L9: el verificador independiente de la Fase 2 encontró la vía de escape: con
  la clave `owner` duplicada en el marcador ganaba la primera línea y el
  archivo que declara «no me toques» volvía a autorizar que lo toquen. Falla
  cerrado en las dos puertas: clave duplicada, línea de dueño mal formada y
  marcador que no sea archivo regular son error de configuración (exit 2 en
  update, negativa incluso con `--force` en install), y el README dice
  explícitamente «reescribí la línea, no la agregues».
- L10: ronda de alineación: las dos puertas no coincidían y el README mentía.
  La regla definitiva: un marcador corrupto —no regular, sin `name=selene`,
  con `owner` duplicada o con una línea de dueño que no parsea como
  `owner=<valor no vacío>`— es un error de configuración, no una declaración
  de dueño: `update.sh` exit 2 sin red y `install.sh` se niega aun con
  `--force`, con el mismo diagnóstico (la guarda va antes de la rama de
  prefijo ajeno). Recuperación en el README: editar el marcador o borrarlo;
  `uninstall.sh` también funciona con marcador duplicado.

## Fase 1: el artefacto se achica (supersede S4 y S10-S15)

Dos verificaciónes independientes encontraron que `--apply` concentra todos los
defectos graves: redirects seguidos, extracción que sale del temporal, scratch
propio dentro del directorio de extracción (ruta de ejecución de código
reproducida), URL verificada contra sí misma y éxito sin relectura. Cada
corrección abrió un hermano del mismo defecto.

S16. **Un solo trabajo.** `update.sh` consulta la última versión publicada y la
     compara con la instalada. No descarga el árbol, no extrae, no ejecuta, no
     escribe el prefijo. Se eliminan `--apply`, `--dry-run`, el tarball, la
     extracción y los exit codes 6, 7, 8 y 9.

S17. **Sin parseo de JSON.** `[supersede parcial: S23 (Fase 2) reemplaza la
     cola de esta cadena — sin marcador el dueño es `edition` y un marcador
     sin clave `owner` es `self`; y la corrupción del marcador se detecta
     siempre, con entorno o sin él (L10/R3-001).]` Ningún dato se lee de
     `shell.json`: un escáner de texto sobre JSON tiene una familia infinita
     de bypasses — se cerraron el multilínea y después el escape `\u0075`. El
     dueño sale de `SHELL_UPDATE_OWNER` → la línea `owner=` de
     `$PREFIX/.selene-install` → `self`. Un valor presente que no sea
     exactamente `self` o `edition` es error de configuración: exit `2`, sin
     red. La URL sale de `SHELL_UPDATE_URL` o del default; tampoco de JSON.

S18. **Sin redirects.** La consulta usa `--proto '=https' --max-redirs 0`, rechaza
     userinfo en la URL y acota el tamaño de la respuesta. Un 302 no se sigue,
     aunque el resto de la URL sea impecable.

S19. **Comparación sin depender de la aritmética del shell.** Los componentes se
     acotan antes de comparar: un `99999999999999999999` no puede hacer fallar
     `[` en silencio y reportar «al día».

S20. **Exit codes finales:** `0` al día, `2` configuración inválida, `3` dueño
     edición, `4` no se pudo determinar, `5` hay versión nueva.

S21. **Tests.** Se borran los de `--apply`. Quedan sólo pruebas de comportamiento,
     y se agregan: dueño declarado en el marcador, dueño inválido en el marcador
     → `2`, el entorno gana sobre el marcador, un componente gigante no rompe la
     comparación, y un 302 de la API no se sigue.

## Tasks

- T9 — `update.sh` según S16-S20: borrar `--apply` y todo lo que colgaba de él.
- T10 — tests según S21, borrando los del camino eliminado.
- T11 — README y `shell.json`: el contrato nuevo (marcador + entorno), sin claves
  de política en JSON.

## Fase 2: el marcador declara la dueñez en las dos puertas

S22. **Dos claves, dos preguntas.** `name=selene` responde «¿este árbol es de
     Selene?» y decide adoptabilidad. `owner=self|edition` responde «¿quién
     manda?» y decide política. Con `owner=edition`, `install.sh` se niega igual
     que ante la ausencia del marcador (sin `--force`), y `update.sh` sale `3`.

S23. **Sin marcador = `edition`.** Un prefijo del que no se sabe nada no se
     actualiza ni se adopta. Es fail-closed y la salida es reinstalar con
     `install.sh`, que deja el marcador.

S24. **`install.sh` escribe `owner=self`** al instalar desde cero: un árbol que
     instalamos nosotros es nuestro. Sin esa línea, un árbol recién instalado
     quedaría tratado como ajeno por la regla de S23. Un marcador viejo, sin
     clave `owner`, se lee como `self` — lo escribió nuestro instalador; quien
     quiera bloquear escribe `owner=edition`.

## Tasks

- T12 — `update.sh`: sin marcador → `edition` (hoy cae a `self`); marcador sin
  `owner` → `self`.
- T13 — `install.sh`: adoptable sólo con `name=selene` y `owner` ausente o
  `self`; escribe `owner=self` al instalar.
- T14 — tests de las dos puertas, con un caso que ate S24: un árbol instalado por
  `install.sh` tiene que quedar actualizable.

## Fase 3: Selene se actualiza sola

MoonArch sacó el árbol de su payload: ya no hay edición que escriba el prefijo.
Con un solo dueño, el ciclo completo vuelve a ser nuestro — instalar, actualizar,
desinstalar — y `owner=edition` queda como un estado que ya nadie produce pero
que el código conserva por completitud.

S25. **`--apply` vuelve, con la superficie acotada.** `update.sh --apply` descarga el
     tarball del release y delega la escritura en `install.sh`. Todo lo que hace
     antes de escribir está especificado en S26-S30, y cada punto existe por un
     defecto real que ya se reprodujo una vez.

S26. **La política va primero, y sin red.** Dueño `edition` → exit 3 sin consultar
     nada. Marcador corrupto → exit 2 sin red, con `--apply` o sin él.

S27. **No se degrada ni se reinstala.** Comparar contra la versión instalada antes
     de descargar: iguales → «ya está al día», exit 0, sin descarga; instalada
     adelante → exit 9, sin descarga. Sólo si el release es más nuevo se sigue.

S28. **Sin redirects, en las dos descargas.** API y tarball con
     `--proto '=https' --max-redirs 0` y tope de tamaño; la API además exige
     estado 200. El host es el declarado; la ruta del tarball sale de una
     plantilla fija con el tag ya validado, así que no puede escaparse. Eso es lo
     que se documenta — no una «expectativa independiente», que fue una promesa
     falsa cuando se implementó comparando la misma expresión dos veces.

S29. **Scratch separado del archivo.** El tarball se extrae en un `mktemp -d` y
     **los archivos propios del script van en otro** `mktemp -d`. Un miembro del
     tarball que se llame como un archivo scratch del script produjo una escritura
     fuera del temporal; separar los directorios elimina la clase.

S30. **La extracción no sale del temporal y no trae links.** Listar el archivo y
     abortar si hay miembros absolutos, con `..` o **symlinks** (cualquiera, no
     sólo los que apuntan afuera). Extraer con `--no-same-owner
     --no-same-permissions`. El árbol detectado tiene que ser un directorio real,
     no un symlink, y su ruta real tiene que quedar bajo el temporal.

S31. **El tarball tiene que ser el release.** El `VERSION` de adentro tiene que
     coincidir con el tag o no se instala (exit 7). Es la misma garantía que
     `release.yml` da al publicar.

S32. **El éxito se prueba.** Después de `install.sh` exit 0, releer
     `$PREFIX/VERSION` y exigir el tag; si no coincide, exit 8 diciendo qué quedó.
     El exit 0 del hijo no es evidencia.

S33. **Exit codes:** `0` al día o aplicado · `2` configuración inválida · `3` dueño
     edición · `4` no se pudo determinar · `5` hay versión nueva (`--check`) · `6`
     descarga o URL · `7` archivo inválido o `VERSION` que no coincide · `8` falló
     `install.sh` · `9` instalada adelante.

## Tasks

- T15 — `update.sh --apply` según S25-S33, con el scratch separado y el filtro de symlinks.
- T16 — tests por comportamiento de cada defecto que ya se reprodujo: redirect con cuerpo, miembro symlink, colisión de nombre scratch, `VERSION` que no coincide, `install.sh` que miente, y degradación.
- T17 — README: el ciclo completo, y que `--check` sigue siendo el default.

## Fase 3.1: el release publica un asset, y se verifica por digest

`--apply` estaba muerto en producción: GitHub responde **302 a `codeload.github.com`**
en `archive/refs/tags/<tag>.tar.gz`, y la regla de «200 y sin redirects» hacía
inalcanzable el único origen que el proyecto tenía. Las dos reglas eran correctas
por separado e incompatibles juntas.

S34. **El release publica un asset propio.** `release.yml` construye
     `selene-<tag>.tar.gz` desde el árbol del tag y lo publica junto a
     `selene-<tag>.tar.gz.sha256`. El contenido es el mismo conjunto que instala
     `install.sh` (`RUNTIME_PATHS`), no el repo entero: tests, diseño y `odd/` no
     viajan.

S35. **Se baja el asset, no el archive del tag.** Plantilla fija:
     `<host>/<repo>/releases/download/<tag>/selene-<tag>.tar.gz`. El tag ya está
     validado, así que la ruta no puede escaparse.

S36. **Redirects permitidos, destino verificado.** GitHub redirige también los
     assets, así que prohibirlos no es una opción. Se permite un salto acotado y se
     verifica la **URL efectiva** contra una lista: el host declarado, más
     `codeload.github.com`, `objects.githubusercontent.com` y
     `release-assets.githubusercontent.com` **sólo si** el host declarado es
     `github.com`. Cualquier otro destino → exit 6. Un espejo propio no hereda
     esos hosts.

S37. **El digest es la garantía.** Se descarga el `.sha256` y se verifica el
     archivo **antes de extraer**. Si no coincide → exit 7. Esto reemplaza el
     «VERSION == tag» como prueba de integridad: ahora la prueba es un digest
     publicado por el release, no un dato que el propio tarball declara. El
     `VERSION` interno se sigue exigiendo, pero como consistencia, no como
     garantía.

S38. **El éxito se prueba contra un árbol mínimo.** Después de `install.sh`, exigir
     el tag en `$PREFIX/VERSION` **y** que existan `shell.qml` y el marcador. Hoy la
     prueba es autorreferencial: un `install.sh` que vacía el prefijo y escribe
     `VERSION` reporta éxito.

S39. **El override del entorno completa el apply.** Si `SHELL_UPDATE_OWNER` decidió
     `self` y el marcador no lo dice, el `install.sh` del release se invoca con
     `--force`. Hoy el portón de `update.sh` acepta y el hijo se niega: el override
     documentado no puede terminar.

S40. **Nada de miembros especiales.** El filtro de tipos rechaza además FIFOs,
     dispositivos y hardlinks: hoy un FIFO se extrae y se instala.

## Tasks

- T18 — `release.yml`: construir y publicar el asset y su digest.
- T19 — `update.sh`: asset + allowlist de redirects + digest + S38/S39/S40.
- T20 — tests: redirect a CDN permitido y a host ajeno rechazado, digest que no coincide, árbol mínimo ausente, override que completa, FIFO rechazado.
- T21 — README: el ciclo real, y que borrar el marcador **no** restaura las actualizaciones (sin marcador = edición).
