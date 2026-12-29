# Contribuir a Selene

Una página. Lo que el CI ya verifica y lo que la historia ya sigue, escrito para
no tener que descubrirlo leyendo workflows y commits.

## Flujo

1. **Branch** desde `main`. Nunca commits directos a `main`.
2. **Commits** convencionales, uno por unidad revisable de comportamiento.
3. **PR** contra `main`, con `Closes #N` por cada issue que resuelva y **una**
   label `type:*`.
4. **CI verde**: los cuatro jobs de abajo.
5. **Squash merge**. La historia de `main` es un commit por PR, con `(#N)`.

Nombres de branch: `<tipo>/<tema-en-kebab>`, por ejemplo `fix/update-check-trust`
o `refactor/identity-and-curve`.

## Commits

Tipos que usa la historia del repo:

| Tipo | Cuándo |
| --- | --- |
| `feat` | funcionalidad nueva |
| `fix` | corrección de un defecto |
| `refactor` | reescritura sin cambio de comportamiento |
| `docs` | sólo documentación |
| `chore` | mantenimiento, tooling, infraestructura |
| `ci` | workflows de GitHub Actions |
| `build` | instalador, versionado, empaquetado |

`test` y `style` también son válidos si el cambio lo amerita. **No hay
commitlint**: la convención depende de la disciplina, no de un verificador, así
que un mensaje fuera de formato no rompe el CI pero sí la historia.

Asunto en imperativo, en español, sin punto final. El cuerpo explica el *por qué*
y las decisiones no obvias; el diff ya dice el *qué*.

## Verificaciones

Las cuatro corren en contenedor `archlinux:latest` con `quickshell` instalado.
En local hace falta lo mismo: `quickshell` y las herramientas de Qt 6.

| Job | Qué corre | Comando local |
| --- | --- | --- |
| `python-contracts` | `python3 -m unittest discover -s tests -v`, más `py_compile` de todo `.py` | ver abajo |
| `qml-tests` | `qmltestrunner` sobre cada `tests/*/tst_*.qml` con `QT_QPA_PLATFORM=offscreen` | ver abajo |
| `qml-lint` | `qmllint --missing-property error` sobre todos los `.qml` y `.js` | ver abajo |
| `workflow-validation` | `actionlint` sobre `.github/workflows` | `./actionlint` |

```bash
# python-contracts
python3 -m unittest discover -s tests -v

# qml-tests
export QT_QPA_PLATFORM=offscreen
for t in tests/*/tst_*.qml; do
  /usr/lib/qt6/bin/qmltestrunner -input "$t" || exit 1
done

# qml-lint
mapfile -t files < <(find . \( -name '*.qml' -o -name '*.js' \) \
  -not -path './.git/*' -not -path './.atl/*' -not -path './.zcode/*')
/usr/lib/qt6/bin/qmllint --missing-property error "${files[@]}"
```

Si el CI no arrancó solo al pushear, se puede disparar a mano:
`gh workflow run ci.yml --ref <branch>`.

## Tests

Dos formas, según lo que se esté fijando:

- **`tests/test_*.py`** — contratos sobre el código fuente: qué dice un archivo,
  qué claves declara un JSON, qué comandos corre un workflow. Cubren lo que un
  test de ejecución no puede montar (Quickshell, polkit, systemd) y son la
  mayoría del suite.
- **`tests/<caso>/tst_*.qml`** — lógica pura con `qmltestrunner`. Cada suite
  importa su helper de `Services/*.js`, así que no requieren una sesión de
  Quickshell viva.

Un test que sólo busca un identificador en un archivo es una garantía falsa: si
borrás la condición que lo usa, sigue verde. Preferí aserciones sobre el
comportamiento —o sobre la relación entre dos archivos, como "el workflow y el
documento dicen lo mismo"— y probá el contrato con mutación antes de confiar en
él.

## Labels

| Label | Uso |
| --- | --- |
| `type:bug` | corrección de un defecto |
| `type:feature` | funcionalidad nueva |
| `type:chore` | mantenimiento, tooling, infraestructura |
| `type:refactor` | reescritura sin cambio de comportamiento |
| `type:docs` | sólo documentación |
| `status:approved` | issue aprobado por el mantenedor; un PR puede linkearlo |
| `accessibility` | barrera que afecta a personas con discapacidad |
| `bug` | default de GitHub que quedó; `type:bug` es la que se usa |
| `documentation` | default de GitHub que quedó; `type:docs` es la que se usa |
| `enhancement` | default de GitHub que quedó; `type:feature` es la que se usa |
| `good first issue` | apto para quien recién llega |
| `help wanted` | se busca ayuda externa |
| `question` | se pide más información |
| `duplicate` | ya existe |
| `invalid` | no corresponde |
| `wontfix` | no se va a hacer |

Las `type:*` son la taxonomía de trabajo; los defaults de GitHub (`bug`,
`enhancement`, `documentation`) siguen existiendo y conviene no usarlos para no
dividir el criterio. La de MoonArch no se importa: no hay `status:needs-review`.
Una label nueva se crea en el repo antes de usarse en un formulario.

## Restricciones duras

Cosas que no son preferencia sino contrato, y que un PR puede romper en silencio:

- **Vocabulario shell ↔ compositor.** Los nombres y las curvas de
  `Services/Anim.qml` replican `hyprland.lua` del compositor. Renombrar una curva
  en la shell sin el cambio correspondiente del lado del compositor rompe el
  contrato de nombres. (#20 es el ejemplo: `gentle` → `ease`.)
- **Identidad declarable, no asumida.** Ningún `.qml` ni `.js` puede asumir el
  nombre, el locale ni las tipografías de quien escribió el código:
  `tests/test_identity_contracts.py` falla si vuelven a aparecer. La cadena es
  entorno → `shell.json` → valor del sistema.
- **El instalador no pisa la config del usuario.** `install.sh` escribe una marca
  y se niega a escribir sobre una instalación existente sin `--force`; el
  casing de los paths importa. Un cambio ahí necesita test, no sólo revisión a
  ojo.
- **Los workflows son código.** `.github/workflows/release.yml` verifica que el
  tag coincida con `VERSION` y corre el CI sobre el árbol tagueado antes de
  publicar (`verificar` llama a `ci.yml` y el job `release` depende de ese
  resultado): un tag que no coincide o un commit con la suite roja no generan
  release ni asset. `actionlint` corre en el CI, así que un workflow inválido no
  llega a `main`.
