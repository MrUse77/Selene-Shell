import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.Io
import "../../Services"
import "../../Components"

// Dashboard bento de Selene: drawer derecho en el monitor enfocado.
PanelWindow {

    // Capa Overlay: por encima de las ventanas, incluso fullscreen
    WlrLayershell.layer: WlrLayer.Overlay
    // Sin zona exclusiva: flota sobre las ventanas, no les roba lugar
    exclusionMode: ExclusionMode.Ignore
    id: root

    property var modelData

    readonly property var player: Media.player

    screen: modelData
    anchors {
        top: true
        right: true
        bottom: true
    }
    // Gap de diseño bajo la barra: 2 reproduce el top previo (10 + 44 + 2 = 56).
    readonly property int gapBelowBar: 2
    // Falso positivo: PanelWindow.margins existe en runtime pero Quickshell no
    // lo declara en sus .qmltypes.
    // qmllint disable missing-property
    margins {
        top: Geometry.panelTop(gapBelowBar)
        right: Geometry.barMarginSide
        bottom: Geometry.barMarginSide
    }
    // qmllint enable missing-property
    implicitWidth: 470
    color: "transparent"
    visible: OverlayCoordinator.dashboardOpen && OverlayCoordinator.targetScreen === modelData
    // Hyprland renderiza fullscreen por encima de toda capa layer-shell
    // salvo que la superficie tenga foco de teclado: con focusable mientras
    // está abierto, el dashboard queda encima incluso de ventanas fullscreen.
    focusable: OverlayCoordinator.dashboardOpen && OverlayCoordinator.targetScreen === modelData

    onVisibleChanged: {
        Hardware.active = true;
        if (visible) refreshBt();
    }

    // ---- Bluetooth ----
    property bool btOn: false
    // D5: una lectura fallida no puede leerse como el último valor conocido.
    property bool btUnavailable: false

    readonly property Process btProc: Process {
        // Mismo guard que Services/Commands.qml: FailedToStart emite
        // runningChanged sin onStarted/onExited, y sin lectura no hay verdad.
        property bool startedOk: false
        // Una salida que no reconocemos tampoco es una lectura: si `bluetoothctl
        // show` sale 0 y no dice nada que entendamos, la tarjeta lo declara en
        // vez de repetir el último valor conocido (D5).
        property bool sawPowered: false
        stdout: SplitParser {
            onRead: data => {
                if (data.includes("Powered: yes")) {
                    root.btOn = true;
                    root.btUnavailable = false;
                    btProc.sawPowered = true;
                } else if (data.includes("Powered: no")) {
                    root.btOn = false;
                    root.btUnavailable = false;
                    btProc.sawPowered = true;
                }
            }
        }
        onStarted: btProc.startedOk = true
        onExited: exitCode => {
            if (exitCode !== 0) {
                root.btUnavailable = true;
                return;
            }
            // Diferido un turno del event loop: QProcess puede emitir finished
            // con datos todavía en el pipe, así que la última lectura pendiente
            // tiene que aterrizar antes de concluir que no hubo ninguna.
            Qt.callLater(() => {
                if (!btProc.sawPowered) root.btUnavailable = true;
            });
        }
        onRunningChanged: {
            if (!btProc.running && !btProc.startedOk)
                root.btUnavailable = true;
        }
    }

    function refreshBt() {
        // Sondeo pasivo: si el comando no parsea no hay lectura posible, así que
        // la tarjeta lo dice en vez de repetir el último valor (D5).
        const btArgv = Commands.argv(Commands.bluetooth, ["show"]);
        if (!btArgv.ok) {
            root.btUnavailable = true;
            return;
        }
        // Falso positivo: qmllint tipa btProc como Process y no ve las
        // propiedades declaradas inline en el objeto.
        // qmllint disable missing-property
        btProc.startedOk = false;
        btProc.sawPowered = false;
        // qmllint enable missing-property
        btProc.exec(btArgv.args);
    }

    function toggleBt() {
        const btArgv = Commands.argv(Commands.bluetooth, ["power", btOn ? "on" : "off"]);
        Commands.launch(btArgv, "Selene bluetooth failed");
        if (!btArgv.ok) {
            root.btUnavailable = true;
            return;
        }
        btOn = !btOn;
        Qt.callLater(refreshBt);
    }

    function fmtTime(sec) {
        if (!isFinite(sec) || sec < 0) sec = 0;
        const m = Math.floor(sec / 60);
        const s = Math.floor(sec % 60);
        return m + ":" + String(s).padStart(2, "0");
    }

    // Drawer deslizante
    Rectangle {
        id: drawer
        anchors.fill: parent
        radius: Theme.rCard
        color: Theme.alpha(Theme.bg, 0.96)
        border.width: 1
        border.color: Theme.alpha(Theme.accent, 0.16)
        clip: true

        x: root.visible ? 0 : parent.width + 20
        opacity: root.visible ? 1 : 0

        Behavior on x {
            NumberAnimation { duration: Anim.slower; easing.bezierCurve: Anim.easeOutQuint }
        }
        Behavior on opacity {
            NumberAnimation { duration: Anim.slow; easing.bezierCurve: Anim.smooth }
        }

        Flickable {
            anchors.fill: parent
            contentWidth: width
            contentHeight: column.implicitHeight + 32
            clip: true

            Column {
                id: column
                x: 16
                y: 16
                width: parent.width - 32
                spacing: 12

                // ---- Usuario ----
                Card {
                    width: parent.width
                    height: 84

                    Row {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 14

                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 56
                            height: 56
                            radius: 28
                            color: Theme.alpha(Theme.accent, 0.18)
                            border.width: 1
                            border.color: Theme.alpha(Theme.accent, 0.4)

                            Text {
                                anchors.centerIn: parent
                                text: (Quickshell.env("USER") ?? "a").charAt(0).toUpperCase()
                                color: Theme.accent
                                font.family: Theme.font
                                font.pixelSize: 24
                                font.bold: true
                            }
                        }

                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 3

                            Text {
                                // Nombre mostrado por la cadena del patrón: sin
                                // configurar nada sale el usuario del sistema, no
                                // el nombre de quien escribió esto.
                                text: Theme.pick(Quickshell.env("SHELL_DISPLAY_NAME"),
                                                 Settings.str("displayName"),
                                                 Quickshell.env("USER") ?? "",
                                                 "")
                                color: Theme.text
                                font.family: Theme.font
                                font.pixelSize: 18
                                font.bold: true
                            }
                            Text {
                                text: "encendido " + Hardware.uptimeText()
                                color: Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 11
                            }
                        }

                    }
                }

                // ---- Toggles ----
                Row {
                    width: parent.width
                    spacing: 12

                    Card {
                        width: (parent.width - 12) / 2
                        height: 52

                        Row {
                            anchors.centerIn: parent
                            spacing: 10

                            Text {
                                text: root.btOn ? "󰂯" : "󰂲"
                                color: root.btUnavailable ? Theme.textDim
                                     : root.btOn ? Theme.cyan : Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 17
                            }
                            Text {
                                text: root.btUnavailable ? "Bluetooth unavailable"
                                     : root.btOn ? "Bluetooth" : "Bluetooth off"
                                color: root.btUnavailable ? Theme.textDim
                                     : root.btOn ? Theme.text : Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 12
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.toggleBt()
                        }
                    }

                    Card {
                        width: (parent.width - 12) / 2
                        height: 52

                        Row {
                            anchors.centerIn: parent
                            spacing: 10

                            Text {
                                text: ShellState.dnd ? "󰂛" : "󰂚"
                                color: ShellState.dnd ? Theme.warning : Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 17
                            }
                            Text {
                                text: ShellState.dnd ? "No molestar" : "Notificaciones"
                                color: ShellState.dnd ? Theme.text : Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 12
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: ShellState.dnd = !ShellState.dnd
                        }
                    }
                }

                // ---- Volumen y salida de audio ----
                // Mismo componente que el popup de la barra. Sin recordatorio de
                // teclas: acá no hay atajos que lo respalden.
                Card {
                    width: parent.width
                    height: audioPanel.implicitHeight

                    AudioPanel {
                        id: audioPanel
                        anchors.fill: parent
                        showKeyboardHint: false
                    }
                }

                // ---- Selene ----
                Card {
                    width: parent.width
                    height: 52

                    Text {
                        id: seleneIcon
                        anchors.left: parent.left
                        anchors.leftMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        text: "󰒲"
                        color: Theme.purple
                        font.family: Theme.font
                        font.pixelSize: 17
                    }

                    Column {
                        anchors.left: seleneIcon.right
                        anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 1

                        Text {
                            text: "Selene " + (UpdateCheck.version !== "" ? UpdateCheck.version : "sin VERSION")
                            color: Theme.text
                            font.family: Theme.font
                            font.pixelSize: 12
                        }

                        // Sólo cuando hay red y hay una release más nueva: sin
                        // datos no se anuncia nada. Si la URL del release no es
                        // del repo, el aviso lo dice en vez de ofrecer un link
                        // que no se va a abrir (#44).
                        Text {
                            visible: UpdateCheck.available
                            text: UpdateCheck.latest + " disponible"
                                  + (UpdateCheck.url === "" ? " (link no verificado)" : "")
                            color: Theme.warning
                            font.family: Theme.fontMono
                            font.pixelSize: 10
                        }
                    }

                    Text {
                        anchors.right: parent.right
                        anchors.rightMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        visible: UpdateCheck.available && UpdateCheck.url !== ""
                        text: "descargar"
                        color: Theme.accent
                        font.family: Theme.font
                        font.pixelSize: 11

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (UpdateCheck.url !== "") Qt.openUrlExternally(UpdateCheck.url);
                            }
                        }
                    }
                }

                // ---- Recursos ----
                Card {
                    width: parent.width
                    height: 120

                    Row {
                        anchors.centerIn: parent
                        spacing: 36

                        Gauge {
                            value: Hardware.cpu / 100
                            label: "CPU"
                            valueText: Math.round(Hardware.cpu) + "%"
                            barColor: Theme.urgent
                            alertAt: Hardware.cpuCrit
                        }
                        Gauge {
                            value: Hardware.ram / 100
                            label: "RAM"
                            valueText: Math.round(Hardware.ram) + "%"
                            barColor: Theme.accent
                            alertAt: Hardware.ramWarn
                        }
                        Gauge {
                            value: Hardware.disk / 100
                            label: "DISCO"
                            valueText: Math.round(Hardware.disk) + "%"
                            barColor: Theme.success
                        }
                    }
                }

                // ---- Battery ----
                Card {
                    id: batteryCard

                    readonly property color bandColor:
                        Battery.band === "cyan" ? Theme.cyan
                        : Battery.band === "success" ? Theme.success
                        : Battery.band === "urgent" ? Theme.urgent
                        : Battery.band === "warning" ? Theme.warning
                        : Battery.band === "accent" ? Theme.accent
                        : Theme.textDim

                    width: parent.width
                    visible: Battery.available
                    height: Battery.available ? 126 : 0

                    Column {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 8

                        Row {
                            width: parent.width
                            height: 34
                            spacing: 10

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: Battery.icon
                                color: batteryCard.bandColor
                                font.family: Theme.font
                                font.pixelSize: 24
                            }

                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - 104
                                spacing: 1

                                Text {
                                    text: "Battery"
                                    color: Theme.text
                                    font.family: Theme.font
                                    font.pixelSize: 13
                                    font.bold: true
                                }

                                Text {
                                    text: Battery.status
                                    color: batteryCard.bandColor
                                    font.family: Theme.font
                                    font.pixelSize: 11
                                }
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: Battery.hasPercentage ? Battery.roundedPercent + "%" : "—"
                                color: Battery.hasPercentage ? Theme.text : Theme.textDim
                                font.family: Theme.fontMono
                                font.pixelSize: 20
                                font.bold: true
                            }
                        }

                        Row {
                            width: parent.width
                            height: 16
                            spacing: 12

                            Text {
                                text: Battery.onAc ? "AC power" : "Battery power"
                                color: Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 11
                            }

                            Text {
                                visible: Battery.remainingText !== ""
                                text: Battery.remainingText + (Battery.charging ? " to full" : " remaining")
                                color: Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 11
                            }

                            Text {
                                visible: Battery.batteryCount > 1
                                text: Battery.batteryCount + " batteries"
                                color: Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 11
                            }
                        }

                        Rectangle {
                            width: parent.width
                            visible: Battery.hasPercentage
                            height: Battery.hasPercentage ? 8 : 0
                            radius: 4
                            color: Theme.alpha(Theme.text, 0.1)
                            clip: true

                            Rectangle {
                                height: parent.height
                                width: Battery.hasPercentage ? parent.width * Battery.ratio : 0
                                radius: parent.radius
                                color: batteryCard.bandColor
                            }
                        }
                    }
                }

                // ---- Medios ----
                Card {
                    width: parent.width
                    height: !Media.hasPlayers ? 64 : Media.hasMetadata ? 210 : 94

                    Text {
                        anchors.centerIn: parent
                        visible: !Media.hasPlayers
                        text: "No media players"
                        color: Theme.textDim
                        font.family: Theme.font
                        font.pixelSize: 13
                    }

                    Column {
                        anchors.fill: parent
                        anchors.margins: 14
                        visible: Media.hasPlayers
                        spacing: 8

                        Row {
                            width: parent.width
                            height: 20
                            spacing: 8

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - (Media.playerCount > 1 ? 104 : 0)
                                text: Media.identity
                                elide: Text.ElideRight
                                color: Theme.textDim
                                font.family: Theme.font
                                font.pixelSize: 11
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: Media.playerCount > 1
                                text: "󰒮"
                                color: Theme.text
                                font.family: Theme.font
                                font.pixelSize: 14

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: Media.selectPreviousPlayer()
                                }
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: Media.playerCount > 1
                                text: (Media.playerIndex + 1) + "/" + Media.playerCount
                                color: Theme.textDim
                                font.family: Theme.fontMono
                                font.pixelSize: 10
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: Media.playerCount > 1
                                text: "󰒭"
                                color: Theme.text
                                font.family: Theme.font
                                font.pixelSize: 14

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: Media.selectNextPlayer()
                                }
                            }
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: !Media.hasMetadata
                            text: "Nothing playing"
                            color: Theme.textDim
                            font.family: Theme.font
                            font.pixelSize: 13
                        }

                        Row {
                            width: parent.width
                            height: 96
                            visible: Media.hasMetadata
                            spacing: 12

                            Rectangle {
                                width: 96
                                height: 96
                                radius: Theme.rInner
                                color: Theme.alpha(Theme.accent, 0.12)
                                clip: true

                                Image {
                                    id: artwork
                                    anchors.fill: parent
                                    source: root.player?.trackArtUrl ?? ""
                                    visible: source.toString() !== "" && status !== Image.Error
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                }

                                Text {
                                    anchors.centerIn: parent
                                    visible: artwork.source.toString() === "" || artwork.status === Image.Error
                                    text: "󰎈"
                                    color: Theme.accent
                                    font.family: Theme.font
                                    font.pixelSize: 34
                                }
                            }

                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - 108
                                spacing: 4

                                Text {
                                    width: parent.width
                                    text: root.player?.trackTitle ?? ""
                                    elide: Text.ElideRight
                                    color: Theme.text
                                    font.family: Theme.font
                                    font.pixelSize: 14
                                    font.bold: true
                                }

                                Text {
                                    width: parent.width
                                    text: root.player?.trackArtist ?? ""
                                    elide: Text.ElideRight
                                    color: Theme.textDim
                                    font.family: Theme.font
                                    font.pixelSize: 11
                                }

                                Text {
                                    width: parent.width
                                    visible: text !== ""
                                    text: root.player?.trackAlbum ?? ""
                                    elide: Text.ElideRight
                                    color: Theme.textDim
                                    font.family: Theme.font
                                    font.pixelSize: 10
                                }

                                StyledSlider {
                                    width: parent.width
                                    visible: Media.canSeek
                                    value: Media.length > 0 ? Media.position / Media.length : 0
                                    fillColor: Theme.accent
                                    onMoved: value => Media.seekTo(value * Media.length)
                                }

                                Row {
                                    width: parent.width
                                    visible: Media.canSeek

                                    Text {
                                        text: root.fmtTime(Media.position)
                                        color: Theme.textDim
                                        font.family: Theme.fontMono
                                        font.pixelSize: 10
                                    }

                                    Item { width: parent.width - 70; height: 1 }

                                    Text {
                                        text: root.fmtTime(Media.length)
                                        color: Theme.textDim
                                        font.family: Theme.fontMono
                                        font.pixelSize: 10
                                    }
                                }
                            }
                        }

                        Row {
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: Media.hasMetadata
                            spacing: 22

                            Text {
                                text: "󰒮"
                                color: Media.canGoPrevious ? Theme.text : Theme.textDim
                                opacity: Media.canGoPrevious ? 1 : 0.45
                                font.family: Theme.font
                                font.pixelSize: 18

                                MouseArea {
                                    anchors.fill: parent
                                    enabled: Media.canGoPrevious
                                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                    onClicked: Media.previous()
                                }
                            }

                            Text {
                                text: root.player?.isPlaying ? "󰏤" : "󰐊"
                                color: Media.canTogglePlaying ? Theme.accent : Theme.textDim
                                opacity: Media.canTogglePlaying ? 1 : 0.45
                                font.family: Theme.font
                                font.pixelSize: 22

                                MouseArea {
                                    anchors.fill: parent
                                    enabled: Media.canTogglePlaying
                                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                    onClicked: Media.togglePlaying()
                                }
                            }

                            Text {
                                text: "󰒭"
                                color: Media.canGoNext ? Theme.text : Theme.textDim
                                opacity: Media.canGoNext ? 1 : 0.45
                                font.family: Theme.font
                                font.pixelSize: 18

                                MouseArea {
                                    anchors.fill: parent
                                    enabled: Media.canGoNext
                                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                    onClicked: Media.next()
                                }
                            }
                        }
                    }
                }

                // ---- Sesión ----
                Card {
                    width: parent.width
                    height: 64

                    Row {
                        anchors.centerIn: parent
                        spacing: 26

                        // [icon, label, color, comando, args, survivesReload]
                        // `survivesReload` es la decisión explícita de D2: las
                        // acciones de sesión son fire-and-forget y sobrevivir es
                        // gratis; `hyprctl dispatch exit` se queda tracked porque
                        // su exit code es la señal del compositor.
                        Repeater {
                            model: [
                                { icon: "󰐥", label: "Apagar", color: "urgent", cmd: Commands.systemctl, args: ["poweroff"], survivesReload: true },
                                { icon: "󰜉", label: "Reiniciar", color: "purple", cmd: Commands.systemctl, args: ["reboot"], survivesReload: true },
                                { icon: "󰤄", label: "Suspender", color: "cyan", cmd: Commands.systemctl, args: ["suspend"], survivesReload: true },
                                { icon: "󰍁", label: "Bloquear", color: "accent", cmd: Commands.lock, args: [], survivesReload: true },
                                { icon: "󰿅", label: "Salir", color: "warning", cmd: Commands.hyprctl, args: ["dispatch", "exit"], survivesReload: false }
                            ]

                            delegate: Column {
                                required property var modelData

                                spacing: 3

                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: modelData.icon
                                    color: modelData.color === "urgent" ? Theme.urgent
                                         : modelData.color === "purple" ? Theme.purple
                                         : modelData.color === "cyan" ? Theme.cyan
                                         : modelData.color === "warning" ? Theme.warning
                                         : Theme.accent
                                    font.family: Theme.font
                                    font.pixelSize: 18

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: modelData.survivesReload
                                            ? Commands.launchDetached(Commands.argv(modelData.cmd, modelData.args), "Selene session action failed")
                                            : Commands.launch(Commands.argv(modelData.cmd, modelData.args), "Selene session action failed")
                                    }
                                }

                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: modelData.label
                                    color: Theme.textDim
                                    font.family: Theme.font
                                    font.pixelSize: 9
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
