Objective: cerrar K5 — la veracidad y la confianza del canal de actualización: el aviso tiene que reflejar el último intento, ninguna URL de la red se abre sin validar, un prerelease no se ofrece nunca como estable, y el chequeo se puede apagar.
Branch: `fix/update-check-trust` | Delivery: `ask-on-risk` | Forecast: ~180 authored changed lines.
Tests: `QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tests/version-check/tst_version_check.qml -import . -o -,txt`; `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests`; `qmllint --missing-property error` sobre los QML/JS tocados.

## Specs

- S1: “Tras un chequeo fallido, el dashboard no muestra ningún aviso.” (#43). Check: `available` se deriva de `status === "ok"` además de la comparación, y un fallo limpia `latest` y `url`.
- S2: “La próxima vez que hay red, el chequeo se recupera sin esperar 24 h.” (#43). Check: la cadencia depende del último resultado — 24 h con respuesta, reintento corto sin ella.
- S3: “Una URL que no sea del repo no se abre y el aviso lo indica.” (#44). Check: `isTrustedReleaseUrl` cubre otro host, `http`, un host que sólo empieza igual, vacío y no-string; `urlFromRelease` descarta lo que no pasa; el dashboard no ofrece el link y el aviso lo dice.
- S4: “Un tag `v0.2.0-rc1` no se ofrece como actualización a un cliente en `0.2.0`.” (#44). Check: `isNewer` devuelve false para cualquier candidato con sufijo, incluso con terna mayor; el workflow publica con `--prerelease` cuando el tag tiene sufijo.
- S5: “`updateCheck: false` no dispara ninguna request (ni al arrancar ni por timer).” (#45). Check: `check()` corta, el timer inicial ni arma y los dos timers dependen de `enabled`.
- S6: “El default está documentado en el README y cubierto por un test.” y “La clave se declara en `shell.json` como `null`, como el resto.” (#45). Check: `bool("updateCheck", true)` en un solo lugar, contrato que lo pinea, `shell.json` con la clave en `null`, README con el default y la cadena.

## Tasks

- T1 | S1-S6 | parent inline | pending | RED por spec, después GREEN. Riesgo: item 5 (toca el workflow de release) — se declara en el assess.

## Log

- L1 (2026-12-02): “Si” — arrancar K5, cuarto cluster del orden del triage.
- L2 (2026-12-02): Decisión de producto consultada al usuario porque el issue la deja abierta a propósito: **default `true`** para `updateCheck`. Apagarlo por defecto cambiaría el comportamiento de quien ya lo tenía sin que lo haya pedido; quien no lo quiera lo apaga explícitamente.
- L3 (2026-12-02): La interpretación del flag de entorno (`0/false/no/off` vs `1/true/yes/on`, con fallback ante basura) vive en `VersionLogic.envFlag`, que es puro y tiene casos en la suite QML. El servicio sólo compone la cadena entorno → `shell.json` → default.
- L4 (2026-12-02): El work unit se escribió sobre `main` antes de crear la rama; la rama se creó con los cambios sin commitear y el primer commit es el slice completo. Queda anotado para no repetirlo.
