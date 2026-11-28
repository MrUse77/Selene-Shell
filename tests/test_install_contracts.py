"""Contratos del instalador: layout, preservación de config y guardas de daño.

Los instaladores se corren de verdad contra un HOME temporal y un `quickshell`
falso, así que estos tests no dependen de tener la shell instalada ni de tocar
la configuración real de quien los corre.

Las guardas de daño se cubren en los dos scripts: son las que evitan un
`rm -rf` sobre datos del usuario, y el desinstalador es el que borra.
"""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "install.sh"
UNINSTALL = ROOT / "uninstall.sh"


class InstallerContracts(unittest.TestCase):

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="selene-home-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.stub_version("0.3.2")
        self.env = {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "PATH": f"{self.bin}:{os.environ.get('PATH', '')}",
        }
        self.prefix = self.home / ".config" / "quickshell" / "selene"

    # ---- Stubs ----

    def stub_version(self, version: str) -> None:
        stub = self.bin / "quickshell"
        stub.write_text(f'#!/bin/sh\necho "Quickshell {version} (stub)"\n', encoding="utf-8")
        stub.chmod(0o755)

    def stub_frozen_clock(self, stamp: str = "20240101-000000") -> None:
        """Fija `date` para que varias instalaciones caigan en el mismo segundo."""
        stub = self.bin / "date"
        stub.write_text(f'#!/bin/sh\necho "{stamp}"\n', encoding="utf-8")
        stub.chmod(0o755)

    def stub_failing_copy(self) -> Path:
        """`cp` que falla a partir de la segunda copia, para cortar la instalación."""
        counter = self.home / "cp.count"
        stub = self.bin / "cp"
        stub.write_text(
            "#!/bin/sh\n"
            f'count_file="{counter}"\n'
            'n=$(($(cat "$count_file" 2>/dev/null || echo 0) + 1))\n'
            'echo "$n" > "$count_file"\n'
            '[ "$n" -ge 2 ] && { echo "cp: fallo simulado" >&2; exit 1; }\n'
            'exec /bin/cp "$@"\n',
            encoding="utf-8",
        )
        stub.chmod(0o755)
        return counter

    def run_script(self, script: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(script), *args],
            capture_output=True, text=True, env={**self.env, **(env or {})}, timeout=60,
        )

    # ---- Instalación ----

    def test_install_places_a_runnable_tree(self) -> None:
        result = self.run_script(INSTALL)
        self.assertEqual(result.returncode, 0, result.stderr)

        for expected in ("shell.qml", "shell.json", "Components", "Modules", "Services"):
            self.assertTrue((self.prefix / expected).exists(), f"falta {expected}")

        # Lo que no es runtime no se instala: tests, diseño y docs quedan afuera.
        for excluded in ("tests", "design", "openspec", "README.md", ".git"):
            self.assertFalse((self.prefix / excluded).exists(), f"no debería instalarse {excluded}")

    def test_reinstall_preserves_the_user_config(self) -> None:
        self.assertEqual(self.run_script(INSTALL).returncode, 0)

        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "mi-tema"}\n', encoding="utf-8")

        second = self.run_script(INSTALL)
        self.assertEqual(second.returncode, 0, second.stderr)

        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "mi-tema"}\n',
                         "una reinstalación no debe pisar la config del usuario")
        self.assertGreaterEqual(len(list(self.prefix.parent.glob("selene.bak.*"))), 1,
                                "el árbol previo debe quedar respaldado")

    def test_same_second_installs_get_distinct_backups(self) -> None:
        self.stub_frozen_clock()
        self.assertEqual(self.run_script(INSTALL).returncode, 0)
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "ultimo-valor"}\n', encoding="utf-8")

        for _ in range(2):
            result = self.run_script(INSTALL)
            self.assertEqual(result.returncode, 0, result.stderr)

        backups = sorted(self.prefix.parent.glob("selene.bak.*"))
        self.assertEqual(len(backups), 2, "cada instalación necesita su propio backup")
        for backup in backups:
            self.assertFalse((backup / "selene").exists(),
                             f"{backup.name} tiene un árbol anidado: el backup se pisó")
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "ultimo-valor"}\n')

    def test_failed_copy_leaves_the_live_install_untouched(self) -> None:
        self.assertEqual(self.run_script(INSTALL).returncode, 0)
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "intacto"}\n', encoding="utf-8")
        before = sorted(p.name for p in self.prefix.rglob("*"))

        self.stub_failing_copy()
        result = self.run_script(INSTALL)

        self.assertNotEqual(result.returncode, 0, "una copia fallida no puede reportar éxito")
        self.assertEqual(sorted(p.name for p in self.prefix.rglob("*")), before,
                         "la instalación en uso debe quedar intacta")
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "intacto"}\n')
        self.assertEqual(list(self.prefix.parent.glob("selene.new.*")), [],
                         "el staging no debe quedar tirado")

    def test_symlinked_config_stays_a_symlink(self) -> None:
        dotfiles = self.home / "dotfiles"
        dotfiles.mkdir()
        target = dotfiles / "selene-shell.json"
        target.write_text('{"themeCommand": "desde-dotfiles"}\n', encoding="utf-8")

        self.assertEqual(self.run_script(INSTALL).returncode, 0)
        config = self.prefix / "shell.json"
        config.unlink()
        config.symlink_to(target)

        self.assertEqual(self.run_script(INSTALL).returncode, 0)

        self.assertTrue(config.is_symlink(), "el instalador no debe materializar la config enlazada")
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "desde-dotfiles"}\n')

    # ---- Guardas de daño ----

    def test_unsafe_prefixes_are_refused_by_both_scripts(self) -> None:
        sentinel = self.home / "no-borrar.txt"
        sentinel.write_text("dato del usuario\n", encoding="utf-8")

        unsafe = (
            "relative/selene",
            "   ",
            ".",
            "..",
            str(self.home),        # el HOME entero
            f"{self.home}//",      # la misma ruta con barra final
            f"{self.home}/.",      # y con punto final
            "/",
        )

        for script in (INSTALL, UNINSTALL):
            for prefix in unsafe:
                with self.subTest(script=script.name, prefix=prefix):
                    result = self.run_script(script, env={"SELENE_PREFIX": prefix})
                    self.assertNotEqual(result.returncode, 0, f"{script.name} aceptó {prefix!r}")
                    self.assertTrue(sentinel.exists(), f"{script.name} borró datos del HOME con {prefix!r}")
                    self.assertTrue(self.home.exists(), f"{script.name} borró el HOME con {prefix!r}")

    def test_symlinked_home_is_not_treated_as_the_prefix(self) -> None:
        """Si el HOME es un symlink, comparar contra la forma cruda deja pasar
        SELENE_PREFIX=$HOME: el prefijo canónico y el HOME canónico coinciden."""
        real_home = self.home / "real-home"
        real_home.mkdir()
        (real_home / "tesis.txt").write_text("no tocar\n", encoding="utf-8")
        linked_home = self.home / "link-home"
        linked_home.symlink_to(real_home)

        for script in (INSTALL, UNINSTALL):
            with self.subTest(script=script.name):
                result = self.run_script(
                    script,
                    env={"HOME": str(linked_home), "SELENE_PREFIX": str(linked_home)},
                )
                self.assertNotEqual(result.returncode, 0, "el HOME enlazado no puede ser el prefijo")
                self.assertTrue((real_home / "tesis.txt").exists(), "se movió o borró el HOME")
                self.assertTrue(real_home.exists())

    def test_old_quickshell_is_rejected_before_touching_anything(self) -> None:
        self.stub_version("0.2.0")
        result = self.run_script(INSTALL)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("anterior al mínimo soportado", result.stderr)
        self.assertFalse(self.prefix.exists(), "no debe instalar nada si el runtime no alcanza")

    def test_uninstall_refuses_a_directory_it_did_not_install(self) -> None:
        foreign = self.home / "ajeno"
        foreign.mkdir()
        (foreign / "tesis.txt").write_text("no tocar\n", encoding="utf-8")

        result = self.run_script(UNINSTALL, env={"SELENE_PREFIX": str(foreign)})

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no parece una instalación de Selene", result.stderr)
        self.assertTrue((foreign / "tesis.txt").exists(), "no debe borrar un directorio ajeno")

    # ---- Desinstalación ----

    def test_uninstall_reports_without_deleting_on_dry_run(self) -> None:
        self.assertEqual(self.run_script(INSTALL).returncode, 0)

        dry = self.run_script(UNINSTALL, "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertTrue(self.prefix.exists(), "--dry-run no debe borrar nada")

        real = self.run_script(UNINSTALL)
        self.assertEqual(real.returncode, 0, real.stderr)
        self.assertFalse(self.prefix.exists())

    def test_uninstall_keeps_the_backups(self) -> None:
        self.assertEqual(self.run_script(INSTALL).returncode, 0)
        self.assertEqual(self.run_script(INSTALL).returncode, 0)
        backups = list(self.prefix.parent.glob("selene.bak.*"))
        self.assertTrue(backups)

        self.assertEqual(self.run_script(UNINSTALL).returncode, 0)
        for backup in backups:
            self.assertTrue(backup.exists(), f"el desinstalador borró el backup {backup.name}")

    def test_uninstall_without_install_is_harmless(self) -> None:
        result = self.run_script(UNINSTALL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No hay nada instalado", result.stdout)


if __name__ == "__main__":
    unittest.main()
