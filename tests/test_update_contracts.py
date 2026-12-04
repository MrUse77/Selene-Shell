"""Contratos de update.sh en su Fase 1: sólo consulta y compara.

El artefacto se achicó (S16-S21): `update.sh` averigua la última versión
publicada y la compara con la instalada. No descarga el árbol, no extrae, no
ejecuta nada y no escribe el prefijo: instalar sigue siendo trabajo de
`install.sh`. El dueño sale del entorno o del marcador, nunca de `shell.json`;
la URL sale del entorno o del default. Estos tests afirman la política, los
exit codes y los mensajes, y ejecutan el script contra un servidor falso local
(TLS con certificado propio sobre `http.server`), sin red real.
"""

from pathlib import Path
import functools
import json
import os
import shutil
import subprocess
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent.parent
UPDATE = ROOT / "update.sh"
INSTALL = ROOT / "install.sh"
SHELL_JSON = ROOT / "shell.json"
README = ROOT / "README.md"
SPEC = ROOT / "odd" / "tasks" / "update-ownership.md"

REPO_PATH = "MrUse77/Selene-Shell"
API_PATH = f"/repos/{REPO_PATH}/releases/latest"

# Exit codes finales del contrato (S20).
EXIT_OK = 0
EXIT_BAD_CONFIG = 2
EXIT_DENIED_EDITION = 3
EXIT_UNDETERMINED = 4
EXIT_NEW_VERSION = 5


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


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


