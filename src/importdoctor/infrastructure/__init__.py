"""Infrastructure adapters.

Concrete implementations of the domain ports. This is the only layer permitted to import
heavy third-party libraries (pyarrow, pandas, openpyxl, xlrd, ijson, lxml,
charset-normalizer). It depends inward on :mod:`importdoctor.domain` and never on the
application or UI layers.
"""

from __future__ import annotations
