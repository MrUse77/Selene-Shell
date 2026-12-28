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
import hashlib
import io
import json
import re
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
INSTALL = ROOT / "install.sh"
SHELL_JSON = ROOT / "shell.json"
README = ROOT / "README.md"
SPEC = ROOT / "odd" / "tasks" / "update-ownership.md"

REPO_PATH = "MrUse77/Selene-Shell"
API_PATH = f"/repos/{REPO_PATH}/releases/latest"
ARCHIVE_PATH = f"/{REPO_PATH}/archive/refs/tags"
PREFIX_SH = ROOT / "scripts" / "prefix.sh"

# Exit codes del contrato (S20/S33).
EXIT_OK = 0
EXIT_BAD_CONFIG = 2
EXIT_DENIED_EDITION = 3
EXIT_UNDETERMINED = 4
EXIT_NEW_VERSION = 5
EXIT_APPLY_URL = 6
EXIT_APPLY_VERSION = 7
EXIT_APPLY_INSTALL = 8
EXIT_DOWNGRADE = 9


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

    def test_s25_the_apply_surface_is_bounded(self) -> None:
        """--apply volvió con la superficie de S26-S33. Lo que no vuelve: ni un
        segundo camino de escritura, ni pipes de bytes bajados, ni escritura
        del prefijo por parte de update.sh."""
        source = UPDATE.read_text(encoding="utf-8")

        for forbidden in (r"\bwget\b", r"\bgit clone\b", r"\bpkexec\b", r"\bparu\b",
                          r"\|\s*(ba)?sh\b", r">\s*\"\$PREFIX", r"\brm -rf \"\$PREFIX"):
            self.assertNotRegex(source, forbidden,
                                f"update.sh no debería contener {forbidden!r}")
        # Scratch separado del archivo (S29): dos mktemp -d distintos, y las
        # listas de miembros y directorios viven en el scratch.
        self.assertRegex(source, r"\bmktemp -d\b")
        self.assertIn("--no-same-owner --no-same-permissions", source,
                      "la extracción no trae dueños ni permisos del tarball")
        self.assertGreaterEqual(source.count("max-redirs"), 3,
                                "S36: redirects acotados en API, tarball y digest")
        # Cota puesta por el propio autor (no por el spec): que el artefacto no
        # vuelva a crecer sin querer. Fase 3 (S25-S33) la subió de 260 a 460 y
        # la Fase 3.1 (asset con digest, allowlist de hosts, S38-S40), a este
        # tope: --apply ahora verifica el digest y el host del redirect.
        self.assertLessEqual(len(source.splitlines()), 660,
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
        for needle in ("update.sh", "--check", "--apply", "SHELL_UPDATE_OWNER",
                       "SHELL_UPDATE_URL", ".selene-install", "VERSION", "edition",
                       "no se integra", "reescribí la línea", "sin comentarios"):
            self.assertIn(needle, readme, f"el README no documenta {needle!r}")
        for removed in ("updateOwner", "updateUrl"):
            self.assertNotIn(removed, readme, f"el README todavía documenta {removed!r}")

    def test_t18_the_workflow_publishes_a_self_sufficient_asset(self) -> None:
        """Fase 3.1 (T18): release.yml construye selene-<tag>.tar.gz con el
        conjunto que instala install.sh MÁS lo que --apply necesita (el
        install.sh del tarball y scripts/prefix.sh que él sourcea), publica
        el digest y lo sube al release existente, reintentable (--clobber)."""
        yml = read(".github/workflows/release.yml")
        for needle in ("selene-$tag.tar.gz", "selene-$tag.tar.gz.sha256",
                       "sha256sum", "gh release upload --clobber",
                       "tar --no-same-owner"):
        # install.sh entra por el for path in …: la comparación de listas de
        # abajo es la que lo pinnea.
            self.assertIn(needle, yml, f"el workflow no publica {needle!r}")
        # La lista de paths del workflow tiene que contener RUNTIME_PATHS de
        # install.sh y el install.sh mismo: sin él, el asset no es
        # autosuficiente para instalar.
        install_paths = re.search(r"RUNTIME_PATHS=\(([^)]*)\)", read("install.sh"))
        assert install_paths is not None, "install.sh sin RUNTIME_PATHS"
        expected = install_paths.group(1).split() + ["install.sh"]
        yml_paths = re.search(r"for path in ([^\n]*); do", yml)
        assert yml_paths is not None, "el workflow no tiene la copia de RUNTIME_PATHS"
        self.assertEqual(sorted(yml_paths.group(1).split()), sorted(expected),
                         "la lista del asset del workflow desincronizó con install.sh")
        self.assertIn("scripts/prefix.sh", yml,
                      "el asset trae scripts/prefix.sh (install.sh lo sourcea)")

    def test_t19_the_apply_contract_is_in_the_script(self) -> None:
        """Fase 3.1 (T19): el asset, la allowlist de hosts, el digest y las
        verificaciones S38/S39/S40 están en el código, no en la documentación."""
        source = UPDATE.read_text(encoding="utf-8")
        for needle in ("releases/download/", "selene-$TAG.tar.gz", ".sha256",
                       "--max-redirs 3", "url_effective",
                       "codeload.github.com", "objects.githubusercontent.com",
                       "release-assets.githubusercontent.com",
                       "sha256sum", "no coincide con el publicado",
                       "quedó incompleto", "install.sh corre con --force"):
            self.assertIn(needle, source, f"update.sh no implementa {needle!r}")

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
    """Servidor que redirige con 302 reales según redirect_what:

    - "api-fake": el /releases/latest redirige a redirect_location (por
      defecto, un host ajeno); el destino sirve un JSON mentiroso v9.9.9.
    - "fixed": el archivo del tarball redirige a redirect_location (un host
      alcanzable en el sandbox, para probar la allowlist por host).
    - "asset-cdn": el asset del release redirige a
      release-assets.githubusercontent.com SÓLO cuando el Host es github.com
      (el follow, resuelto por el stub de curl, sirve el archivo).
    - "foreign": el tarball redirige a un host ajeno.

    http.server llama a handle() dentro de super().__init__, así que los
    atributos se asignan antes de esa llamada, no después."""

    def __init__(self, *args, **kwargs) -> None:
        self.redirect_what = kwargs.pop("redirect_what", None)
        self.redirect_location = kwargs.pop("redirect_location", None)
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        _ReleaseHandler.hits.append(self.path)
        host = (self.headers.get("Host") or "").split(":")[0]

        if self.redirect_what == "api-fake" and "/releases/latest" in self.path:
            self.send_response(302)
            self.send_header("Location",
                             self.redirect_location or "https://evil.example/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.redirect_what == "asset-cdn" and "releases/download/" in self.path \
                and self.path.endswith(".tar.gz") and host == "github.com":
            self.send_response(302)
            self.send_header("Location",
                             f"https://release-assets.githubusercontent.com{self.path}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.redirect_what == "fixed" and "releases/download/" in self.path:
            self.send_response(302)
            self.send_header("Location", self.redirect_location or "https://evil.example/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.redirect_what == "foreign" and "releases/download/" in self.path:
            self.send_response(302)
            self.send_header("Location", "https://evil.example/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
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
        self.servers = []
        self.cert = None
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
        # Canario para las pruebas de symlinks del tarball: un archivo de afuera
        # (del temporal de extracción) que tiene que quedar byte-idéntico.
        self.canary = self.sandbox / "canario"
        self.asset_out = self.sandbox / "asset-out"
        self.canary.write_text("byte original\n", encoding="utf-8")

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

    def start_server(self, redirect: str | None = None,
                     redirect_location: str | None = None) -> int:
        """Levanta un servidor falso; varios pueden coexistir (los redirects
        de Fase 3.1 apuntan a un segundo servidor alcanzable). El cert se
        genera una vez por test y todos los servidores lo comparten. Escribe
        el stub de curl con --resolve para los hosts de GitHub: así un test
        con `github.com` declarado nunca sale a la red real. Devuelve el
        puerto."""
        if self.cert is None:
            cert = self.sandbox / "cert.pem"
            key = self.sandbox / "key.pem"
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                 "-keyout", str(key), "-out", str(cert), "-days", "2",
                 "-subj", "/CN=127.0.0.1",
                 "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost,"
                            "DNS:github.com,DNS:api.github.com,"
                            "DNS:codeload.github.com,"
                            "DNS:release-assets.githubusercontent.com,"
                            "DNS:objects.githubusercontent.com"],
                check=True, capture_output=True, timeout=60,
            )
            self.cert = cert
        cert = self.cert
        handler_class = _RedirectingHandler if redirect else _ReleaseHandler
        kwargs: dict = {"directory": str(self.docroot)}
        if redirect:
            kwargs["redirect_what"] = redirect
            if redirect_location is not None:
                kwargs["redirect_location"] = redirect_location
        handler = functools.partial(handler_class, **kwargs)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, self.sandbox / "key.pem")
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.servers.append(httpd)
        port = httpd.server_address[1]  # type: ignore[attr-defined]
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return port

    def point_curl_at(self, port: int) -> None:
        """Apunta los hosts de GitHub al servidor falso con --connect-to, que
        es transparente para curl: la URL y el Host header quedan intactos, así
        que un test con `github.com` declarado nunca sale a la red real y
        %{url_effective} conserva el host que hay que verificar."""
        stub = self.bin / "curl"
        connect_tos = " ".join(
            f"--connect-to {h}:443:127.0.0.1:{port}"
            for h in ("api.github.com", "github.com", "codeload.github.com",
                      "release-assets.githubusercontent.com",
                      "objects.githubusercontent.com"))
        stub.write_text("#!/bin/sh\nexec /usr/bin/curl " + connect_tos + ' "$@"\n',
                        encoding="utf-8")
        stub.chmod(0o755)

    def stop_server(self) -> None:
        for httpd in self.servers:
            httpd.shutdown()
        self.servers = []

    @property
    def port(self) -> int:
        """El puerto del último servidor levantado (compat con los tests que
        declaran su URL contra el server más reciente)."""
        return self.last_port()

    @property
    def api_url(self) -> str:
        return f"https://127.0.0.1:{self.port}{API_PATH}"

    @property
    def github_api_url(self) -> str:
        return f"https://github.com{API_PATH}"

    def last_port(self) -> int:
        assert self.servers, "no hay servidores levantados"
        return self.servers[-1].server_address[1]  # type: ignore[attr-defined]

    def set_release_tag(self, tag: str | None) -> None:
        """Publica el JSON del release con ese tag (None lo deja sin tag_name)."""
        endpoint = self.docroot / f"repos/{REPO_PATH}/releases/latest"
        endpoint.parent.mkdir(parents=True, exist_ok=True)
        if tag is None:
            payload = {"html_url": f"https://github.com/{REPO_PATH}/releases/"}
        else:
            payload = {"tag_name": tag}
        endpoint.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    def put_tarball(self, tag: str, tarball_version: str | None = None,
                    install_body: str | None = None,
                    symlink_members: list[str] | None = None,
                    extra_members: list[str] | None = None,
                    absolute_members: list[str] | None = None,
                    dotdot_members: list[str] | None = None,
                    fifo_members: list[str] | None = None,
                    digest_sha256: str | None = None,
                    pad_bytes: int = 0) -> None:
        """Publica el tarball del release: wrapper de directorio como los
        archives de GitHub, el install.sh real (o uno fijo con install_body),
        y miembros trampa opcionales: symlinks con linkname absoluto hacia el
        canario, archivos con nombres absolutos, con .. o con nombres de
        scratch del script. Con pad_bytes, un archivo grande de relleno hace
        que tar lea en varios bloques: una colisión de scratch durante la
        extracción ya no queda escondida en el buffer de lectura."""
        tag_norm = tag.removeprefix("v")
        wrapper = self.sandbox / f"Selene-Shell-{tag_norm}"
        if wrapper.exists():
            shutil.rmtree(wrapper)
        wrapper.mkdir()
        (wrapper / "VERSION").write_text(f"{tarball_version or tag_norm}\n",
                                         encoding="utf-8")
        (wrapper / "shell.json").write_text("{}\n", encoding="utf-8")
        (wrapper / "shell.qml").write_text("// árbol del release\n", encoding="utf-8")
        if pad_bytes:
            # bytes aleatorios: el relleno tiene que ser incompresible, si no
            # gzip lo reduce a nada y la colisión vuelve a esconderse en el
            # buffer de lectura de tar
            (wrapper / "datos.bin").write_bytes(os.urandom(pad_bytes))
        for runtime in ("Components", "Modules", "Services"):
            (wrapper / runtime).mkdir()
        (wrapper / "scripts").mkdir()
        shutil.copy2(PREFIX_SH, wrapper / "scripts" / "prefix.sh")
        # El árbol del release trae el ciclo completo: install.sh exige que
        # existan todas las RUNTIME_PATHS, y update.sh y uninstall.sh sourcean
        # scripts/prefix.sh desde su propio directorio.
        for cycle in ("update.sh", "uninstall.sh"):
            shutil.copy2(ROOT / cycle, wrapper / cycle)
        if install_body is None:
            shutil.copy2(INSTALL, wrapper / "install.sh")
        else:
            (wrapper / "install.sh").write_text(install_body, encoding="utf-8")

        target = self.docroot / f"{REPO_PATH}/archive/refs/tags"
        target.mkdir(parents=True, exist_ok=True)
        asset_dir = self.docroot / f"{REPO_PATH}/releases/download/{tag}"
        asset_dir.mkdir(parents=True, exist_ok=True)
        tar_path = target / f"{tag}.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tar:
            tar.add(wrapper, arcname=wrapper.name)
            for name in (symlink_members or []):
                link = tarfile.TarInfo(name)
                link.type = tarfile.SYMTYPE
                link.linkname = str(self.canary)
                tar.addfile(link)
            for name in (extra_members or []):
                junk = self.sandbox / "junk-member"
                junk.write_text("relleno\n", encoding="utf-8")
                tar.add(junk, arcname=name)
            for name in (absolute_members or []):
                info = tarfile.TarInfo(name)
                data = b"fuga\n"
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            for name in (dotdot_members or []):
                info = tarfile.TarInfo(name)
                data = b"fuga\n"
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            for name in (fifo_members or []):
                info = tarfile.TarInfo(name)
                info.type = tarfile.FIFOTYPE
                tar.addfile(info)

        # Fase 3.1 (S34/S35): el asset del release, con su digest, en la ruta
        # que la plantilla de update.sh baja.
        data = tar_path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        asset_tarball = asset_dir / f"selene-{tag}.tar.gz"
        asset_tarball.write_bytes(data)
        (asset_dir / f"selene-{tag}.tar.gz.sha256").write_text(
            (digest if digest_sha256 is None else digest_sha256)
            + f"  selene-{tag}.tar.gz\n", encoding="utf-8")

    def plant_canary(self) -> Path:
        canary = self.sandbox / "canario"
        canary.write_text("byte original\n", encoding="utf-8")
        return canary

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
        if self.servers:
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

    def test_a_specific_tag_endpoint_is_accepted(self) -> None:
        """Un tag concreto permite probar un prerelease, que /releases/latest
        nunca devuelve. El endpoint tiene que llegar al servidor, no morir en 2."""
        self.start_server()
        self.set_release_tag("v0.2.0-rc1")
        self.seed_prefix("0.1.0")
        result = self.run_update(
            SHELL_UPDATE_URL=f"{self.api_url.rsplit('/releases/latest', 1)[0]}/releases/tags/v0.2.0-rc1")
        # Lo que se prueba acá es que la validación acepta el endpoint: el
        # servidor falso sólo publica /releases/latest, así que la consulta
        # termina en 4 (no se pudo consultar) y no en 2 (URL rechazada). Que la
        # respuesta se procese está cubierto por los tests del endpoint default.
        self.assertNotIn("no es un endpoint", result.stderr)
        self.assertEqual(result.returncode, EXIT_UNDETERMINED, result.stderr)

    def test_the_installed_tree_carries_its_own_updater(self) -> None:
        """El ciclo viaja con la instalación: una máquina con Selene instalada
        tiene que poder actualizarse sin un clon del repo. Sin esto, «se
        actualiza sola» no es alcanzable desde una instalación."""
        shutil.rmtree(self.prefix)
        result = subprocess.run(
            ["bash", str(INSTALL)],
            capture_output=True, text=True, env=self.env, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        installed_update = self.prefix / "update.sh"
        self.assertTrue(installed_update.exists(), "el árbol instalado no trae update.sh")
        self.assertTrue(os.access(installed_update, os.X_OK), "update.sh no es ejecutable")
        # update.sh sourcea scripts/prefix.sh desde su propio directorio
        self.assertTrue((self.prefix / "scripts" / "prefix.sh").exists(),
                        "falta scripts/prefix.sh: update.sh no podría arrancar")
        self.assertTrue((self.prefix / "uninstall.sh").exists(),
                        "el árbol instalado no trae uninstall.sh")

        # Y el del prefijo funciona: llega a comparar, no muere por no
        # encontrarse a sí mismo ni por un prefijo que no reconoce.
        self.start_server()
        self.set_release_tag("v0.2.0")
        run = subprocess.run(
            ["sh", str(installed_update), "--check"],
            capture_output=True, text=True, timeout=60,
            env={**self.env, "SHELL_UPDATE_URL": self.api_url,
                 "CURL_CA_BUNDLE": str(self.cert)},
        )
        self.assertIn(run.returncode, (EXIT_OK, EXIT_NEW_VERSION), run.stderr)
        self.assertNotIn("no es un archivo", run.stderr)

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

    # `chmod 000` no vuelve ilegible un archivo para root, y el CI corre como
    # root en el contenedor: sin el salteo el test lee el marcador normal, el
    # script consulta y sale 5, y el assert de exit 2 falla por la razón
    # equivocada. La clase queda cubierta por las formas no-regulares, que no se
    # pueden leer ni como root.
    @unittest.skipIf(os.geteuid() == 0, "root lee el marcador aunque esté en 000")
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

    def test_s18_an_api_redirect_outside_the_allowlist_is_rejected(self) -> None:
        """S36: el redirect del API que termina en un host fuera de la lista
        no se usa, aunque el destino conteste 200 con un JSON mentiroso: sin
        allowlist, este JSON v9.9.9 ofrecería una actualización."""
        port2 = self.start_server()   # destino alcanzable: JSON v9.9.9 con 200
        self.set_release_tag("v9.9.9")
        port1 = self.start_server(redirect="api-fake",
                                  redirect_location=f"https://localhost:{port2}{API_PATH}")
        self.point_curl_at(port1)
        self.seed_prefix("0.1.0")

        result = self.run_update(SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_URL, result.stderr)
        self.assertIn("no permitido", result.stderr)
        self.assertIn("localhost", result.stderr)
        self.assertNotEqual(result.returncode, EXIT_NEW_VERSION,
                            "un release de un host fuera de la lista no puede ofrecer nada")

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

    # ---- Fase 3: --apply, cada defecto histórico con su prueba (S25-S33) ----

    def test_s25_apply_installs_a_newer_release(self) -> None:
        """El camino feliz: baja el asset del release más nuevo, verifica el
        digest y deja la escritura en install.sh, que preserva la config."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")
        config = self.prefix / "shell.json"
        config.write_text('{"themeCommand": "mío"}\n', encoding="utf-8")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertHits([
            API_PATH,
            f"/{REPO_PATH}/releases/download/v0.2.0/selene-v0.2.0.tar.gz",
            f"/{REPO_PATH}/releases/download/v0.2.0/selene-v0.2.0.tar.gz.sha256",
        ])
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.2.0")
        self.assertEqual(read_marker_owner(self.prefix / ".selene-install"), "self")
        self.assertEqual(config.read_text(encoding="utf-8"), '{"themeCommand": "mío"}\n')
        self.assertGreaterEqual(len(list(self.prefix.parent.glob("selene.bak.*"))), 1,
                                "quien escribió el árbol fue install.sh, con su backup")

    def test_s25_dry_run_reports_the_plan_without_downloading(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")
        before = self.snapshot(self.prefix)

        result = self.run_update("--apply", "--dry-run", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("Se aplicaría", result.stdout)
        self.assertIn(f"/{REPO_PATH}/releases/download/v0.2.0/selene-v0.2.0.tar.gz", result.stdout)
        self.assertIn("install.sh", result.stdout)
        self.assertHits([API_PATH], "el dry-run no baja el tarball")
        self.assertEqual(self.snapshot(self.prefix), before)

    def test_s26_apply_denies_before_any_network(self) -> None:
        """S26: dueño edition → 3 sin consultar nada; marcador corrupto → 2
        sin red, con --apply o sin él."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.seed_prefix("0.1.0", owner="edition")
        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_DENIED_EDITION, result.stderr)
        self.assertHits([])

        self.seed_prefix("0.1.0", owner="self")
        marker = self.prefix / ".selene-install"
        marker.write_text("name=selene\nversion=0.1.0\nowner=self\nowner=edition\n",
                          encoding="utf-8")
        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_BAD_CONFIG, result.stderr)
        self.assertIn("más de una vez", result.stderr)
        self.assertHits([])

    def test_s27_apply_never_downgrades_or_reinstalls(self) -> None:
        """S27: la comparación contra la instalada va antes de descargar.
        Instalada adelante → 9 sin descarga; iguales → 0 sin descarga."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")

        self.seed_prefix("0.3.0", owner="self")
        before = self.snapshot(self.prefix)
        _ReleaseHandler.hits.clear()
        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_DOWNGRADE, result.stderr)
        self.assertIn("no se degrada", result.stderr)
        self.assertHits([API_PATH], "la degradación no se descarga ni siquiera")
        self.assertEqual(self.snapshot(self.prefix), before)

        self.seed_prefix("0.2.0", owner="self")
        before = self.snapshot(self.prefix)
        _ReleaseHandler.hits.clear()
        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("no se descarga nada", result.stdout)
        self.assertHits([API_PATH], "con lo instalado al día no se consulta el tarball")
        self.assertEqual(self.snapshot(self.prefix), before)

    def test_s28_apply_a_redirect_outside_the_allowlist_is_rejected(self) -> None:
        """S36: el redirect del tarball que termina en un host fuera de la
        lista no se extrae, aunque el destino conteste 200 con el tarball
        real: sin allowlist, este apply instalaría entero."""
        port2 = self.start_server()   # destino alcanzable: sirve el tarball real
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        port1 = self.start_server(redirect="fixed",
                                  redirect_location=f"https://localhost:{port2}{ARCHIVE_PATH}/v0.2.0.tar.gz")
        self.point_curl_at(port1)
        self.seed_prefix("0.1.0", owner="self")
        # (el point_curl_at apunta al declarado: el follow a localhost:port2
        # es alcanzable sin stub)

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_URL, result.stderr)
        self.assertIn("no permitido", result.stderr)
        self.assertIn("localhost", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0", "nada se extrae ni se instala")

    # ---- Fase 3.1: asset con digest, allowlist y árbol mínimo (S34-S40) ----

    def test_s36_redirect_to_the_cdn_is_allowed_and_installs(self) -> None:
        """S36: con github.com declarado, el redirect a los hosts de assets de
        GitHub está permitido; el asset se baja y se instala."""
        self.start_server(redirect="asset-cdn")
        self.point_curl_at(self.port)
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=f"https://api.github.com{API_PATH}")

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.2.0")
        asset_path = f"/{REPO_PATH}/releases/download/v0.2.0/selene-v0.2.0.tar.gz"
        self.assertEqual(_ReleaseHandler.hits.count(asset_path), 2,
                         "el redirect a la CDN se siguió: el mismo path dos veces")

    def test_s36_a_foreign_redirect_is_rejected(self) -> None:
        """T20: redirect a un host ajeno → exit 6 (el destino no es alcanzable
        en el sandbox: curl muere resolviéndolo)."""
        self.start_server(redirect="foreign")
        self.point_curl_at(self.port)
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=f"https://api.github.com{API_PATH}")

        self.assertEqual(result.returncode, EXIT_APPLY_URL, result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s36_a_mirror_does_not_inherit_the_github_hosts(self) -> None:
        """S36: un espejo propio no hereda los hosts de GitHub: su redirect a
        codeload.github.com termina en un host no permitido, aunque el
        destino conteste 200 con el tarball real."""
        port2 = self.start_server()   # destino alcanzable: sirve el tarball real
        port1 = self.start_server(redirect="fixed",
                                  redirect_location=f"https://codeload.github.com{ARCHIVE_PATH}/v0.2.0.tar.gz")
        self.point_curl_at(port2)
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_URL, result.stderr)
        self.assertIn("no permitido", result.stderr)
        self.assertIn("codeload.github.com", result.stderr,
                      "el diagnóstico nombra el host que no está en la lista")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s37_a_bad_digest_is_rejected_before_extracting(self) -> None:
        """S37: el digest publicado es la garantía; si no coincide, exit 7 sin
        extraer nada."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", digest_sha256="0" * 64)
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("no coincide", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s38_a_minimal_tree_cannot_claim_success(self) -> None:
        """S38: el éxito se prueba contra un árbol mínimo (tag en VERSION más
        shell.qml y marcador): un install.sh que vacía el prefijo y escribe el
        tag no reporta éxito."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", install_body=(
            "#!/bin/sh\n"
            'rm -rf "${SELENE_PREFIX:?}"/*\n'
            'printf "%s\\n" "0.2.0" > "$SELENE_PREFIX/VERSION"\n'))
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_INSTALL, result.stderr)
        self.assertIn("incompleto", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.2.0", "el tag está; lo que falta es el árbol")
        self.assertFalse((self.prefix / "shell.qml").exists())

    def test_s39_the_environment_override_completes_the_apply(self) -> None:
        """S39: si SHELL_UPDATE_OWNER decidió self y el marcador lo declara
        (owner=self), el install.sh del release corre con --force y el apply
        termina."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_OWNER="self",
                                 SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertIn("--force", result.stdout,
                      "el override se le pasa a install.sh, documentado")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.2.0")

    def test_s39_an_edition_marker_is_never_forced_by_the_environment(self) -> None:
        """S39-corr: el --force del override nunca aplica cuando el marcador
        declara edition: el install.sh se niega y el apply termina en 8."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="edition")

        result = self.run_update("--apply", SHELL_UPDATE_OWNER="self",
                                 SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_INSTALL, result.stderr)
        self.assertNotIn("corre con --force", result.stdout + result.stderr,
                         "el mensaje no puede mentir: el marcador SÍ lo declara")
        self.assertIn("owner=edition", result.stderr,
                      "la negativa de install.sh se muestra tal cual")

    def test_s40_a_fifo_member_is_rejected(self) -> None:
        """S40: nada de miembros especiales: un FIFO no se extrae ni se instala."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", fifo_members=["Selene-Shell-0.2.0/cola"])
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("FIFO", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s30_a_symlink_member_is_rejected(self) -> None:
        """S30: el tarball no trae links, ni siquiera a archivos propios. Un
        miembro symlink aborta la extracción (exit 7) y no escribe afuera."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", symlink_members=["Selene-Shell-0.2.0/atajo"])
        self.seed_prefix("0.1.0", owner="self")
        before = self.canary.read_bytes()

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(self.canary.read_bytes(), before,
                         "el symlink no se extrae ni se sigue")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s30_absolute_and_dotdot_members_are_rejected(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", absolute_members=["/tmp/fuga-absoluta"])
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("absoluta", result.stderr)

        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", dotdot_members=["../../fuga-con-puntos"])
        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)
        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("..", result.stderr)

    def test_s29_a_scratch_collision_cannot_write_outside(self) -> None:
        """S29: los archivos propios del script viven en un temporal distinto
        del de extracción. Un tarball con miembros llamados como los archivos
        scratch —symlinks absolutos, la ruta de ejecución de código que ya se
        reprodujo— se aborta y nada se escribe afuera."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", symlink_members=[
            "miembros.list", "dirs.list", "tarball.tar.gz"])
        self.seed_prefix("0.1.0", owner="self")
        before = self.canary.read_bytes()

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(self.canary.read_bytes(), before,
                         "la redirección del script no puede escribir afuera")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s29_regular_members_with_scratch_names_are_harmless(self) -> None:
        """La clase se eliminó: un tarball con archivos regulares llamados como
        los scratch del script se extrae sin que la extracción pise el archivo
        que tar está leyendo ni que las listas del script los pisen (viven en
        el otro temporal) y el flujo llega hasta el final. El relleno hace
        grande al tarball: una colisión con el archivo que se lee ya no queda
        escondida en el buffer de lectura."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", extra_members=[
            "miembros.list", "dirs.list", "tarball.tar.gz"], pad_bytes=131072)
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.2.0")

    def test_s31_a_tarball_whose_version_disagrees_is_rejected(self) -> None:
        """S31: el VERSION de adentro tiene que coincidir con el tag (es la
        garantía que release.yml da al publicar)."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", tarball_version="9.9.9")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_VERSION, result.stderr)
        self.assertIn("no coincide", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0", "un tarball mentiroso no llega a instalarse")

    def test_s32_a_silent_install_sh_cannot_claim_success(self) -> None:
        """S32: el exit 0 del hijo no es evidencia. Se releer
        $PREFIX/VERSION y se exige el tag; si no coincide, exit 8 con lo que
        quedó instalado."""
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", install_body="#!/bin/sh\nexit 0\n")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_INSTALL, result.stderr)
        self.assertIn("0.1.0", result.stderr, "el mensaje tiene que decir qué quedó")
        self.assertIn("0.2.0", result.stderr, "el mensaje tiene que decir qué se esperaba")
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    def test_s32_a_failing_install_sh_reports_8(self) -> None:
        self.start_server()
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0", install_body="#!/bin/sh\nexit 3\n")
        self.seed_prefix("0.1.0", owner="self")

        result = self.run_update("--apply", SHELL_UPDATE_URL=self.api_url)

        self.assertEqual(result.returncode, EXIT_APPLY_INSTALL, result.stderr)
        self.assertIn("falló", result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.1.0")

    # ---- Fase 3.1: defaults literales y asset construido como el release ----

    def test_the_defaults_reach_the_fake_server(self) -> None:
        """Fase 3.1 (blocker 3): los hosts literales del default —api.github.com
        para el API, github.com para el asset y codeload.github.com como
        destino del redirect— tienen que llegar al servidor falso con
        --connect-to. Sin este test, todo bug del default es invisible por
        construcción."""
        self.start_server(redirect="asset-cdn")
        self.point_curl_at(self.port)
        self.set_release_tag("v0.2.0")
        self.put_tarball("v0.2.0")
        self.seed_prefix("0.1.0", owner="self")

        # --check con los defaults: llega a comparar y sale 5
        result = self.run_update()
        self.assertEqual(result.returncode, EXIT_NEW_VERSION, result.stderr)
        self.assertIn("hay versión nueva", result.stdout)

        # --apply con los defaults: baja el asset desde github.com, sigue el
        # redirect a codeload.github.com y aplica
        result = self.run_update("--apply")
        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         "0.2.0")

    def test_the_asset_built_like_the_release_installs_itself(self) -> None:
        """Fase 3.1 (verificador, punto 1/2): el fixture aplica el artefacto
        que el release produce, no uno mejor. Ejecuta los pasos literales del
        workflow (con gh reemplazado por una copia local) y corre un --apply
        completo desde ESE asset."""
        # El workflow construye el asset desde ESTE árbol, así que su tag es el
        # que el árbol declara: con el v0.1.0 fijo, un bump de VERSION rompía el
        # fixture por una razón que el workflow real nunca produce.
        tag = f"v{read('VERSION').strip()}"
        self.start_server(redirect="asset-cdn")
        self.point_curl_at(self.port)
        self.set_release_tag(tag)
        self.build_asset_like_the_release(tag)
        self.seed_prefix("0.0.1", owner="self")

        # Un estable se aplica desde /releases/latest; un prerelease sólo si la
        # URL nombra su tag, que es la forma documentada de probar un RC.
        url = self.api_url
        if "-" in tag:
            base = self.api_url.rsplit("/releases/latest", 1)[0]
            url = f"{base}/releases/tags/{tag}"
            endpoint = self.docroot / f"repos/{REPO_PATH}/releases/tags/{tag}"
            endpoint.parent.mkdir(parents=True, exist_ok=True)
            endpoint.write_text(json.dumps({"tag_name": tag}) + "\n", encoding="utf-8")

        result = self.run_update("--apply", SHELL_UPDATE_URL=url)

        self.assertEqual(result.returncode, EXIT_OK, result.stderr)
        self.assertEqual((self.prefix / "VERSION").read_text(encoding="utf-8").strip(),
                         tag[1:])
        self.assertTrue((self.prefix / "shell.qml").exists(),
                        "el install.sh del asset corrió de verdad y dejó el árbol")

    def build_asset_like_the_release(self, tag: str) -> None:
        """Ejecuta los pasos literales del workflow (con gh reemplazado por
        una copia al directorio del test) y deja el asset con su digest en la
        ruta que la plantilla de update.sh baja."""
        yml = read(".github/workflows/release.yml")
        start = yml.index("- name: Construir y publicar el asset del release")
        block = yml[yml.index("run: |", start) + len("run: |"):]
        lines = []
        for line in block.splitlines():
            if line.strip() == "":
                lines.append("")
            elif line.startswith("          "):
                lines.append(line[10:])
            else:
                break
        script = "\n".join(lines)
        gh_at = script.index("gh release upload")
        script = script[:gh_at] + (
            'mkdir -p "$ASSET_OUT" && '
            'cp "$work"/selene-*.tar.gz "$work"/selene-*.tar.gz.sha256 "$ASSET_OUT/"\n')
        env = dict(os.environ, GITHUB_REF_NAME=tag, ASSET_OUT=str(self.asset_out))
        subprocess.run(["bash", "-c", script], cwd=str(ROOT), env=env,
                       check=True, capture_output=True, timeout=120)
        asset_dir = self.docroot / f"{REPO_PATH}/releases/download/{tag}"
        asset_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.asset_out / f"selene-{tag}.tar.gz",
                     asset_dir / f"selene-{tag}.tar.gz")
        shutil.copy2(self.asset_out / f"selene-{tag}.tar.gz.sha256",
                     asset_dir / f"selene-{tag}.tar.gz.sha256")

    # ---- Uso ----

    def test_usage_errors_are_2(self) -> None:
        self.start_server()
        self.seed_prefix("0.1.0")
        for args in (("--force",), ("--dry-run",), ("--check", "--apply")):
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
