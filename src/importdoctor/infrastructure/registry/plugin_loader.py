"""Plugin loader: discover → validate → check compat → load → register, with failure isolation.

Implements the lifecycle from ``docs/04-plugins/03-plugin-lifecycle-and-security.md`` §1-§2 at the
scope wired today (no UI, no per-run isolation harness yet): entry-point discovery via
``importlib.metadata`` for the five locked groups, manifest validation and ``api_version`` compat
via the SDK, offline-permission enforcement, and guarded registration into the ``RuleRegistry``.

**Failure isolation is the core invariant:** a failure at any stage marks *this* plugin and never
aborts the others or the host. Built-ins win id collisions (a plugin's colliding contribution is
rejected; its other contributions still register).

Discovery is injectable (``entry_points_fn`` / ``manifest_reader``) so the pipeline is unit-tested
without installing real distributions.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum

from importdoctor.constants import (
    ENTRY_POINT_EXPORTERS,
    ENTRY_POINT_FIXERS,
    ENTRY_POINT_PARSERS,
    ENTRY_POINT_RULES,
    ENTRY_POINT_SCHEMAS,
)
from importdoctor.domain.errors import PluginError
from importdoctor.domain.ports import Logger, RuleRegistry
from importdoctor.sdk.manifest import EntryPointRef, PluginManifest, parse_manifest
from importdoctor.sdk.version import API_VERSION, compatible

_ALL_GROUPS = (
    ENTRY_POINT_RULES,
    ENTRY_POINT_FIXERS,
    ENTRY_POINT_PARSERS,
    ENTRY_POINT_EXPORTERS,
    ENTRY_POINT_SCHEMAS,
)


class PluginStatus(Enum):
    """Terminal load state for a discovered plugin (mirrors the lifecycle state machine §3)."""

    ACTIVE = "active"
    INVALID = "invalid"  # manifest missing/malformed
    INCOMPATIBLE = "incompatible"  # api_version mismatch
    FAILED = "failed"  # load/init/register error
    DISABLED = "disabled"  # user-disabled (persisted)
    BLOCKED = "blocked"  # declared a denied capability (e.g. network while offline-locked)


@dataclass(frozen=True)
class PluginRecord:
    """The outcome of processing one plugin, for the Plugin Manager UI and logs."""

    plugin_id: str
    name: str
    version: str
    status: PluginStatus
    reason: str = ""
    registered: tuple[str, ...] = ()


@dataclass(frozen=True)
class PluginCandidate:
    """A discovered plugin: its validated manifest and per-component loader thunks.

    Each component pairs its declared :class:`EntryPointRef` with a zero-arg callable that imports
    and returns the contributed object (a class or instance).
    """

    manifest: PluginManifest
    components: tuple[tuple[EntryPointRef, Callable[[], object]], ...] = ()


class PluginLoader:
    """Validates and registers plugin candidates into a :class:`RuleRegistry`.

    Args:
        host_api_version: The host's SDK contract version used for compat checks.
        offline_locked: If True (default), a plugin declaring ``network = true`` is blocked.
        disabled_ids: Plugin ids the user has disabled (not loaded).
        logger: Optional logger for isolated-failure reporting (local only).
    """

    def __init__(
        self,
        *,
        host_api_version: str = API_VERSION,
        offline_locked: bool = True,
        disabled_ids: Iterable[str] = (),
        logger: Logger | None = None,
    ) -> None:
        self._host_api_version = host_api_version
        self._offline_locked = offline_locked
        self._disabled = frozenset(disabled_ids)
        self._log = logger

    def load(
        self,
        candidates: Sequence[PluginCandidate],
        registry: RuleRegistry,
    ) -> list[PluginRecord]:
        """Process each candidate into the registry; return one record per candidate."""
        return [self._load_one(candidate, registry) for candidate in candidates]

    def _load_one(self, candidate: PluginCandidate, registry: RuleRegistry) -> PluginRecord:
        manifest = candidate.manifest

        def record(
            status: PluginStatus, reason: str = "", registered: tuple[str, ...] = ()
        ) -> PluginRecord:
            return PluginRecord(
                plugin_id=manifest.id,
                name=manifest.name,
                version=manifest.version,
                status=status,
                reason=reason,
                registered=registered,
            )

        if manifest.id in self._disabled:
            return record(PluginStatus.DISABLED, "Disabled by the user.")
        if not compatible(manifest.api_version, self._host_api_version):
            return record(
                PluginStatus.INCOMPATIBLE,
                f"Needs API {manifest.api_version}; host provides {self._host_api_version}.",
            )
        if manifest.permissions.network and self._offline_locked:
            return record(
                PluginStatus.BLOCKED,
                "Declares network access, which is blocked by the offline guarantee.",
            )

        registered: list[str] = []
        for ref, loader in candidate.components:
            try:
                self._register_component(ref, loader, registry)
            except PluginError as exc:
                # Id collision or a bad contribution: reject THIS component, keep the rest.
                self._warn(manifest.id, ref.name, exc)
            except Exception as exc:
                self._warn(manifest.id, ref.name, exc)
                return record(
                    PluginStatus.FAILED,
                    f"Failed to load component '{ref.name}': {exc}",
                    tuple(registered),
                )
            else:
                registered.append(ref.name)
        return record(PluginStatus.ACTIVE, registered=tuple(registered))

    def _register_component(
        self,
        ref: EntryPointRef,
        loader: Callable[[], object],
        registry: RuleRegistry,
    ) -> None:
        obj = loader()
        instance = obj() if isinstance(obj, type) else obj
        if ref.group == ENTRY_POINT_RULES:
            registry.register_rule(instance)  # type: ignore[arg-type]
        elif ref.group == ENTRY_POINT_FIXERS:
            registry.register_fixer(instance)  # type: ignore[arg-type]
        elif ref.group == ENTRY_POINT_PARSERS:
            registry.register_parser(instance)  # type: ignore[arg-type]
        elif ref.group == ENTRY_POINT_EXPORTERS:
            registry.register_exporter(instance)  # type: ignore[arg-type]
        elif ref.group == ENTRY_POINT_SCHEMAS:
            self._register_schemas(instance, registry)
        else:  # pragma: no cover - groups are constrained by manifest validation
            raise PluginError(f"Unknown entry-point group: {ref.group}")

    @staticmethod
    def _register_schemas(instance: object, registry: RuleRegistry) -> None:
        provider = getattr(instance, "schemas", None)
        schemas = provider() if callable(provider) else (instance,)
        for schema in schemas:
            registry.register_schema(schema)  # type: ignore[arg-type]

    def _warn(self, plugin_id: str, component: str, exc: Exception) -> None:
        if self._log is not None:
            self._log.warning(
                "plugin_component_failed",
                plugin_id=plugin_id,
                component=component,
                error=str(exc),
            )


# --- installed-distribution discovery -------------------------------------------------------

# Duck-typed entry point: importlib.metadata.EntryPoint satisfies this (name/group/load + dist).
EntryPointsFn = Callable[[], Iterable["_EntryPointLike"]]
ManifestReader = Callable[[str], str | None]


@dataclass
class _EntryPointLike:
    name: str
    group: str
    dist_name: str
    load: Callable[[], object] = field(default=lambda: None)


def discover_installed(
    *,
    entry_points_fn: EntryPointsFn | None = None,
    manifest_reader: ManifestReader | None = None,
) -> tuple[list[PluginCandidate], list[PluginRecord]]:
    """Discover installed plugins across the five entry-point groups.

    Returns valid candidates plus ``INVALID`` records for distributions whose ``plugin.toml`` is
    missing or malformed. Both seams are injectable for testing.
    """
    eps = _collect_entry_points(entry_points_fn)
    read_manifest = manifest_reader or _default_manifest_reader
    candidates: list[PluginCandidate] = []
    invalid: list[PluginRecord] = []
    for dist_name, entry_points in _group_by_distribution(eps).items():
        text = read_manifest(dist_name)
        if text is None:
            invalid.append(_invalid_record(dist_name, "No plugin.toml found."))
            continue
        try:
            manifest = parse_manifest(text)
        except PluginError as exc:
            invalid.append(_invalid_record(dist_name, exc.user_message))
            continue
        components = tuple((_ref(ep), ep.load) for ep in entry_points)
        candidates.append(PluginCandidate(manifest=manifest, components=components))
    return candidates, invalid


def _collect_entry_points(entry_points_fn: EntryPointsFn | None) -> list[_EntryPointLike]:
    if entry_points_fn is not None:
        return list(entry_points_fn())
    from importlib.metadata import entry_points

    collected: list[_EntryPointLike] = []
    for group in _ALL_GROUPS:
        for ep in entry_points(group=group):
            dist = ep.dist
            dist_name = dist.name if dist is not None else ep.value
            collected.append(
                _EntryPointLike(
                    name=ep.name,
                    group=group,
                    dist_name=dist_name,
                    load=ep.load,
                )
            )
    return collected


def _default_manifest_reader(dist_name: str) -> str | None:
    from importlib.metadata import PackageNotFoundError, distribution

    try:
        dist = distribution(dist_name)
    except PackageNotFoundError:
        return None
    for candidate in ("plugin.toml", f"{dist_name}/plugin.toml"):
        try:
            text = dist.read_text(candidate)
        except (FileNotFoundError, OSError):
            text = None
        if text is not None:
            return text
    return None


def _group_by_distribution(
    eps: Iterable[_EntryPointLike],
) -> dict[str, list[_EntryPointLike]]:
    grouped: dict[str, list[_EntryPointLike]] = {}
    for ep in eps:
        grouped.setdefault(ep.dist_name, []).append(ep)
    return grouped


def _ref(ep: _EntryPointLike) -> EntryPointRef:
    return EntryPointRef(name=ep.name, object_path="", group=ep.group)


def _invalid_record(dist_name: str, reason: str) -> PluginRecord:
    return PluginRecord(
        plugin_id=dist_name,
        name=dist_name,
        version="",
        status=PluginStatus.INVALID,
        reason=reason,
    )
