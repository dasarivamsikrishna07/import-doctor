"""The pure domain core of Import Doctor.

This package and everything under it may import **only** the Python standard library and
``typing`` — no Qt, pandas, pyarrow, openpyxl, xlrd, ijson, lxml, or any file/network I/O.
The constraint is enforced by import-linter (see ``.importlinter``) and exists so the most
valuable logic is deterministic, fast to test, and insulated from third-party churn
(see ``docs/02-architecture/02-domain-model.md`` §2).
"""

from __future__ import annotations
