"""Console entry point: ``python -m importdoctor`` launches the desktop app."""

from __future__ import annotations

import sys

from importdoctor.main import run

if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(run(sys.argv))
