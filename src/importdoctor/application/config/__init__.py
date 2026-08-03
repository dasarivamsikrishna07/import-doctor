"""Typed configuration facade, central defaults, and versioned migrations."""

from importdoctor.application.config.defaults import CONFIG_VERSION, DEFAULTS
from importdoctor.application.config.migrations import migrate
from importdoctor.application.config.settings import Settings

__all__ = ["CONFIG_VERSION", "DEFAULTS", "Settings", "migrate"]
