"""Contratos del versionado: fuente única, instalación, servicio y release.

Un tag que no coincide con `VERSION` publica una release mentirosa, y un
`VERSION` que no se instala deja la shell sin saber su propia versión. Los dos
casos se verifican acá porque ninguno se ve en runtime hasta que es tarde.
"""

from pathlib import Path
import json
import re
import unittest

ROOT = Path(__file__).resolve().parent.parent


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def jobs_of(workflow: str) -> dict[str, str]:
    """Los bloques de job de primer nivel de un workflow, por id."""
    after = workflow.split("\njobs:\n", 1)[1]
    blocks: dict[str, list[str]] = {}
    current = None
    for line in after.splitlines():
        match = re.match(r"^  ([a-z][a-z0-9-]*):$", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    return {job: "\n".join(lines) for job, lines in blocks.items()}


class VersionContracts(unittest.TestCase):

    def test_version_file_is_semver(self) -> None:
        version = read("VERSION").strip()
        # release.yml exige que el tag coincida con VERSION y publica los tags
        # con sufijo como prerelease: si VERSION no admitiera sufijo, nunca se
        # podría cortar un release candidate.
        self.assertRegex(version, r"^\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$",
                         "VERSION debe ser una terna semver, sin prefijo v")

    def test_installer_ships_the_version_file(self) -> None:
        self.assertIn("VERSION", read("install.sh"),
                      "sin VERSION la shell instalada no sabe su versión")

    def test_update_check_is_a_declared_singleton(self) -> None:
        qmldir = read("Services/qmldir")
        self.assertIn("singleton UpdateCheck UpdateCheck.qml", qmldir)

    def test_release_workflow_guards_the_tag_against_version(self) -> None:
        workflow = read(".github/workflows/release.yml")
        self.assertIn("tags: ['v*']", workflow,
                      "el release tiene que dispararse con tags v*")
        self.assertIn("< VERSION", workflow,
                      "el job debe comparar VERSION con el tag")
        self.assertIn("gh release create", workflow)
        self.assertIn("--generate-notes", workflow)

    def test_the_release_waits_for_the_ci_on_the_tagged_tree(self) -> None:
        """#64: el release salía con el CI del commit del tag en rojo.

        El job que publica tiene que depender de un job que corra el CI sobre el
        árbol tagueado (el mismo ci.yml): un fallo ahí no crea release ni sube
        el asset. Ninguno de los dos jobs puede saltearse la verificación con
        `if:` ni `continue-on-error:`, y `workflow_call` tiene que ser una clave
        real, no una línea comentada."""
        self.assertRegex(read(".github/workflows/ci.yml"),
                         r"(?m)^  workflow_call:$",
                         "ci.yml tiene que poder llamarse desde el release")
        jobs = jobs_of(read(".github/workflows/release.yml"))
        self.assertIn("release", jobs, "falta el job que publica")
        gates = [job for job, block in jobs.items()
                 if re.search(r"(?m)^    uses: \./\.github/workflows/ci\.yml$", block)]
        self.assertEqual(len(gates), 1,
                         "release.yml tiene que verificar el árbol tagueado con ci.yml")
        gate = gates[0]
        for job in (gate, "release"):
            self.assertNotRegex(
                jobs[job], r"(?m)^\s+(if|continue-on-error):",
                f"el job {job} no puede saltearse ni tolerar la verificación")
        needs = re.search(r"(?m)^    needs:\s*(.+?)\s*$", jobs["release"])
        self.assertIsNotNone(needs,
                             "release tiene que esperar a la verificación del CI")
        waited = [part.strip().strip("\"'")
                  for part in needs.group(1).strip("[]").split(",")]
        self.assertIn(gate, waited,
                      "release tiene que necesitar al job que corre el CI del tag")

    def test_dashboard_shows_version_and_update_state(self) -> None:
        dashboard = read("Modules/Dashboard/Dashboard.qml")
        self.assertIn("UpdateCheck.version", dashboard)
        self.assertIn("UpdateCheck.available", dashboard)
        self.assertIn("UpdateCheck.url", dashboard)

    def test_update_check_reads_version_and_compares_with_logic(self) -> None:
        service = read("Services/UpdateCheck.qml")
        # La versión sale del archivo, no de una constante repetida en el QML.
        self.assertIn("VERSION", service)
        self.assertIn("VersionLogic.isNewer", service)
        self.assertIn("FileView", service)

    def test_version_logic_never_reports_an_update_without_data(self) -> None:
        logic = read("Services/VersionLogic.js")
        body = logic[logic.index("function isNewer"):]
        self.assertIn("delta === null ? false", body,
                      "sin versiones parseables no se puede anunciar una actualización")

    def test_shell_json_is_not_used_for_the_version(self) -> None:
        """La versión es del árbol, no config del usuario: si estuviera en
        shell.json, una reinstalación la pisaría o el usuario podría falsearla."""
        config = json.loads(read("shell.json"))
        self.assertNotIn("version", config)


    # ---- Chequeo de actualizaciones opcional (#45) ----

    def test_the_update_check_can_be_turned_off(self) -> None:
        source = read("Services/UpdateCheck.qml")
        self.assertIn('"updateCheck"', source, "hace falta la clave de configuración")
        self.assertIn("SHELL_UPDATE_CHECK", source, "la cadena arranca en el entorno")
        self.assertIn("if (!enabled) return;", source,
                      "con el chequeo apagado no puede dispararse ninguna request")
        self.assertIn("running: root.enabled", source,
                      "con el chequeo apagado el timer inicial ni arma")
        self.assertIn('bool("updateCheck", true)', source,
                      "el default es true y vive en un solo lugar")
        self.assertIn('"updateCheck"', read("shell.json"),
                      "la clave se declara como null, igual que el resto")

    def test_the_update_check_waits_for_the_settings_to_load(self) -> None:
        """Antes de leer `shell.json`, `enabled` vale el default: si el chequeo
        inicial no espera, dispara una request que el usuario ya había apagado."""
        self.assertIn("property bool loaded", read("Services/Settings.qml"))
        self.assertIn("running: root.enabled && Settings.loaded",
                      read("Services/UpdateCheck.qml"))

    # ---- El aviso refleja el último intento (#43) ----

    def test_a_failed_check_announces_nothing(self) -> None:
        source = read("Services/UpdateCheck.qml")
        self.assertIn('status === "ok"', source,
                      "available no puede salir sólo de latest/version")
        self.assertIn('latest = ""', source,
                      "un fallo tiene que limpiar la release anterior")

    def test_a_failed_check_retries_before_a_whole_day(self) -> None:
        self.assertIn("30 * 60 * 1000", read("Services/UpdateCheck.qml"),
                      "un fallo inicial no puede dejar sin chequeo hasta el día siguiente")

    # ---- Cadena de actualización (#44) ----

    def test_the_release_workflow_never_publishes_a_prerelease_as_stable(self) -> None:
        workflow = read(".github/workflows/release.yml")
        self.assertIn("--prerelease", workflow,
                      "un tag con sufijo tiene que publicarse como prerelease")
        self.assertIn('"$GITHUB_REF_NAME" == *-*', workflow,
                      "la condición mira el sufijo del tag")

    def test_the_dashboard_only_offers_a_link_it_verified(self) -> None:
        dashboard = read("Modules/Dashboard/Dashboard.qml")
        self.assertIn("UpdateCheck.url !== \"\"", dashboard,
                      "el link de descarga no puede ofrecerse sin URL verificada")


if __name__ == "__main__":
    unittest.main()
