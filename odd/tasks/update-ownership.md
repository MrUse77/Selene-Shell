# update.sh: la política de dueñez, en un script

`update.sh` junto a `install.sh` y `uninstall.sh`. Decide **si** Selene puede
actualizarse según quién es dueño del árbol, y cuando puede, delega en un comando
declarable. No implementa la descarga: no inventa un segundo camino de escritura.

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
    code propio y estable: `3`.

S4. **Dueño `self`: delega.** Ejecuta el comando declarado `updateCommand`
    (`SHELL_UPDATE_COMMAND` → `shell.json.updateCommand`). Si no hay comando
    declarado, lo dice y sale con exit `4`: no finge éxito ni corre algo por
    defecto.

S5. **Un solo escritor.** `update.sh` no escribe el árbol ni descarga nada por su
    cuenta. El que escribe sigue siendo `install.sh` (o el comando declarado, que
    puede invocarlo).

S6. **No lee config ajena.** Nada de `~/.config/moonarch/*`. Un producto leyendo
    la config de otro es el acoplamiento que este contrato evita; el dueño se
    declara en `shell.json`.

S7. **Verificable sin la máquina objetivo.** Contratos Python que afirman la
    política, los exit codes y los mensajes, más un harness que **ejecuta** el
    script en un `mktemp -d` con un `shell.json` falso: cubre `self` con y sin
    comando, `edition`, clave ausente, valor inválido y `shell.json` inexistente.

S8. **Documentado.** README con el contrato entre repos: `updateOwner`,
    `.selene-install` como declaración de dueñez, `VERSION` como fuente de verdad
    por release, y que esta rama **no se integra** hasta que se decida.

S9. **Sin cambio para nadie.** El default `self` es el comportamiento actual:
    nadie que no configure nada ve una diferencia.

## Tasks

- T1 — `update.sh` con la cadena de política, los dos dueños y los exit codes 3/4.
- T2 — `tests/test_update_contracts.py`: contratos + harness de ejecución en sandbox.
- T3 — `shell.json` con `updateOwner` y `updateCommand` en `null`.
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
