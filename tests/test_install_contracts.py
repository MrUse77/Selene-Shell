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
import time
import unittest


def read_marker_owner(path: Path) -> str | None:
    """Parseo real del marcador, alineado con los parsers de los scripts:
    parte sólo por \\n (un \\r final queda en el valor y hace la línea
    inválida, igual que en los scripts), exige la línea exactamente
    `owner=<valor>` y rechaza duplicados y llaves disfrazadas (`xowner=self`).
    Devuelve el valor de `owner=` o None."""
    lines = path.read_text(encoding="utf-8").split("\n")
    hits = [ln.split("=", 1)[1] for ln in lines if ln.lower().startswith("owner=")]
    assert len(hits) <= 1, f"marcador con owner duplicado: {hits}"
    if not hits:
        return None
    value = hits[0]
    assert value in ("self", "edition"), f"valor de owner no declarable: {value!r}"
    return value

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "install.sh"
UNINSTALL = ROOT / "uninstall.sh"
MARKER = ".selene-install"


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

    def stall_copy(self, delay: float = 1.0) -> None:
        """`cp` lento para que dos instalaciones se solapen de verdad."""
        stub = self.bin / "cp"
        stub.write_text(f'#!/bin/sh\nsleep {delay}\nexec /bin/cp "$@"\n', encoding="utf-8")
        stub.chmod(0o755)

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

    def test_a_dotdot_component_is_normalized_like_before(self) -> None:
        """Rechazar todo `..` era un cambio de comportamiento no pedido: un prefijo
        como `/opt/foo/../bar` funcionaba antes y tiene que seguir funcionando. El
        escape `$HOME/..` sigue cayendo en `/` y se rechaza."""
        prefix_sh = ROOT / "scripts" / "prefix.sh"

        normalized = subprocess.run(
            ["bash", "-c", f'source "{prefix_sh}"; validate_prefix "{self.home}/sub/../casa" "$HOME"'],
            capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": os.environ.get("PATH", "")},
        )
        self.assertEqual(normalized.returncode, 0, normalized.stderr)
        self.assertEqual(normalized.stdout.strip(), str(self.home / "casa"),
                         "un `..` intermedio tiene que resolverse, no rechazarse")

        escape = subprocess.run(
            ["bash", "-c", f'source "{prefix_sh}"; validate_prefix "$HOME/.." "$HOME"'],
            capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": os.environ.get("PATH", "")},
        )
        self.assertNotEqual(escape.returncode, 0,
                            "$HOME/.. resuelve a / y la guarda de raíz tiene que rechazarlo")

    def test_prefix_normalization_never_doubles_the_root_slash(self) -> None:
        """Un prefijo de un solo componente se normalizaba a `//data`, y `//data`
        no matchea el chequeo que rechaza un ancestro del HOME: `SELENE_PREFIX=/home`
        pasaba la guarda y el desinstalador borraba /home."""
        script = f'source "{ROOT / "scripts" / "prefix.sh"}"; validate_prefix /data "$HOME"'
        result = subprocess.run(
            ["bash", "-c", script], capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": os.environ.get("PATH", "")},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "/data",
                         "el prefijo normalizado no puede duplicar la barra de la raíz")

    def test_a_prefix_that_contains_the_home_is_refused(self) -> None:
        """La guarda de ancestro tiene que valer también con `--force`: es la que
        evita que el desinstalador borre el HOME entero."""
        nested_home = self.home / "casa"
        nested_home.mkdir()
        (nested_home / "tesis.txt").write_text("no tocar\n", encoding="utf-8")

        for script in (INSTALL, UNINSTALL):
            with self.subTest(script=script.name):
                result = self.run_script(
                    script, "--force",
                    env={"HOME": str(nested_home), "SELENE_PREFIX": str(self.home)},
                )
                self.assertNotEqual(result.returncode, 0,
                                    "un ancestro del HOME no puede ser el prefijo")
                self.assertTrue((nested_home / "tesis.txt").exists(), "se tocó el HOME")
                self.assertTrue(self.home.exists())

    def test_uninstall_removes_the_symlink_and_not_its_target(self) -> None:
        """El prefijo se opera por nombre: si es un symlink, borrar el enlace no
        puede llevarse el árbol del otro lado."""
        self.assertEqual(self.run_script(INSTALL).returncode, 0)
        real = self.prefix.parent / "arbol-real"
        self.prefix.rename(real)
        link = self.home / "enlace"
        link.symlink_to(real)

        result = self.run_script(UNINSTALL, env={"SELENE_PREFIX": str(link)})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(link.is_symlink(), "el enlace tiene que desaparecer")
        self.assertTrue((real / "shell.qml").is_file(),
                        "el destino del enlace no se puede borrar desde el enlace")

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

    # ---- Marcador de instalación (#40) ----

    def test_install_writes_the_install_marker(self) -> None:
        result = self.run_script(INSTALL)
        self.assertEqual(result.returncode, 0, result.stderr)

        marker = self.prefix / MARKER
        self.assertTrue(marker.is_file(), "la instalación debe dejar su marcador")
        content = marker.read_text(encoding="utf-8")
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn("name=selene", content)
        self.assertIn(f"version={version}", content)
        # Fase 2 (S24): un árbol que instalamos nosotros es nuestro; el
        # instalador declara quién manda en el marcador que ya genera.
        self.assertEqual(read_marker_owner(marker), "self",
                         "la instalación desde cero declara owner=self")

    # ---- Fase 2: dos claves, dos preguntas (S22-S24) ----

    def write_marker(self, owner: str | None = None) -> None:
        """Un marcador como el que dejaría (o no) una instalación."""
        self.prefix.mkdir(parents=True, exist_ok=True)
        lines = ["name=selene\n", "version=0.1.0\n", "installed_at=x\n"]
        if owner is not None:
            lines.append(f"owner={owner}\n")
        (self.prefix / MARKER).write_text("".join(lines), encoding="utf-8")

    def test_fase2_an_edition_marker_is_not_adoptable(self) -> None:
        """`owner=edition` declara que manda la edición: el instalador se niega
        exactamente como ante la ausencia del marcador (con `--force` respalda
        y reemplaza). Un valor que no sea self o edition ya no tiene ese
        escape: es corrupto (test_r5)."""
        self.write_marker("edition")
        (self.prefix / "notas.txt").write_text("no tocar\n", encoding="utf-8")

        result = self.run_script(INSTALL)

        self.assertNotEqual(result.returncode, 0, "owner=edition no se adopta sin más")
        self.assertIn("--force", result.stderr,
                      "el rechazo debe nombrar su salida ejecutable")
        self.assertIn("owner=", result.stderr)
        self.assertTrue((self.prefix / "notas.txt").exists(),
                        "no debe mover un árbol que no adopta")
        self.assertEqual(list(self.prefix.parent.glob("selene.bak.*")), [],
                         "no debe respaldar un árbol que no adopta")

    def test_fase2_force_adopts_an_edition_marker(self) -> None:
        """Con --force el respaldo previo se respeta y el árbol se reemplaza;
        el marcador nuevo queda declarando owner=self."""
        self.write_marker("edition")
        (self.prefix / "notas.txt").write_text("respaldar\n", encoding="utf-8")

        result = self.run_script(INSTALL, "--force")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreaterEqual(len(list(self.prefix.parent.glob("selene.bak.*"))), 1,
                                "el árbol previo tiene que quedar respaldado")
        self.assertEqual(read_marker_owner(self.prefix / MARKER), "self")

    def test_fase2_a_self_marker_is_adoptable(self) -> None:
        self.write_marker("self")
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "mío"}\n', encoding="utf-8")

        result = self.run_script(INSTALL)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "mío"}\n')

    def test_fase2_an_old_marker_without_owner_is_adoptable(self) -> None:
        """Un marcador viejo, sin clave owner, lo escribió nuestro instalador:
        se adopta, y la reinstalación lo deja declarando owner=self."""
        self.write_marker(None)
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "viejo"}\n', encoding="utf-8")

        result = self.run_script(INSTALL)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "viejo"}\n')
        self.assertEqual(read_marker_owner(self.prefix / MARKER), "self",
                         "la reinstalación declara quién manda")

    # ---- Una declaración corrupta no autoriza a nadie (F1/F3) ----

    def test_f1_a_duplicated_owner_marker_is_not_adoptable(self) -> None:
        """Clave owner duplicada —con el mismo valor o distinto, en cualquier
        orden— es una declaración corrupta: se niega, y ni siquiera con
        --force, porque una declaración rota no se puede interpretar."""
        for lines in (["owner=self", "owner=edition"], ["owner=edition", "owner=self"],
                      ["owner=self", "owner=self"]):
            with self.subTest(lines=lines):
                self.write_marker(None)
                marker = self.prefix / MARKER
                marker.write_text("name=selene\nversion=0.1.0\n"
                                  + "".join(l + "\n" for l in lines), encoding="utf-8")
                (self.prefix / "notas.txt").write_text("no tocar\n", encoding="utf-8")

                result = self.run_script(INSTALL)
                self.assertNotEqual(result.returncode, 0, f"{lines} no se adopta")
                self.assertIn("más de una vez", result.stderr)
                self.assertIn("reescribí", result.stderr)
                self.assertTrue((self.prefix / "notas.txt").exists(),
                                "un marcador corrupto no se toca")

                forced = self.run_script(INSTALL, "--force")
                self.assertNotEqual(forced.returncode, 0,
                                    "un marcador corrupto no se adopta ni forzado")
                self.assertTrue((self.prefix / "notas.txt").exists(),
                                "el árbol queda intacto")

    def test_f3_a_malformed_owner_line_is_not_adoptable(self) -> None:
        """Una línea que contenga owner y un "=" sin parsear como
        owner=<valor> es un marcador roto, no un árbol sin dueño."""
        for line in ("owner=", "owner =edition", "OWNER=edition"):
            with self.subTest(line=line):
                self.write_marker(None)
                (self.prefix / MARKER).write_text(
                    f"name=selene\nversion=0.1.0\n{line}\n", encoding="utf-8")
                (self.prefix / "notas.txt").write_text("no tocar\n", encoding="utf-8")

                result = self.run_script(INSTALL)
                self.assertNotEqual(result.returncode, 0, f"{line!r} no se adopta")
                self.assertTrue((self.prefix / "notas.txt").exists(),
                                "un marcador corrupto no se toca")

    def test_r4_a_bare_owner_line_is_not_adoptable(self) -> None:
        """R4-001: una línea `owner` sin `=` es corrupta, no un marcador viejo
        sin dueño: se niega también con --force."""
        self.write_marker(None)
        marker = self.prefix / MARKER
        marker.write_text("name=selene\nversion=0.1.0\nowner\n", encoding="utf-8")
        (self.prefix / "notas.txt").write_text("no tocar\n", encoding="utf-8")

        for extra in ([], ["--force"]):
            with self.subTest(extra=extra):
                result = self.run_script(INSTALL, *extra)
                self.assertNotEqual(result.returncode, 0,
                                    "una línea owner suelta es corrupta")
                self.assertIn("mal formada", result.stderr)
                self.assertTrue((self.prefix / "notas.txt").exists(),
                                "el árbol queda intacto")

    # ---- El writer nunca escribe a través del symlink del marcador (R-moon-1) ----

    def test_marker_symlink_target_stays_byte_identical(self) -> None:
        """Pregunta de MoonArch: cuando el writer reescribe un marcador que era
        un symlink, ¿sigue el link o reemplaza la entrada? Por construcción el
        marcador se escribe en $staging/$MARKER (archivo nuevo en directorio
        nuevo) y el staging se mueve entero; nada escribe con > sobre la ruta
        final. La prueba: prefijo con el marcador como symlink a un archivo de
        afuera, install (que lo trata como corrupto y se niega, con o sin
        --force), y el archivo apuntado queda byte-idéntico."""
        original = "name=selene\nversion=0.1.0\nowner=self\n"
        for label, extra in (("sin --force", []), ("con --force", ["--force"])):
            with self.subTest(run=label):
                outside = self.home / f"marcador-afuera-{label.replace(' ', '-')}"
                outside.write_text(original, encoding="utf-8")
                prefix = self.home / f"p-symlink-{label.replace(' ', '-')}"
                prefix.mkdir(parents=True)
                (prefix / "shell.qml").write_text("// árbol\n", encoding="utf-8")
                (prefix / MARKER).symlink_to(outside)

                result = self.run_script(INSTALL, *extra,
                                         env={"SELENE_PREFIX": str(prefix)})
                self.assertNotEqual(result.returncode, 0,
                                    "un marcador symlink es corrupto: no se adopta")
                self.assertIn("archivo regular", result.stderr)
                self.assertEqual(outside.read_text(encoding="utf-8"), original,
                                 "el archivo apuntado tiene que quedar byte-idéntico")

    # ---- Marcador ilegible: fail-closed en install también (R-moon-2) ----

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0,
                     "como root, chmod 000 no oculta nada; un directorio del camino "
                     "sin permiso tampoco valdría para root")
    def test_an_unreadable_marker_is_refused_by_install(self) -> None:
        """Si el marcador no se puede leer, no hay declaración de dueño: se
        niega sin red y sin adopción, también con --force."""
        self.assertEqual(self.run_script(INSTALL).returncode, 0, "la instalación base pasa")
        marker = self.prefix / MARKER
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "mío"}\n', encoding="utf-8")
        marker.chmod(0o000)

        for extra in ([], ["--force"]):
            with self.subTest(extra=extra):
                result = self.run_script(INSTALL, *extra)
                self.assertNotEqual(result.returncode, 0,
                                    "un marcador ilegible no autoriza a nadie")
                self.assertIn("no se puede leer", result.stderr)
                self.assertEqual(config.read_text(encoding="utf-8"),
                                 '{"themeCommand": "mío"}\n',
                                 "la config queda intacta")
                self.assertEqual(list(self.prefix.parent.glob("selene.bak.*")), [],
                                 "sin respaldo: nada se reemplazó")

    def test_r5_an_invalid_owner_value_is_not_adoptable_even_with_force(self) -> None:
        """R5: owner=banana no es exactamente self ni edition → corrupto, con el
        mismo diagnóstico en las dos puertas y sin escape --force."""
        for extra in ([], ["--force"]):
            with self.subTest(extra=extra):
                self.write_marker("banana")
                (self.prefix / "notas.txt").write_text("no tocar\n", encoding="utf-8")

                result = self.run_script(INSTALL, *extra)
                self.assertNotEqual(result.returncode, 0,
                                    "banana no se adopta, con o sin --force")
                self.assertIn('sólo "self" o "edition"', result.stderr)
                self.assertTrue((self.prefix / "notas.txt").exists(),
                                "el árbol queda intacto")

    def test_uninstall_refuses_a_foreign_directory_that_looks_like_ours(self) -> None:
        foreign = self.home / "ajeno"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// no es nuestro\n", encoding="utf-8")
        (foreign / "tesis.txt").write_text("no tocar\n", encoding="utf-8")

        result = self.run_script(UNINSTALL, env={"SELENE_PREFIX": str(foreign)})

        self.assertNotEqual(result.returncode, 0, "un shell.qml suelto no acredita la instalación")
        self.assertIn("--force", result.stderr, "el rechazo debe nombrar su salida ejecutable")
        self.assertTrue((foreign / "shell.qml").exists(), "no debe borrar un directorio ajeno")
        self.assertTrue((foreign / "tesis.txt").exists())

    def test_uninstall_force_removes_a_prefix_without_marker(self) -> None:
        foreign = self.home / "ajeno"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// no es nuestro\n", encoding="utf-8")

        result = self.run_script(UNINSTALL, "--force", env={"SELENE_PREFIX": str(foreign)})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(foreign.exists(), "--force es la salida y tiene que funcionar")

    # ---- Lock de exclusión mutua (R3-002) ----

    def test_install_does_not_truncate_a_preexisting_lock_file(self) -> None:
        self.prefix.parent.mkdir(parents=True)
        lock = self.prefix.parent / "selene.lock"
        lock.write_text("dato-del-usuario\n", encoding="utf-8")

        result = self.run_script(INSTALL)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(lock.read_text(encoding="utf-8"), "dato-del-usuario\n",
                         "abrir el lock no puede truncar un archivo que ya existía")

    def test_install_refuses_a_lock_that_is_a_symlink(self) -> None:
        target = self.home / "tesis.txt"
        target.write_text("no tocar\n", encoding="utf-8")
        self.prefix.parent.mkdir(parents=True)
        lock = self.prefix.parent / "selene.lock"
        lock.symlink_to(target)

        result = self.run_script(INSTALL)

        self.assertNotEqual(result.returncode, 0,
                            "un symlink en el lock es una escritura fuera del prefijo")
        self.assertIn("SELENE_PREFIX", result.stderr,
                      "el rechazo debe nombrar su salida ejecutable")
        self.assertEqual(target.read_text(encoding="utf-8"), "no tocar\n",
                         "el lock no puede truncar el destino del symlink")
        self.assertTrue(lock.is_symlink(), "no debe reemplazar el symlink")

    def test_install_refuses_to_replace_a_prefix_without_marker(self) -> None:
        foreign = self.home / "ocupado"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// ajeno\n", encoding="utf-8")
        (foreign / "notas.txt").write_text("no tocar\n", encoding="utf-8")

        result = self.run_script(INSTALL, env={"SELENE_PREFIX": str(foreign)})

        self.assertNotEqual(result.returncode, 0, "no puede apropiarse de un prefijo ajeno")
        self.assertIn("--force", result.stderr, "el rechazo debe nombrar su salida ejecutable")
        self.assertTrue((foreign / "notas.txt").exists(), "no debe mover un prefijo ajeno")
        self.assertEqual(list(foreign.parent.glob("ocupado.bak.*")), [],
                         "no debe respaldar un árbol ajeno")

    def test_is_selene_tree_honours_the_callers_marker(self) -> None:
        tree = self.home / "tree"
        tree.mkdir()
        (tree / "otro-marcador").write_text("name=selene\n", encoding="utf-8")
        probe = (
            'source "$1/scripts/prefix.sh"\n'
            'if is_selene_tree "$2"; then echo default-si; else echo default-no; fi\n'
            'MARKER=otro-marcador\n'
            'if is_selene_tree "$2"; then echo custom-si; else echo custom-no; fi\n'
        )
        result = subprocess.run(
            ["bash", "-c", probe, "probe", str(ROOT), str(tree)],
            capture_output=True, text=True, timeout=30,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["default-no", "custom-si"],
                         "is_selene_tree tiene que usar el MARKER del que llama, no uno fijo")

    def test_install_refuses_a_dangling_symlink_at_the_prefix(self) -> None:
        self.prefix.parent.mkdir(parents=True)
        self.prefix.symlink_to(self.home / "no-existe")

        result = self.run_script(INSTALL)

        self.assertNotEqual(result.returncode, 0,
                            "un symlink roto en el prefijo está ocupado igual que un directorio")
        self.assertIn("--force", result.stderr, "el rechazo debe nombrar su salida ejecutable")
        self.assertTrue(self.prefix.is_symlink(), "no debe mover un prefijo que no puede apropiarse")

    def test_install_force_replaces_a_dangling_symlink_at_the_prefix(self) -> None:
        self.prefix.parent.mkdir(parents=True)
        self.prefix.symlink_to(self.home / "no-existe")

        result = self.run_script(INSTALL, "--force")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.prefix / MARKER).is_file(),
                        "el prefijo tiene que quedar como árbol de Selene")
        self.assertTrue(self.prefix.is_dir() and not self.prefix.is_symlink())
        backups = list(self.prefix.parent.glob("selene.bak.*"))
        self.assertEqual(len(backups), 1, "el symlink previo no puede desaparecer sin respaldo")
        self.assertTrue(backups[0].is_symlink(), "el respaldo del symlink es el symlink")

    def test_install_force_replaces_a_prefix_without_marker(self) -> None:
        foreign = self.home / "ocupado"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// ajeno\n", encoding="utf-8")
        (foreign / "notas.txt").write_text("no tocar\n", encoding="utf-8")

        result = self.run_script(INSTALL, "--force", env={"SELENE_PREFIX": str(foreign)})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((foreign / MARKER).is_file())
        self.assertTrue((foreign / "Modules").is_dir())
        backups = list(foreign.parent.glob("ocupado.bak.*"))
        self.assertEqual(len(backups), 1, "el árbol anterior no puede perderse")
        self.assertEqual((backups[0] / "notas.txt").read_text(encoding="utf-8"), "no tocar\n",
                         "un backup vacío no sirve: tiene que conservar el contenido ajeno")
        self.assertEqual((backups[0] / "shell.qml").read_text(encoding="utf-8"), "// ajeno\n")

    def test_install_refuses_a_prefix_that_is_a_regular_file(self) -> None:
        occupied = self.home / "ocupado"
        occupied.write_text("archivo suelto\n", encoding="utf-8")

        result = self.run_script(INSTALL, env={"SELENE_PREFIX": str(occupied)})

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--force", result.stderr, "el rechazo debe nombrar su salida ejecutable")
        self.assertTrue(occupied.is_file(), "no debe tocar un archivo ajeno")

    def test_install_force_replaces_a_prefix_that_is_a_regular_file(self) -> None:
        occupied = self.home / "ocupado"
        occupied.write_text("archivo suelto\n", encoding="utf-8")

        result = self.run_script(INSTALL, "--force", env={"SELENE_PREFIX": str(occupied)})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((occupied / MARKER).is_file(), "el prefijo tiene que quedar como árbol")
        backups = list(occupied.parent.glob("ocupado.bak.*"))
        self.assertEqual(len(backups), 1, "un archivo previo no puede desaparecer sin respaldo")
        self.assertTrue(backups[0].is_file(),
                        "el respaldo de un archivo suelto tiene que ser un archivo")
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "archivo suelto\n",
                         "el respaldo tiene que conservar el contenido original")

    def test_a_symlinked_home_is_rejected_as_the_prefix_even_with_force(self) -> None:
        """Con el HOME enlazado, el prefijo literal y el HOME canónico no coincidían,
        así que `--force` movía o borraba el enlace del HOME en vez de rechazarlo."""
        real_home = self.home / "real-home"
        real_home.mkdir()
        (real_home / "tesis.txt").write_text("no tocar\n", encoding="utf-8")
        linked_home = self.home / "link-home"
        linked_home.symlink_to(real_home)

        for script in (INSTALL, UNINSTALL):
            with self.subTest(script=script.name):
                result = self.run_script(
                    script, "--force",
                    env={"HOME": str(linked_home), "SELENE_PREFIX": str(linked_home)},
                )
                self.assertNotEqual(result.returncode, 0,
                                    "el HOME enlazado no puede ser el prefijo, ni con --force")
                self.assertTrue(linked_home.is_symlink(), "no se puede tocar el enlace del HOME")
                self.assertTrue((real_home / "tesis.txt").exists())

    def test_the_suggested_install_command_acts_on_the_same_prefix(self) -> None:
        """Un `--force` sin reinyectar SELENE_PREFIX apunta al prefijo por defecto:
        seguir el rechazo operaría sobre otra instalación."""
        foreign = self.home / "ocupado"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// ajeno\n", encoding="utf-8")

        result = self.run_script(INSTALL, env={"SELENE_PREFIX": str(foreign)})
        self.assertNotEqual(result.returncode, 0)

        suggested = [line.strip() for line in result.stderr.splitlines() if "--force" in line]
        self.assertEqual(len(suggested), 1, f"hace falta un único comando sugerido: {result.stderr}")
        self.assertIn(f'SELENE_PREFIX="{foreign}"', suggested[0],
                      "el comando sugerido tiene que apuntar a este prefijo, no al default")

        ran = subprocess.run(["bash", "-c", suggested[0]], capture_output=True, text=True,
                             env=self.env, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertTrue((foreign / MARKER).is_file(),
                        "el comando sugerido tiene que resolver este mismo prefijo")

    def test_the_suggested_uninstall_command_acts_on_the_same_prefix(self) -> None:
        foreign = self.home / "ajeno"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// ajeno\n", encoding="utf-8")

        result = self.run_script(UNINSTALL, env={"SELENE_PREFIX": str(foreign)})
        self.assertNotEqual(result.returncode, 0)

        suggested = [line.strip() for line in result.stderr.splitlines() if "--force" in line]
        self.assertEqual(len(suggested), 1, f"hace falta un único comando sugerido: {result.stderr}")
        self.assertIn(f'SELENE_PREFIX="{foreign}"', suggested[0],
                      "el comando sugerido tiene que apuntar a este prefijo, no al default")

        ran = subprocess.run(["bash", "-c", suggested[0]], capture_output=True, text=True,
                             env=self.env, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertFalse(foreign.exists(), "el comando sugerido tiene que borrar ese árbol")

    def test_uninstall_dry_run_refuses_an_unmarked_prefix(self) -> None:
        """Un plan de borrado sobre un árbol ajeno con salida 0 es aprobar algo que
        la corrida real rechaza."""
        foreign = self.home / "ajeno"
        foreign.mkdir()
        (foreign / "shell.qml").write_text("// ajeno\n", encoding="utf-8")

        result = self.run_script(UNINSTALL, "--dry-run", env={"SELENE_PREFIX": str(foreign)})

        self.assertNotEqual(result.returncode, 0, "--dry-run no puede avalar un árbol ajeno")
        self.assertNotIn("Se eliminaría", result.stdout)
        self.assertTrue((foreign / "shell.qml").exists())

    # ---- Recuperación del backup de config (#41) ----

    def make_backup(self, suffix: str, config: str | None, age: float,
                    broken_link: bool = False) -> Path:
        """Backup sintético con nombre y antigüedad controlados por separado."""
        backup = self.prefix.parent / f"selene.bak.20240101-000000.{suffix}"
        backup.mkdir(parents=True, exist_ok=True)
        config_path = backup / "shell.json"
        if broken_link:
            config_path.symlink_to(self.home / "no-existe.json")
        elif config is not None:
            config_path.write_text(config, encoding="utf-8")
        stamp = time.time() - age
        os.utime(backup, (stamp, stamp))
        return backup

    def test_recovery_picks_the_newest_backup_by_mtime_not_by_name(self) -> None:
        # `.1234` es más nuevo pero ordena antes que `.99` en orden alfabético.
        self.make_backup("1234", '{"themeCommand": "nuevo"}\n', age=10)
        self.make_backup("99", '{"themeCommand": "viejo"}\n', age=600)
        self.assertFalse(self.prefix.exists())

        result = self.run_script(INSTALL)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.prefix / "shell.json").read_text(encoding="utf-8"),
                         '{"themeCommand": "nuevo"}\n',
                         "hay que recuperar el backup más reciente por creación")

    def test_recovery_skips_a_broken_symlink_in_an_older_backup(self) -> None:
        self.make_backup("1234", None, age=600, broken_link=True)
        self.make_backup("99", '{"themeCommand": "recuperable"}\n', age=10)
        self.assertFalse(self.prefix.exists())

        result = self.run_script(INSTALL)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.prefix / "shell.json").read_text(encoding="utf-8"),
                         '{"themeCommand": "recuperable"}\n',
                         "un symlink roto en un backup viejo no puede descartar los demás")

    # ---- Activación concurrente (#42) ----

    def test_install_fails_fast_when_another_install_holds_the_lock(self) -> None:
        self.prefix.parent.mkdir(parents=True)
        lock = self.prefix.parent / "selene.lock"
        holder = subprocess.Popen(["flock", str(lock), "sleep", "10"])
        self.addCleanup(holder.kill)
        try:
            time.sleep(0.5)
            result = self.run_script(INSTALL)
        finally:
            holder.kill()
            holder.wait(timeout=10)

        self.assertNotEqual(result.returncode, 0, "una instalación en curso debe abortar la otra")
        self.assertIn("en curso", result.stderr, "el error tiene que decir qué está pasando")
        self.assertEqual(list(self.prefix.parent.glob("selene.new.*")), [],
                         "no puede quedar staging")

    def test_two_concurrent_installs_do_not_nest_the_tree(self) -> None:
        self.stall_copy()
        runs = [
            subprocess.Popen(["bash", str(INSTALL)], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=self.env)
            for _ in range(2)
        ]
        for run in runs:
            run.communicate(timeout=120)

        codes = [run.returncode for run in runs]
        self.assertEqual(codes.count(0), 1, f"exactamente una instalación debe ganar: {codes}")
        self.assertEqual(list(self.prefix.parent.glob("selene.new.*")), [],
                         "quedó un staging huérfano")
        nested = [p.name for p in self.prefix.iterdir()
                  if p.name == "selene" or p.name.startswith("selene.new.")]
        self.assertEqual(nested, [], f"el staging se anidó dentro del prefijo: {nested}")


if __name__ == "__main__":
    unittest.main()
