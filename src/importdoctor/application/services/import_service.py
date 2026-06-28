"""Import use case: detect a file's format, parse it, and return a :class:`ParseResult`.

Qt-free; depends only on domain ports (a :class:`RuleRegistry` for parser lookup and a
:class:`DatasetFactory` for the sink). The Qt worker that runs this off the UI thread lives
in the ui layer.
"""

from __future__ import annotations

from importdoctor.application.tasks.cancellation import NullCancellationToken
from importdoctor.domain.errors import UnsupportedFormatError
from importdoctor.domain.models.parsing import ParseResult
from importdoctor.domain.models.session import ParseOptions
from importdoctor.domain.ports import (
    CancellationToken,
    DatasetFactory,
    Parser,
    ProgressFn,
    RuleRegistry,
)


class ImportService:
    """Opens a source file into a :class:`Dataset` via the appropriate parser."""

    def __init__(self, registry: RuleRegistry, dataset_factory: DatasetFactory) -> None:
        self._registry = registry
        self._dataset_factory = dataset_factory

    def parser_for(self, path: str) -> Parser:
        """Return the parser that can handle ``path``.

        Raises:
            UnsupportedFormatError: If no registered parser accepts the file.
        """
        for parser in self._registry.all_parsers().values():
            if parser.can_parse(path):
                return parser
        raise UnsupportedFormatError(
            "This file type is not supported. Try exporting it to CSV first.",
            detail=path,
        )

    def open(
        self,
        path: str,
        options: ParseOptions | None = None,
        cancel: CancellationToken | None = None,
        on_progress: ProgressFn | None = None,
    ) -> ParseResult:
        """Detect format, parse ``path`` (streaming), and return the result."""
        parser = self.parser_for(path)
        sink = self._dataset_factory.new_sink()
        return parser.parse(
            path,
            options or ParseOptions(),
            sink,
            cancel or NullCancellationToken(),
            on_progress,
        )
