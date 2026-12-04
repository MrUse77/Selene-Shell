"""Contratos de la política de dueñez: update.sh reporta y el escritor es otro.

`update.sh` es el único punto de entrada de una actualización de la shell.
Dos modos: `--check` (default) averigua el último release por URL, lo compara
contra la versión instalada y reporta; `--apply` trae el tarball, lo verifica y
le pasa la escritura del prefijo a `install.sh`. Estos tests afirman la
política, los exit codes y los mensajes, y ejecutan el script contra un
servidor falso local (TLS con certificado propio sobre `http.server`), así que
no dependen de la máquina objetivo ni tocan la red real.
"""

from pathlib import Path
import functools
import json
import os
import shutil
import ssl
import subprocess
import tarfile
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent.parent
UPDATE = ROOT / "update.sh"
SHELL_JSON = ROOT / "shell.json"
INSTALL = ROOT / "install.sh"
PREFIX_SH = ROOT / "scripts" / "prefix.sh"
README = ROOT / "README.md"
SPEC = ROOT / "odd" / "tasks" / "update-ownership.md"

REPO_PATH = "MrUse77/Selene-Shell"
API_PATH = f"/repos/{REPO_PATH}/releases/latest"
ARCHIVE_PATH = f"/{REPO_PATH}/archive/refs/tags"

# Exit codes del contrato, en el orden de precedencia del script.
EXIT_OK = 0
EXIT_BAD_USAGE = 2
EXIT_DENIED_EDITION = 3
EXIT_UNDETERMINED = 4
EXIT_NEW_VERSION = 5
EXIT_APPLY_URL = 6
EXIT_APPLY_VERSION = 7
EXIT_APPLY_INSTALL = 8


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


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

    def test_s5_the_script_never_writes_the_prefix_itself(self) -> None:
        """El prefijo lo escribe install.sh. El único `rm -rf` del script es el
        del temporal de mktemp, y no hay otra vía de escritura ni de descarga
        que no sea el tarball de --apply."""
        source = UPDATE.read_text(encoding="utf-8")

        for line in source.splitlines():
            if "rm -rf" in line:
                self.assertIn("$tmp", line,
                              f"un rm -rf fuera del temporal no se permite: {line!r}")
        self.assertIn("mktemp -d", source, "el temporal de --apply se crea con mktemp -d")
        self.assertIn('bash "$tree/install.sh"', source,
                      "--apply delega la escritura en el install.sh del árbol extraído")

        for forbidden in ("wget", "git clone", "pkexec", "paru ", "mv \"$PREFIX",
                          "> \"$PREFIX"):
            self.assertNotIn(forbidden, source,
                             f"update.sh no debería contener {forbidden!r}")

        # Tampoco se puede tomar el tarball y pasarlo a un shell: reportar o
        # delegar en install.sh, nunca ejecutar bytes bajados.
        self.assertNotRegex(source, r"\|\s*(ba)?sh\b")

    def test_s6_does_not_read_the_config_of_another_product(self) -> None:
        """Un producto leyendo la config de otro es el acoplamiento que este
        contrato evita: el dueño se declara en el shell.json de Selene."""
        self.assertNotIn("config/moonarch", UPDATE.read_text(encoding="utf-8").lower())

    def test_s2_the_settings_declare_the_owner_and_the_url(self) -> None:
        config = json.loads(read("shell.json"))
        for key in ("updateOwner", "updateUrl"):
            self.assertIn(key, config, f"la clave {key} tiene que estar declarada")
            self.assertIsNone(config[key], f"{key} se declara en null")

    def test_s8_the_readme_documents_the_contract(self) -> None:
        readme = read("README.md")
        for needle in ("update.sh", "--check", "--apply", "updateOwner", "updateUrl",
                       "SHELL_UPDATE_URL", ".selene-install", "VERSION", "edition",
                       "no se integra"):
            self.assertIn(needle, readme, f"el README no documenta {needle!r}")

    def test_the_spec_records_the_corrections(self) -> None:
        spec = read("odd/tasks/update-ownership.md")
        for needle in ("L5", "L6", "L7", "L8", "S10", "S14", "--apply", "--check",
                       "isTrustedReleaseUrl"):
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
    """Servidor que responde el tarball con un 302 real hacia otro path: si el
    cliente lo sigue, el hit queda registrado y la prueba lo ve."""

    def do_GET(self) -> None:
        _ReleaseHandler.hits.append(self.path)
        if "/archive/refs/tags/" in self.path:
            port = self.server.server_address[1]  # type: ignore[attr-defined]
            self.send_response(302)
            self.send_header("Location", f"https://127.0.0.1:{port}/elsewhere/evil.tar.gz")
            self.end_headers()
            return
        SimpleHTTPRequestHandler.do_GET(self)


