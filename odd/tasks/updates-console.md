Objective: implement GitHub issue #37 level-1 updates console, replacing the external terminal with an anchored non-interactive popup.
Branch: `feat/issue-37-updates-console` | Delivery: `ask-on-risk` | Forecast: ~450 authored changed lines.
Tests: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`; `QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tests/updates-console -import . -o -,txt`; `qmllint --missing-property error` on changed QML/JS.

## Specs

- S1: “El clic abre un popup anclado al widget, no una terminal externa.” Check: widget toggles ShellState; per-screen overlay popup follows the AudioPicker anchoring pattern; no detached launch remains in UpdatesWidget.
- S2: “La salida del comando se ve en vivo, con scrollback y sin bloquear la barra.” Check: tracked Process uses SplitParser for stdout/stderr; line-append logic tests; popup exposes scrollable output.
- S3: “El popup informa el resultado: éxito, fallo con código, o comando no resoluble.” Check: state/status logic tests cover success, nonzero exit and start/parse failure; popup exposes the result.
- S4: “Se puede cancelar una actualización en curso.” Check: cancel sets Process.running false and reports cancellation; control is available only while running.
- S5: “El widget refleja el estado mientras corre (mismo patrón que `AudioWidget.active`).” Check: UpdatesWidget.active binds popup/run state through BarWidget.
- S6: “`Commands.updates` deja de necesitar un emulador de terminal en su default.” Check: command contract proves the new default contains no terminal emulator.
- S7: “paru --noconfirm” Check: Commands.updates uses this exact default while preserving environment and shell.json overrides.
- S8: “Limpiar al cerrar” — “Cada apertura empieza vacía; si hay una ejecución en curso, se conserva sólo hasta que termine.” Check: close/clear state-transition tests cover idle and running processes; no new durable log is introduced.

## Tasks

- T1 | S2-S4, S8 | parent inline | done | RED: missing UpdatesConsoleLogic.js/UpdatesConsole.qml; GREEN: 9 QML tests + 4 service contracts. Commit `95070c4`; RDD medium, reviewDue false (`under_budget`).
- T2 | S1-S8 | parent inline | done | RED: absent popup/state/widget bindings and old command default; GREEN: 40 combined contracts + 9 QML tests, then multi-screen regression 5/5. Commit `7a36438`; RDD medium, reviewDue false (`under_budget`).
- T3 | S1-S8 | parent inline | done | Python 146/146; QML 141/141 in 9 suites; CI qmllint 66 files exit 0; 11 Python helpers byte-compile; Quickshell startup smoke passed. Verification task needs no separate source commit.

## Log

- L1 (2026-11-28): “Resolvamos la issue 37”
- L2 (2026-11-28): GitHub issue #37, “feat(updates): abrir una consola de actualización en vez de una terminal externa”, is OPEN with no comments. No PRs matched `#37`, `updates console`, `updates popup` or `paru terminal`. Current default branch is clean at `20d3fd1`.
- L3 (2026-11-28): User decisions: “paru --noconfirm”; “Limpiar al cerrar” — “Cada apertura empieza vacía; si hay una ejecución en curso, se conserva sólo hasta que termine.”
- L4 (2026-11-28): Exploration mapped the existing AudioPicker popup/ShellState pattern and Process + SplitParser streaming APIs. Scope remains level 1: no PTY, stdin, helper binary or cross-restart console history. The prior `ghostty -e paru` default came from #28 preserving existing behavior; #37 explicitly supersedes it.
- L5 (2026-11-28): T1 RED observed for the absent logic module and service. GREEN after implementation: qmltestrunner 9 passed/0 failed; Python service contracts 4 passed/0 failed. Qt6 qmllint reports only the same local-qmldir singleton warning already reproduced on Services/Commands.qml; no other warning remains.
- L6 (2026-11-28): T2 RED observed for absent popup/ShellState/widget integration and the old default. GREEN: 40 contracts across updates console, commands and audio picker; qmltestrunner 9/9. UpdatesWidget.qml is qmllint-clean after explicit screen passing from Bar. The remaining PanelWindow uncreatable-type diagnostic also exists on CalendarPopup/HistoryPopup. Test contracts were split by work unit and remained 8/8 green.
- L7 (2026-11-28): Work unit 1 committed as `95070c4` (`feat(updates): add tracked update console service`, 334 authored lines). Pre-commit checks: 9 QML tests + 4 service contracts green; git diff --check clean. RDD assess: medium/native medium, reviewDue false, reason under_budget; no independent verifier required. Pending review boundary remains `main`.
- L8 (2026-11-28): Full local suites green before final smoke: Python unittest 145/145; 9 QML suites, 141/141 tests. Self-review found and fixed a multi-screen close bug: RED `test_screen_switch_does_not_clear_an_open_console`, then GREEN with a global-open guard in UpdatesConsolePopup; integration contracts 5/5 after the fix. No real update command was run.
- L9 (2026-11-28): Work unit 2 committed as `7a36438` (`feat(updates): open console from bar widget`, 313 authored lines). Final Python suite: 146/146. Delegated residual verification plus parent spot check: exact CI qmllint over 66 files exited 0 with 67 baseline-category warnings and zero missing-property diagnostics; 11 Python files byte-compiled with redirected pycache; Quickshell 0.3.2 loaded the new singleton and popup without runtime/registration errors. The smoke used `/bin/true`, never clicked the widget and never ran paru; interactive rendering after toggle remains unverified. The temporary qs process was killed and the user's original shell stayed alive.
- L10 (2026-11-28): RDD assess after work unit 2: medium/native medium over 647 authored lines, reviewDue false, reason under_budget; no independent verifier required by risk. Delivery boundary recorded: slice 1 `95070c4` (334 lines), slice 2 `7a36438` (313 lines). Strategy remains `ask-on-risk`; publishing was not requested, so no delivery-shape question, push or PR was made.
