"""Typed settings facade (config doc §2/§3).

Callers use named, documented accessors instead of raw keys; each reads its default from the
central :data:`DEFAULTS` registry and coerces/validates through the :class:`ConfigStore` port
(never touching the backing store directly). Enums are stored as their string value. Pure logic;
no Qt.
"""

from __future__ import annotations

from importdoctor.application.config.defaults import (
    DEFAULTS,
    FONT_SCALE_MAX,
    FONT_SCALE_MIN,
)
from importdoctor.domain.ports import ConfigStore


def _default_str(key: str) -> str:
    value = DEFAULTS[key]
    return value if isinstance(value, str) else ""


def _default_int(key: str) -> int:
    value = DEFAULTS[key]
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _default_bool(key: str) -> bool:
    value = DEFAULTS[key]
    return value if isinstance(value, bool) else False


def _default_float(key: str) -> float:
    value = DEFAULTS[key]
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


class Settings:
    """Typed view over a :class:`ConfigStore`, defaulting from the :data:`DEFAULTS` catalog."""

    def __init__(self, store: ConfigStore) -> None:
        self._c = store

    # --- generic guarded access (keys must be in the documented catalog) ----------------------

    def get_json(self, key: str) -> object:
        """Read a structured (list/dict) value, defaulting from the catalog."""
        return self._c.get_json(key, DEFAULTS.get(key))

    def set(self, key: str, value: object) -> None:
        """Set a catalog key.

        Raises:
            KeyError: If ``key`` is not a documented configuration key.
        """
        if key not in DEFAULTS:
            raise KeyError(f"unknown configuration key: {key!r}")
        self._c.set(key, value)

    # --- meta/ ---
    @property
    def first_run(self) -> bool:
        return self._c.get_bool("meta/first_run", _default_bool("meta/first_run"))

    @first_run.setter
    def first_run(self, value: bool) -> None:
        self._c.set("meta/first_run", value)

    # --- ui/ ---
    @property
    def theme(self) -> str:
        return self._c.get_str("ui/theme", _default_str("ui/theme"))

    @theme.setter
    def theme(self, value: str) -> None:
        self._c.set("ui/theme", value)

    @property
    def font_scale(self) -> float:
        raw = self._c.get_float("ui/font_scale", _default_float("ui/font_scale"))
        return min(FONT_SCALE_MAX, max(FONT_SCALE_MIN, raw))  # clamp to documented bounds

    @font_scale.setter
    def font_scale(self, value: float) -> None:
        self._c.set("ui/font_scale", value)

    @property
    def high_contrast(self) -> bool:
        return self._c.get_bool("ui/high_contrast", _default_bool("ui/high_contrast"))

    # --- recent/ ---
    @property
    def recent_max(self) -> int:
        return self._c.get_int("recent/max", _default_int("recent/max"))

    # --- engine/ ---
    @property
    def validate_on_open(self) -> bool:
        return self._c.get_bool("engine/validate_on_open", _default_bool("engine/validate_on_open"))

    @property
    def dedup_fuzzy_threshold(self) -> float:
        return self._c.get_float(
            "engine/dedup_fuzzy_threshold", _default_float("engine/dedup_fuzzy_threshold")
        )

    @property
    def max_issues_per_rule(self) -> int:
        return self._c.get_int(
            "engine/max_issues_per_rule", _default_int("engine/max_issues_per_rule")
        )

    @property
    def disabled_rules(self) -> tuple[str, ...]:
        value = self._c.get_json("engine/disabled_rules", [])
        return tuple(str(item) for item in value) if isinstance(value, list) else ()

    @disabled_rules.setter
    def disabled_rules(self, value: tuple[str, ...]) -> None:
        self._c.set("engine/disabled_rules", sorted(set(value)))

    @property
    def enabled_rules(self) -> tuple[str, ...]:
        """Rules the user switched **on** that ship switched off.

        Kept separate from ``disabled_rules`` because "not disabled" cannot express "turned on":
        a rule that is off by default would be indistinguishable from one the user never touched.
        """
        value = self._c.get_json("engine/enabled_rules", [])
        return tuple(str(item) for item in value) if isinstance(value, list) else ()

    @enabled_rules.setter
    def enabled_rules(self, value: tuple[str, ...]) -> None:
        self._c.set("engine/enabled_rules", sorted(set(value)))

    @property
    def rule_params(self) -> dict[str, dict[str, object]]:
        value = self._c.get_json("engine/rule_params", {})
        if not isinstance(value, dict):
            return {}
        result: dict[str, dict[str, object]] = {}
        for rule_id, params in value.items():
            if isinstance(params, dict):
                result[str(rule_id)] = {str(k): v for k, v in params.items()}
        return result

    @rule_params.setter
    def rule_params(self, value: dict[str, dict[str, object]]) -> None:
        self._c.set("engine/rule_params", value)

    # --- performance/ ---
    @property
    def chunk_rows(self) -> int:
        return self._c.get_int("performance/chunk_rows", _default_int("performance/chunk_rows"))

    @property
    def issue_batch_size(self) -> int:
        return self._c.get_int(
            "performance/issue_batch_size", _default_int("performance/issue_batch_size")
        )

    # --- recovery/ ---
    @property
    def recovery_enabled(self) -> bool:
        return self._c.get_bool("recovery/enabled", _default_bool("recovery/enabled"))

    @property
    def autosave_interval_sec(self) -> int:
        return self._c.get_int(
            "recovery/autosave_interval_sec", _default_int("recovery/autosave_interval_sec")
        )

    # --- logging/ ---
    @property
    def log_level(self) -> str:
        return self._c.get_str("logging/level", _default_str("logging/level"))

    # --- plugins/ ---
    @property
    def disabled_plugins(self) -> tuple[str, ...]:
        value = self._c.get_json("plugins/disabled", [])
        return tuple(str(item) for item in value) if isinstance(value, list) else ()

    @property
    def allow_plugin_network(self) -> bool:
        return self._c.get_bool("plugins/allow_network", _default_bool("plugins/allow_network"))

    # --- update/ ---
    @property
    def update_check_enabled(self) -> bool:
        return self._c.get_bool("update/check_enabled", _default_bool("update/check_enabled"))