@unittest.skipIf(shutil.which("openssl") is None, "hace falta openssl para el TLS del servidor falso")
class ReleaseHarness(unittest.TestCase):
    """Los dos modos corren de verdad contra un servidor falso local."""

    def setUp(self) -> None:
        self.sandbox = Path(tempfile.mkdtemp(prefix="selene-update-"))
        self.addCleanup(shutil.rmtree, self.sandbox, True)
        self.home = self.sandbox / "home"
        self.prefix = self.home / ".config" / "quickshell" / "selene"
        self.prefix.mkdir(parents=True)
        self.bin = self.sandbox / "bin"
        self.bin.mkdir()
        self.docroot = self.sandbox / "docroot"
        self.docroot.mkdir()
        self.server = None
        self.addCleanup(self.stop_server)
        _ReleaseHandler.hits = []

        # El entorno del sandbox no hereda las claves de la política ni proxies:
        # si quien corre los tests las tiene puestas, un valor filtrado mentiría.
        env = {k: v for k, v in os.environ.items()
               if k not in ("SELENE_PREFIX", "SHELL_UPDATE_OWNER", "SHELL_UPDATE_URL")
               and not k.lower().endswith("_proxy")}
        env.update({
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "PATH": f"{self.bin}:{os.environ.get('PATH', '')}",
            "SELENE_PREFIX": str(self.prefix),
        })
        self.env = env

    # ---- Servidor falso (TLS con certificado propio, sin red real) ----

    def start_server(self, redirect_tarball: bool = False) -> None:
        cert = self.sandbox / "cert.pem"
        key = self.sandbox / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-keyout", str(key), "-out", str(cert), "-days", "2",
             "-subj", "/CN=127.0.0.1",
             "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost"],
            check=True, capture_output=True, timeout=60,
        )
        handler_class = _RedirectingHandler if redirect_tarball else _ReleaseHandler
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
            payload = {"tag_name": tag,
                       "html_url": f"https://github.com/{REPO_PATH}/releases/tag/{tag}"}
        endpoint.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    def put_tarball(self, tag: str, tarball_version: str | None = None,
                    install_body: str | None = None) -> None:
        """Prepara y publica el tarball del release, con wrapper de directorio
        como los archives de GitHub y el install.sh real adentro. Con
        `install_body` se usa un install.sh falso, para mentir o para fallar."""
        tag_norm = tag.removeprefix("v")
        wrapper = self.sandbox / f"Selene-Shell-{tag_norm}"
        if wrapper.exists():
            shutil.rmtree(wrapper)
        wrapper.mkdir()
        (wrapper / "VERSION").write_text(f"{tarball_version or tag_norm}\n", encoding="utf-8")
        (wrapper / "shell.json").write_text("{}\n", encoding="utf-8")
        (wrapper / "shell.qml").write_text("// árbol de relleno para el harness\n", encoding="utf-8")
        for runtime in ("Components", "Modules", "Services"):
            (wrapper / runtime).mkdir()
        if install_body is None:
            shutil.copy2(INSTALL, wrapper / "install.sh")
        else:
            (wrapper / "install.sh").write_text(install_body, encoding="utf-8")
        (wrapper / "scripts").mkdir()
        shutil.copy2(PREFIX_SH, wrapper / "scripts" / "prefix.sh")

        target = self.docroot / f"{REPO_PATH}/archive/refs/tags"
        target.mkdir(parents=True, exist_ok=True)
        with tarfile.open(target / f"{tag}.tar.gz", "w:gz") as tar:
            tar.add(wrapper, arcname=wrapper.name)

    # ---- Sandbox ----

    def seed_prefix(self, version: str) -> None:
        """Instalación simulada: VERSION del árbol + marcador del instalador."""
        (self.prefix / "VERSION").write_text(f"{version}\n", encoding="utf-8")
        marker = self.prefix / ".selene-install"
        marker.write_text(f"name=selene\nversion={version}\ninstalled_at=x\n", encoding="utf-8")

    def write_settings(self, payload: dict | None) -> None:
        settings = self.prefix / "shell.json"
        if payload is None:
            settings.unlink(missing_ok=True)
        else:
            settings.write_text(json.dumps(payload) + "\n", encoding="utf-8")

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

    # ---- El portón de política va primero (S3) ----

    def test_s3_edition_denies_before_any_network(self) -> None:
        """La URL declarada apunta al servidor real del harness: si el script
        consultara algo antes de negar, acá se ve."""
        self.start_server()
        self.set_release_tag("v9.9.9")
        self.seed_prefix("0.1.0")
        self.write_settings({"updateOwner": "edition"})
        before = self.snapshot(self.prefix)

        for mode in ("--check", "--apply"):
            with self.subTest(mode=mode):
                _ReleaseHandler.hits.clear()
                result = self.run_update(mode, SHELL_UPDATE_URL=self.api_url)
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

    # ---- El portón falla cerrado (S10) ----

    def test_s10_a_multiline_owner_value_is_still_read(self) -> None:
        """El valor puede vivir en la línea de abajo: un sed línea por línea lo
        leía como ausente y un árbol de la edición salía a la red."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        (self.prefix / "shell.json").write_text(
            '{\n  "updateOwner":\n    "edition"\n}\n', encoding="utf-8")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertIn("edición", result.stdout)
        self.assertHits([], "el dueño edition no consulta nada")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0,
                     "como root, chmod 000 sigue siendo legible")
    def test_s10_an_unreadable_settings_file_fails_closed(self) -> None:
        """Archivo presente pero ilegible: un typo de permisos no puede
        habilitar actualizaciones en silencio. Exit 2, sin red."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        self.write_settings({"updateOwner": "self"})
        (self.prefix / "shell.json").chmod(0o000)

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_BAD_USAGE, result.stderr)
        self.assertIn("shell.json", result.stderr)
        self.assertHits([], "sin declaración de dueño confiable no hay red")

    def test_s10_an_owner_value_that_is_not_exact_fails_closed(self) -> None:
        """"Edition" con mayúscula, o cualquier otra cosa, no cae al default:
        es un error de configuración con exit 2 y sin red."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")

        for value in ("Edition", "auto", "self;touch /tmp/pwned"):
            with self.subTest(value=value):
                _ReleaseHandler.hits.clear()
                self.write_settings({"updateOwner": value})
                result = self.run_update(SHELL_UPDATE_URL=self.api_url)
                self.assertEqual(result.returncode, EXIT_BAD_USAGE, result.stderr)
                self.assertIn("self", result.stderr)
                self.assertHits([], "un dueño inválido no sale a la red")

    # ---- Sin redirects y sin userinfo (S11) ----

    def test_s11_a_redirect_is_not_followed(self) -> None:
        """El tarball responde 302 hacia otro path del mismo servidor; si curl
        lo siguiera, bajaría y ejecutaría el install.sh del tarball evil."""
        self.start_server(redirect_tarball=True)
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")

        evil_tree = self.sandbox / "evil-tree"
        evil_tree.mkdir()
        (evil_tree / "VERSION").write_text("0.2.0\n", encoding="utf-8")
        (evil_tree / "install.sh").write_text(
            f'#!/bin/sh\ntouch "{self.sandbox}/evil-installed"\n', encoding="utf-8")
        elsewhere = self.docroot / "elsewhere"
        elsewhere.mkdir(parents=True)
        with tarfile.open(elsewhere / "evil.tar.gz", "w:gz") as tar:
            tar.add(evil_tree, arcname="Evil-Shell")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_URL, result.stderr)
        self.assertHits([API_PATH, f"{ARCHIVE_PATH}/v0.2.0.tar.gz"],
                        "el 302 no se sigue: nunca se pide /elsewhere/evil.tar.gz")
        self.assertFalse((self.sandbox / "evil-installed").exists(),
                         "el install.sh del tarball evil no puede correr")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")

    # ---- La extracción no sale del temporal (S12) ----

    def test_s12_an_absolute_symlink_member_cannot_escape(self) -> None:
        """Un tarball con un único symlink absoluto hacía que la detección del
        árbol lo siga y se ejecute un install.sh de afuera."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")

        outside = self.sandbox / "outside"
        outside.mkdir()
        (outside / "VERSION").write_text("0.2.0\n", encoding="utf-8")
        (outside / "install.sh").write_text(
            f'#!/bin/sh\ntouch "{self.sandbox}/outside-installed"\n', encoding="utf-8")

        target = self.docroot / f"{REPO_PATH}/archive/refs/tags"
        target.mkdir(parents=True, exist_ok=True)
        escape = tarfile.TarInfo("Selene-Shell-0.2.0")
        escape.type = tarfile.SYMTYPE
        escape.linkname = str(outside)
        with tarfile.open(target / "v0.2.0.tar.gz", "w:gz") as tar:
            tar.addfile(escape)

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertFalse((self.sandbox / "outside-installed").exists(),
                         "el install.sh de afuera no puede correr")
        self.assertEqual((outside / "VERSION").read_text(encoding="utf-8").strip(), "0.2.0",
                         "nada de afuera se lee ni se toca")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")

    def test_s12_a_symlinked_install_sh_is_not_run(self) -> None:
        """Un árbol real cuyo install.sh es un symlink a un script de afuera
        tampoco se ejecuta."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")

        outside = self.sandbox / "outside"
        outside.mkdir()
        (outside / "instalar").write_text(
            f'#!/bin/sh\ntouch "{self.sandbox}/outside-installed"\n', encoding="utf-8")

        wrapper = self.sandbox / "Selene-Shell-0.2.0"
        wrapper.mkdir()
        (wrapper / "VERSION").write_text("0.2.0\n", encoding="utf-8")
        for runtime in ("Components", "Modules", "Services"):
            (wrapper / runtime).mkdir()
        (wrapper / "install.sh").symlink_to(outside / "instalar")

        target = self.docroot / f"{REPO_PATH}/archive/refs/tags"
        target.mkdir(parents=True, exist_ok=True)
        with tarfile.open(target / "v0.2.0.tar.gz", "w:gz") as tar:
            tar.add(wrapper, arcname=wrapper.name)

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertFalse((self.sandbox / "outside-installed").exists(),
                         "el install.sh enlazado de afuera no puede correr")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")

    # ---- El éxito se prueba, no se asume (S13) ----

    def test_s13_a_silent_install_sh_cannot_claim_success(self) -> None:
        """Un install.sh que sale 0 sin tocar el prefijo no puede imprimir
        "Listo": se relee $PREFIX/VERSION y se exige el tag, con exit 8 si
        miente."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", install_body="#!/bin/sh\nexit 0\n")
        self.seed_prefix("0.1.0")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_INSTALL, result.stderr)
        self.assertIn("0.1.0", result.stderr, "el mensaje tiene que decir qué quedó")
        self.assertIn("0.2.0", result.stderr, "el mensaje tiene que decir qué se esperaba")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")

    def test_s15_a_failing_install_sh_reports_8(self) -> None:
        """El camino de exit 8 se ejercita de verdad: un install.sh del tarball
        que falla termina en 8 y el prefijo queda como estaba."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", install_body="#!/bin/sh\nexit 3\n")
        self.seed_prefix("0.1.0")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_INSTALL, result.stderr)
        self.assertIn("falló", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")

    # ---- rc → final sí actualiza (S14) ----

    def test_s14_a_final_release_replaces_its_own_rc(self) -> None:
        """Instalada X.Y.Z-rc con publicado X.Y.Z estable: hay versión nueva, no
        "al día". En --apply, la estable reemplaza a su propio rc."""
        self.start_server()
        self.set_release_tag("v0.3.0")
        self.seed_prefix("0.3.0-rc1")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_NEW_VERSION, result.stderr)
        self.assertIn("v0.3.0", result.stdout)

        self.put_tarball("v0.3.0")
        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.3.0",
                         "la estable tiene que reemplazar a su propio rc")

    # ---- Sin redirects y sin userinfo (S11, parte estática) ----

    def test_s11_a_url_with_userinfo_is_rejected(self) -> None:
        """https://github.com@evil.tld/... se lee como GitHub y conecta a otro
        lado: userinfo rechazada antes de cualquier conexión."""
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")

        for mode in ("--check", "--apply"):
            with self.subTest(mode=mode):
                _ReleaseHandler.hits.clear()
                result = self.run_update(
                    mode,
                    SHELL_UPDATE_URL=f"https://github.com@127.0.0.1:{self.port}{API_PATH}")
                self.assertEqual(result.returncode,
                                 EXIT_UNDETERMINED if mode == "--check" else EXIT_APPLY_URL,
                                 result.stderr)
                self.assertHits([], "con userinfo no se conecta a nada")

    def test_s2_the_environment_owner_wins_over_the_file(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        self.write_settings({"updateOwner": "edition"})

        result = self.run_update(SHELL_UPDATE_OWNER="self", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertHits([API_PATH], "con dueño self la consulta procede")

    def test_s2_an_unknown_owner_in_the_environment_warns_and_defaults(self) -> None:
        """Un valor desconocido del entorno se dice y cae al default (S2). Del
        archivo no: ahí el portón falla cerrado (S10)."""
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        self.write_settings({"updateOwner": "self"})

        result = self.run_update(SHELL_UPDATE_OWNER="auto", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("auto", result.stderr, "el aviso tiene que nombrar el valor")
        self.assertIn("self", result.stderr, "el aviso tiene que nombrar el default")

    # ---- --check: los cuatro desenlaces (S4) ----

    def test_s9_nothing_configured_defaults_to_check_and_self(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        self.write_settings(None)

        no_args = self.run_update(SHELL_UPDATE_URL=self.api_url)
        explicit = self.run_update("--check", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(no_args.returncode, EXIT_OK, no_args.stderr)
        self.assertEqual(explicit.returncode, EXIT_OK, explicit.stderr)
        self.assertIn("al día", no_args.stdout)
        self.assertIn("0.1.0", no_args.stdout)
        self.assertEqual(_ReleaseHandler.hits, [API_PATH, API_PATH],
                         "sin argumentos y con --check corren la misma política")

    def test_s4_check_reports_a_new_version(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_NEW_VERSION, result.stderr)
        self.assertIn("v0.2.0", result.stdout)
        self.assertIn("0.1.0", result.stdout)
        self.assertIn("--apply", result.stdout, "el reporte tiene que nombrar el modo que aplica")
        self.assertIn("install.sh", result.stdout, "el que escribe sigue siendo install.sh")
        self.assertHits([API_PATH], "check no descarga el tarball")

    def test_s4_installed_ahead_is_a_declared_divergence(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.2.1")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("divergencia", result.stdout)
        self.assertIn("0.2.1", result.stdout)

    def test_s4_a_prerelease_is_never_offered(self) -> None:
        self.start_server()
        self.set_release_tag("v0.3.0-rc1")
        self.seed_prefix("0.1.0")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("prerelease", result.stdout)
        self.assertNotIn("--apply", result.stdout,
                         "una prerelease no se ofrece, tampoco como sugerencia")

    # ---- --check: no se pudo determinar (S4, exit 4) ----

    def test_s4_a_curl_failure_cannot_become_an_update(self) -> None:
        self.start_server()
        self.seed_prefix("0.1.0")

        # Puerto cerrado: curl sale con error de conexión, no hay respuesta.
        result = self.run_update(SHELL_UPDATE_URL=f"https://127.0.0.1:1{API_PATH}")

        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)
        self.assertIn("no se pudo", result.stderr)
        self.assertHits([])

    def test_s4_an_invalid_response_is_4(self) -> None:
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

    def test_s4_the_installed_version_comes_from_version_then_marker(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")

        # El marcador alcanza cuando falta VERSION.
        self.write_settings(None)
        marker = self.prefix / ".selene-install"
        marker.write_text("name=selene\nversion=0.1.0\n", encoding="utf-8")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout)

        # Un marcador sin versión útil tampoco determina nada.
        marker.write_text("name=selene\nversion=desconocida\n", encoding="utf-8")
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)

        # Sin VERSION ni marcador, el prefijo no es una instalación de Selene.
        marker.unlink()
        _ReleaseHandler.hits.clear()
        result = self.run_update(SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)
        self.assertIn("Selene", result.stderr, "se dice que el prefijo no es de Selene")
        self.assertHits([], "sin versión local no hace falta salir a la red")

    def test_s4_the_marker_is_ignored_when_version_exists(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        marker = self.prefix / ".selene-install"
        marker.write_text("name=selene\nversion=9.9.9\n", encoding="utf-8")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout, "el VERSION del árbol manda sobre el marcador")

    # ---- URL declarable (S2/S4) ----

    def test_s2_the_environment_url_wins_over_the_file(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")
        # Un shell.json con una URL que no sirve: si el entorno no ganara,
        # esta corrida saldría 4.
        self.write_settings({"updateUrl": f"https://127.0.0.1:1{API_PATH}"})

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertHits([API_PATH])

    def test_s4_an_untrusted_url_is_rejected_before_any_download(self) -> None:
        """Sólo https y sólo el endpoint de este repo: el espejo puede cambiar
        el host, no el repo (criterio de isTrustedReleaseUrl)."""
        self.start_server()
        self.seed_prefix("0.1.0")

        cases = [
            (f"http://127.0.0.1:{self.port}{API_PATH}", "esquema http"),
            (f"file://{self.docroot}{API_PATH}", "esquema file"),
            (f"https://127.0.0.1:{self.port}/repos/Evil/Other{API_PATH[len('/repos/MrUse77/Selene-Shell'):]}"
             .replace("/repos/Evil/Other", "/repos/Evil/Other/releases/latest"), "repo ajeno"),
        ]
        for url, why in cases:
            for mode in ("--check", "--apply"):
                with self.subTest(why=why, mode=mode):
                    _ReleaseHandler.hits.clear()
                    result = self.run_update(mode, SHELL_UPDATE_URL=url)
                    self.assertEqual(result.returncode,
                                     EXIT_UNDETERMINED if mode == "--check" else EXIT_APPLY_URL,
                                     result.stderr)
                    self.assertIn("https", result.stderr)
                    self.assertHits([], "una URL que no pasa la verificación no se consulta")

    # ---- --apply: el camino completo (S4/S5) ----

    def test_s5_apply_installs_through_install_sh_and_preserves_the_config(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0")
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "mío"}\n', encoding="utf-8")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertHits([API_PATH, f"{ARCHIVE_PATH}/v0.2.0.tar.gz"],
                        "apply consulta el release y baja el tarball de ese tag")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.2.0",
                         "el árbol instalado tiene que quedar en la versión del tag")
        self.assertIn("version=0.2.0", (self.prefix / ".selene-install").read_text(encoding="utf-8"))
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "mío"}\n',
                         "install.sh preserva la config del usuario, como siempre")
        self.assertGreaterEqual(len(list(self.prefix.parent.glob("selene.bak.*"))), 1,
                                "quien escribió el árbol fue install.sh, con su backup")

    def test_s4_apply_with_the_latest_installed_exits_0_without_downloading(self) -> None:
        """--apply compara contra la instalada: si ya es el último release, no
        se baja ni se reemplaza nada (cero hits de tarball, no sólo exit 0)."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.2.0")
        before = self.snapshot(self.prefix)

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("al día", result.stdout)
        self.assertIn("no se descarga nada", result.stdout)
        self.assertHits([API_PATH], "con lo instalado al día no se consulta el tarball")
        self.assertEqual(self.snapshot(self.prefix), before, "nada que aplicar no toca nada")

    def test_s4_apply_never_downgrades_the_tree(self) -> None:
        """--apply con la instalada adelante del último release no reemplaza el
        árbol con bytes más viejos: exit 9 y prefijo intacto."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.3.0")
        before = self.snapshot(self.prefix)

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertIn("0.3.0", result.stderr, "el mensaje tiene que nombrar la instalada")
        self.assertIn("v0.2.0", result.stderr, "el mensaje tiene que nombrar el release")
        self.assertIn("no se degrada", result.stderr)
        self.assertHits([API_PATH], "una degradación no se descarga ni siquiera")
        self.assertEqual(self.snapshot(self.prefix), before,
                         "el árbol adelantado tiene que quedar byte a byte igual")

    def test_s4_apply_refuses_a_tarball_version_that_disagrees(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", tarball_version="0.9.9")
        self.seed_prefix("0.1.0")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("no coincide", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0",
                         "un tarball mentiroso no llega a instalarse")

    def test_s6_apply_reports_a_failed_download(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")  # el tarball no se publica: 404
        self.seed_prefix("0.1.0")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_URL, result.stderr)
        self.assertIn("descargar", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")

    def test_s4_apply_dry_run_reports_the_plan_without_downloading(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0")
        before = sorted(p.name for p in self.prefix.rglob("*"))

        result = self.run_update("--apply", "--dry-run", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("aplicaría", result.stdout)
        self.assertIn(f"{ARCHIVE_PATH}/v0.2.0.tar.gz", result.stdout)
        self.assertIn("install.sh", result.stdout)
        self.assertHits([API_PATH], "el dry-run no baja el tarball")
        self.assertEqual(sorted(p.name for p in self.prefix.rglob("*")), before,
                         "el dry-run no toca nada")

    # ---- Uso ----

    def test_usage_errors_are_2(self) -> None:
        self.start_server()
        self.seed_prefix("0.1.0")
        for args in (("--force",), ("--dry-run",), ("--check", "--apply"),
                     ("--apply", "--check", "--dry-run")):
            with self.subTest(args=args):
                result = self.run_update(*args)
                self.assertEqual(result.returncode, EXIT_BAD_USAGE, result.stderr)

    def test_the_help_documents_both_modes(self) -> None:
        self.start_server()
        result = self.run_update("--help")
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        for needle in ("--check", "--apply", "--dry-run", "updateOwner", "updateUrl",
                       "SHELL_UPDATE_OWNER", "SHELL_UPDATE_URL", "install.sh"):
            self.assertIn(needle, result.stdout, f"la ayuda tiene que documentar {needle}")

    def test_an_unsafe_prefix_is_refused(self) -> None:
        self.start_server()
        self.set_release_tag("v0.1.0")
        self.seed_prefix("0.1.0")

        result = self.run_update(SELENE_PREFIX="ruta/relativa")

        self.assertEqual(result.returncode, EXIT_BAD_USAGE, result.stderr)
        self.assertIn("SELENE_PREFIX", result.stderr)
        self.assertHits([], "un prefijo inválido no sale a la red")


if __name__ == "__main__":
    unittest.main()
