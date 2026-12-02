# Tope de carga de batería (TLP) — front

Popup del widget de batería que permite ver y fijar el tope de carga, persistente
con rollback, reusando el camino privilegiado de `Services/Commands.qml` y el
patrón declarativo de `detection` de `Services/Hardware.qml`.

## Specs

S1. **Superficie.** El control vive en un popup del `BatteryWidget` de la barra,
    que se abre al hacer click, siguiendo el patrón de `AudioWidget` →
    `AudioPickerPopup` (`ShellState.<algo>Open` + `PanelWindow`). El widget
    mantiene su `visible: Battery.available` actual: sin batería no hay widget ni
    popup.

S2. **Sin soporte no hay control.** Si el hardware no expone un control de tope
    de carga, la fila del switch se reemplaza por un bloque de texto que dice que
    no lo hay. Nunca un switch inerte ni un botón muerto.

S3. **Sin cargador no se cambia.** Con AC desconectado (`Battery.onAc === false`)
    se muestra el valor real pero no se ofrece cambiarlo, con el motivo junto al
    control.

S4. **El valor es el real del sistema.** Después de cada cambio se relee el
    estado real; no hay estado optimista guardado en QML. Si la lectura falla, se
    muestra que no se pudo leer, no el último valor conocido como si fuera actual.

S5. **Camino privilegiado declarado.** La escritura pasa por `Services/Commands.qml`
    (`argv()`, `launchDetached(..., onResult)`, `/usr/bin/pkexec` pineado), nunca
    por escritura directa a sysfs desde QML ni por `Process` propio.

S6. **El fallo se dice.** Si la escritura falla o se cancela la autenticación, la
    UI dice el motivo y el control vuelve al valor real.

S7. **Persistente con rollback.** El cambio escribe
    `/etc/tlp.d/50-selene-charge.conf` y aplica con `tlp start`. Antes de
    escribir, si el archivo existe, se respalda; existe una forma de volver al
    estado anterior. Textual del usuario: «El valor sobrevive reinicios y eventos
    AC. Costo: la shell edita config del sistema, y hace falta rollback y backup.
    Es el camino más caro de los tres.»

S8. **Detección declarativa.** `shell.json` admite `chargeControl` (ruta sysfs o
    nombre de mecanismo) con autodetección cuando falta, igual que `tempSensor` en
    `Services/Hardware.qml`. La ausencia es un estado válido y visible.

S9. **Lógica pura y testeada.** La proyección vive en `Services/ChargeLimitLogic.js`,
    sin imports de Quickshell, con suite propia en `tests/charge-limit/`.

S10. **Alcance recortado.** No hay perfiles de energía en este trabajo. Textual
     del usuario: «Solo límite de carga: No implementamos perfiles en este
     cluster.»

S11. **Dos mecanismos, una fila.** La sonda reconoce los dos controles que existen
     de verdad: (a) umbrales porcentuales, `charge_control_end_threshold` bajo
     `/sys/class/power_supply/BAT*`; y (b) el booleano legacy de IdeaPad,
     `conservation_mode` bajo el driver `ideapad_acpi`. Textual del issue #29: «El
     control de carga que expone el hardware es **conservation mode legacy de
     IdeaPad** ... que TLP mapea a `STOP_CHARGE_THRESH_BAT0`» y «`BAT0` **no**
     expone `charge_control_start_threshold` ni `charge_control_end_threshold`: en
     esta máquina no hay umbrales porcentuales, hay un booleano». Para (b) el valor
     escrito es `1` (activado) o `0` (desactivado), nunca un porcentaje, y la clave
     TLP es `STOP_CHARGE_THRESH_BAT0` derivada del nombre de la batería, no de la
     ruta del control. Si no existe ninguno de los dos, es el estado «sin soporte».

S12. **La confirmación compara el valor leído.** `refresh()` pone `value = -1` antes
     de lanzar la lectura asíncrona, así que comparar el objetivo inmediatamente
     después de `refresh()` hace el éxito inalcanzable y convierte todo cambio
     exitoso en «no se pudo confirmar». La comparación va donde llega la lectura.

S13. **Servicio singleton, como el resto.** `Services/qmldir` declara
     `singleton ChargeLimit ChargeLimit.qml` con `pragma Singleton`, y el popup lo
     usa directo como `Battery` o `Audio`. Sin prop drilling por `service`.

## Tasks

- T1 — `Services/ChargeLimitLogic.js` + `tests/charge-limit/tst_charge_limit_logic.qml`: proyección pura (soportado, editable, motivo, etiqueta, plan de escritura). Sin Quickshell.
- T2 — `Services/ChargeLimit.qml` + `shell.json`: detección declarativa, lectura real, escritura por `Commands.qml` y relectura.
- T3 — `Modules/Bar/BatteryPopup.qml` + click en `BatteryWidget.qml` + `ShellState.qml` + `shell.qml`: el popup con la fila del diseño 01 y sus cuatro estados.
- T5 — corregir S11/S12/S13 y volver a probar: soporte de `conservation_mode`, confirmación por lectura, y registro como singleton.
- T4 — `tests/test_charge_limit_contracts.py`: contratos sobre las restricciones que un test de ejecución no puede montar (pkexec pineado, sin sysfs desde QML, clave declarada).

