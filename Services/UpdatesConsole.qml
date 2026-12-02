pragma ComponentBehavior: Bound
pragma Singleton

import QtQuick
import Quickshell.Io
import "./CommandLogic.js" as CommandLogic
import "./UpdatesConsoleLogic.js" as UpdatesConsoleLogic

// Consola no interactiva de actualizaciones (#37): un proceso tracked por
// ejecución, salida viva y estado compartido entre el widget y el popup.
Item {
    id: root

    property var _state: UpdatesConsoleLogic.initialState()
    property var _process: null

    readonly property string status: _state.status
    readonly property string output: _state.output
    readonly property var exitCode: _state.exitCode
    readonly property string statusText: UpdatesConsoleLogic.statusText(_state)
    readonly property bool running: status === "running"

    // El aviso de cancelación vive en la lógica pura, donde la suite QML puede
    // fijar la condición de verdad. Ver `cancellationCaveat` en
    // UpdatesConsoleLogic.js y odd/tasks/console-elevation.md (#46).
    readonly property string cancellationCaveat: UpdatesConsoleLogic.cancellationCaveat(_state)

    function start() {
        if (running) return;

        _state = UpdatesConsoleLogic.begin(_state);
        const parsed = Commands.argv(Commands.updates, []);
        if (!parsed.ok) {
            _state = UpdatesConsoleLogic.fail(_state, parsed.error);
            return;
        }

        const proc = _launcher.createObject(root, { argv: parsed.args });
        if (!proc) {
            _state = UpdatesConsoleLogic.fail(
                _state,
                CommandLogic.failureMessage("create", {})
            );
            return;
        }

        _process = proc;
        // qmllint disable missing-property
        proc.exec(proc.argv);
        // qmllint enable missing-property
    }

    function cancel() {
        if (!running) return;

        const proc = _process;
        _process = null;
        _state = UpdatesConsoleLogic.finish(_state, null, true);
        if (proc) {
            proc.running = false;
            proc.destroy();
        }
    }

    // Mientras corre, el log sobrevive al cierre hasta el resultado; una vez
    // terminado, o si ya estaba terminado, la próxima apertura empieza vacía.
    // Un cancel no está "terminado": cerrar no puede borrar el aviso de que el
    // proceso puede seguir vivo, o el usuario lo pierde con el primer Esc y
    // reabre en "Ready to update". Se va recién cuando arranca una corrida nueva.
    function close() {
        if (cancellationCaveat !== "") return;
        _state = UpdatesConsoleLogic.close(_state);
    }

    function _append(line) {
        _state = UpdatesConsoleLogic.appendLine(_state, line);
    }

    function _finish(proc, code) {
        if (proc !== _process) return;
        _process = null;
        _state = UpdatesConsoleLogic.finish(_state, code, false);
        proc.destroy();
    }

    function _failStart(proc) {
        if (proc !== _process) return;
        _process = null;
        _state = UpdatesConsoleLogic.fail(
            _state,
            CommandLogic.failureMessage("start", { program: proc.argv[0] })
        );
        proc.destroy();
    }

    Component {
        id: _launcher

        Process {
            id: proc
            required property var argv
            property bool startedOk: false

            stdout: SplitParser {
                onRead: data => root._append(data)
            }
            stderr: SplitParser {
                onRead: data => root._append(data)
            }

            onStarted: proc.startedOk = true
            onExited: exitCode => root._finish(proc, exitCode)
            onRunningChanged: {
                if (CommandLogic.startFailed(proc.startedOk, proc.running))
                    root._failStart(proc);
            }
        }
    }
}
