Objective: cerrar K3 — la elevación de punta a punta de la consola de updates: pinear el helper de polkit, ser honesto sobre lo que la cancelación no puede garantizar, y ejercitar el wiring real del `Process` a nivel servicio.
Branch: `fix/console-elevation` | Delivery: `ask-on-risk` | Forecast: ~180 authored changed lines.
Tests: `QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tests/updates-console-service/tst_updates_console_service.qml -import . -o -,txt`; `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests`; `qmllint --missing-property error` sobre los QML/JS tocados.

## Specs

- S1: “Al cancelar, la transacción privilegiada termina verificablemente, **o** el popup informa explícitamente que puede seguir corriendo en background.” (#46). Se toma la segunda rama, porque la primera está medida como imposible en S2. Check: cancelar un comando elevado deja un aviso con un comando ejecutable para verificarlo.
- S2: “El comportamiento queda verificado o documentado con evidencia de cómo Quickshell propaga el stop a los hijos elevados.” (#46). Check: la evidencia del probe está en L2 y sostiene la rama elegida en S1.
- S3: “Un contract test pinea el camino de cancelación.” (#46). Check: `tests/test_updates_console_contracts.py` fija el aviso y su condición.
- S4: “El default usa `/usr/bin/pkexec`.” y “El contrato de comandos (`tests/test_commands_contracts.py`) pinea la ruta absoluta.” (#50). Check: el default resuelto por `Commands.updates` lleva la ruta absoluta y el contrato la exige.
- S5: “Test de servicio con proceso real que pruebe `_failStart` vía `onRunningChanged`.” (#51). **BLOQUEADO, no entregado.** El runner de este repo no puede instanciar tipos de Quickshell: `/usr/lib/qt6/qml/Quickshell/qmldir` declara `optional plugin quickshell-coreplugin` y el paquete no instala ningún `.so`, así que los tipos C++ sólo existen bajo el binario `qs`. Ninguna suite del repo importa `Quickshell` por eso. Ver L5.
- S6: “Test de servicio que pruebe que `cancel()` deja el proceso en `running === false`.” y “Ningún test ejecuta `paru` ni muta el sistema.” (#51). **BLOQUEADO** por la misma razón que S5. El caso `paru` sigue garantizado por diseño: los contratos usan sólo texto fuente y la suite QML no instancia el servicio.

## Tasks

- T1 | S1-S4 | parent inline | done | RED: 4 contratos (ruta pineada y aviso de cancelación). GREEN: 175 Python, 146 QML, qmllint exit 0. Riesgo: item 2 (nombra el helper de elevación de privilegios).
- T2 | S5-S6 | #51 bloqueado | blocked | Requiere un runner que cargue los tipos de Quickshell. Ver L5. No se entrega como está: un test que no puede compilar no es evidencia.

## Log

- L1 (2026-12-02): “si” — arrancar K3, tercer cluster del orden del triage.
- L2 (2026-12-02): Evidencia para S2, medida con un probe (`qs -p` con un `Process` que lanza `sh -c 'sleep 45 & …; wait'` y a los 2,5 s hace `running = false` + `destroy()`): **el nieto sobrevivió** (`kill -0` sobre el pid registrado devolvió vivo). O sea, Quickshell frena el hijo directo y no propaga el stop a los descendientes. Con `paru → pkexec → paru(root) → pacman`, cancelar deja la transacción elevada corriendo. La rama (a) del criterio —terminar la transacción verificablemente— requeriría grupo de procesos propio y señalización por PGID desde QML, que el alcance nivel 1 de la consola excluye explícitamente (sin binario auxiliar). Se toma la rama (b) y el aviso nombra el comando con el que el usuario puede verificarlo.
- L3 (2026-12-02): Decisión: el aviso no es un estado nuevo ni un flag de configuración. `UpdatesConsole` expone `cancellationCaveat`, que sólo tiene texto cuando el estado es `cancelled` y el comando resuelto eleva; el popup lo muestra debajo del header. Es un arreglo de mensaje, que es el tamaño correcto para este defecto.
- L4 (2026-12-02): Para S5/S6 el servicio iba a aceptar un comando opcional en `start(command)`. **Revertido**: sin un runner que cargue el `Process` de Quickshell no hay consumidor para ese seam, y agregar API de producción para un test que no puede existir es al revés. El servicio queda igual.
- L5 (2026-12-02): #51 no es implementable con el arnés actual, con evidencia: `/usr/lib/qt6/qml/Quickshell/qmldir` declara `optional plugin quickshell-coreplugin`, no hay ningún `.so` bajo ese árbol, y una suite que importa `Quickshell` falla en compilación con `module "Quickshell" plugin "quickshell-coreplugin" not found` (probado con y sin `-import` extra). Los tipos C++ vienen del binario `qs`, no de un plugin QML. Una suite con `qs -p` sería posible en local pero no en el CI de este repo (contenedor sin compositor). Se retira la suite, #51 queda abierto, y la decisión de cómo cubrirlo es del maintainer.