## Límite de verificación

Esta máquina es un desktop ASUS sin batería, sin TLP y sin `ideapad_acpi`. T2 se
puede escribir pero **no** se puede verificar de punta a punta acá: no hay
hardware que ejercite la escritura ni TLP que aplique la config. Cualquier
reporte de este trabajo tiene que declarar ese gap; no se lo puede presentar como
verificado.

## Log

- L1 (pedido del usuario, verbatim): «Nono, lo vi mal yo. Hablo del diseño del 03,
  me gustaría para los estados de la batería. Para el tope de carga (que es a lo
  que iba esto), usa el 01» y «Por ahora hace el front del tope de carga».
- L2: decisiones de producto del usuario — persistencia «Siempre persistente»,
  superficie «Popup ahora, card después», alcance «Solo límite de carga».
- L3: diseño `design/battery-popup/01-tope-de-carga.html` elegido como spec
  visual; `02-dos-modos-explicitos.html` queda como alternativa no elegida.
- L4: relevamiento read-only del 2026-xx: esta máquina no tiene
  `/sys/class/power_supply`, ni `/etc/tlp.d`, ni `tlp`; sí `pkexec` y `upower`.
- L5: implementado el front T1–T4 (S1–S10). Desviación declarada:
  `Services/qmldir` está fuera del alcance permitido, así que `ChargeLimit.qml`
  no es singleton registrado; shell.qml instancia una única copia y se la pasa
  a cada `BatteryPopup` vía `service`. La verificación queda acotada: lectura
  (autodetección sin batería → sin salida) y rollback del script de escritura
  probados con `sh` en sandbox (`tlp start` falla → restaura el conf, exit 7);
  el camino privilegiado real (pkexec + TLP sobre hardware con batería) NO se
  pudo verificar en esta máquina: sin batería, sin TLP y sin `ideapad_acpi`.
- L5: diseño `design/battery-popup/`; se elige `01-tope-de-carga.html` (fila con
  interruptor). `03-estados-de-bateria.html` y `04-perfiles-de-energia.html` documentan
  las otras dos piezas del popup y no se implementan en este cluster.
- L6: el usuario descartó la alternativa de dos modos explícitos; su artboard se eliminó.
- L7: revisión del primer diff del writer. Tres hallazgos: (1) la sonda sólo buscaba
  umbrales porcentuales, que es justo el control que la máquina objetivo **no**
  tiene, así que en la IdeaPad habría mostrado «sin soporte» y el feature no
  existiría; (2) el timer de confirmación reseteaba el valor y comparaba antes de
  que llegara la lectura, de modo que el éxito era inalcanzable; (3) el servicio
  quedó fuera de `Services/qmldir` por estar fuera del alcance del writer, cuando
  es una línea y el repo tiene 16 singletons. Se agregan S11, S12, S13 y T5.
- L8: T5 cerrado. La sonda emite ahora «ruta valor mecanismo batería» y detecta
  los dos mecanismos (S11): umbrales porcentuales bajo `BAT*` y el booleano
  `conservation_mode` del driver `ideapad_acpi` con el id `VPC*` descubierto;
  `writeArgs` valida por mecanismo (20..100 vs 1/0) y la clave TLP sale del
  nombre de la batería descubierto. La confirmación compara en `_applyReadLine`
  vía `confirmState` de la lógica pura (S12): el timer solo cuenta intentos y
  re-lee. `ChargeLimit` quedó singleton registrado (S13): `pragma Singleton` +
  línea en `Services/qmldir`, sin prop drilling. Verificación offline con árbol
  sysfs falso en /tmp: detección correcta en 8 escenarios (auto/nombre/ruta ×
  mecanismo, y conservation sin batería → clave global). El gap sigue en pie:
  pkexec + TLP + hardware real no se puede ejercitar acá (sin batería, sin TLP,
  sin ideapad_acpi).

## Entrega

7 commits, 2099 líneas: `docs(design)` ×2, `feat(charge)` ×2, `feat(bar)` ×1 y
`fix(charge)` ×1 con la corrección del review, más el ajuste de metadatos del
artboard eliminado. El diseño y el spec van primero porque son lo que el código
tiene que cumplir; la lógica pura va antes que el servicio, y el popup al final
porque depende de los dos.

Review nativo tier high (`review-4e2df29cc470af5a`): 4 CRITICAL corregidos y
aprobados por el validador dirigido. Después del acknowledgement se agregaron
dos commits de sólo metadatos (`design/battery-popup/layout.json` y esta
sección): no tocan código ni comportamiento.
