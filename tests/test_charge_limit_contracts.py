#!/usr/bin/env python3
"""Offline structural contracts for Selene's battery charge-limit front.

Cubre las restricciones que un test de ejecución no puede montar: pkexec
pineado, ninguna escritura a sysfs desde QML, clave declarativa y el patrón
popup de la barra. La lógica pura tiene su suite QML en tests/charge-limit/.
"""

from pathlib import Path
import re
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOGIC = PROJECT_ROOT / "Services" / "ChargeLimitLogic.js"
SERVICE = PROJECT_ROOT / "Services" / "ChargeLimit.qml"
SHELL_JSON = PROJECT_ROOT / "shell.json"
SHELL_QML = PROJECT_ROOT / "shell.qml"
SHELL_STATE = PROJECT_ROOT / "Services" / "ShellState.qml"
POPUP = PROJECT_ROOT / "Modules" / "Bar" / "BatteryPopup.qml"
WIDGET = PROJECT_ROOT / "Modules" / "Bar" / "BatteryWidget.qml"
BAR_QMLDIR = PROJECT_ROOT / "Modules" / "Bar" / "qmldir"
SERVICES_QMLDIR = PROJECT_ROOT / "Services" / "qmldir"
LOGIC_SUITE = PROJECT_ROOT / "tests" / "charge-limit" / "tst_charge_limit_logic.qml"


class ChargeLimitContracts(unittest.TestCase):
    def read_required(self, path: Path) -> str:
        self.assertTrue(path.exists(), f"required charge-limit file is missing: {path}")
        return path.read_text(encoding="utf-8")

    @staticmethod
    def _no_redirect(source: str) -> str:
        """Redirecciones de escritura reales (el `">/etc/` del texto rico no)."""
        return re.sub(r'["\']\s*>\s*/[^"\n]*', '', source)

    # ---- S9: lógica pura con suite propia ----

    def test_pure_logic_has_no_quickshell_and_has_qml_suite(self) -> None:
        logic = self.read_required(LOGIC)
        self.assertNotIn("Quickshell", logic)
        self.assertNotIn("import Qt", logic)
        self.assertTrue(LOGIC_SUITE.exists(), "missing tests/charge-limit suite")

    def test_conf_path_and_rollback_script_live_in_the_pure_logic(self) -> None:
        logic = self.read_required(LOGIC)
        self.assertIn('CONF_PATH = "/etc/tlp.d/50-selene-charge.conf"', logic)
        self.assertIn("cp -a", logic)          # backup previo a la escritura
        self.assertIn("tlp start", logic)      # aplica con TLP
        self.assertIn(".bak", logic)           # copia conservada / rollback

    # ---- S11: dos mecanismos, una fila ----

    def test_both_real_mechanisms_are_represented(self) -> None:
        logic = self.read_required(LOGIC)
        service = self.read_required(SERVICE)
        # (a) umbrales porcentuales:
        self.assertIn("charge_control_end_threshold", logic)
        self.assertIn("charge_control_end_threshold", service)
        # (b) conservation mode legacy de IdeaPad, con el id VPC* descubierto:
        self.assertIn("conservation_mode", logic)
        self.assertIn("conservation_mode", service)
        self.assertIn("ideapad_acpi", service)
        self.assertRegex(service, r"VPC\*")
        # La copia del subtítulo nombra al mecanismo, sin inventar
        # porcentajes; el popup la muestra vía projection.sub.
        self.assertRegex(logic, r"Conservación de IdeaPad")

    def test_confirmation_compares_the_value_where_the_read_arrives(self) -> None:
        logic = self.read_required(LOGIC)
        service = self.read_required(SERVICE)
        # S12: la comparación vive en la lógica pura y se aplica al llegar la
        # lectura, no tras lanzarla (el valor queda -1 hasta entonces).
        self.assertIn("function confirmState(", logic)
        self.assertIn("confirmState", service)
        self.assertNotIn("root.value === root._target", service)

    # ---- S5: camino privilegiado declarado, nunca sysfs desde QML ----

    def test_service_pins_pkexec_and_goes_through_commands(self) -> None:
        service = self.read_required(SERVICE)
        self.assertIn('"/usr/bin/pkexec"', service)               # default pineado
        self.assertIn("Commands.argv", service)
        self.assertIn("Commands.launchDetached", service)

    def test_service_never_writes_sysfs_directly(self) -> None:
        service = self.read_required(SERVICE)
        popup = self.read_required(POPUP)
        for source in (service, popup):
            self.assertNotIn("FileView", source)   # sin escrituras declarativas
            self.assertNotIn("Writer", source)
            self.assertNotIn("execDetached", source)  # solo vía Commands
            # Sin redirecciones de escritura a rutas del sistema: la escritura
            # viaja por el argv del plan, nunca desde QML.
            redirected = self._no_redirect(source)
            # 2>/dev/null es descarte de stderr, no escritura.
            self.assertNotRegex(redirected, r">\s*/(sys|etc)/")
        self.assertNotIn("charge_control_end_threshold", popup)

    def test_service_confirms_by_rereading_not_by_optimistic_state(self) -> None:
        service = self.read_required(SERVICE)
        self.assertIn("function refresh()", service)   # relectura del real (S4)
        self.assertRegex(service, r"launchDetached")
        # La confirmación vuelve por lectura: writing se baja tras re-leer.
        self.assertIn("root.writing = false", service)
        self.assertNotIn("property bool optimistic", service)

    # ---- S8: detección declarativa, ausencia como estado válido ----

    def test_shell_json_declares_charge_control_key(self) -> None:
        shell_json = self.read_required(SHELL_JSON)
        self.assertRegex(shell_json, r'"chargeControl"\s*:\s*null')

    def test_service_reads_the_declared_setting_with_env_chain(self) -> None:
        service = self.read_required(SERVICE)
        self.assertIn('Settings.str("chargeControl")', service)
        self.assertIn("SHELL_CHARGE_CONTROL", service)

    # ---- S13: servicio singleton, como el resto ----

    def test_service_is_a_registered_singleton(self) -> None:
        service = self.read_required(SERVICE)
        services_qmldir = self.read_required(SERVICES_QMLDIR)
        self.assertIn("pragma Singleton", service)
        self.assertRegex(services_qmldir, r"singleton ChargeLimit ChargeLimit\.qml")

    def test_popup_uses_the_singleton_without_prop_drilling(self) -> None:
        popup = self.read_required(POPUP)
        shell_qml = self.read_required(SHELL_QML)
        qmldir = self.read_required(BAR_QMLDIR)

        self.assertIn("BatteryPopup BatteryPopup.qml", qmldir)
        # Sin prop drilling: el popup usa el singleton directo (S13).
        self.assertNotIn("property var service", popup)
        self.assertRegex(popup, r"\bChargeLimit\.")
        self.assertNotIn("service:", shell_qml)
        self.assertNotRegex(shell_qml, r"ChargeLimit\s*\{")
        self.assertRegex(shell_qml, r"BatteryPopup\s*\{\s*\}")

    def test_shell_state_owns_the_open_flag(self) -> None:
        shell_state = self.read_required(SHELL_STATE)
        self.assertIn("property bool chargeOpen", shell_state)
        self.assertIn("function toggleCharge", shell_state)

    def test_widget_opens_the_popup_and_stays_conditional(self) -> None:
        widget = self.read_required(WIDGET)
        self.assertIn("visible: Battery.available", widget)
        self.assertIn("ShellState.toggleCharge", widget)

    # ---- S2/S3/S6: los estados se dicen, nunca un switch muerto ----

    def test_popup_states_are_declared_and_spoken(self) -> None:
        popup = self.read_required(POPUP)
        logic = self.read_required(LOGIC)
        self.assertIn("Tope de carga", popup)              # etiqueta de la fila
        # S2: sin soporte la fila se reemplaza por el bloque de la proyección.
        self.assertRegex(popup, r'state\s*===\s*"unsupported"')
        # El texto de los estados vive en la proyección pura; el popup
        # lo muestra (sub para el bloque, reason junto al control):
        self.assertIn("Este hardware no expone control de carga", logic)
        self.assertIn("Conectá el cargador", logic)        # motivo S3
        # El popup aliasa projection al singleton (S13) y muestra reason:
        self.assertRegex(popup, r"projection\.reason")
        self.assertIn("lastError", popup)                  # S6: el fallo se dice
        self.assertIn("/etc/tlp.d/50-selene-charge.conf", popup)  # alcance S7

    # ---- S10: alcance recortado, sin perfiles de energía ----

    def test_no_power_profiles_scope_in_the_new_files(self) -> None:
        for path in (LOGIC, SERVICE, POPUP):
            source = self.read_required(path)
            self.assertNotIn("powerprofilesctl", source)
            self.assertNotIn("power-profiles-daemon", source)

