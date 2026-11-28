pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "VersionLogic.js" as VersionLogic

// Versión instalada y, si hay red, si existe una release más nueva.
//
// Un chequeo al arrancar y cada 24 h: el rate limit anónimo de GitHub es de 60
// por hora y por IP, así que sobra. Sin red o con la API caída el estado queda
// en "unknown" y no se anuncia nada: un fallo de red no es una actualización.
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

    readonly property bool available: VersionLogic.isNewer(latest, version)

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
                root.status = "unknown";
                return;
            }
            try {
                const release = JSON.parse(payload.text);
                root.latest = VersionLogic.tagFromRelease(release);
                root.url = VersionLogic.urlFromRelease(release);
                root.status = "ok";
            } catch (error) {
                root.status = "unknown";
            }
        }
    }

    Timer {
        interval: 24 * 60 * 60 * 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.check()
    }

    function check() {
        if (releaseFetch.running) return;
        checking = true;
        releaseFetch.running = true;
    }
}
