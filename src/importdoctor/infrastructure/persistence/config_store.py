"""``FileConfigStore``: a JSON, filesystem-backed :class:`ConfigStore` adapter.

The configuration doc specifies a ``QSettings``-backed store, but ``QSettings`` requires QtCore,
which is a UI-layer dependency the headless engine must not pull in (config is read by non-UI
subsystems such as recent lists and health weights). This adapter honors the *port* (the real
contract) with a Qt-free JSON store: atomic writes (temp + fsync + replace), safe-default reads,
and prefix-scoped key listing. A ``QSettings`` adapter implementing the same port lands with the
UI layer. See ``docs/02-architecture/10-configuration.md`` and ``docs/RECONCILIATIONS.md`` #13.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import cast

_TRUE_TOKENS = frozenset({"1", "true", "yes", "on"})


class FileConfigStore:
    """Filesystem :class:`~importdoctor.domain.ports.ConfigStore` implementation (JSON).

    Values are held in memory and flushed to ``path`` atomically. A corrupt config file is set
    aside (``<name>.corrupt``) and the store starts empty so the app always launches (spec §9).
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._data: dict[str, object] = self._load()

    def _load(self) -> dict[str, object]:
        if not self._path.is_file():
            return {}
        try:
            parsed = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._quarantine_corrupt()
            return {}
        if not isinstance(parsed, dict):
            self._quarantine_corrupt()
            return {}
        return parsed

    def _quarantine_corrupt(self) -> None:
        backup = self._path.with_suffix(self._path.suffix + ".corrupt")
        try:
            os.replace(self._path, backup)
        except OSError:  # pragma: no cover - best-effort; never blocks startup
            pass

    # --- typed reads (safe defaults on missing/invalid) --------------------------------------

    def get_str(self, key: str, default: str = "") -> str:
        value = self._data.get(key, default)
        return value if isinstance(value, str) else default

    def get_int(self, key: str, default: int = 0) -> int:
        value = self._data.get(key, default)
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return value
        try:
            return int(cast("str", value))
        except (TypeError, ValueError):
            return default

    def get_float(self, key: str, default: float = 0.0) -> float:
        value = self._data.get(key, default)
        if isinstance(value, bool):
            return default
        if isinstance(value, (int, float)):
            return float(value)
        try:
            return float(cast("str", value))
        except (TypeError, ValueError):
            return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self._data.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            return value.strip().lower() in _TRUE_TOKENS
        return default

    def get_json(self, key: str, default: object = None) -> object:
        return self._data.get(key, default)

    # --- writes ------------------------------------------------------------------------------

    def set(self, key: str, value: object) -> None:
        self._data[key] = value
        self.sync()

    def remove(self, key: str) -> None:
        if key in self._data:
            del self._data[key]
            self.sync()

    def contains(self, key: str) -> bool:
        return key in self._data

    def keys(self, prefix: str = "") -> tuple[str, ...]:
        return tuple(sorted(k for k in self._data if k.startswith(prefix)))

    def sync(self) -> None:
        """Flush the in-memory config to disk atomically."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.parent / f".importdoctor-{uuid.uuid4().hex}.tmp"
        payload = json.dumps(self._data, ensure_ascii=False, indent=2, sort_keys=True).encode(
            "utf-8"
        )
        committed = False
        try:
            with tmp.open("wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self._path)
            committed = True
        finally:
            if not committed:
                tmp.unlink(missing_ok=True)


def new_install_id() -> str:
    """Generate a local-only install id (never transmitted; for log correlation)."""
    return uuid.uuid4().hex
