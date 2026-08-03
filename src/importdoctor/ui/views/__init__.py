"""View widgets (QWidget subclasses). Render state; emit intent. No business logic."""

from importdoctor.ui.views.dashboard_view import DashboardView
from importdoctor.ui.views.health_panel import HealthPanel

__all__ = ["DashboardView", "HealthPanel"]