class TheArtifact(unittest.TestCase):
    """Contratos estructurales: qué es el script y qué no se le permite hacer."""

    def test_s1_the_artifact_exists_next_to_its_siblings(self) -> None:
        self.assertTrue(UPDATE.exists(), "falta update.sh en la raíz del repo")
        self.assertTrue(os.access(UPDATE, os.X_OK), "update.sh debe ser ejecutable")

        shebang = UPDATE.read_text(encoding="utf-8").splitlines()[0]
        self.assertRegex(shebang, r"^#!(\S*/sh|\S*/env sh)\s*$",
                         "update.sh corre con sh, como el resto de los scripts de árbol")

    def test_s1_the_artifact_parses_with_both_shells(self) -> None:
        for shell in ("sh", "bash"):
            result = subprocess.run([shell, "-n", str(UPDATE)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0,
                             f"update.sh no compila con {shell}: {result.stderr}")

    def test_s16_the_script_only_checks_and_compares(self) -> None:
        """Un solo trabajo: consultar y comparar. Ni tarball, ni extracción, ni
        ejecución, ni escritura del prefijo; y el artefacto mide lo que mide."""
        source = UPDATE.read_text(encoding="utf-8")

        for forbidden in (r"\bmktemp\b", r"\btar\b", "--apply", "--dry-run",
                          r"\brm -rf\b", r"\bwget\b", r"\bgit clone\b", r"\bpkexec\b",
                          r"\brealpath\b", r" -o ", "shell.json"):
            self.assertNotRegex(source, forbidden,
                                f"update.sh no debería contener {forbidden!r}")

        # Tampoco se puede tomar la respuesta y pasarla a un shell.
        self.assertNotRegex(source, r"\|\s*(ba)?sh\b")
        # Cota puesta por el propio autor (no por el spec): que el artefacto no
        # vuelva a crecer sin querer. Las guardas fail-closed de F1-F3 la
        # subieron de 200 a 240; el chequeo del código HTTP y la guarda de
        # symlinks del marcador la subieron de 240 a este tope.
        self.assertLessEqual(len(source.splitlines()), 260,
                             "update.sh no tiene que volver a engordar")

    def test_s17_the_policy_does_not_live_in_shell_json(self) -> None:
        """El dueño sale del entorno o del marcador, y la URL del entorno o del
        default: dejar las claves en el JSON sería mentir sobre de dónde sale
        la política."""
        config = json.loads(read("shell.json"))
        self.assertNotIn("updateOwner", config)
        self.assertNotIn("updateUrl", config)

    def test_s6_does_not_read_the_config_of_another_product(self) -> None:
        """Un producto leyendo la config de otro es el acoplamiento que este
        contrato evita."""
        self.assertNotIn("config/moonarch", UPDATE.read_text(encoding="utf-8").lower())

    def test_s8_the_readme_documents_the_contract(self) -> None:
        readme = read("README.md")
        for needle in ("update.sh", "--check", "SHELL_UPDATE_OWNER", "SHELL_UPDATE_URL",
                       ".selene-install", "VERSION", "edition", "no se integra",
                       "reescribí la línea", "sin comentarios"):
            self.assertIn(needle, readme, f"el README no documenta {needle!r}")
        for removed in ("updateOwner", "updateUrl"):
            self.assertNotIn(removed, readme, f"el README todavía documenta {removed!r}")
        # --apply no se chequea acá: el flag del selector de temas
        # (moonarch/theme-selector --list|--apply) es legítimo y no es del update.

    def test_the_spec_records_the_fase_1(self) -> None:
        spec = read("odd/tasks/update-ownership.md")
        for needle in ("L8", "S16", "S17", "S18", "S19", "S20", "S21", "supersede"):
            self.assertIn(needle, spec)


class _ReleaseHandler(SimpleHTTPRequestHandler):
    """http.server que anota cada GET, para afirmar que no hubo red de más."""

    hits: list[str] = []

    def do_GET(self) -> None:
        _ReleaseHandler.hits.append(self.path)
        super().do_GET()

    def log_message(self, *args: object) -> None:
        pass


class _RedirectingHandler(_ReleaseHandler):
    """Servidor que responde el API con un 302 real hacia otro path y con
    cuerpo JSON: como curl -f no falla en 3xx, un cuerpo así se usaría como
    respuesta válida si el código no se verificara. Si el cliente lo sigue,
    el hit queda registrado y la prueba lo ve."""

    def do_GET(self) -> None:
        _ReleaseHandler.hits.append(self.path)
        if "/releases/latest" in self.path:
            port = self.server.server_address[1]  # type: ignore[attr-defined]
            body = b'{"tag_name": "v9.9.9"}\n'
            self.send_response(302)
            self.send_header("Location", f"https://127.0.0.1:{port}/elsewhere/evil.json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        SimpleHTTPRequestHandler.do_GET(self)


@unittest.skipIf(shutil.which("openssl") is None, "hace falta openssl para el TLS del servidor falso")
class ReleaseHarness(unittest.TestCase):
    """El script corre de verdad contra un servidor falso local."""

    def setUp(self) -> None:
        self.sandbox = Path(tempfile.mkdtemp(prefix="selene-update-"))
        self.addCleanup(shutil.rmtree, self.sandbox, True)
        self.home = self.sandbox / "home"
        self.prefix = self.home / ".config" / "quickshell" / "selene"
        self.prefix.mkdir(parents=True)
        self.bin = self.sandbox / "bin"
        self.bin.mkdir()
        # F5: el install.sh real exige quickshell en PATH; el stub es el mismo
        # que usa tests/test_install_contracts.py.
        stub = self.bin / "quickshell"
        stub.write_text('#!/bin/sh\necho "Quickshell 0.3.2 (stub)"\n', encoding="utf-8")
        stub.chmod(0o755)
        self.docroot = self.sandbox / "docroot"
        self.docroot.mkdir()
        self.server = None
        self.addCleanup(self.stop_server)
        _ReleaseHandler.hits = []

        # El entorno del sandbox no hereda las claves de la política, proxies
        # ni bundles de CA: con un CURL_CA_BUNDLE corporativo la suite se
        # pondría roja por razones ajenas a los tests (hallazgo d).
        env = {k: v for k, v in os.environ.items()
               if k not in ("SELENE_PREFIX", "SHELL_UPDATE_OWNER", "SHELL_UPDATE_URL",
                            "CURL_CA_BUNDLE")
               and not k.lower().endswith("_proxy")}
        env.update({
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "PATH": f"{self.bin}:{os.environ.get('PATH', '')}",
            "SELENE_PREFIX": str(self.prefix),
        })
        self.env = env

    def corrupt_marker_forms(self) -> list[tuple[str, object, str]]:
        """Las formas corruptas del marcador, con la frase de diagnóstico común
        a las dos puertas. Un marcador corrupto es un error de configuración,
        no una declaración de dueño."""
        sandbox = self.sandbox

        def dir_marker(p: Path) -> None:
            p.mkdir()

        def fifo_marker(p: Path) -> None:
            os.mkfifo(p)

        def devnull_marker(p: Path) -> None:
            p.symlink_to("/dev/null")

        def valid_target_marker(p: Path) -> None:
            # el objetivo es un archivo de marcador perfectamente válido
            target = sandbox / "dueno-valido"
            target.parent.mkdir(exist_ok=True)
            target.write_text("name=selene\nversion=0.1.0\nowner=self\n",
                              encoding="utf-8")
            p.symlink_to(target)

        def broken_symlink_marker(p: Path) -> None:
            p.symlink_to(sandbox / "no-existe")

        def dup(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nowner=self\nowner=edition\n",
                         encoding="utf-8")

        def dup_reversed(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nowner=edition\nowner=self\n",
                         encoding="utf-8")

        def crlf(p: Path) -> None:
            p.write_bytes(b"name=selene\r\nversion=0.1.0\r\nowner=self\r\n")

        def trailing_space(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nowner=self \n", encoding="utf-8")

        def xowner(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nxowner=self\n", encoding="utf-8")

        def equals_in_value(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nowner=self=x\n", encoding="utf-8")

        def comment(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\n# owner=edition to lock\n",
                         encoding="utf-8")

        def bom(p: Path) -> None:
            p.write_bytes(b"\xef\xbb\xbfname=selene\nversion=0.1.0\nowner=self\n")

        def no_name(p: Path) -> None:
            p.write_text("version=0.1.0\nowner=self\n", encoding="utf-8")

        return [
            ("directorio", dir_marker, "archivo regular"),
            ("fifo", fifo_marker, "archivo regular"),
            ("devnull", devnull_marker, "archivo regular"),
            ("symlink a archivo válido", valid_target_marker, "archivo regular"),
            ("symlink roto", broken_symlink_marker, "archivo regular"),
            ("duplicada (self, edition)", dup, "más de una vez"),
            ("duplicada (edition, self)", dup_reversed, "más de una vez"),
            ("crlf", crlf, "name=selene"),
            ("owner=self con espacio final", trailing_space, "mal formada"),
            ("xowner=", xowner, "mal formada"),
            ("owner=self=x", equals_in_value, "mal formada"),
            ("comentario con owner", comment, "mal formada"),
            ("bom", bom, "name=selene"),
            ("sin name=selene", no_name, "name=selene"),
        ]

    # ---- Servidor falso (TLS con certificado propio, sin red real) ----

    def start_server(self, redirect_api: bool = False) -> None:
        cert = self.sandbox / "cert.pem"
        key = self.sandbox / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-keyout", str(key), "-out", str(cert), "-days", "2",
             "-subj", "/CN=127.0.0.1",
             "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost"],
            check=True, capture_output=True, timeout=60,
        )
        handler_class = _RedirectingHandler if redirect_api else _ReleaseHandler
        handler = functools.partial(handler_class, directory=str(self.docroot))
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.server = httpd
        self.cert = cert
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

    def stop_server(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server = None

    @property
    def port(self) -> int:
        assert self.server is not None
        return self.server.server_address[1]  # type: ignore[attr-defined]

    @property
    def api_url(self) -> str:
        return f"https://127.0.0.1:{self.port}{API_PATH}"

    def set_release_tag(self, tag: str | None) -> None:
        """Publica el JSON del release con ese tag (None lo deja sin tag_name)."""
        endpoint = self.docroot / f"repos/{REPO_PATH}/releases/latest"
        endpoint.parent.mkdir(parents=True, exist_ok=True)
        if tag is None:
            payload = {"html_url": f"https://github.com/{REPO_PATH}/releases/"}
        else:
            payload = {"tag_name": tag}
        endpoint.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    def seed_prefix(self, version: str, owner: str | None = None) -> None:
        """Instalación simulada: VERSION del árbol + marcador del instalador,
        con la línea owner= opcional que declara el dueño."""
        (self.prefix / "VERSION").write_text(f"{version}\n", encoding="utf-8")
        marker = self.prefix / ".selene-install"
        lines = [f"name=selene\nversion={version}\ninstalled_at=x\n"]
        if owner is not None:
            lines.append(f"owner={owner}\n")
        marker.write_text("".join(lines), encoding="utf-8")

    def snapshot(self, directory: Path) -> dict[str, str]:
        return {
            str(p.relative_to(directory)): p.read_bytes().hex() if p.is_file() else "<dir>"
            for p in sorted(directory.rglob("*"))
        }

    def run_update(self, *args: str, **extra_env: str) -> subprocess.CompletedProcess:
        env = {**self.env, **extra_env}
        if self.server is not None:
            # curl valida el certificado propio contra este bundle; el script
            # no cambia nada para los tests.
            env.setdefault("CURL_CA_BUNDLE", str(self.cert))
        return subprocess.run(
            ["sh", str(UPDATE), *args],
            capture_output=True, text=True, env=env, timeout=60,
        )

    def assertHits(self, expected: list[str], msg: str = "") -> None:
        self.assertEqual(_ReleaseHandler.hits, expected,
                         msg or "el script pidió del servidor algo distinto de lo esperado")

    # ---- El portón de política va primero (S3/S22/S23) ----

    def test_s23_without_a_marker_the_tree_is_treated_as_edition(self) -> None:
        """Un prefijo del que no se sabe nada no se actualiza: fail-closed, la
        salida es reinstalar con install.sh (S23)."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        (self.prefix / ".selene-install").unlink()
        before = self.snapshot(self.prefix)

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertIn("edición", result.stdout)
        self.assertIn("install.sh", result.stdout, "la salida declarada es reinstalar")
        self.assertHits([], "sin marcador no hay red")
        self.assertEqual(self.snapshot(self.prefix), before, "denegar no toca el prefijo")

        # Un prefijo vacío por completo tampoco se sabe de quién es.
        empty = self.sandbox / "vacio"
        empty.mkdir()
        result = self.run_update(SHELL_UPDATE_URL=self.api_url,
                                 SELENE_PREFIX=str(empty))
        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertHits([])

    def test_s24_an_old_marker_without_owner_is_self(self) -> None:
        """Un marcador viejo, sin clave owner, lo escribió nuestro instalador:
        es self (S24)."""
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")   # marcador sin línea owner

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout)
        self.assertHits([API_PATH])

    def test_s23_a_hanging_symlink_marker_is_unreadable(self) -> None:
        """Un symlink colgante no es "sin marcador": existe como entrada y no
        se puede leer; el portón falla cerrado (exit 2, sin red)."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        marker = self.prefix / ".selene-install"
        marker.unlink()
        marker.symlink_to(self.sandbox / "no-existe")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
        self.assertHits([], "un marcador ilegible no habilita la consulta")

    def test_s21_the_environment_owner_beats_an_absent_marker(self) -> None:
        """El entorno gana sobre la cadena del marcador: con SHELL_UPDATE_OWNER
       =self un árbol sin marcador consulta igual, y con edition niega."""
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        (self.prefix / ".selene-install").unlink()

        result = self.run_update(SHELL_UPDATE_OWNER="self", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertHits([API_PATH])

        _ReleaseHandler.hits.clear()
        result = self.run_update(SHELL_UPDATE_OWNER="edition", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertHits([])

    def test_s24_a_tree_installed_by_install_sh_stays_updatable(self) -> None:
        """El caso que ata S24: un árbol instalado por nuestro install.sh queda
        actualizable — update.sh contra el servidor falso da 0 o 5, nunca 3."""
        # El sandbox crea el prefijo vacío: un prefijo sin marcador no es
        # adoptable, así que el install corre sobre un directorio nuevo.
        shutil.rmtree(self.prefix)
        result = subprocess.run(
            ["bash", str(INSTALL)],
            capture_output=True, text=True, env=self.env, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        marker = self.prefix / ".selene-install"
        self.assertEqual(read_marker_owner(marker), "self",
                         "nuestro instalador declara quién manda en el árbol que instala")

        self.start_server()
        self.set_release_tag("v0.1.0")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertIn(result.returncode, (EXIT_OK, EXIT_NEW_VERSION), result.stderr)
        self.assertNotEqual(result.returncode, EXIT_DENIED_EDITION,
                            "un árbol que instalamos nosotros no puede quedar tratado como ajeno")
        self.assertHits([API_PATH])

    def test_s3_edition_denies_before_any_network(self) -> None:
        """La URL declarada apunta al servidor real del harness: si el script
        consultara algo antes de negar, acá se ve."""
        self.start_server()
        self.set_release_tag("v9.9.9")
        self.seed_prefix("0.1.0", owner="edition")
        before = self.snapshot(self.prefix)

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertIn("edición", result.stdout,
                      "el mensaje tiene que decir a quién pertenece el árbol")
        self.assertIn("MoonArch", result.stdout,
                      "el mensaje tiene que decir cómo se actualiza")
        self.assertNotIn("--force", result.stdout + result.stderr,
                         "una denegación no ofrece salidas que no existen")
        self.assertHits([], "la negativa es previa y barata: sin red")
        self.assertEqual(self.snapshot(self.prefix), before,
                         "denegar no puede tocar el árbol")

    # ---- El dueño sale del marcador y del entorno, nunca de JSON (S17/S21) ----

    def test_s21_owner_from_the_marker_gates_the_update(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout)
        self.assertHits([API_PATH])

    def test_s21_an_invalid_owner_in_the_marker_fails_closed(self) -> None:
        """Un typo en el marcador no puede habilitar actualizaciones en
        silencio: exit 2, sin red, prefijo intacto."""
        self.start_server()
        self.set_release_tag("v0.2.0")

        for value in ("banana", "Edition", "self;reboot"):
            with self.subTest(value=value):
                self.seed_prefix("0.1.0", owner=value)
                before = self.snapshot(self.prefix)
                _ReleaseHandler.hits.clear()
                result = self.run_update(SHELL_UPDATE_URL=self.api_url)
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                self.assertIn("self", result.stderr)
                self.assertHits([], "un dueño inválido no sale a la red")
                self.assertEqual(self.snapshot(self.prefix), before,
                                 "el portón no toca el prefijo")

    def test_s21_the_environment_owner_wins_over_the_marker(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")

        # El marcador dice edition; SHELL_UPDATE_OWNER=self lo pisa.
        self.seed_prefix("0.1.0", owner="edition")
        result = self.run_update(SHELL_UPDATE_OWNER="self", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertHits([API_PATH], "el entorno gana sobre el marcador")

        # Y al revés: el marcador dice self; SHELL_UPDATE_OWNER=edition niega.
        _ReleaseHandler.hits.clear()
        self.seed_prefix("0.1.0", owner="self")
        result = self.run_update(SHELL_UPDATE_OWNER="edition", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertHits([], "con dueño edition no hay red")

    def test_s21_an_invalid_owner_in_the_environment_fails_closed(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update(SHELL_UPDATE_OWNER="auto", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
        self.assertIn("self", result.stderr)
        self.assertHits([], "un dueño inválido no sale a la red")

    def test_s17_an_unreadable_marker_fails_closed(self) -> None:
        """Marcador presente pero ilegible: sin declaración de dueño confiable
        no se consulta nada."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")
        (self.prefix / ".selene-install").chmod(0o000)

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
        self.assertIn("dueño", result.stderr)
        self.assertHits([], "sin declaración de dueño confiable no hay red")

    # ---- Defaults (S9) ----

    def test_s9_nothing_configured_defaults_to_check_and_self(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")

        no_args = self.run_update(SHELL_UPDATE_URL=self.api_url)
        explicit = self.run_update("--check", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(no_args.returncode, EXIT_OK, no_args.stderr)
        self.assertEqual(explicit.returncode, EXIT_OK, explicit.stderr)
        self.assertIn("al día", no_args.stdout)
        self.assertIn("0.1.0", no_args.stdout)
        self.assertEqual(_ReleaseHandler.hits, [API_PATH, API_PATH],
                         "sin argumentos y con --check corren la misma política")

    # ---- --check: los cuatro desenlaces (S16) ----

    def test_s16_check_reports_a_new_version(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_NEW_VERSION, result.stderr)
        self.assertIn("v0.2.0", result.stdout)
        self.assertIn("0.1.0", result.stdout)
        self.assertIn("install.sh", result.stdout, "el que escribe sigue siendo install.sh")
        self.assertHits([API_PATH])

    def test_s16_installed_ahead_is_a_declared_divergence(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.2.1")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("divergencia", result.stdout)
        self.assertIn("0.2.1", result.stdout)

    def test_s14_a_final_release_replaces_its_own_rc(self) -> None:
        """Instalada X.Y.Z-rc con publicado X.Y.Z estable: hay versión nueva, no
        \"al día\"."""
        self.start_server()
        self.set_release_tag("v0.3.0")
        self.seed_prefix("0.3.0-rc1")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_NEW_VERSION, result.stderr)
        self.assertIn("v0.3.0", result.stdout)

    def test_s16_a_prerelease_is_never_offered(self) -> None:
        self.start_server()
        self.set_release_tag("v0.3.0-rc1")
        self.seed_prefix("0.1.0")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("prerelease", result.stdout)
        self.assertNotIn("install.sh", result.stdout,
                         "una prerelease no se ofrece, tampoco como sugerencia")

    # ---- No se pudo determinar (S20, exit 4) ----

    def test_s16_a_curl_failure_cannot_become_an_update(self) -> None:
        self.start_server()
        self.seed_prefix("0.1.0")

        result = self.run_update(SHELL_UPDATE_URL=f"https://127.0.0.1:1{API_PATH}")

        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)
        self.assertIn("no se pudo", result.stderr)
        self.assertHits([])

    def test_s16_an_invalid_response_is_4(self) -> None:
        self.start_server()
        self.seed_prefix("0.1.0")

        for payload_tag in (None, "9.9", "sin-version"):
            with self.subTest(tag=payload_tag):
                _ReleaseHandler.hits.clear()
                self.set_release_tag(payload_tag)
                result = self.run_update(SHELL_UPDATE_URL=self.api_url)
                self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)
                self.assertIn("tag_name", result.stderr,
                              "el diagnóstico tiene que nombrar el campo o su forma")

    def test_s16_the_installed_version_comes_from_version_then_marker(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")

        # El marcador alcanza cuando falta VERSION.
        marker = self.prefix / ".selene-install"
        marker.write_text("name=selene\nversion=0.1.0\n", encoding="utf-8")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout)

        # Un marcador sin versión útil tampoco determina nada.
        marker.write_text("name=selene\nversion=desconocida\n", encoding="utf-8")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)

        # Sin marcador no se sabe quién manda: el portón falla cerrado (S23)
        # antes de preguntarse por la versión.
        marker.unlink()
        _ReleaseHandler.hits.clear()
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertIn("edición", result.stdout)
        self.assertHits([], "sin marcador no hay red ni preguntas de versión")

    def test_s16_the_marker_is_ignored_when_version_exists(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        marker = self.prefix / ".selene-install"
        marker.write_text("name=selene\nversion=9.9.9\n", encoding="utf-8")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout, "el VERSION del árbol manda sobre el marcador")

    # ---- El marcador falla cerrado en las dos preguntas (F1/F2/F3) ----

    def test_f1_a_duplicated_owner_key_fails_closed(self) -> None:
        """Clave owner duplicada —con el mismo valor o distinto— es una
        declaración corrupta: no autoriza a nadie y no sale a la red."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        marker = self.prefix / ".selene-install"

        for lines in (["owner=self", "owner=edition"], ["owner=edition", "owner=self"],
                      ["owner=self", "owner=self"]):
            with self.subTest(lines=lines):
                marker.write_text("name=selene\nversion=0.1.0\n"
                                  + "".join(l + "\n" for l in lines), encoding="utf-8")
                before = self.snapshot(self.prefix)
                _ReleaseHandler.hits.clear()
                result = self.run_update(SHELL_UPDATE_URL=self.api_url)
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                self.assertIn("más de una vez", result.stderr)
                self.assertIn("reescribí", result.stderr)
                self.assertHits([], "una declaración corrupta no sale a la red")
                self.assertEqual(self.snapshot(self.prefix), before,
                                 "el portón no toca el prefijo")

    def test_fase2_corrupt_markers_are_refused_by_both_doors(self) -> None:
        """Para cada forma corrupta, las dos puertas se niegan sobre el MISMO
        prefijo — update con exit 2 y sin red, install con y sin --force — y
        el prefijo queda intacto. Un marcador corrupto es un error de
        configuración, no una declaración de dueño."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        forms = self.corrupt_marker_forms()
        for form, build, phrase in forms:
            with self.subTest(form=form):
                prefix = self.sandbox / f"prefijo-{form.replace(' ', '-')}"
                prefix.mkdir()
                (prefix / "VERSION").write_text("0.1.0\n", encoding="utf-8")
                sentinel = prefix / "centinela.txt"
                sentinel.write_text("no tocar\n", encoding="utf-8")
                build(prefix / ".selene-install")
                _ReleaseHandler.hits.clear()
                env = {**self.env, "SELENE_PREFIX": str(prefix)}

                result = self.run_update(SHELL_UPDATE_URL=self.api_url, SELENE_PREFIX=str(prefix))
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                self.assertIn(phrase, result.stderr)
                self.assertHits([], f"{form}: un marcador corrupto no sale a la red")

                plain = subprocess.run(["bash", str(INSTALL)], capture_output=True,
                                       text=True, env=env, timeout=60)
                self.assertNotEqual(plain.returncode, 0, f"{form}: install no adopta")
                self.assertIn(phrase, plain.stderr)

                forced = subprocess.run(["bash", str(INSTALL), "--force"], capture_output=True,
                                        text=True, env=env, timeout=60)
                self.assertNotEqual(forced.returncode, 0,
                                    f"{form}: corrupto no se adopta ni forzado")
                self.assertIn(phrase, forced.stderr)
                self.assertTrue(sentinel.exists(), f"{form}: el prefijo queda intacto")
                self.assertEqual(list(prefix.parent.glob("prefijo-*.bak.*")), [],
                                 f"{form}: sin respaldo: nada se reemplazó")

    def test_f3_an_owner_line_that_does_not_parse_fails_closed(self) -> None:
        """Una línea que contenga owner y un "=" pero no parsee como
        owner=<valor exacto> es error, no silencio: vacía, con espacios,
        con otra caja o con la clave disfrazada."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        marker = self.prefix / ".selene-install"

        for line in ("owner=", "owner =edition", "OWNER=edition", "xowner=self",
                     "owner=self "):
            with self.subTest(line=line):
                marker.write_text(f"name=selene\nversion=0.1.0\n{line}\n",
                                  encoding="utf-8")
                _ReleaseHandler.hits.clear()
                result = self.run_update(SHELL_UPDATE_URL=self.api_url)
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                self.assertHits([], "una línea de dueño que no parsea no sale a la red")

    # ---- La corrupción se detecta siempre, con entorno o sin él (R3-001) ----

    def test_r3_corruption_is_detected_even_with_the_environment_set(self) -> None:
        """R3-001: si el marcador existe se valida primero, aunque
        SHELL_UPDATE_OWNER esté seteada; un marcador corrupto es exit 2 con
        cero hits, y el entorno no lo salva ni diciendo self ni edition."""
        self.start_server()
        self.set_release_tag("v0.2.0")

        def dir_marker(p: Path) -> None:
            p.mkdir()

        def fifo_marker(p: Path) -> None:
            os.mkfifo(p)

        def dup(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nowner=self\nowner=edition\n",
                         encoding="utf-8")

        def bare_owner(p: Path) -> None:
            p.write_text("name=selene\nversion=0.1.0\nowner\n", encoding="utf-8")

        def no_name(p: Path) -> None:
            p.write_text("version=0.1.0\nowner=self\n", encoding="utf-8")

        forms = self.corrupt_marker_forms()
        for form, build, phrase in forms:
            for env_owner in ("self", "edition"):
                with self.subTest(form=form, env=env_owner):
                    prefix = self.sandbox / f"r3-{form.replace(' ', '-')}-{env_owner}"
                    prefix.mkdir()
                    (prefix / "VERSION").write_text("0.1.0\n", encoding="utf-8")
                    build(prefix / ".selene-install")
                    _ReleaseHandler.hits.clear()
                    result = self.run_update(SHELL_UPDATE_OWNER=env_owner,
                                             SHELL_UPDATE_URL=self.api_url,
                                             SELENE_PREFIX=str(prefix))
                    self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                    self.assertIn(phrase, result.stderr)
                    self.assertHits([], f"{form}/{env_owner}: corrupto no sale a la red")

    # ---- El enum es parte de la declaración, antes de cualquier override (R5) ----

    def test_r5_an_invalid_owner_value_is_corrupt_even_with_the_environment_set(self) -> None:
        """R5: owner=banana no es exactamente self ni edition → corrupto, y el
        enum se valida en marker_validate ANTES de resolver el override del
        entorno: con SHELL_UPDATE_OWNER seteado tampoco sale a la red."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        phrase = 'sólo "self" o "edition"'

        for env_owner in ("self", "edition"):
            with self.subTest(env=env_owner):
                prefix = self.sandbox / f"r5-banana-{env_owner}"
                prefix.mkdir()
                (prefix / "VERSION").write_text("0.1.0\n", encoding="utf-8")
                (prefix / ".selene-install").write_text(
                    "name=selene\nversion=0.1.0\nowner=banana\n", encoding="utf-8")
                _ReleaseHandler.hits.clear()
                result = self.run_update(SHELL_UPDATE_OWNER=env_owner,
                                         SHELL_UPDATE_URL=self.api_url,
                                         SELENE_PREFIX=str(prefix))
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                self.assertIn(phrase, result.stderr)
                self.assertHits([], f"banana + env={env_owner} no sale a la red")

        with self.subTest(env="sin entorno"):
            prefix = self.sandbox / "r5-banana-sin-entorno"
            prefix.mkdir()
            (prefix / "VERSION").write_text("0.1.0\n", encoding="utf-8")
            (prefix / ".selene-install").write_text(
                "name=selene\nversion=0.1.0\nowner=banana\n", encoding="utf-8")
            _ReleaseHandler.hits.clear()
            result = self.run_update(SHELL_UPDATE_URL=self.api_url, SELENE_PREFIX=str(prefix))
            self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
            self.assertIn(phrase, result.stderr)
            self.assertHits([])

    # ---- Una línea owner sin "=" también es corrupta (R4-001) ----

    def test_r4_a_bare_owner_line_is_corrupt_in_both_doors(self) -> None:
        """R4-001: una línea que contenga owner pero no parsee como
        owner=<valor no vacío> es corrupta, tenga = o no. El diagnóstico es el
        mismo en las dos puertas, y install se niega también con --force."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        prefix = self.sandbox / "r4-owner-suelto"
        prefix.mkdir()
        (prefix / "VERSION").write_text("0.1.0\n", encoding="utf-8")
        (prefix / ".selene-install").write_text("name=selene\nversion=0.1.0\nowner\n",
                                                encoding="utf-8")
        sentinel = prefix / "centinela.txt"
        sentinel.write_text("no tocar\n", encoding="utf-8")
        env = {**self.env, "SELENE_PREFIX": str(prefix)}

        _ReleaseHandler.hits.clear()
        result = self.run_update(SHELL_UPDATE_URL=self.api_url, SELENE_PREFIX=str(prefix))
        self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
        self.assertIn("mal formada", result.stderr)
        self.assertHits([], "un marcador corrupto no sale a la red")

        plain = subprocess.run(["bash", str(INSTALL)], capture_output=True, text=True,
                               env=env, timeout=60)
        self.assertNotEqual(plain.returncode, 0, "install no adopta un marcador corrupto")
        self.assertIn("mal formada", plain.stderr)

        forced = subprocess.run(["bash", str(INSTALL), "--force"], capture_output=True,
                                text=True, env=env, timeout=60)
        self.assertNotEqual(forced.returncode, 0, "corrupto no se adopta ni forzado")
        self.assertIn("mal formada", forced.stderr)
        self.assertTrue(sentinel.exists(), "el prefijo queda intacto")

    # ---- La propiedad "no escribe el prefijo", también en el éxito (F8) ----

    def test_f8_a_successful_check_leaves_the_prefix_byte_identical(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        before = self.snapshot(self.prefix)

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_NEW_VERSION, result.stderr)
        self.assertEqual(self.snapshot(self.prefix), before,
                         "un check exitoso tampoco escribe el prefijo")

    # ---- Comparación acotada (S19) ----

    def test_s19_a_giant_component_cannot_break_the_comparison(self) -> None:
        """Un 99999999999999999999 no puede hacer fallar la aritmética de [
        en silencio y reportar \"al día\": los componentes se acotan antes de
        comparar, y un componente gigante es \"no se pudo determinar\"."""
        self.start_server()
        self.seed_prefix("0.1.0")

        self.set_release_tag("v99999999999999999999.0.0")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)

        self.set_release_tag("v0.2.0")
        (self.prefix / "VERSION").write_text("99999999999999999999.0.0\n", encoding="utf-8")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)
        self.assertHits([API_PATH], "el tag gigante llega a consultarse; la comparación se acota")

    # ---- Sin redirects, sin userinfo, URL declarable (S18) ----

    def test_s18_a_redirect_from_the_api_is_not_followed(self) -> None:
        """El API responde 302 hacia otro path; si curl lo siguiera, leería un
        release mentiroso de /elsewhere y ofrecería una actualización."""
        self.start_server(redirect_api=True)
        self.seed_prefix("0.1.0")
        evil = self.docroot / "elsewhere" / "evil.json"
        evil.parent.mkdir(parents=True)
        evil.write_text('{"tag_name": "v9.9.9"}\n', encoding="utf-8")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)
        self.assertNotEqual(result.returncode, EXIT_NEW_VERSION,
                            "un release de /elsewhere no puede ofrecer una actualización")
        self.assertHits([API_PATH], "el 302 no se sigue: nunca se pide /elsewhere/evil.json")

    def test_s18_an_untrusted_url_is_rejected_before_any_connection(self) -> None:
        """Sólo https, sin userinfo y sólo el endpoint de este repo: el espejo
        puede cambiar el host, no el repo."""
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")

        cases = [
            (f"http://127.0.0.1:{self.port}{API_PATH}", "esquema http"),
            (f"file://{self.docroot}{API_PATH}", "esquema file"),
            (f"https://github.com@127.0.0.1:{self.port}{API_PATH}", "userinfo"),
            (f"https://127.0.0.1:{self.port}/repos/Evil/Other/releases/latest", "repo ajeno"),
        ]
        for url, why in cases:
            with self.subTest(why=why):
                _ReleaseHandler.hits.clear()
                result = self.run_update(SHELL_UPDATE_URL=url)
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
                self.assertHits([], "una URL que no pasa la verificación no se consulta")

    # ---- Uso ----

    def test_usage_errors_are_2(self) -> None:
        self.start_server()
        self.seed_prefix("0.1.0")
        for args in (("--force",), ("--apply",), ("--dry-run",)):
            with self.subTest(args=args):
                result = self.run_update(*args)
                self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)

    def test_the_help_documents_the_contract(self) -> None:
        self.start_server()
        result = self.run_update("--help")
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        for needle in ("--check", "SHELL_UPDATE_OWNER", "SHELL_UPDATE_URL",
                       ".selene-install", "install.sh", "edition", "Sin marcador"):
            self.assertIn(needle, result.stdout, f"la ayuda tiene que documentar {needle}")
        self.assertNotIn("updateOwner", result.stdout,
                         "la ayuda no documenta claves que ya no existen")

    def test_an_unsafe_prefix_is_refused(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")

        result = self.run_update(SELENE_PREFIX="ruta/relativa")

        self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
        self.assertIn("SELENE_PREFIX", result.stderr)
        self.assertHits([], "un prefijo inválido no sale a la red")


if __name__ == "__main__":
    unittest.main()
