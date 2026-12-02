import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import "../../Services"
import "../../Components"

// Popup del tope de carga bajo el widget de batería (S1), con la fila del
// diseño 01 y sus cuatro estados:
//   Soportado · AC   → switch activo, cambia al instante y relee el real (S4)
//   Sin cargador     → se muestra el valor, switch inerte con motivo (S3)
//   Sin soporte      → bloque de texto, nunca un switch muerto (S2)
//   Fallo al escribir → dice el motivo y vuelve al valor real (S6)
//
// El valor mostrado SIEMPRE es el real leído por el singleton ChargeLimit
// (S4/S13): acá no hay estado optimista. La escritura vive ahí, vía Commands
// (S5); este popup solo lee y dispara.
PanelWindow {
    id: root

    property var modelData
    readonly property string screenName: modelData?.name ?? ""
    readonly property var projection: ChargeLimit.projection

    screen: modelData
    visible: ShellState.chargeOpen && ShellState.chargeScreen === screenName
    anchors {
        top: true
        left: true
    }
    // El popup se centra en el porcentaje del widget: ShellState guarda el
    // centro (en coordenadas de pantalla) al abrirlo, como en el de audio.
    readonly property int gapBelowBar: 4
    readonly property int edgeInset: 8
    readonly property real centerX: ShellState.chargeCenterX
    // Falso positivo: QuickshellScreenInfo.width existe en runtime pero
    // Quickshell no lo declara en sus .qmltypes.
    // qmllint disable missing-property
    readonly property real screenWidth: screen ? screen.width : 0
    // qmllint enable missing-property
    readonly property int leftMargin: {
        const desired = centerX - implicitWidth / 2;
        const maxLeft = screenWidth - implicitWidth - edgeInset;
        return Math.round(Math.max(edgeInset, Math.min(maxLeft, desired)));
    }
    // Falso positivo: PanelWindow.margins existe en runtime pero Quickshell no
    // lo declara en sus .qmltypes.
    // qmllint disable missing-property
    margins {
        top: Geometry.panelTop(gapBelowBar)
        left: leftMargin
    }
    // qmllint enable missing-property
    // Capa Overlay: por encima de las ventanas, incluso fullscreen
    WlrLayershell.layer: WlrLayer.Overlay
    exclusionMode: ExclusionMode.Ignore
    implicitWidth: 392
    implicitHeight: content.height + 36
    color: "transparent"
    aboveWindows: true
    focusable: ShellState.chargeOpen

    onVisibleChanged: {
        if (!visible) return;
        // Al abrir se pide lectura fresca: el valor mostrado es el del
        // sistema, no el último recordado (S4).
        ChargeLimit.refresh();
        keyCatcher.forceActiveFocus();
    }

    // Keys solo se adjunta a Items; en la raíz (PanelWindow) el attach falla.
    Item {
        id: keyCatcher
        anchors.fill: parent
        focus: true
        Keys.onEscapePressed: ShellState.chargeOpen = false
        Keys.onReturnPressed: root.toggle()
        Keys.onEnterPressed: root.toggle()
    }

    HyprlandFocusGrab {
        active: root.visible
        onCleared: ShellState.chargeOpen = false
    }

    function toggle() {
        if (root.projection && root.projection.editable)
            ChargeLimit.apply(!root.projection.checked);
    }

    // Estado en español para el encabezado (Battery.status viene en inglés).
    readonly property string estadoBateria:
        Battery.charging ? "Cargando"
        : Battery.discharging ? "Descargando"
        : Battery.full ? "Completa"
        : Battery.empty ? "Vacía"
        : "—"

    Card {
        anchors.fill: parent
    }

    Column {
        id: content
        anchors {
            top: parent.top
            left: parent.left
            right: parent.right
            margins: 18
        }
        spacing: 12

        // ---- Encabezado: porcentaje real + estado de la batería ----
        Item {
            width: parent.width
            height: 40

            Text {
                id: headNum
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: Battery.hasPercentage ? String(Battery.roundedPercent) : "—"
                color: Theme.warning
                font.family: Theme.fontMono
                font.pixelSize: 34
                font.bold: true
            }

            Text {
                anchors.left: headNum.right
                anchors.leftMargin: 4
                anchors.baseline: headNum.baseline
                text: "%"
                color: Theme.warning
                font.family: Theme.fontMono
                font.pixelSize: 16
            }

            Column {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2

                Text {
                    anchors.right: parent.right
                    text: root.estadoBateria
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.fontSize
                }

                Text {
                    anchors.right: parent.right
                    visible: Battery.remainingText !== ""
                    text: Battery.charging
                        ? "completa en " + Battery.remainingText
                        : Battery.remainingText + " restantes"
                    color: Theme.textDim
                    font.family: Theme.fontMono
                    font.pixelSize: 12
                }
            }
        }

        Rectangle {
            width: parent.width
            height: 1
            color: Theme.surface
        }

        // ---- Sin control o sin lectura: bloque de texto, nada que tocar ----
        // S2 (nunca un switch inerte) y S4 (nunca el último valor como actual).
        Text {
            visible: root.projection !== null
                && (root.projection.state === "unsupported"
                    || root.projection.state === "unreadable")
            width: parent.width
            text: root.projection ? root.projection.sub : ""
            color: Theme.textDim
            font.family: Theme.font
            font.pixelSize: Theme.fontSize
            wrapMode: Text.WordWrap
        }

        // ---- Fila del diseño 01: etiqueta + sub/motivo + interruptor ----
        Row {
            visible: root.projection !== null
                && root.projection.state !== "unsupported"
                && root.projection.state !== "unreadable"
            width: parent.width
            spacing: 12

            Column {
                width: parent.width - 46 - 12
                spacing: 3

                Text {
                    text: "Tope de carga"
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.fontSize
                }

                Text {
                    width: parent.width
                    // El valor real se muestra siempre que se haya leído (S3):
                    // sin cargador se ve el tope aunque no se pueda cambiar.
                    visible: root.projection !== null && root.projection.sub !== ""
                    text: root.projection ? root.projection.sub : ""
                    color: Theme.textDim
                    font.family: Theme.font
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                }

                Text {
                    width: parent.width
                    // Motivo junto al control (S3): sin cargador o aplicando.
                    visible: root.projection !== null && root.projection.reason !== ""
                    text: root.projection ? root.projection.reason : ""
                    color: root.projection && root.projection.state === "confirming"
                        ? Theme.textDim : Theme.warning
                    font.family: Theme.font
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                }
            }

            // Interruptor del diseño 01: cápsula 46x26 con perilla. Inerte
            // cuando no es editable (S3): se muestra, no se toca.
            Item {
                id: chargeSwitch
                width: 46
                height: 26
                anchors.verticalCenter: parent.verticalCenter
                opacity: root.projection && root.projection.editable ? 1 : 0.45

                readonly property bool checked:
                    root.projection !== null && root.projection.checked === true

                Rectangle {
                    anchors.fill: parent
                    radius: height / 2
                    color: chargeSwitch.checked
                        ? Theme.alpha(Theme.success, 0.22) : Theme.surfaceBright
                    border.width: 1
                    border.color: chargeSwitch.checked ? Theme.success : Theme.gray

                    Behavior on border.color {
                        ColorAnimation { duration: Anim.fast; easing.bezierCurve: Anim.smooth }
                    }
                    Behavior on color {
                        ColorAnimation { duration: Anim.fast; easing.bezierCurve: Anim.smooth }
                    }
                }

                Rectangle {
                    x: chargeSwitch.checked ? parent.width - width - 3 : 3
                    anchors.verticalCenter: parent.verticalCenter
                    width: 18
                    height: 18
                    radius: height / 2
                    color: chargeSwitch.checked ? Theme.success : Theme.textDim

                    Behavior on x {
                        NumberAnimation { duration: Anim.fast; easing.bezierCurve: Anim.smooth }
                    }
                    Behavior on color {
                        ColorAnimation { duration: Anim.fast; easing.bezierCurve: Anim.smooth }
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    enabled: root.projection !== null && root.projection.editable
                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: root.toggle()
                }
            }
        }

        // S6: el fallo se dice. Aparece junto al control y desaparece cuando
        // la relectura confirma un cambio exitoso.
        Text {
            visible: ChargeLimit.lastError !== ""
            width: parent.width
            text: ChargeLimit.lastError
            color: Theme.urgent
            font.family: Theme.font
            font.pixelSize: 12
            wrapMode: Text.WordWrap
        }

        // Alcance (S7): persistente, en conf del sistema, con TLP.
        Rectangle {
            width: parent.width
            height: scopeRow.height + 22
            radius: Theme.rInner
            color: Theme.surface

            Row {
                id: scopeRow
                anchors.centerIn: parent
                width: parent.width - 24
                spacing: 8

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "󰒓"
                    color: Theme.textDim
                    font.family: Theme.font
                    font.pixelSize: 14
                }

                Text {
                    width: parent.width - 22
                    textFormat: Text.StyledText
                    text: "Aplica a todo el sistema y sobrevive reinicios. Escribe <font color=\""
                        + Theme.cyan + "\">/etc/tlp.d/50-selene-charge.conf</font> y reinicia TLP."
                    color: Theme.textDim
                    font.family: Theme.font
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                }
            }
        }

        // Pie: control real detectado + cierre por teclado.
        Item {
            width: parent.width
            height: 18

            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 90
                elide: Text.ElideMiddle
                text: ChargeLimit.path !== ""
                    ? ChargeLimit.path
                    : (ChargeLimit.supported ? "" : "Sin control de carga")
                color: Theme.textDim
                font.family: Theme.fontMono
                font.pixelSize: 11
            }

            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "Esc cerrar"
                color: Theme.textDim
                font.family: Theme.font
                font.pixelSize: 11
            }
        }
    }
}
