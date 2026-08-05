"""Rule-configuration use case: enable/disable rules and edit their parameters, persistently.

Qt-free. Assembles per-rule view-models (metadata + enabled state + effective parameters + the
parameter schema) from the :class:`RuleRegistry` and the typed :class:`Settings`, coerces/validates
parameter values against each :class:`ParamSpec`, and persists changes through the settings/config
store (atomic, survives restart). Exposes the enabled-rule set and effective ``params_by_rule`` that
:class:`ValidationService` consumes, so a settings change is reflected on the next validation.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from importdoctor.application.config.settings import Settings
from importdoctor.domain.errors import ValidationError
from importdoctor.domain.ports import RuleRegistry
from importdoctor.domain.rules.base import ParamSpec, RuleMetadata


@dataclass(frozen=True, slots=True)
class RuleParamView:
    """A single editable rule parameter, resolved to its current (effective) value."""

    name: str
    label: str
    help: str
    type_name: str  # "bool" | "int" | "float" | "str" | "collection"
    value: object  # current effective value
    default: object
    minimum: float | None
    maximum: float | None
    choices: tuple[object, ...] | None


@dataclass(frozen=True, slots=True)
class RuleView:
    """Everything the Rule Manager needs to display and edit one rule."""

    rule_id: str
    title: str
    description: str
    severity: str
    dimension: str  # data-quality "category"
    scope: str  # RuleScope
    enabled: bool
    #: Whether the rule ships on. A rule that is off by default is opt-in: it needs
    #: configuration or is too noisy to run unasked, and the Rule Manager says so.
    enabled_by_default: bool
    has_fixer: bool
    params: tuple[RuleParamView, ...]


_COLLECTION_TYPES = (tuple, list, set, frozenset)


def _type_name(spec: ParamSpec) -> str:
    if spec.type is bool:
        return "bool"
    if spec.type is int:
        return "int"
    if spec.type is float:
        return "float"
    if spec.type in _COLLECTION_TYPES:
        return "collection"
    return "str"


class RuleConfigService:
    """Reads/writes rule enable-state and parameters; feeds validation the effective config."""

    def __init__(self, registry: RuleRegistry, settings: Settings) -> None:
        self._registry = registry
        self._settings = settings

    # --- reading -----------------------------------------------------------------------------

    def _metadata(self) -> tuple[RuleMetadata, ...]:
        return tuple(
            sorted(
                (self._registry.metadata(rule.rule_id) for rule in self._registry.all_rules()),
                key=lambda m: m.rule_id,
            )
        )

    def is_enabled(self, rule_id: str) -> bool:
        try:
            meta = self._registry.metadata(rule_id)
        except Exception:
            return False
        return self._is_on(
            meta, set(self._settings.disabled_rules), set(self._settings.enabled_rules)
        )

    def enabled_rule_ids(self) -> frozenset[str]:
        """Ids of the rules that should run.

        A rule runs when it ships on and the user has not turned it off, or when it ships off
        and the user has turned it on. ``default_enabled`` was previously declared on every rule
        and read by nothing, so opt-in rules ran regardless of their own declaration.
        """
        disabled = set(self._settings.disabled_rules)
        enabled = set(self._settings.enabled_rules)
        return frozenset(m.rule_id for m in self._metadata() if self._is_on(m, disabled, enabled))

    @staticmethod
    def _is_on(meta: RuleMetadata, disabled: set[str], enabled: set[str]) -> bool:
        if meta.rule_id in disabled:
            return False
        return meta.default_enabled or meta.rule_id in enabled

    def effective_params(self, rule_id: str) -> dict[str, object]:
        """Stored params overlaid on the schema defaults, coerced to declared types."""
        meta = self._registry.metadata(rule_id)
        stored = self._settings.rule_params.get(rule_id, {})
        resolved: dict[str, object] = {}
        for name, spec in meta.param_schema.items():
            raw = stored[name] if name in stored else spec.default
            resolved[name] = self._coerce(spec, raw)
        return resolved

    def params_by_rule(self) -> dict[str, dict[str, object]]:
        """Effective parameters for every rule that declares any (for the rule engine)."""
        return {
            meta.rule_id: self.effective_params(meta.rule_id)
            for meta in self._metadata()
            if meta.param_schema
        }

    def list_rules(self) -> tuple[RuleView, ...]:
        """View-models for every registered rule, sorted by id (deterministic)."""
        disabled = set(self._settings.disabled_rules)
        explicitly_enabled = set(self._settings.enabled_rules)
        views: list[RuleView] = []
        for meta in self._metadata():
            effective = self.effective_params(meta.rule_id)
            params = tuple(
                RuleParamView(
                    name=name,
                    label=spec.label or name,
                    help=spec.help,
                    type_name=_type_name(spec),
                    value=effective[name],
                    default=self._coerce(spec, spec.default),
                    minimum=spec.minimum,
                    maximum=spec.maximum,
                    choices=spec.choices,
                )
                for name, spec in meta.param_schema.items()
            )
            views.append(
                RuleView(
                    rule_id=meta.rule_id,
                    title=meta.title,
                    description=meta.description,
                    severity=meta.default_severity.value,
                    dimension=meta.dimension.value,
                    scope=meta.category.value,
                    enabled=self._is_on(meta, disabled, explicitly_enabled),
                    enabled_by_default=meta.default_enabled,
                    has_fixer=meta.has_fixer,
                    params=params,
                )
            )
        return tuple(views)

    # --- writing -----------------------------------------------------------------------------

    def save(
        self,
        enabled_ids: Collection[str],
        params: Mapping[str, Mapping[str, object]],
    ) -> None:
        """Persist enable-state and parameters (unknown rules/params ignored; values coerced).

        ``enabled_ids`` is the set the user has ticked. Both stored sets are derived from it, so
        there is one source of truth: a rule that ships on and is not ticked becomes disabled,
        and a rule that ships off and is ticked becomes explicitly enabled. Storing only the
        deviations keeps a settings file portable across releases that change a rules default.
        """
        known = {m.rule_id: m for m in self._metadata()}
        ticked = {rid for rid in enabled_ids if rid in known}
        self._settings.disabled_rules = tuple(
            rid for rid, meta in known.items() if meta.default_enabled and rid not in ticked
        )
        self._settings.enabled_rules = tuple(
            rid for rid, meta in known.items() if not meta.default_enabled and rid in ticked
        )

        cleaned: dict[str, dict[str, object]] = {}
        for rule_id, meta in known.items():
            supplied = params.get(rule_id, {})
            resolved: dict[str, object] = {}
            for name, spec in meta.param_schema.items():
                if name in supplied:
                    resolved[name] = self._to_storable(self._coerce(spec, supplied[name]))
            if resolved:
                cleaned[rule_id] = resolved
        self._settings.rule_params = cleaned

    def reset_defaults(self) -> None:
        """Clear all rule enable/disable overrides and custom parameters."""
        self._settings.disabled_rules = ()
        self._settings.enabled_rules = ()
        self._settings.rule_params = {}

    # --- coercion / validation ---------------------------------------------------------------

    def _coerce(self, spec: ParamSpec, raw: object) -> object:
        """Coerce ``raw`` to the parameter's declared type, validating bounds/choices.

        A parameter whose default is ``None`` is genuinely optional — an unset ``max_length``
        means "no limit", which no value of the declared type can express. ``None`` therefore
        passes through as "unset" rather than being coerced or rejected.
        """
        if raw is None and spec.default is None:
            return None
        type_name = _type_name(spec)
        value: object
        if type_name == "bool":
            value = self._to_bool(raw)
        elif type_name == "int":
            value = self._to_number(spec, raw, as_int=True)
        elif type_name == "float":
            value = self._to_number(spec, raw, as_int=False)
        elif type_name == "collection":
            value = self._to_collection(raw)
        else:
            value = "" if raw is None else str(raw)

        if spec.choices is not None and value not in spec.choices:
            label = spec.label or "parameter"
            raise ValidationError(f"{value!r} is not an allowed value for {label}")
        return value

    def _to_bool(self, raw: object) -> bool:
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in {"1", "true", "yes"}

    def _to_number(self, spec: ParamSpec, raw: object, *, as_int: bool) -> object:
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise ValidationError(f"{raw!r} is not a valid number")
        try:
            number = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"{raw!r} is not a valid number") from exc
        if spec.minimum is not None and number < spec.minimum:
            raise ValidationError(f"value {number} is below the minimum {spec.minimum}")
        if spec.maximum is not None and number > spec.maximum:
            raise ValidationError(f"value {number} is above the maximum {spec.maximum}")
        return int(number) if as_int else number

    def _to_collection(self, raw: object) -> tuple[str, ...]:
        if isinstance(raw, str):
            return tuple(part.strip() for part in raw.split(",") if part.strip())
        if isinstance(raw, _COLLECTION_TYPES):
            return tuple(str(item) for item in raw)
        return ()

    def _to_storable(self, value: object) -> object:
        """Make a coerced value JSON-serializable (tuples/sets -> lists)."""
        if isinstance(value, _COLLECTION_TYPES):
            return [str(item) for item in value]
        return value
