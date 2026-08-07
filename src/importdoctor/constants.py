"""Process-wide constants.

Centralizes application identity and the plugin entry-point group names locked in
``docs/04-plugins/01-plugin-architecture.md`` and ``docs/09-adr/ADR-003-plugin-entrypoints.md``.
This module is pure (stdlib only) so it is safe to import from any layer.
"""

from __future__ import annotations

from typing import Final

APP_ID: Final = "importdoctor"
APP_NAME: Final = "Import Doctor"
ORG_NAME: Final = "Import Doctor"

#: The single place the support address is defined. The About dialog, the licence-activation
#: dialog, the end-user manual and the installer all read it from here, so moving to a dedicated
#: domain address later is a one-line change rather than a search across files and documents.
SUPPORT_EMAIL: Final = "dasarivamsikrishna07@gmail.com"

#: Vendor identity used in the About dialog and the licence documents.
VENDOR_NAME: Final = "Vamsi Krishna Dasari"

# Entry-point groups used to discover third-party plugins (LOCKED). Built-in capabilities
# self-register; plugins register through these groups.
ENTRY_POINT_RULES: Final = "importdoctor.rules"
ENTRY_POINT_FIXERS: Final = "importdoctor.fixers"
ENTRY_POINT_PARSERS: Final = "importdoctor.parsers"
ENTRY_POINT_EXPORTERS: Final = "importdoctor.exporters"
ENTRY_POINT_SCHEMAS: Final = "importdoctor.schemas"

# Streaming defaults (see docs/02-architecture/06-large-file-streaming.md §4).
DATASET_CHUNK_ROWS: Final = 65_536
"""Default number of rows per streaming chunk / Arrow RecordBatch."""

SNIFF_BUDGET_BYTES: Final = 256 * 1024
"""Maximum bytes a parser reads during ``sniff()`` (bounded probe)."""
