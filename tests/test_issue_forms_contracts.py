"""Contratos de los formularios de issue.

El riesgo no es de ejecución sino de deriva: un formulario que ofrece un
componente que ya no existe en el árbol, o una label que no está en la
taxonomía del repo. Los dos se verifican sin red y sin PyYAML (el CI instala
`python` pelado y no tiene el módulo, así que un `import yaml` acá pasaría en
local y rompería el job de contratos). El parseo de abajo es mínimo y sólo
entiende la forma que estos formularios tienen.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ISSUE_TEMPLATE_DIR = PROJECT_ROOT / ".github" / "ISSUE_TEMPLATE"

BUG_FORM = "bug_report.yml"
FEATURE_FORM = "feature_request.yml"
CONFIG = "config.yml"

FIELD_TYPES = frozenset({"markdown", "dropdown", "textarea", "input", "checkboxes"})

# `discover -s tests` deja `tests/` en sys.path, pero `-m unittest tests.x` no:
# el insert cubre las dos formas de correr el suite.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from repo_taxonomy import REPO_LABELS  # noqa: E402


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def form_sections(text: str) -> list[dict]:
    """Devuelve un dict por campo del formulario (`  - type: <tipo>`)."""
    sections = []
    for raw in re.split(r"(?m)^  - type: ", text)[1:]:
        body = raw.partition("\n")[2]
        ident = re.search(r"(?m)^\s+id: (\S+)\s*$", body)
        sections.append({
            "type": raw.partition("\n")[0].strip(),
            "id": ident.group(1) if ident else None,
            "required": bool(re.search(r"(?m)^\s+required: true\s*$", body)),
            "body": body,
        })
    return sections


def componente_options(text: str) -> list[str]:
    """Las opciones del dropdown `componente`, sin comillas ni indentación."""
    for section in form_sections(text):
        if section["id"] != "componente":
            continue
        block = section["body"].split("options:", 1)[1]
        block = block.split("validations:", 1)[0]
        return [
            value.strip().strip('"').strip("'")
            for value in re.findall(r"(?m)^ {8}- (.+?)\s*$", block)
        ]
    return []


def declared_labels(text: str) -> list[str]:
    match = re.search(r"(?m)^labels: \[(.+)\]$", text)
    if not match:
        return []
    return [
        value.strip().strip('"').strip("'")
        for value in match.group(1).split(",")
        if value.strip()
    ]


class IssueFormContracts(unittest.TestCase):
    def test_every_form_is_a_valid_issue_form(self):
        for name in (BUG_FORM, FEATURE_FORM):
            with self.subTest(form=name):
                text = read(ISSUE_TEMPLATE_DIR / name)
                for key in ("name:", "description:", "labels:", "body:"):
                    self.assertTrue(f"\n{key}" in f"\n{text}", f"{name} sin {key}")
                sections = form_sections(text)
                self.assertTrue(sections, f"{name} no declara campos")
                unknown = {s["type"] for s in sections} - FIELD_TYPES
                self.assertFalse(unknown, f"{name}: tipos desconocidos {unknown}")

    def test_every_offered_component_exists_in_the_tree(self):
        for name in (BUG_FORM, FEATURE_FORM):
            with self.subTest(form=name):
                options = componente_options(read(ISSUE_TEMPLATE_DIR / name))
                self.assertTrue(options, f"{name} no ofrece componentes")

                paths = []
                for option in options:
                    found = re.findall(r"`([^`]+)`", option)
                    if not found:
                        # La única opción sin ruta es la válvula de escape.
                        self.assertEqual(option, "Otro", f"opción sin ruta: {option}")
                        continue
                    self.assertEqual(len(found), 1, f"opción con varias rutas: {option}")
                    paths.append(found[0])

                self.assertTrue(paths, f"{name} no nombra ninguna ruta real")
                for path in paths:
                    self.assertTrue(
                        (PROJECT_ROOT / path).exists(),
                        f"{name} ofrece `{path}`, que no existe en el árbol",
                    )

    def test_both_forms_offer_the_same_components(self):
        bug = componente_options(read(ISSUE_TEMPLATE_DIR / BUG_FORM))
        feature = componente_options(read(ISSUE_TEMPLATE_DIR / FEATURE_FORM))
        self.assertEqual(bug, feature, "los dos formularios se desincronizaron")

    def test_forms_only_declare_labels_from_the_taxonomy(self):
        for name in (BUG_FORM, FEATURE_FORM):
            with self.subTest(form=name):
                labels = declared_labels(read(ISSUE_TEMPLATE_DIR / name))
                self.assertTrue(labels, f"{name} no declara labels")
                unknown = set(labels) - REPO_LABELS
                self.assertFalse(
                    unknown, f"{name} usa labels que no existen: {unknown}")
                types = [label for label in labels if label.startswith("type:")]
                self.assertEqual(
                    len(types), 1,
                    f"{name} tiene que declarar exactamente una label type:*",
                )

    def test_the_contract_fields_are_required(self):
        required_by_form = {
            BUG_FORM: ("ambito", "componente", "descripcion", "pasos"),
            FEATURE_FORM: ("ambito", "componente", "descripcion"),
        }
        for name, expected in required_by_form.items():
            with self.subTest(form=name):
                sections = {s["id"]: s for s in form_sections(
                    read(ISSUE_TEMPLATE_DIR / name))}
                for field in expected:
                    self.assertTrue(field in sections, f"{name} sin el campo {field}")
                    self.assertTrue(
                        sections[field]["required"],
                        f"{name}: {field} quedó opcional",
                    )

    def test_blank_issues_are_explicitly_decided(self):
        text = read(ISSUE_TEMPLATE_DIR / CONFIG)
        match = re.search(r"(?m)^blank_issues_enabled:\s*(true|false)\s*$", text)
        self.assertIsNotNone(match, "config.yml no declara blank_issues_enabled")


if __name__ == "__main__":
    unittest.main()
