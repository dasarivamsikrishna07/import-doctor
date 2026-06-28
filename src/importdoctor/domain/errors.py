"""Typed domain exceptions.

Every error separates a ``user_message`` (plain language, actionable, safe to show in a
dialog) from an optional ``detail`` (technical, routed to the log only). The service
boundary maps these to UI dialogs and log entries — raw tracebacks are never shown to
users. See ``docs/02-architecture/07-error-handling-and-logging.md`` and
``docs/02-architecture/02-domain-model.md`` §15.
"""

from __future__ import annotations


class ImportDoctorError(Exception):
    """Base class for all Import Doctor domain errors.

    Args:
        user_message: Plain-language, actionable message safe to display to end users.
        detail: Optional technical detail routed to the log only (never shown to users).
    """

    def __init__(self, user_message: str, detail: str | None = None) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


class ParseError(ImportDoctorError):
    """A source file could not be parsed (malformed content, bad encoding, etc.)."""


class UnsupportedFormatError(ImportDoctorError):
    """No parser/exporter is available for the requested file format."""


class ValidationError(ImportDoctorError):
    """Invalid configuration or parameters supplied to a rule, schema, or service."""


class SchemaError(ImportDoctorError):
    """A schema is invalid, or a session/schema could not be (de)serialized."""


class FixError(ImportDoctorError):
    """A fix could not be applied or reverted (e.g. its target no longer exists)."""


class ExportError(ImportDoctorError):
    """A dataset could not be exported to the requested destination/format."""


class PluginError(ImportDoctorError):
    """A plugin failed to load, validate, or run (isolated so the app survives)."""


class SessionError(ImportDoctorError):
    """A session could not be saved, loaded, or restored (incompatible/corrupt data)."""


class OperationCancelled(ImportDoctorError):
    """A cooperative cancellation was requested; reported as a clean cancel, not a failure."""
