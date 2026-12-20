"""Tests for the plugin loader (compat/permission gating, isolation, discovery)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from importdoctor.constants import ENTRY_POINT_RULES
from importdoctor.domain.errors import PluginError
from importdoctor.domain.models.health import Dimension
from importdoctor.domain.models.issue import Issue, Location, LocationScope, Severity
from importdoctor.domain.ports import Logger
from importdoctor.domain.rules.base import (
    BaseRule,
    CellUnit,
    RuleContext,
    RuleMetadata,
    RuleScope,
    WorkUnit,
)
from importdoctor.infrastructure.registry import build_default_registry
from importdoctor.infrastructure.registry.plugin_loader import (
    PluginCandidate,
    PluginLoader,
    PluginStatus,
    discover_installed,
)
from importdoctor.infrastructure.registry.plugin_loader import (
    _EntryPointLike as EntryPointLike,
)
from importdoctor.sdk.manifest import EntryPointRef, PluginManifest, parse_manifest


def _manifest(
    plugin_id: str = "com.acme.demo",
    *,
    api_version: str = "1.0",
    network: bool = False,
) -> PluginManifest:
    net = "true" if network else "false"
    return parse_manifest(
        f'id="{plugin_id}"\nname="Demo"\nversion="1.0.0"\napi_version="{api_version}"\n'
        f'author="Me"\ndescription="d"\n[permissions]\nnetwork = {net}\n'
    )


def _make_rule_class(rule_id: str) -> type[BaseRule]:
    class _PluginRule(BaseRule):
        metadata = RuleMetadata(
            rule_id=rule_id,
            title="Plugin rule",
            category=RuleScope.CELL,
            dimension=Dimension.VALIDITY,
            default_severity=Severity.WARNING,
            description="A plugin-contributed rule.",
        )

        def evaluate(self, unit: WorkUnit, ctx: RuleContext) -> Iterator[Issue]:
            if isinstance(unit, CellUnit) and unit.value == "bad":
                yield Issue(
                    rule_id=rule_id,
                    severity=Severity.WARNING,
                    message="bad value",
                    location=Location(LocationScope.CELL, unit.row, unit.column),
                )

    return _PluginRule


def _candidate(
    rule_cls: type[BaseRule], *, api_version: str = "1.0", network: bool = False
) -> PluginCandidate:
    ref = EntryPointRef(name="demo_rule", object_path="m:C", group=ENTRY_POINT_RULES)
    return PluginCandidate(
        manifest=_manifest(api_version=api_version, network=network),
        components=((ref, lambda: rule_cls),),
    )


def test_active_plugin_registers_rule() -> None:
    registry = build_default_registry()
    rule_cls = _make_rule_class("com.acme.demo.rule")
    [record] = PluginLoader().load([_candidate(rule_cls)], registry)
    assert record.status is PluginStatus.ACTIVE
    assert record.registered == ("demo_rule",)
    assert registry.rule("com.acme.demo.rule") is not None


def test_instance_component_is_registered_directly() -> None:
    registry = build_default_registry()
    rule = _make_rule_class("com.acme.demo.inst")()
    ref = EntryPointRef(name="r", object_path="m:C", group=ENTRY_POINT_RULES)
    candidate = PluginCandidate(manifest=_manifest(), components=((ref, lambda: rule),))
    [record] = PluginLoader().load([candidate], registry)
    assert record.status is PluginStatus.ACTIVE


def test_incompatible_api_version_is_not_loaded() -> None:
    registry = build_default_registry()
    rule_cls = _make_rule_class("com.acme.demo.rule")
    [record] = PluginLoader(host_api_version="1.0").load(
        [_candidate(rule_cls, api_version="2.0")], registry
    )
    assert record.status is PluginStatus.INCOMPATIBLE
    assert registry.rule("com.acme.demo.rule") is None


def test_disabled_plugin_is_skipped() -> None:
    registry = build_default_registry()
    rule_cls = _make_rule_class("com.acme.demo.rule")
    loader = PluginLoader(disabled_ids={"com.acme.demo"})
    [record] = loader.load([_candidate(rule_cls)], registry)
    assert record.status is PluginStatus.DISABLED
    assert registry.rule("com.acme.demo.rule") is None


def test_network_plugin_blocked_when_offline_locked() -> None:
    registry = build_default_registry()
    rule_cls = _make_rule_class("com.acme.demo.rule")
    [record] = PluginLoader(offline_locked=True).load(
        [_candidate(rule_cls, network=True)], registry
    )
    assert record.status is PluginStatus.BLOCKED


def test_network_plugin_allowed_when_not_offline_locked() -> None:
    registry = build_default_registry()
    rule_cls = _make_rule_class("com.acme.demo.net")
    [record] = PluginLoader(offline_locked=False).load(
        [_candidate(rule_cls, network=True)], registry
    )
    assert record.status is PluginStatus.ACTIVE


def test_duplicate_rule_id_rejected_but_plugin_stays_active() -> None:
    registry = build_default_registry()
    dup_id = registry.all_rules()[0].rule_id  # collide with a built-in
    rule_cls = _make_rule_class(dup_id)
    [record] = PluginLoader().load([_candidate(rule_cls)], registry)
    # The colliding component is rejected (built-in wins) but the plugin is not failed.
    assert record.status is PluginStatus.ACTIVE
    assert record.registered == ()


def test_component_load_exception_marks_failed() -> None:
    registry = build_default_registry()

    def boom() -> object:
        raise RuntimeError("import blew up")

    ref = EntryPointRef(name="broken", object_path="m:C", group=ENTRY_POINT_RULES)
    candidate = PluginCandidate(manifest=_manifest(), components=((ref, boom),))
    [record] = PluginLoader().load([candidate], registry)
    assert record.status is PluginStatus.FAILED
    assert "broken" in record.reason


def test_logger_is_notified_on_component_failure() -> None:
    events: list[tuple[str, dict[str, object]]] = []

    class _Logger:
        def debug(self, event: str, **ctx: object) -> None: ...
        def info(self, event: str, **ctx: object) -> None: ...
        def warning(self, event: str, **ctx: object) -> None:
            events.append((event, ctx))

        def error(self, event: str, **ctx: object) -> None: ...
        def exception(self, event: str, **ctx: object) -> None: ...
        def child(self, **ctx: object) -> Logger:
            return self

        def close(self) -> None: ...

    registry = build_default_registry()
    dup_id = registry.all_rules()[0].rule_id
    rule_cls = _make_rule_class(dup_id)
    PluginLoader(logger=_Logger()).load([_candidate(rule_cls)], registry)
    assert events and events[0][0] == "plugin_component_failed"


def test_registers_fixer_parser_exporter_and_schema() -> None:
    from importdoctor.constants import (
        ENTRY_POINT_EXPORTERS,
        ENTRY_POINT_FIXERS,
        ENTRY_POINT_PARSERS,
        ENTRY_POINT_SCHEMAS,
    )
    from importdoctor.domain.models.schema import Schema

    registry = build_default_registry()

    class _Fixer:
        rule_id = "com.acme.demo.fix"

    class _Parser:
        format_id = "acme-parquet"

    class _Exporter:
        format_id = "acme-sql"

    schema = Schema(schema_id="acme", name="acme-schema", version=1, columns=())

    class _SchemaProvider:
        def schemas(self) -> list[Schema]:
            return [schema]

    components = (
        (EntryPointRef("f", "m:F", ENTRY_POINT_FIXERS), lambda: _Fixer()),
        (EntryPointRef("p", "m:P", ENTRY_POINT_PARSERS), lambda: _Parser()),
        (EntryPointRef("e", "m:E", ENTRY_POINT_EXPORTERS), lambda: _Exporter()),
        (EntryPointRef("s", "m:S", ENTRY_POINT_SCHEMAS), lambda: _SchemaProvider()),
    )
    candidate = PluginCandidate(manifest=_manifest(), components=components)
    [record] = PluginLoader().load([candidate], registry)
    assert record.status is PluginStatus.ACTIVE
    assert registry.fixer_for("com.acme.demo.fix") is not None
    assert registry.parser_for("acme-parquet") is not None
    assert registry.exporter_for("acme-sql") is not None


def test_registers_bare_schema_without_provider() -> None:
    from importdoctor.constants import ENTRY_POINT_SCHEMAS
    from importdoctor.domain.models.schema import Schema

    registry = build_default_registry()
    schema = Schema(schema_id="bare", name="bare-schema", version=1, columns=())
    ref = EntryPointRef("s", "m:S", ENTRY_POINT_SCHEMAS)
    candidate = PluginCandidate(manifest=_manifest(), components=((ref, lambda: schema),))
    [record] = PluginLoader().load([candidate], registry)
    assert record.status is PluginStatus.ACTIVE


# --- discover_installed (injected seams) ----------------------------------------------------


def test_discover_installed_builds_candidates() -> None:
    manifest_text = (
        'id="com.acme.demo"\nname="Demo"\nversion="1.0.0"\napi_version="1.0"\n'
        'author="Me"\ndescription="d"\n'
    )
    eps = [
        EntryPointLike(
            name="demo_rule",
            group=ENTRY_POINT_RULES,
            dist_name="acme-demo",
            load=lambda: _make_rule_class("com.acme.demo.rule"),
        )
    ]
    candidates, invalid = discover_installed(
        entry_points_fn=lambda: eps,
        manifest_reader=lambda dist: manifest_text if dist == "acme-demo" else None,
    )
    assert invalid == []
    assert len(candidates) == 1
    assert candidates[0].manifest.id == "com.acme.demo"
    assert candidates[0].components[0][0].group == ENTRY_POINT_RULES


def test_discover_installed_flags_missing_manifest() -> None:
    eps = [EntryPointLike(name="r", group=ENTRY_POINT_RULES, dist_name="acme-demo")]
    candidates, invalid = discover_installed(
        entry_points_fn=lambda: eps,
        manifest_reader=lambda dist: None,
    )
    assert candidates == []
    assert invalid[0].status is PluginStatus.INVALID
    assert "No plugin.toml" in invalid[0].reason


def test_discover_installed_flags_malformed_manifest() -> None:
    eps = [EntryPointLike(name="r", group=ENTRY_POINT_RULES, dist_name="acme-demo")]
    candidates, invalid = discover_installed(
        entry_points_fn=lambda: eps,
        manifest_reader=lambda dist: "id = = broken",
    )
    assert candidates == []
    assert invalid[0].status is PluginStatus.INVALID


def test_discover_then_load_end_to_end() -> None:
    manifest_text = (
        'id="com.acme.demo"\nname="Demo"\nversion="1.0.0"\napi_version="1.0"\n'
        'author="Me"\ndescription="d"\n'
    )
    eps = [
        EntryPointLike(
            name="demo_rule",
            group=ENTRY_POINT_RULES,
            dist_name="acme-demo",
            load=lambda: _make_rule_class("com.acme.demo.e2e"),
        )
    ]
    candidates, _ = discover_installed(
        entry_points_fn=lambda: eps, manifest_reader=lambda dist: manifest_text
    )
    registry = build_default_registry()
    records = PluginLoader().load(candidates, registry)
    assert records[0].status is PluginStatus.ACTIVE
    assert registry.rule("com.acme.demo.e2e") is not None


def test_manifest_missing_required_field_raises_plugin_error() -> None:
    with pytest.raises(PluginError):
        parse_manifest('name = "x"')  # missing id/version/etc.


def test_discover_installed_default_seams_are_safe() -> None:
    # With no plugin distributions installed, the real importlib.metadata paths yield nothing
    # rather than raising (exercises the default entry_points + manifest-reader branches).
    candidates, invalid = discover_installed()
    assert candidates == []
    assert invalid == []


def test_default_manifest_reader_handles_missing_and_present_dist() -> None:
    from importdoctor.infrastructure.registry.plugin_loader import _default_manifest_reader

    assert _default_manifest_reader("no-such-distribution-xyz") is None
    # An installed distribution that ships no plugin.toml also returns None (not an error).
    assert _default_manifest_reader("importdoctor") is None


def test_default_collect_entry_points_reads_real_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as md

    from importdoctor.infrastructure.registry import plugin_loader as mod

    class _Dist:
        name = "acme-demo"

    class _EP:
        def __init__(self, group: str) -> None:
            self.name = "demo_rule"
            self.value = "id_demo.rule:R"
            self.group = group
            self.dist = _Dist()

        def load(self) -> object:
            return object()

    def fake_entry_points(*, group: str) -> list[_EP]:
        return [_EP(group)] if group == ENTRY_POINT_RULES else []

    monkeypatch.setattr(md, "entry_points", fake_entry_points)
    collected = mod._collect_entry_points(None)
    assert [ep.dist_name for ep in collected] == ["acme-demo"]
    assert collected[0].group == ENTRY_POINT_RULES
    assert callable(collected[0].load)


def test_default_manifest_reader_reads_and_handles_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as md

    from importdoctor.infrastructure.registry.plugin_loader import _default_manifest_reader

    class _FoundDist:
        def read_text(self, name: str) -> str | None:
            return "id=1" if name == "plugin.toml" else None

    class _RaisingDist:
        def read_text(self, name: str) -> str | None:
            raise FileNotFoundError(name)

    monkeypatch.setattr(md, "distribution", lambda _n: _FoundDist())
    assert _default_manifest_reader("acme-demo") == "id=1"

    monkeypatch.setattr(md, "distribution", lambda _n: _RaisingDist())
    assert _default_manifest_reader("acme-demo") is None
