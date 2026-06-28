"""Application layer: use-case services and orchestration.

Depends only on :mod:`importdoctor.domain` (models + ports); never imports infrastructure,
the UI, or Qt. Concrete adapters are injected by the composition root.
"""

from __future__ import annotations
