# Command Palette

**Document:** 05-ui-ux/07-command-palette.md
**Status:** Draft v1.0 (thin-spec, implemented Module 31)
**Last updated:** 2026-08-03
**Related:** [01-ui-architecture.md](01-ui-architecture.md), [04-keyboard-shortcuts.md](04-keyboard-shortcuts.md), [../RECONCILIATIONS.md](../RECONCILIATIONS.md)

## Purpose

A keyboard-first launcher (Ctrl+Shift+P) that lists every user-invokable action and runs it. It is
a thin surface over a single **command registry** that is the one source of truth for "what the app
can do", shared with the shortcut system (Module 30). Thin-spec module — recorded in
[`../RECONCILIATIONS.md`](../RECONCILIATIONS.md) (#15).

## Model

- `Command(command_id, label, default_sequence, handler)` — a stable id, a display label, an
  optional default key sequence, and a zero-arg handler. Defined in `ui/app/shortcuts.py` and
  reused by both the palette and the shortcut manager.
- `CommandRegistry` (`ui/app/command_router.py`) — `register`, `all_commands` (ordered by label),
  `get`, and `run(command_id) -> bool` which invokes the handler and emits `commandRun`.
- `CommandPalette` (`ui/views/command_palette.py`) — a search box + list bound to the registry;
  typing filters by label (case-insensitive substring), activating an item emits `commandChosen`
  and dispatches through the registry.

## Behavior

- Opening the palette (Ctrl+Shift+P, registered via the `ShortcutManager`) shows all commands.
- Selecting a command runs it and closes the palette.
- The registry is populated by the main window and, at composition (Module 40), by each
  presenter/screen contributing its actions.

## Out of scope (future)

Fuzzy ranking/scoring, recently-used ordering, command categories/icons, and argument prompts are
deferred; the seam (`Command` + registry) supports adding them without changing callers.
