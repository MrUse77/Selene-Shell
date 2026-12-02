Objective: cerrar el cluster K4 — que las dos únicas operaciones destructivas del repo (`install.sh`, `uninstall.sh`) dejen de depender de una heurística de nombre, elijan bien el backup de recuperación y no puedan anidar el staging.
Branch: `fix/install-destructive-safety` | Delivery: `ask-on-risk` | Forecast: ~200 authored changed lines.
Tests: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`; `shellcheck install.sh uninstall.sh scripts/prefix.sh`.

## Specs

- S1: “Escribir un marcador propio al instalar (por ejemplo `.selene-install` con la versión)” (#40). Check: tras `install.sh`, `$PREFIX/.selene-install` existe y contiene `name=selene` y la versión de `VERSION`.
- S2: “Un directorio sin marcador no se mueve ni se borra; el script explica por qué.” (#40). Check: `install.sh` y `uninstall.sh` rechazan un prefijo existente sin marcador, no lo tocan, y el stderr nombra la salida ejecutable `--force`.
- S3: “Un directorio con `shell.qml` pero sin marcador se rechaza.” (#40). Check: un directorio ajeno con un `shell.qml` adentro sobrevive intacto a `uninstall.sh` y a `install.sh`.
- S4: la salida ejecutable de S2 no es un dead-end. Check: `--force` sobre un prefijo sin marcador funciona en los dos scripts (mueve a backup / borra), y el mensaje sin `--force` imprime el comando exacto que lo resuelve.
- S5: “Con tres backups del mismo segundo, se restaura el más reciente por creación.” (#41). Check: con un reloj congelado y mtimes distintos, la restauración elige el backup más nuevo por mtime aunque el orden lexicográfico diga lo contrario.
- S6: “Un symlink roto en el backup más viejo no impide usar los demás.” (#41). Check: un `shell.json` enlazado a un destino inexistente se saltea y se recupera el de un backup posterior.
- S7: “Dos instalaciones simultáneas: una gana, la otra sale con error claro y no deja staging.” (#42) + “No queda ningún árbol `selene.new.*` después.” Check: con el lock tomado, `install.sh` falla rápido nombrando la instalación en curso; tras dos corridas concurrentes no hay `selene.new.*` ni árbol anidado dentro del prefijo.

## Tasks

- T1 | S1-S7 | parent inline | done | RED por cada spec, después GREEN. 159 tests OK, `bash -n` limpio en los tres scripts, `git diff --check` limpio. Riesgo: item 1 (borrado recursivo de datos del usuario).
- T2 | S1-S7 | gentle-ai-verify | done | Verificación independiente PASS sin blockers. Reprodujo los tres defectos contra el código de `main` en un scratch: #40 (uninstall borraba un directorio ajeno con `shell.qml`), #41 (restauraba la config vieja), #42 (6 de 8 corridas concurrentes anidaban el staging con éxito falso). Con el cambio: 0 de 8.

## Log

- L1 (2026-12-02): “Hace el delivery de este cambio” (delivery de #37, cerrado en `d95c409`). Después, elegido K4: “K4 — seguridad destructiva de install.sh”.
- L2 (2026-12-02): El triage delegado agrupó #40, #41 y #42 en K4 porque las tres nacen de lo mismo: las dos operaciones destructivas del repo deciden con una heurística de nombre. `uninstall.sh:40-42` borra cualquier directorio que contenga `shell.qml`; `install.sh:93` mueve cualquier prefijo preexistente; `install.sh:71-73` elige el backup con `sort | tail -1` sobre el glob y arranca mirando sólo `candidates[0]`; `install.sh:97` puede anidar el staging si el prefijo reaparece entre el backup y la activación.
- L3 (2026-12-02): Decisiones de diseño tomadas en el parent, sin producto abierto. Marcador `.selene-install` con `name=selene`, `version`, `installed_at`; un solo flag nuevo `--force` en los dos scripts, con el mismo significado (actuar sobre un prefijo sin marcador) y usado como salida ejecutable que el rechazo imprime. Los backups se eligen recorriendo los directorios `*.bak.*` y comparando por mtime (`-nt`), salteando entradas sin `shell.json` utilizable. Concurrencia por `flock -n` sobre `<prefijo>.lock`, más una guarda `[ -e "$PREFIX" ]` antes del `mv` final para que una activación perdida no pueda anidar el árbol.
- L4 (2026-12-02): Riesgo declarado: item 1 — el cambio gobierna un `rm -rf` y un `mv` sobre datos del usuario. Exige verificación independiente y hace probable que el review nativo quede debido.
- L5 (2026-12-02): RED observado para S1-S7 (8 fallos + 1 error, después corregido un bug del propio test: `Popen` no acepta `capture_output`). GREEN por áreas: S1-S4 con marcador y `--force`, S5-S6 con recuperación por mtime, S7 con `flock` y guarda de activación. El test concurrente es el que prueba el defecto real: antes las dos instalaciones devolvían `[0, 0]`.
- L6 (2026-12-02): Verificación independiente PASS, sin blockers, seis advertencias. La única que era un defecto introducido acá: con el prefijo ocupado por un *archivo suelto*, `--force` no lo respaldaba (el `mv` previo sólo miraba `-d`) y la guarda nueva lo reportaba como “el prefijo reapareció durante la activación” — un diagnóstico equivocado y sin salida. Corregido con RED (`test_install_force_replaces_a_prefix_that_is_a_regular_file`) y GREEN ensanchando el respaldo a `-e`/`-L` y el trap a `-e`. Advertencias 1, 4, 5 y 6 quedan como follow-ups: el marcador no es una credencial de seguridad, mtimes iguales conservan el orden del glob, un `shell.json` ilegible en el backup más nuevo aborta en voz alta, y `uninstall.sh` no toma el lock. La 2 (`uninstall --force` borra sin respaldo) es de diseño y quedó documentada en `--help` y README.
