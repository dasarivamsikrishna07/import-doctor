"""Built-in :class:`TemplateProvider` backed by bundled JSON resources (offline).

Every ``*.json`` under :mod:`importdoctor.infrastructure.templates.data` is a target-system
template. The catalog loads them all at construction and orders them deterministically, so the
picker scales to unlimited systems grouped by ``category`` — adding a system is dropping a JSON
file, no code change. Resources are read via :mod:`importlib.resources` so it works from source and
from a frozen (PyInstaller) build alike.
"""

from __future__ import annotations

import json
from importlib.resources import files

from importdoctor.domain.models.template import Template

_DATA_PACKAGE = "importdoctor.infrastructure.templates.data"


def _load_templates() -> tuple[Template, ...]:
    templates: list[Template] = []
    for entry in files(_DATA_PACKAGE).iterdir():
        if entry.name.endswith(".json"):
            data = json.loads(entry.read_text(encoding="utf-8"))
            templates.append(Template.from_dict(data))
    # Deterministic order: category, then system, then object (stable picker + tests).
    templates.sort(key=lambda t: (t.category, t.system, t.object_name))
    return tuple(templates)


class BuiltinTemplateCatalog:
    """Loads and serves the bundled templates. Implements ``TemplateProvider``."""

    def __init__(self) -> None:
        self._templates = _load_templates()

    def list(self) -> tuple[Template, ...]:
        return self._templates

    def get(self, template_id: str) -> Template | None:
        for template in self._templates:
            if template.template_id == template_id:
                return template
        return None
