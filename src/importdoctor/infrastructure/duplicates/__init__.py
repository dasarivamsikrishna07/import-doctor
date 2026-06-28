"""Duplicate-detection engine (exact tier; fuzzy tier is a documented future extension)."""

from __future__ import annotations

from importdoctor.infrastructure.duplicates.exact_detector import ExactDuplicateDetector
from importdoctor.infrastructure.duplicates.normalize import composite_key, normalize

__all__ = ["ExactDuplicateDetector", "composite_key", "normalize"]
