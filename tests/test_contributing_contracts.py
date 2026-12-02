"""Contratos de CONTRIBUTING.md contra el CI y la taxonomía reales.

El documento existe para que no haya que descubrir el flujo leyendo workflows y
commits. Ese valor se pierde en silencio si el CI cambia y el documento no, así
que acá se afirma que los dos dicen lo mismo: cada job que `ci.yml` declara
aparece en la tabla del documento, cada comando documentado es uno que el CI
corre de verdad, y la tabla de labels coincide con la taxonomía del repo.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONTRIBUTING = PROJECT_ROOT / "CONTRIBUTING.md"
CI_WORKFLOW = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"

# Fragments que el CI ejecuta y que el documento tiene que mostrar. Se afirman
# en los dos archivos para que no puedan divergir sin que un test falle.
CI_COMMANDS = (
    "python3 -m unittest discover -s tests -v",
    "qmltestrunner -input",
    "qmllint --missing-property error",
    "actionlint",
)

# `discover -s tests` deja `tests/` en sys.path, pero `-m unittest tests.x` no:
# el insert cubre las dos formas de correr el suite.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from repo_taxonomy import REPO_LABELS  # noqa: E402


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def ci_job_ids(text: str) -> list[str]:
    after_jobs = text.split("\njobs:\n", 1)[1]
    return re.findall(r"(?m)^ {2}([a-z][a-z0-9-]*):$", after_jobs)


def section(document: str, heading: str) -> str:
    """El cuerpo de `## <heading>` hasta el próximo encabezado de nivel 2."""
    marker = f"\n## {heading}\n"
    start = document.find(marker)
    if start == -1:
        return ""
    body = document[start + len(marker):]
    end = body.find("\n## ")
    return body if end == -1 else body[:end]


def executed_lines(text: str, command: str) -> list[str]:
    """Las líneas que mencionan `command` y no están comentadas.

    Sin esto, documentar un comando sólo en un comentario lo daría por
    cubierto: es exactamente la forma en que un test de substring miente.
    """
    return [
        line for line in text.splitlines()
        if command in line and not line.lstrip().startswith("#")
    ]


class ContributingContracts(unittest.TestCase):
    def setUp(self):
        self.document = read(CONTRIBUTING)

    def test_every_ci_job_is_documented(self):
        jobs = ci_job_ids(read(CI_WORKFLOW))
        self.assertTrue(jobs, "no se pudo leer ningún job de ci.yml")
        for job in jobs:
            with self.subTest(job=job):
                # Fila de la tabla de verificaciones, no una mención suelta:
                # `"qml-lint" in document` lo satisface un comentario de bash.
                self.assertTrue(
                    f"| `{job}` |" in self.document,
                    f"CONTRIBUTING no documenta el job {job} en la tabla",
                )

    def test_the_documented_commands_are_the_ones_ci_runs(self):
        workflow = read(CI_WORKFLOW)
        for command in CI_COMMANDS:
            with self.subTest(command=command):
                self.assertTrue(
                    executed_lines(workflow, command),
                    "el CI dejó de correr este comando",
                )
                self.assertTrue(
                    executed_lines(self.document, command),
                    "CONTRIBUTING lo menciona sólo en un comentario, no lo documenta",
                )

    def test_the_label_table_matches_the_taxonomy(self):
        # Sólo las filas de la tabla, en las dos direcciones: una label que falta
        # y una que sobra son el mismo problema. El texto alrededor no cuenta, así
        # que se puede hablar de una label de MoonArch para decir que no existe.
        labels_section = section(self.document, "Labels")
        self.assertTrue(labels_section, "falta la sección Labels")
        documented = {
            match.group(1)
            for match in re.finditer(r"(?m)^\| `([^`]+)` \|", labels_section)
        }
        self.assertEqual(
            documented, set(REPO_LABELS),
            "la tabla de labels se separó de la taxonomía real",
        )

    def test_the_hard_constraints_name_real_protected_files(self):
        for path in (
            "Services/Anim.qml",
            "tests/test_identity_contracts.py",
            "install.sh",
            "VERSION",
            ".github/workflows/release.yml",
        ):
            with self.subTest(path=path):
                self.assertTrue(path in self.document, f"no se documentó {path}")
                self.assertTrue((PROJECT_ROOT / path).exists(), f"{path} no existe")


if __name__ == "__main__":
    unittest.main()
