"""UI layer (PySide6). Depends only on application/domain; contains no business logic.

Module 20 lands the Qt-free foundation of the design system (theme tokens + QSS rendering). The
Qt-bound ``ThemeManager(QObject)`` and live ``QApplication`` styling arrive with the UI shell
(Phase 5), when PySide6 is a build dependency. See ``docs/RECONCILIATIONS.md`` #14.
"""
