Objective: cerrar el cluster K2 del triage — el ciclo de vida de la consola de updates al cerrar y reabrir: cancelar pierde el resultado, el auto-scroll pisa el scrollback manual, y un update en curso queda inalcanzable si el contador llega a 0.
Branch: `fix/console-lifecycle` | Delivery: `ask-on-risk` | Forecast: ~150 authored changed lines.
Tests: `QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tests/updates-console/tst_updates_console_logic.qml -import . -o -,txt`; `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests`; `qmllint --missing-property error` sobre los QML/JS tocados.

## Specs

- S1: “Un cancel explícito siempre termina en estado `cancelled`, aunque la consola se haya cerrado y reabierto.” (#47). Check: transición close → cancel devuelve `cancelled` con `statusText` "Update cancelled".
- S2: “El resultado tardío (éxito/fallo) tras reabrir no se descarta en silencio.” (#47). Check: cerrar mientras corre y terminar después deja el estado terminal con su código, no `idle`.
- S3: “Tests de transición cubren close → reopen → cancel y close → reopen → exit.” (#47). Check: las dos transiciones existen como casos en `tst_updates_console_logic.qml`.
- S4: “El auto-follow sólo se aplica si la vista ya estaba al fondo.” y “Scrollear hacia arriba durante una ejecución mantiene la posición hasta volver al fondo manualmente.” (#48). Check: predicado puro `followsOutput(...)` cubierto con casos al fondo, arriba y exactamente al borde; el popup lo usa en vez del salto incondicional.
- S5: “Mientras `UpdatesConsole.running`, el widget sigue accesible o existe una vía alternativa de reapertura.”, “El popup de una ejecución en curso siempre se puede reabrir.” y “El estado activo refleja el proceso en curso aunque el contador sea 0.” (#49). Check: `visible` del widget deja de depender sólo de `Updates.count`.
- S6: supersede el S8 de `odd/tasks/updates-console.md`. La decisión original era “Cada apertura empieza vacía; si hay una ejecución en curso, se conserva sólo hasta que termine.” Las tres lentes del review nativo (#47) muestran que descartar el resultado tardío es un defecto, no una preferencia: el estado terminal sobrevive hasta que la consola se cierra sobre un estado terminal. `clearOnExit` se elimina en vez de agregar otro flag.

## Tasks

- T1 | S1-S6 | parent inline | done | RED por spec: 4 fallas QML (cancelado tras cierre, resultado tardío de éxito y de fallo, predicado de auto-follow) y 2 contratos (visibilidad del widget y uso del predicado en el popup). GREEN: 14 tests QML en la suite de la consola, 174 Python, `qmllint --missing-property error` exit 0 sobre 66 archivos. El test que fijaba el defecto (`..._only_until_exit`) se reescribió para S2.

## Log

- L1 (2026-12-02): “Dale” — arrancar K2, el segundo cluster del orden propuesto en el triage.
- L2 (2026-12-02): El cluster agrupa #47, #48 y #49 porque los tres son el mismo ciclo de vida visto desde ángulos distintos: qué pasa con el estado cuando la consola se cierra, se reabre y el proceso termina. Evidencia de `main` @ `ec5a3e5`: `UpdatesConsoleLogic.js:38` (`clearOnExit` antes de la rama de cancelado), `UpdatesConsolePopup.qml:152-154` (`contentY` al fondo incondicional), `UpdatesWidget.qml:14` (`visible: Updates.count > 0`).
- L3 (2026-12-02): Decisión de diseño del parent: se **elimina** `clearOnExit` en vez de sumar otro flag. El comportamiento nuevo se sigue solo: cerrar sobre un estado terminal limpia, y un resultado que llega con la consola cerrada se conserva. Un resultado que el usuario no llegó a ver no es basura.
- L4 (2026-12-02): El test existente `test_close_while_running_preserves_output_only_until_exit` fija el defecto como comportamiento esperado (asserta `idle` tras el exit). Se reescribe para el comportamiento de S2 en vez de borrarlo: la aserción vieja era el pin del bug.
- L5 (2026-12-02): Quitar `clearOnExit` no alcanza para S2: el clic del widget hacía toggle **y** `start()`, así que reabrir sobre un resultado pendiente llamaba a `begin()` y borraba justamente lo que había que mostrar. Se cambia el clic: abre siempre, y arranca sólo si el estado es `idle`. Ver el resultado y pedir una actualización nueva son dos acciones distintas; cerrar sobre un estado terminal deja la consola en reposo para el segundo clic. Riesgo declarado: ninguno de los ítems 1-6 (estado de UI en memoria, sin datos persistentes ni contratos externos).
