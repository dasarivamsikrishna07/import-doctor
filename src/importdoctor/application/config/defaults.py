"""Central configuration defaults registry (config doc §5/§6).

Defaults are declared **once** here so the documented key catalog and the code stay in sync (a
test asserts the typed :class:`~importdoctor.application.config.settings.Settings` accessors read
these keys). Pure data — no Qt, no I/O.
"""

from __future__ import annotations

from typing import Final

from importdoctor.constants import DATASET_CHUNK_ROWS

CONFIG_VERSION: Final = 1
"""Current config schema version (``meta/config_version``)."""

# Full key catalog with defaults. "auto" sentinels defer to runtime detection.
DEFAULTS: Final[dict[str, object]] = {
    # meta/
    "meta/config_version": CONFIG_VERSION,
    "meta/first_run": True,
    # ui/
    "ui/theme": "system",
    "ui/density": "comfortable",
    "ui/font_scale": 1.0,
    "ui/show_welcome": True,
    "ui/high_contrast": False,
    # recent/
    "recent/files": [],
    "recent/sessions": [],
    "recent/max": 15,
    "recent/pinned": [],
    # import/
    "import/default_encoding": "auto",
    "import/csv_delimiter": "auto",
    "import/has_header_default": True,
    "import/sample_bytes": 1_048_576,
    # export/
    "export/last_format": "csv",
    "export/encoding": "utf-8",
    "export/csv_delimiter": ",",
    "export/xlsx_sheet_name": "Sheet1",
    "export/json_shape": "records",
    "export/include_changelog": False,
    # engine/
    "engine/validate_on_open": True,
    "engine/dedup_fuzzy_threshold": 0.85,
    "engine/max_issues_per_rule": 100_000,
    "engine/disabled_rules": [],
    "engine/enabled_rules": [],
    "engine/rule_params": {},
    # performance/
    "performance/chunk_rows": DATASET_CHUNK_ROWS,
    "performance/chunk_target_bytes": 16_777_216,
    "performance/spill_threshold_bytes": 536_870_912,
    "performance/issue_batch_size": 500,
    # recovery/
    "recovery/enabled": True,
    "recovery/autosave_interval_sec": 30,
    "recovery/checkpoint_interval_sec": 300,
    # logging/
    "logging/level": "info",
    "logging/max_bytes": 5_242_880,
    "logging/backup_count": 5,
    "privacy/redact_paths": True,
    # plugins/
    "plugins/disabled": [],
    "plugins/allow_network": False,
    # update/
    "update/check_enabled": True,
    "update/channel": "stable",
    # font-scale accessibility bounds (config doc §6)
}

FONT_SCALE_MIN: Final = 0.8
FONT_SCALE_MAX: Final = 2.0