class CorrectionContracts(unittest.TestCase):
    """Pinean la corrección acotada del review: cada una falla si el defecto vuelve."""

    def read_text(self, path):
        self.assertTrue(path.exists(), f"falta {path}")
        return path.read_text(encoding="utf-8")

    def test_autodetection_never_overrides_a_configured_control(self):
        # Un chargeControl explícito es autoritativo: si no resuelve, el estado
        # es "sin soporte", no "encontré otro control parecido".
        source = self.read_text(SERVICE)
        self.assertEqual(
            source.count("if [ -z \"$cfg\" ] && [ -z \"$f\" ]; then"), 2,
            "las dos autodetecciones tienen que estar guardadas por la ausencia de config",
        )
        self.assertNotIn("'if [ -z \"$f\" ]; then',", source)

    def test_the_value_is_shown_even_when_it_cannot_be_changed(self):
        # S3: sin cargador se ve el valor real, aunque el switch quede inerte.
        self.assertIn(
            'root.projection.sub !== ""', self.read_text(POPUP),
            "el subtítulo no puede esconderse detrás del motivo",
        )

    def test_a_late_confirmation_clears_the_failure_message(self):
        # Si pkexec termina después del timeout, el valor real ya es el objetivo:
        # el mensaje de fallo no puede sobrevivirle.
        self.assertIn("root._target >= 0", self.read_text(SERVICE))


if __name__ == "__main__":
    unittest.main(verbosity=2)
