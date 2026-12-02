import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import "../../Services"
import "../../Components"
import "../../Services/UpdatesConsoleLogic.js" as UpdatesConsoleLogic

// Consola de actualización anclada al widget (#37). No es una terminal: sólo
// muestra stdout/stderr del proceso tracked y permite cancelarlo.
PanelWindow {
    id: root

    WlrLayershell.layer: WlrLayer.Overlay
    exclusionMode: ExclusionMode.Ignore

    property var modelData
    readonly property string screenName: modelData?.name ?? ""

    screen: modelData
    visible: ShellState.updatesConsoleOpen && ShellState.updatesConsoleScreen === screenName
    anchors {
        top: true
        left: true
    }

    readonly property int gapBelowBar: 4
    readonly property int edgeInset: 8
    readonly property real centerX: ShellState.updatesConsoleCenterX
    // QuickshellScreenInfo.width existe en runtime, pero no en sus qmltypes.
    // qmllint disable missing-property
    readonly property real screenWidth: screen ? screen.width : 0
    // qmllint enable missing-property
    readonly property int leftMargin: {
        const desired = centerX - implicitWidth / 2;
        const maxLeft = screenWidth - implicitWidth - edgeInset;
        return Math.round(Math.max(edgeInset, Math.min(maxLeft, desired)));
    }
    // PanelWindow.margins existe en runtime, pero no en sus qmltypes.
    // qmllint disable missing-property
    margins {
        top: Geometry.panelTop(gapBelowBar)
        left: leftMargin
    }
    // qmllint enable missing-property

    implicitWidth: 560
    implicitHeight: 420
    color: "transparent"
    aboveWindows: true
    focusable: ShellState.updatesConsoleOpen

    onVisibleChanged: {
        if (visible) {
            keyCatcher.forceActiveFocus();
        } else if (!ShellState.updatesConsoleOpen) {
            UpdatesConsole.close();
        }
    }

    Item {
        id: keyCatcher
        anchors.fill: parent
        focus: true
        Keys.onEscapePressed: ShellState.updatesConsoleOpen = false
    }

    HyprlandFocusGrab {
        active: root.visible
        onCleared: ShellState.updatesConsoleOpen = false
    }

    Card {
        anchors.fill: parent

        Column {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 12

            Row {
                id: header
                width: parent.width
                height: UpdatesConsole.cancellationCaveat === "" ? 40 : 56
                spacing: 12

                Column {
                    width: parent.width - (cancelButton.visible ? cancelButton.width + header.spacing : 0)
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2

                    Text {
                        text: "System updates"
                        color: Theme.text
                        font.family: Theme.font
                        font.pixelSize: 16
                        font.weight: Font.DemiBold
                    }

                    Text {
                        width: parent.width
                        text: UpdatesConsole.statusText
                        color: UpdatesConsole.status === "failure" ? Theme.urgent : Theme.textDim
                        font.family: Theme.font
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }

                    // Un cancel sobre un comando elevado no termina la
                    // transacción de root: el popup lo dice en vez de dar el
                    // trabajo por terminado (#46).
                    Text {
                        width: parent.width
                        visible: UpdatesConsole.cancellationCaveat !== ""
                        text: UpdatesConsole.cancellationCaveat
                        color: Theme.warning
                        font.family: Theme.font
                        font.pixelSize: 10
                        wrapMode: Text.WordWrap
                    }
                }

                Rectangle {
                    id: cancelButton
                    visible: UpdatesConsole.running
                    width: 112
                    height: 32
                    radius: height / 2
                    color: cancelMouse.pressed ? Theme.alpha(Theme.urgent, 0.28) : Theme.alpha(Theme.urgent, 0.14)
                    border.width: 1
                    border.color: Theme.alpha(Theme.urgent, 0.36)

                    Text {
                        anchors.centerIn: parent
                        text: "Cancel update"
                        color: Theme.urgent
                        font.family: Theme.font
                        font.pixelSize: 11
                    }

                    MouseArea {
                        id: cancelMouse
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: UpdatesConsole.cancel()
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: parent.height - header.height - parent.spacing
                radius: Theme.rCard / 2
                color: Theme.alpha(Theme.bg, 0.72)
                border.width: 1
                border.color: Theme.alpha(Theme.text, 0.08)

                Flickable {
                    id: outputScroll
                    anchors.fill: parent
                    anchors.margins: 12
                    clip: true
                    contentWidth: width
                    contentHeight: outputText.implicitHeight

                    // El auto-follow sólo aplica si la vista ya estaba al fondo.
                    // Si el usuario scrolleó para leer salida previa, la próxima
                    // línea no puede devolverlo al final (#48).
                    property bool follow: true

                    onContentYChanged: {
                        follow = UpdatesConsoleLogic.followsOutput(contentY, height, contentHeight);
                    }
                    onContentHeightChanged: {
                        if (follow) contentY = Math.max(0, contentHeight - height);
                    }

                    Text {
                        id: outputText
                        width: parent.width
                        text: UpdatesConsole.output
                        color: Theme.text
                        font.family: Theme.fontMono
                        font.pixelSize: 11
                        wrapMode: Text.Wrap
                    }

                    Text {
                        visible: UpdatesConsole.output === ""
                        text: "No output yet."
                        color: Theme.textDim
                        font.family: Theme.fontMono
                        font.pixelSize: 11
                    }
                }
            }
        }
    }
}
