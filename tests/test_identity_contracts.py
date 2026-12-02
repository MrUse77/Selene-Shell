#!/usr/bin/env python3
"""Contratos de identidad y vocabulario: nada del entorno del autor hardcodeado.

El dashboard mostraba el nombre del autor como fallback, el calendario forzaba
`es_AR` y el tema asumía dos Nerd Fonts concretas. Ninguna de las tres es una
decisión del proyecto: son supuestos del equipo donde se escribió, y quien
instala Selene en otro lado los hereda.
"""

from pathlib import Path
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".git", ".atl", ".zcode", "tests", "design", "odd", "openspec"}


def read(rel: str) -> str:
    return (PROJECT_ROOT / rel).read_text(encoding="utf-8")


class IdentityContracts(unittest.TestCase):

    def test_no_source_assumes_the_authors_name_or_locale(self) -> None:
        offenders = []
        for path in PROJECT_ROOT.rglob("*"):
            if path.suffix not in (".qml", ".js"):
                continue
            if SKIP_DIRS & set(path.relative_to(PROJECT_ROOT).parts):
                continue
            text = path.read_text(encoding="utf-8")
            for needle in ("agustin", "es_AR"):
                if needle in text:
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)}: {needle}")

        self.assertEqual(offenders, [], "identidad del autor escrita en el código")

    def test_display_name_resolves_through_the_pattern_chain(self) -> None:
        dashboard = read("Modules/Dashboard/Dashboard.qml")
        self.assertTrue("SHELL_DISPLAY_NAME" in dashboard, "el entorno tiene que poder pisarlo")
        self.assertTrue('"displayName"' in dashboard, "la clave de shell.json tiene que existir")

    def test_locale_resolves_to_the_system_one_by_default(self) -> None:
        calendar = read("Modules/Bar/CalendarPopup.qml")
        self.assertTrue("SHELL_LOCALE" in calendar)
        self.assertTrue('"locale"' in calendar)
        self.assertTrue("Qt.locale()" in calendar,
                      "sin configurar nada, el locale del sistema")

    def test_theme_fonts_are_declarable(self) -> None:
        theme = read("Services/Theme.qml")
        self.assertTrue('"fontFamily"' in theme)
        self.assertTrue('"monoFamily"' in theme)

    def test_shell_json_declares_the_identity_keys(self) -> None:
        source = read("shell.json")
        for key in ("displayName", "locale", "fontFamily", "monoFamily"):
            self.assertTrue(f'"{key}"' in source, key)

    # ---- Vocabulario de animación (#20) ----

    def test_the_curve_is_named_like_the_compositor(self) -> None:
        anim = read("Services/Anim.qml")
        self.assertIn("readonly property var ease", anim)
        self.assertNotIn("readonly property var gentle", anim)
        self.assertIn("[0.25, 0.1, 0.25, 1, 1, 1]", anim,
                      "el renombre fue sólo de nombre: los puntos son los mismos")

    def test_the_rename_reached_every_consumer(self) -> None:
        workspaces = read("Modules/Bar/Workspaces.qml")
        self.assertIn("Anim.ease", workspaces)
        self.assertNotIn("Anim.gentle", workspaces)


if __name__ == "__main__":
    unittest.main()
