# Notifications

**Document:** 05-ui-ux/09-notifications.md
**Status:** Draft v1.0 (thin-spec, implemented Module 33)
**Last updated:** 2026-08-03
**Related:** [02-design-system-and-theming.md](02-design-system-and-theming.md), [05-accessibility.md](05-accessibility.md), [../RECONCILIATIONS.md](../RECONCILIATIONS.md)

## Purpose

A lightweight, in-process toast system for transient feedback (success / info / warning / error).
Local only — no network, no external notification service. Thin-spec module — recorded in
[`../RECONCILIATIONS.md`](../RECONCILIATIONS.md) (#15).

## Model

- `NotificationLevel` — SUCCESS / INFO / WARNING / ERROR.
- `NotificationCenter` (`ui/views/notifications.py`) — `notify(level, message, *, timeout_ms=None)`
  appends a styled toast that auto-dismisses after the timeout; emits `notified(level, message)`;
  `active_count()` exposes the live toast count.

## Accessibility

Each toast's text is prefixed with its level ("Error: …") and styled via the severity object names
from the design system (`SeverityError` / `SeverityWarning` / `SeverityInfo`), so meaning never
depends on color alone (per [05-accessibility.md](05-accessibility.md)).

## Out of scope (future)

Action buttons on toasts, a persistent notification log/center, positioning/animation, and
de-duplication of repeated messages are deferred.
