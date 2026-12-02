"""Taxonomía de labels del repo, en un solo lugar.

`gh label list` es la verdad y esta lista es su foto. Los dos contratos que la
usan —los formularios de issue y el CONTRIBUTING— tienen que coincidir con ella;
si estuviera escrita en cada test, los dos podrían divergir entre sí sin que
ninguno falle.
"""

REPO_LABELS = frozenset({
    "accessibility",
    "bug",
    "documentation",
    "duplicate",
    "enhancement",
    "good first issue",
    "help wanted",
    "invalid",
    "question",
    "wontfix",
    "status:approved",
    "type:bug",
    "type:chore",
    "type:docs",
    "type:feature",
    "type:refactor",
})
