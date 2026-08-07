"""Composition root (Module 40): build every adapter/service and launch the app.

This is the ONLY place concrete infrastructure is wired to services and the UI (manual
constructor injection, no DI framework). Split into small, testable ``build_*`` functions plus a
thin :func:`run` that launches Qt — so the wiring can be unit-tested headlessly without starting
the GUI. See ``docs/02-architecture/04-dependency-injection.md``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # Qt stays out of the import graph until run() actually launches the GUI.
    from importdoctor.ui.themes.theme_manager import ThemeManager

from importdoctor.application.config.migrations import migrate
from importdoctor.application.config.settings import Settings
from importdoctor.application.reporting.markdown_report_renderer import MarkdownReportRenderer
from importdoctor.application.reporting.report_service import ReportService
from importdoctor.application.services.duplicate_service import DuplicateService
from importdoctor.application.services.export_service import ExportService
from importdoctor.application.services.health_service import HealthService
from importdoctor.application.services.import_service import ImportService
from importdoctor.application.services.license_service import LicenseService
from importdoctor.application.services.normalization_service import NormalizationService
from importdoctor.application.services.recovery_service import RecoveryService
from importdoctor.application.services.rule_config_service import RuleConfigService
from importdoctor.application.services.schema_service import SchemaService
from importdoctor.application.services.session_service import SessionService
from importdoctor.application.services.template_service import TemplateService
from importdoctor.application.services.validation_service import ValidationService
from importdoctor.constants import APP_NAME, SUPPORT_EMAIL
from importdoctor.domain.ports import RuleRegistry
from importdoctor.infrastructure.dataset.arrow_dataset import ArrowDatasetFactory
from importdoctor.infrastructure.duplicates.exact_detector import ExactDuplicateDetector
from importdoctor.infrastructure.licensing.validator import load_license_file
from importdoctor.infrastructure.logging.file_logger import RotatingFileLogger, build_file_logger
from importdoctor.infrastructure.persistence.app_lock import AppLock
from importdoctor.infrastructure.persistence.config_store import FileConfigStore
from importdoctor.infrastructure.persistence.journal import NdjsonJournal
from importdoctor.infrastructure.persistence.session_store import (
    FileSessionStore,
    compute_sha256,
)
from importdoctor.infrastructure.registry import (
    PluginLoader,
    build_default_registry,
    discover_installed,
)
from importdoctor.infrastructure.reporting.report_writer import AtomicReportWriter
from importdoctor.infrastructure.templates.builtin_catalog import BuiltinTemplateCatalog


@dataclass
class Services:
    """The wired application services + shared adapters (the app's object graph)."""

    config: FileConfigStore
    settings: Settings
    logger: RotatingFileLogger
    registry: RuleRegistry
    dataset_factory: ArrowDatasetFactory
    imports: ImportService
    validation: ValidationService
    health: HealthService
    export: ExportService
    duplicates: DuplicateService
    reports: ReportService
    rule_config: RuleConfigService
    templates: TemplateService
    normalization: NormalizationService
    sessions: SessionService
    recovery: RecoveryService
    licenses: LicenseService
    plugin_records: tuple[object, ...]


def build_services(*, data_dir: str | Path, log_dir: str | Path) -> Services:
    """Construct the full service graph rooted at ``data_dir`` / ``log_dir`` (no Qt)."""
    data = Path(data_dir)
    data.mkdir(parents=True, exist_ok=True)

    config = FileConfigStore(data / "config.json")
    migrate(config)
    settings = Settings(config)
    logger = build_file_logger(log_dir, settings.log_level.upper(), redact_paths=True)

    registry = build_default_registry()
    candidates, invalid = discover_installed()
    loader = PluginLoader(disabled_ids=settings.disabled_plugins, logger=logger)
    active = loader.load(candidates, registry)
    plugin_records = (*active, *invalid)

    dataset_factory = ArrowDatasetFactory()
    imports = ImportService(registry, dataset_factory)
    validation = ValidationService(registry)
    health = HealthService(config)
    export = ExportService(registry)
    duplicates = DuplicateService(ExactDuplicateDetector())
    reports = ReportService([MarkdownReportRenderer()], AtomicReportWriter())
    rule_config = RuleConfigService(registry, settings)
    normalization = NormalizationService()
    templates = TemplateService(BuiltinTemplateCatalog(), SchemaService(), normalization)

    store = FileSessionStore(data)
    sessions = SessionService(store, imports, source_hasher=compute_sha256)
    recovery = RecoveryService(
        AppLock(data / "app.lock"), NdjsonJournal(data / "journal.ndjson"), store, sessions
    )

    # Free unless a signed licence sits beside the settings. Verification is local arithmetic on
    # bytes the customer already has -- no server, no activation call, so the offline guarantee
    # survives being a paid product. A bad or absent licence resolves to Free rather than
    # blocking anyone from opening their own data.
    check = load_license_file(data / "license.lic")
    licenses = LicenseService(check.license)
    if check.reason:
        logger.warning("license.rejected", reason=check.reason)

    logger.info("app.services_built", plugins=len(active), plugin_errors=len(invalid))
    return Services(
        config=config,
        settings=settings,
        logger=logger,
        registry=registry,
        dataset_factory=dataset_factory,
        imports=imports,
        validation=validation,
        health=health,
        export=export,
        duplicates=duplicates,
        reports=reports,
        rule_config=rule_config,
        templates=templates,
        normalization=normalization,
        sessions=sessions,
        recovery=recovery,
        licenses=licenses,
        plugin_records=plugin_records,
    )


def warm_up(services: Services) -> None:
    """Initialize heavy C extensions (pyarrow, charset-normalizer) on the MAIN thread.

    Touching these libraries for the first time from a Qt worker thread can deadlock in some
    environments (notably WSL2). Exercising the full parse+validate path once on the main thread
    at startup initializes their thread-local state, so subsequent worker-thread parses are safe.
    Cheap (a tiny in-memory CSV) and harmless on every platform.
    """
    import tempfile

    tmp = Path(tempfile.gettempdir()) / "importdoctor-warmup.csv"
    try:
        tmp.write_text("a,b\n1,2\n", encoding="utf-8")
        result = services.imports.open(str(tmp))
        services.validation.validate(result.dataset)
    except Exception as exc:
        services.logger.warning("warmup.failed", error=str(exc))
    finally:
        tmp.unlink(missing_ok=True)


def resolve_app_version() -> str:
    """Best-effort installed package version (for report provenance); ``0.0.0`` if unknown."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("importdoctor")
    except PackageNotFoundError:
        return "0.0.0"


_APP_DIR_NAME = APP_NAME.replace(" ", "")


def default_data_dir() -> Path:
    """OS user-data directory for Import Doctor (recovery/sessions/config).

    Each platform's own convention, per ``docs/02-architecture/07-error-handling-and-logging.md``.
    XDG paths were used everywhere, which put a Unix-style hidden ``.local`` directory in the
    Windows user profile: outside the AppData tree that backup and roaming policy target, and
    not where the documentation told support staff to look.
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / _APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / _APP_DIR_NAME
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(Path.home(), ".local", "share")
    return Path(base) / _APP_DIR_NAME


def default_log_dir() -> Path:
    """OS user log directory for Import Doctor."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / _APP_DIR_NAME / "logs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / _APP_DIR_NAME
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(Path.home(), ".local", "state")
    return Path(base) / _APP_DIR_NAME / "logs"


def _show_preferences(window: object, settings: Settings, themes: ThemeManager) -> None:
    """Open Preferences and re-render the theme so a change is visible straight away.

    Re-rendering matters for more than the colour scheme: the UI font scale is baked into the
    stylesheet, so without this a user who enlarged the text would see nothing change.
    """
    from PySide6.QtWidgets import QDialog, QWidget

    from importdoctor.ui.dialogs.preferences_dialog import PreferencesDialog

    parent = window if isinstance(window, QWidget) else None
    if PreferencesDialog(settings, parent).exec() == QDialog.DialogCode.Accepted:
        themes.apply_from_settings()


def _show_error(window: object, message: str) -> None:
    """Put a failed operation in front of the user, naming where to get help."""
    from PySide6.QtWidgets import QMessageBox, QWidget

    parent = window if isinstance(window, QWidget) else None
    QMessageBox.warning(
        parent,
        "That did not work",
        f"{message}\n\nIf this keeps happening, contact {SUPPORT_EMAIL} and quote the "
        "version shown in Help → About.",
    )


def _show_license(window: object, services: Services, path: Path) -> None:
    """Open the licence dialog and install anything the user successfully activates."""
    from PySide6.QtWidgets import QWidget

    from importdoctor.ui.dialogs.license_dialog import LicenseDialog

    parent = window if isinstance(window, QWidget) else None
    from importdoctor.infrastructure.licensing.validator import verify_key_text

    def verify(text: str) -> tuple[object, bool, str]:
        check = verify_key_text(text)
        return check.license, check.accepted, check.reason

    dialog = LicenseDialog(services.licenses.license, path, verify, parent)  # type: ignore[arg-type]
    dialog.exec()
    if dialog.activated_license is not None:
        services.licenses.set_license(dialog.activated_license)


def run(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - launches the GUI
    """Build the app, wire the UI to the engine, and run the Qt event loop.

    Pass ``--check`` (e.g. to smoke-test a packaged build) to construct and show the window, then
    exit 0 immediately without entering the event loop.
    """
    args = list(argv) if argv is not None else []
    self_check = "--check" in args
    services = build_services(data_dir=default_data_dir(), log_dir=default_log_dir())
    warm_up(services)  # initialize heavy C extensions on the main thread (safe worker parses)

    # Imported lazily so headless builders/tests never import Qt.
    from importdoctor.ui.app.application import ImportDoctorApp
    from importdoctor.ui.app.main_window import MainWindow
    from importdoctor.ui.app.workspace_controller import WorkspaceController

    app = ImportDoctorApp(argv, services.settings)
    window = MainWindow()
    window.set_app_version(resolve_app_version())
    window.dashboard.set_recent(list(services.sessions.recent()))

    controller = WorkspaceController(
        window=window,
        data_grid=window.data_grid,
        validation_view=window.validation,
        diff_view=window.diff_view,
        duplicate_review=window.duplicates_view,
        rule_manager=window.rules_view,
        mapping_view=window.mapping_view,
        quality_view=window.quality_view,
        imports=services.imports,
        validation=services.validation,
        health=services.health,
        export=services.export,
        duplicates=services.duplicates,
        reports=services.reports,
        rule_config=services.rule_config,
        sessions=services.sessions,
        recovery=services.recovery,
        templates=services.templates,
        normalization=services.normalization,
        registry=services.registry,
        tasks=window.tasks,
        navigate=window.show_screen,
        app_version=resolve_app_version(),
        auto_validate=services.settings.validate_on_open,
    )
    window.openRequested.connect(lambda: controller.prompt_open())
    window.openPathRequested.connect(controller.prompt_open)
    window.reopenWithOptionsRequested.connect(controller.reopen_with_options)
    window.exportRequested.connect(controller.prompt_export)
    window.exportReportRequested.connect(controller.prompt_export_report)
    window.undoRequested.connect(controller.undo)
    window.redoRequested.connect(controller.redo)
    window.findDuplicatesRequested.connect(controller.prompt_find_duplicates)
    window.prepareForSystemRequested.connect(controller.prompt_choose_template)
    window.normalizeHeadersRequested.connect(controller.normalize_headers)
    window.saveSessionRequested.connect(controller.prompt_save_session)
    window.openSessionRequested.connect(controller.prompt_open_session)
    window.preferencesRequested.connect(
        lambda: _show_preferences(window, services.settings, app.theme_manager)
    )
    window.licenseRequested.connect(
        lambda: _show_license(window, services, default_data_dir() / "license.lic")
    )
    controller.undoRedoChanged.connect(window.set_undo_redo_enabled)
    controller.sessionSaved.connect(
        lambda _p: window.dashboard.set_recent(list(services.sessions.recent()))
    )
    controller.statusChanged.connect(window.statusBar().showMessage)
    # errorRaised had no listener at all: a failed import produced a status-bar line that
    # scrolled away and nothing else. Put it in front of the user, with somewhere to take it.
    controller.errorRaised.connect(lambda message: _show_error(window, message))

    recovery_status = services.recovery.poll()
    if recovery_status.recoverable:
        services.logger.info(
            "recovery.available", transactions=recovery_status.recovered_transactions
        )

    window.show()
    if self_check:
        # Packaged-build smoke test: construction + theme + wiring all succeeded; exit cleanly.
        window.close()
        services.recovery.finish()
        services.logger.close()
        return 0
    if recovery_status.recoverable:
        controller.offer_recovery(recovery_status)  # prompt to restore prior-crash work
    try:
        return app.exec()
    finally:
        controller.finish_recovery()  # clean exit: drop recovery artifacts + release the lock
        services.logger.close()
