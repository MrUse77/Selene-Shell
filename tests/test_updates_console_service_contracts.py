#!/usr/bin/env python3
"""Service contracts for the level-1 updates console (issue #37)."""

from pathlib import Path
import re
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONSOLE_QML = PROJECT_ROOT / "Services" / "UpdatesConsole.qml"
CONSOLE_LOGIC = PROJECT_ROOT / "Services" / "UpdatesConsoleLogic.js"
SERVICES_QMLDIR = PROJECT_ROOT / "Services" / "qmldir"


class UpdatesConsoleServiceContracts(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_console_is_a_registered_singleton_with_pure_logic(self) -> None:
        self.assertTrue(CONSOLE_QML.exists(), "Services/UpdatesConsole.qml must exist")
        self.assertTrue(CONSOLE_LOGIC.exists(), "Services/UpdatesConsoleLogic.js must exist")
        self.assertIn("pragma Singleton", self.read(CONSOLE_QML))
        self.assertIn("singleton UpdatesConsole UpdatesConsole.qml", self.read(SERVICES_QMLDIR))
        logic = self.read(CONSOLE_LOGIC)
        self.assertIn(".pragma library", logic)
        self.assertNotRegex(logic, re.compile(r"^\s*import\b", re.MULTILINE))

    def test_console_uses_a_tracked_process_and_streams_both_channels(self) -> None:
        source = self.read(CONSOLE_QML)
        self.assertIn("import Quickshell.Io", source)
        self.assertIn("Process {", source)
        self.assertIn("proc.exec(proc.argv)", source)
        self.assertEqual(source.count("SplitParser {"), 2)
        self.assertEqual(source.count("onRead:"), 2)
        self.assertNotIn("launchDetached", source)
        self.assertNotIn("Quickshell.execDetached", source)

    def test_console_handles_exit_start_failure_and_cancellation(self) -> None:
        source = self.read(CONSOLE_QML)
        self.assertIn("onExited:", source)
        self.assertIn("CommandLogic.startFailed", source)
        cancel = re.search(r"function\s+cancel\([\s\S]*?\n    \}", source)
        self.assertIsNotNone(cancel, "UpdatesConsole.cancel must exist")
        self.assertIn("proc.running = false", cancel.group(0))
        self.assertIn("proc.destroy()", cancel.group(0))

    def test_console_uses_the_configured_updates_command(self) -> None:
        source = self.read(CONSOLE_QML)
        self.assertIn("Commands.argv(Commands.updates, [])", source)


if __name__ == "__main__":
    unittest.main()
