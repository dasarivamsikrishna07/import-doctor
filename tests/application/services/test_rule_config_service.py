"""Tests for RuleConfigService: listing, enable/disable, params, persistence, coercion."""

from __future__ import annotations

from pathlib import Path

import pytest

from importdoctor.application.config.settings import Settings
from importdoctor.application.services.rule_config_service import RuleConfigService
from importdoctor.domain.errors import ValidationError
from importdoctor.infrastructure.persistence.config_store import FileConfigStore
from importdoctor.infrastructure.registry import build_default_registry


def _service(tmp_path: Path) -> tuple[RuleConfigService, Settings]:
    settings = Settings(FileConfigStore(tmp_path / "config.json"))
    return RuleConfigService(build_default_registry(), settings), settings


def test_list_rules_covers_all_registered_rules(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    views = service.list_rules()
    ids = {v.rule_id for v in views}
    assert {"whitespace.trim", "encoding.non_printable", "completeness.required_missing"} <= ids
    # sorted deterministically
    assert [v.rule_id for v in views] == sorted(ids)
    # metadata is exposed
    ws = next(v for v in views if v.rule_id == "whitespace.trim")
    assert ws.enabled is True and ws.severity and ws.dimension and ws.scope


def test_required_field_exposes_collection_param(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    rule = next(v for v in service.list_rules() if v.rule_id == "completeness.required_missing")
    assert rule.params  # has a param schema
    param = rule.params[0]
    assert param.name == "required_columns"
    assert param.type_name == "collection"


def test_disable_and_persist_across_instances(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    service.save(disabled_ids=["whitespace.trim"], params={})
    assert "whitespace.trim" not in service.enabled_rule_ids()
    # a fresh service over the same store still sees it disabled (survives "restart")
    reloaded = RuleConfigService(
        build_default_registry(), Settings(FileConfigStore(tmp_path / "config.json"))
    )
    assert "whitespace.trim" not in reloaded.enabled_rule_ids()
    assert reloaded.is_enabled("whitespace.trim") is False


def test_save_params_are_coerced_and_persisted(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    # collection param supplied as a comma-separated string -> tuple, stored as JSON list
    service.save(
        disabled_ids=[],
        params={"completeness.required_missing": {"required_columns": "email, name"}},
    )
    effective = service.effective_params("completeness.required_missing")
    assert effective["required_columns"] == ("email", "name")
    by_rule = service.params_by_rule()
    assert by_rule["completeness.required_missing"]["required_columns"] == ("email", "name")


def test_unknown_rules_and_params_are_ignored_on_save(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    service.save(
        disabled_ids=["no.such.rule"],
        params={"completeness.required_missing": {"bogus": 1}, "no.such.rule": {"x": 1}},
    )
    assert "no.such.rule" not in service.enabled_rule_ids()  # ignored (not registered)
    assert service.enabled_rule_ids() == frozenset(v.rule_id for v in service.list_rules())


def test_reset_defaults_clears_overrides(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    service.save(
        disabled_ids=["whitespace.trim"],
        params={"completeness.required_missing": {"required_columns": "a"}},
    )
    service.reset_defaults()
    assert service.is_enabled("whitespace.trim") is True
    assert service.effective_params("completeness.required_missing")["required_columns"] == ()


def test_effective_params_default_when_unset(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    assert service.effective_params("completeness.required_missing")["required_columns"] == ()


def test_coercion_rejects_out_of_choice(tmp_path: Path) -> None:
    # Synthesize a spec with choices to exercise validation without needing a bespoke rule.
    from importdoctor.domain.rules.base import ParamSpec

    service, _ = _service(tmp_path)
    spec = ParamSpec(type=str, default="a", choices=("a", "b"))
    with pytest.raises(ValidationError):
        service._coerce(spec, "z")
    assert service._coerce(spec, "b") == "b"


def test_coercion_number_bounds(tmp_path: Path) -> None:
    from importdoctor.domain.rules.base import ParamSpec

    service, _ = _service(tmp_path)
    spec = ParamSpec(type=int, default=1, minimum=0, maximum=10)
    assert service._coerce(spec, "5") == 5
    with pytest.raises(ValidationError):
        service._coerce(spec, 11)
    with pytest.raises(ValidationError):
        service._coerce(spec, 0 - 1)  # below minimum
    with pytest.raises(ValidationError):
        service._coerce(spec, "not-a-number")
    with pytest.raises(ValidationError):
        service._coerce(spec, True)  # bool is not a number
    with pytest.raises(ValidationError):
        service._coerce(spec, [1])  # wrong type entirely


def test_coercion_bool_and_float_and_str(tmp_path: Path) -> None:
    from importdoctor.domain.rules.base import ParamSpec

    service, _ = _service(tmp_path)
    assert service._coerce(ParamSpec(type=bool, default=False), "yes") is True
    assert service._coerce(ParamSpec(type=bool, default=True), "off") is False
    assert service._coerce(ParamSpec(type=bool, default=False), True) is True
    assert service._coerce(ParamSpec(type=float, default=0.0), "2.5") == 2.5
    assert service._coerce(ParamSpec(type=str, default=""), None) == ""
    assert service._coerce(ParamSpec(type=str, default=""), 42) == "42"


def test_coercion_collection_from_various_inputs(tmp_path: Path) -> None:
    from importdoctor.domain.rules.base import ParamSpec

    service, _ = _service(tmp_path)
    spec = ParamSpec(type=tuple, default=())
    assert service._coerce(spec, "a, b") == ("a", "b")
    assert service._coerce(spec, ["x", "y"]) == ("x", "y")  # from list
    assert service._coerce(spec, 5) == ()  # unusable input -> empty
    # storable form: collections -> lists, scalars pass through
    assert service._to_storable(("a", "b")) == ["a", "b"]
    assert service._to_storable(7) == 7


def test_save_stores_collection_as_json_list(tmp_path: Path) -> None:
    service, settings = _service(tmp_path)
    service.save(
        disabled_ids=[],
        params={"completeness.required_missing": {"required_columns": ("email", "name")}},
    )
    # persisted form is a JSON-friendly list (tuples are not JSON types)
    assert settings.rule_params["completeness.required_missing"]["required_columns"] == [
        "email",
        "name",
    ]
