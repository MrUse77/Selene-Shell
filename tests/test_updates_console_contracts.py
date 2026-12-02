#!/usr/bin/env python3
"""UI integration contracts for the level-1 updates console (issue #37)."""

from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
POPUP_QML = PROJECT_ROOT / "Modules" / "Bar" / "UpdatesConsolePopup.qml"
CONSOLE_QML = PROJECT_ROOT / "Services" / "UpdatesConsole.qml"
CONSOLE_LOGIC = PROJECT_ROOT / "Services" / "UpdatesConsoleLogic.js"
WIDGET_QML = PROJECT_ROOT / "Modules" / "Bar" / "UpdatesWidget.qml"
BAR_QML = PROJECT_ROOT / "Modules" / "Bar" / "Bar.qml"
BAR_QMLDIR = PROJECT_ROOT / "Modules" / "Bar" / "qmldir"
SHELL_STATE_QML = PROJECT_ROOT / "Services" / "ShellState.qml"
SHELL_QML = PROJECT_ROOT / "shell.qml"


class UpdatesConsoleIntegrationContracts(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_widget_opens_the_console_and_stays_active_while_running(self) -> None:
        source = self.read(WIDGET_QML)
        self.assertIn("active: UpdatesConsole.running ||", source)
        self.assertIn("property var screen", source)
        self.assertIn("UpdatesWidget { screen: root.modelData }", self.read(BAR_QML))
        self.assertIn("ShellState.toggleUpdatesConsole", source)
        self.assertIn("UpdatesConsole.start()", source)
        self.assertIn("Geometry.barMarginSide", source)
        self.assertNotIn("Commands.launchDetached", source)
        self.assertNotIn("Process {", source)

    def test_popup_is_registered_and_mounted_per_screen(self) -> None:
        self.assertTrue(POPUP_QML.exists(), "Modules/Bar/UpdatesConsolePopup.qml must exist")
        self.assertIn("UpdatesConsolePopup UpdatesConsolePopup.qml", self.read(BAR_QMLDIR))
        self.assertIn("UpdatesConsolePopup {}", self.read(SHELL_QML))
        source = self.read(POPUP_QML)
        self.assertIn("PanelWindow", source)
        self.assertIn("WlrLayershell.layer: WlrLayer.Overlay", source)
        self.assertIn("exclusionMode: ExclusionMode.Ignore", source)
        self.assertIn("ShellState.updatesConsoleOpen", source)
        self.assertIn("ShellState.updatesConsoleScreen === screenName", source)
        self.assertIn("Geometry.panelTop(gapBelowBar)", source)
        self.assertIn("HyprlandFocusGrab", source)
        self.assertIn("onCleared: ShellState.updatesConsoleOpen = false", source)

    def test_popup_streams_output_status_and_cancellation(self) -> None:
        source = self.read(POPUP_QML)
        self.assertIn("Flickable {", source)
        self.assertIn("text: UpdatesConsole.output", source)
        self.assertIn("text: UpdatesConsole.statusText", source)
        self.assertIn("visible: UpdatesConsole.running", source)
        self.assertIn("onClicked: UpdatesConsole.cancel()", source)
        self.assertIn("UpdatesConsole.close()", source)

    def test_shell_state_owns_popup_visibility_and_anchor(self) -> None:
        source = self.read(SHELL_STATE_QML)
        self.assertIn("property bool updatesConsoleOpen", source)
        self.assertIn("property string updatesConsoleScreen", source)
        self.assertIn("property real updatesConsoleCenterX", source)
        self.assertIn("function toggleUpdatesConsole(screenName, centerX)", source)

    def test_widget_stays_reachable_while_an_update_runs(self) -> None:
        """#49: si el contador llega a 0 mientras corre, el widget no puede
desesaparecer con el proceso privilegiado todavía vivo."""
        source = self.read(WIDGET_QML)
        visible_line = next(
            (line for line in source.splitlines() if line.strip().startswith("visible:")), None
        )
        self.assertIsNotNone(visible_line, "el widget tiene que declarar su visibilidad")
        self.assertIn("UpdatesConsole.running", visible_line,
                      "el widget no puede depender solo del contador de pendientes")
        self.assertIn("updatesConsoleOpen", visible_line,
                      "una consola abierta también tiene que mantenerlo alcanzable")

    def test_popup_auto_follows_only_when_already_at_the_bottom(self) -> None:
        """#48: el salto al fondo tiene que estar condicionado, no incondicional.

        La decisión vive en el predicado puro `followsOutput`, que cubre la suite
        QML; acá se verifica que el popup lo use en vez de saltar siempre.
        """
        source = self.read(POPUP_QML)
        self.assertIn("UpdatesConsoleLogic.followsOutput", source,
                      "el popup tiene que consultar el predicado de auto-follow")
        self.assertNotIn("onContentHeightChanged: {\n                        contentY", source,
                         "el salto al fondo ya no puede ser incondicional")

    def test_cancelling_says_the_process_may_keep_running(self) -> None:
        """#46: el probe del feature doc muestra que Quickshell frena sólo el hijo
        directo, así que un cancel puede dejar la transacción elevada viva y
        reportarlo a secas le miente al usuario.

        La condición vive en `cancellationCaveat` y la suite QML la cubre con
        casos reales (corriendo, cancelado, éxito, fallo, reposo). Acá se fija
        que el servicio delegue, que cerrar no borre el aviso y que el popup lo
        muestre: grepear identificadores sueltos no probaba la condición.
        """
        logic = self.read(CONSOLE_LOGIC)
        self.assertIn("function cancellationCaveat(state)", logic)
        self.assertIn('if (state.status !== "cancelled") return "";', logic,
                      "el aviso no puede existir fuera de un cancel")
        self.assertIn("pgrep", logic, "el aviso tiene que nombrar un comando ejecutable")

        service = self.read(CONSOLE_QML)
        self.assertIn("UpdatesConsoleLogic.cancellationCaveat(_state)", service,
                      "el servicio tiene que delegar la decisión en la lógica pura")
        self.assertIn('if (cancellationCaveat !== "") return;', service,
                      "cerrar no puede borrar el aviso de una transacción que sigue viva")

        popup = self.read(POPUP_QML)
        self.assertIn("UpdatesConsole.cancellationCaveat", popup,
                      "el popup tiene que mostrar el aviso, no sólo guardarlo")

    def test_screen_switch_does_not_clear_an_open_console(self) -> None:
        source = self.read(POPUP_QML)
        self.assertIn("else if (!ShellState.updatesConsoleOpen)", source)
        self.assertIn("UpdatesConsole.close()", source)


if __name__ == "__main__":
    unittest.main()
