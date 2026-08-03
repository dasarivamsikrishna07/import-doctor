"""Author base classes (plugin SDK §5).

``BaseRule`` and ``BaseFixer`` are re-exported from the domain (built-ins already subclass them,
so plugins share the exact contract). ``BaseParser`` and ``BaseExporter`` are thin scaffolding
that set the ``api_version`` classvar and leave the port's core methods abstract — a plugin
parser/exporter implements the domain :class:`~importdoctor.domain.ports.Parser` /
:class:`~importdoctor.domain.ports.Exporter` protocol. Pure stdlib; no Qt, no heavy libs.
"""

from __future__ import annotations

import abc
from typing import ClassVar

from importdoctor.domain.rules.base import BaseFixer, BaseRule
from importdoctor.sdk.version import API_VERSION

__all__ = ["BaseExporter", "BaseFixer", "BaseParser", "BaseRule"]


class BaseParser(abc.ABC):
    """Author base for a streaming parser plugin (implements the ``Parser`` port).

    Subclasses must stream chunks, honor cancellation, and report progress. ``sniff`` and
    ``parse`` mirror the domain ``Parser`` protocol; keep them dependency-light.
    """

    parser_id: ClassVar[str]
    api_version: ClassVar[str] = API_VERSION
    formats: ClassVar[tuple[str, ...]] = ()

    @abc.abstractmethod
    def can_parse(self, path: str) -> bool:
        """Return True if this parser handles ``path`` (extension/magic-byte hint)."""


class BaseExporter(abc.ABC):
    """Author base for an exporter plugin (implements the ``Exporter`` port).

    Subclasses must stream output for large datasets and honor cancellation.
    """

    exporter_id: ClassVar[str]
    api_version: ClassVar[str] = API_VERSION
    fmt: ClassVar[str] = ""

    @abc.abstractmethod
    def supports(self, options: object) -> bool:
        """Return True if the given export options are supported by this exporter."""
