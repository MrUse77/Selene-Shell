pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "VersionLogic.js" as VersionLogic

// Versión instalada y, si hay red, si existe una release más nueva.
//
// Un chequeo al arrancar y después según el último resultado: una vez por día
// cuando hubo respuesta, y un reintento corto mientras no la haya. Sin red o con
// la API caída no se anuncia nada: un fallo de red no es una actualización.
//
// El chequeo hace una request a api.github.com, así que se puede apagar con
// `updateCheck` (o SHELL_UPDATE_CHECK) y en ese caso no se dispara nada (#45).
//
// El estado se expone para que lo consuma cualquier superficie (hoy el
// dashboard; mañana el módulo de actualizaciones).
Item {
    id: root

    // Versión de este árbol, leída de VERSION (una línea).
    property string version: ""
    // Última release publicada, tal como la devuelve la API ("v0.2.0").
    property string latest: ""
    property string url: ""
    property bool checking: false

    // "" mientras no se sabe, "ok" con respuesta, "unknown" si falló.
    property string status: ""

    // El chequeo golpea la red, así que se puede apagar: entorno → shell.json →
    // default `true`. Apagarlo por defecto cambiaría el comportamiento de quien
    // ya lo tenía sin que lo haya pedido (#45).
    readonly property bool enabled: VersionLogic.envFlag(Quickshell.env("SHELL_UPDATE_CHECK"),
                                                         Settings.bool("updateCheck", true))

    // Un fallo de red no puede dejar en pantalla el aviso del intento anterior:
    // el aviso se deriva del último resultado, no sólo de los valores guardados
    // (#43).
    readonly property bool available: status === "ok" && VersionLogic.isNewer(latest, version)

    readonly property string versionPath: `${Quickshell.shellDir}/VERSION`

    FileView {
        id: versionView
        path: root.versionPath
        printErrors: false
        onLoaded: root.version = text().trim()
        onLoadFailed: root.version = ""
        Component.onCompleted: reload()
    }

    Process {
        id: releaseFetch

        command: [
            "curl", "-fsSL", "--max-time", "8",
            "-H", "Accept: application/vnd.github+json",
            "https://api.github.com/repos/MrUse77/Selene-Shell/releases/latest"
        ]

        stdout: StdioCollector {
            id: payload
        }

        onExited: exitCode => {
            root.checking = false;
            if (exitCode !== 0) {
                // Un fallo no puede dejar colgado el aviso del intento anterior:
                // sin datos frescos no se anuncia nada (#43).
                root.latest = "";
                root.url = "";
                root.status = "unknown";
                return;
            }
            try {
                const release = JSON.parse(payload.text);
                root.latest = VersionLogic.tagFromRelease(release);
                root.url = VersionLogic.urlFromRelease(release);
                root.status = "ok";
            } catch (error) {
                root.latest = "";
                root.url = "";
                root.status = "unknown";
            }
        }
    }

    // Cadencia según el último resultado: una vez por día cuando hay respuesta y
    // un reintento corto mientras no la haya. Un fallo inicial (red no lista,
    // rate limit) dejaba sin chequeo hasta el día siguiente (#43).
    Timer {
        interval: 24 * 60 * 60 * 1000
        running: root.enabled && root.status === "ok"
        repeat: true
        onTriggered: root.check()
    }

    Timer {
        interval: 30 * 60 * 1000
        running: root.enabled && root.status !== "ok"
        repeat: true
        onTriggered: root.check()
    }

    // El chequeo inicial. Espera a que `shell.json` esté leído: antes de eso
    // `enabled` vale el default y dispararía una request que el usuario ya había
    // apagado. Con el servicio apagado este timer ni arranca (#45).
    Timer {
        interval: 0
        running: root.enabled && Settings.loaded
        repeat: false
        onTriggered: root.check()
    }

    function check() {
        if (!enabled) return;
        if (releaseFetch.running) return;
        checking = true;
        releaseFetch.running = true;
    }
}
