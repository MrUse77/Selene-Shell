import QtQuick
import "../../Services"
import "../../Components"

// Actualizaciones pendientes; visible solo cuando hay.
BarWidget {
    id: root

    property var screen

    hoverable: true
    active: UpdatesConsole.running || (ShellState.updatesConsoleOpen && ShellState.updatesConsoleScreen === (root.screen?.name ?? ""))

    // Un update en curso tiene que seguir alcanzable aunque el contador llegue a
    // 0: si no, el proceso privilegiado queda vivo sin forma de reabrirlo,
    // cancelarlo ni ver el resultado (#49).
    visible: Updates.count > 0 || UpdatesConsole.running || ShellState.updatesConsoleOpen
    height: 32
    width: row.implicitWidth + 16

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 7

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "󰮯"
            color: Theme.warning
            font.family: Theme.font
            font.pixelSize: 15
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: Updates.count
            color: Theme.warning
            font.family: Theme.fontMono
            font.pixelSize: 12
        }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        // La consola propia reemplaza la terminal externa (#37). Al cerrar se
        // limpia el resultado; una ejecución activa conserva el log hasta salir.
        onClicked: {
            const centerX = row.mapToItem(null, row.width / 2, 0).x + Geometry.barMarginSide;
            const open = ShellState.toggleUpdatesConsole(root.screen?.name ?? "", centerX);
            // Reabrir no es arrancar: con una corrida en curso o un resultado
            // pendiente el clic sólo muestra la consola. Arrancar queda para
            // cuando está en reposo, o `start()` devolvería la vista a vacío y
            // se llevaría el resultado que el usuario todavía no vio (#47).
            if (open && UpdatesConsole.status === "idle") UpdatesConsole.start();
        }
    }
}
