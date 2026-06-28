# Session Management

**Document:** 02-architecture/09-session-management.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [08-crash-recovery.md](08-crash-recovery.md), [10-configuration.md](10-configuration.md), [02-domain-model.md](02-domain-model.md), [03-application-services.md](03-application-services.md), [../03-engine/04-schema-validation.md](../03-engine/04-schema-validation.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)

## Purpose
A **Session** captures everything needed to reopen a piece of work exactly where the user left it:
the source reference, parse options, applied-fix journal, active schema, active profile, and
view/filter state. This document defines the `Session` entity, the `SessionStore` port and its JSON
serialization format, save/load/recent flows, multi-document handling, the session lifecycle, and
its relationship to crash-recovery autosave.

## Table of Contents
1. [Concepts](#1-concepts)
2. [The Session entity](#2-the-session-entity)
3. [SessionStore port](#3-sessionstore-port)
4. [Serialization format](#4-serialization-format)
5. [Save / load / recent](#5-save--load--recent)
6. [Relationship to crash recovery](#6-relationship-to-crash-recovery)
7. [Multi-document handling](#7-multi-document-handling)
8. [Lifecycle](#8-lifecycle)
9. [Versioning and migration](#9-versioning-and-migration)
10. [Edge cases](#10-edge-cases)
11. [Open questions / Future](#11-open-questions--future)

---

## 1. Concepts

- A **Session** is the persisted, user-saveable unit of work. It is small: it references the source
  file rather than embedding it, and journals the applied fixes rather than the resulting data.
- A **workspace** is the live, in-memory runtime around one open document (its `Dataset`, staging,
  undo/redo stacks, issue list, health score). The session is the durable projection of a
  workspace; the issue list and health score are **recomputed**, not stored (deterministic — see
  [../09-adr/ADR-001-no-ai-in-core.md](../09-adr/ADR-001-no-ai-in-core.md)).
- A **session file** (`.iddoc`, JSON) is what the user explicitly saves (Ctrl+S). The
  crash-recovery autosave (see [08-crash-recovery.md](08-crash-recovery.md)) uses the **same
  entity and format** but lives in the recovery directory and is managed automatically.

This separation keeps session files tiny, portable, and privacy-friendly: a session file does not
contain the user's data, only references and a journal of changes.

---

## 2. The Session entity

`Session` is a domain dataclass (pure Python, in `domain/session.py`). It composes other canonical
domain types.

```python
# domain/session.py (illustrative)
@dataclass
class SourceRef:
    path: str                  # absolute path to the source file (never mutated)
    format: str                # "csv" | "xlsx" | "xls" | "json" | "xml"
    size_bytes: int
    mtime: float
    sha256: str                # integrity check for reopen/recovery
    display_name: str

@dataclass
class ParseOptions:
    encoding: str | None       # None => auto (charset-normalizer)
    delimiter: str | None      # CSV/TSV; None => sniffed
    has_header: bool
    sheet: str | int | None    # XLSX/XLS
    json_record_path: str | None   # ijson path to the record array
    xml_record_xpath: str | None   # element mapping for lxml iterparse
    type_overrides: dict[str, str] # column -> logical type
    # ... format-specific extras

@dataclass
class ViewState:
    active_cell: tuple[int, int] | None
    scroll_row: int
    sort: list[tuple[int, str]]            # (col, "asc"|"desc")
    filters: list["FilterSpec"]
    column_widths: dict[int, int]
    hidden_columns: list[int]
    panel_layout: dict[str, object]        # docked panels, splitter sizes

@dataclass
class FixJournalEntry:                       # mirrors crash-recovery journal record
    seq: int
    ts: str
    txn: str                                 # "single" | "bulk"
    rule_id: str | None
    label: str
    ops: list["FixOp"]                       # {row, col, old, new}
    op_count: int

@dataclass
class Session:
    id: str                                  # stable workspace id (uuid)
    format_version: int                      # session schema version (migration)
    created: str
    updated: str
    source: SourceRef
    parse_options: ParseOptions
    active_schema_ref: "SchemaRef | None"    # inline or file reference (see schema-validation doc)
    active_profile_ref: "ProfileRef | None"  # enabled rules + parameters
    fix_journal: list[FixJournalEntry]       # ordered, committed transactions only
    view_state: ViewState
    notes: str | None
```

Notes:
- **Only committed fixes** are journaled. Uncommitted staging is provisional and intentionally not
  persisted (consistent with crash recovery §2).
- `active_schema_ref` is either an inline schema or a reference to a saved schema JSON; same for the
  profile. This keeps schemas/profiles reusable across sessions.
- The session does **not** store the `Dataset`, the issue list, or the health score — all
  recomputed on load.

---

## 3. SessionStore port

The `SessionStore` is a `domain/ports.py` port; the infrastructure adapter serializes to JSON on
the local filesystem. Application code depends only on the port.

```python
# domain/ports.py (excerpt)
class SessionStore(Protocol):
    def save(self, session: Session, path: str) -> None: ...        # explicit save (.iddoc)
    def load(self, path: str) -> Session: ...                       # raises SessionError
    def autosave(self, session: Session, workspace_dir: str) -> None: ...  # recovery dir
    def load_autosave(self, workspace_dir: str) -> Session: ...
    def list_recent(self) -> list["RecentEntry"]: ...
    def add_recent(self, path: str, session: Session) -> None: ...
    def remove_recent(self, path: str) -> None: ...
```

The application **`SessionService`** orchestrates the store with the live workspace:

```python
class SessionService:
    def capture(self, workspace) -> Session: ...     # workspace -> Session (project state)
    def restore(self, session: Session) -> "Workspace": ...  # re-parse + replay + revalidate
    def save_as(self, workspace, path: str) -> None: ...
    def open(self, path: str) -> "Workspace": ...
```

`restore()` performs: verify `source.sha256` → re-parse with `parse_options` → replay `fix_journal`
in `seq` order onto the `Dataset` staging/committed → load schema/profile → re-validate → rebuild
health score → apply `view_state`. This is exactly the crash-recovery replay (shared code path with
[08-crash-recovery.md](08-crash-recovery.md)).

---

## 4. Serialization format

JSON, UTF-8, with a top-level `format_version`. Written via the atomic temp+rename helper from the
crash-recovery doc. Illustrative `.iddoc`:

```jsonc
{
  "format_version": 1,
  "id": "ws-9f2c…",
  "created": "2026-06-28T13:40:00Z",
  "updated": "2026-06-28T14:05:01Z",
  "source": {
    "path": "C:/Users/gaja/Documents/Q2-payroll.csv",
    "format": "csv", "size_bytes": 524288000,
    "mtime": 1750000000.0, "sha256": "…", "display_name": "Q2-payroll.csv"
  },
  "parse_options": {
    "encoding": "utf-8", "delimiter": ",", "has_header": true,
    "sheet": null, "json_record_path": null, "xml_record_xpath": null,
    "type_overrides": {"employee_id": "string", "salary": "float"}
  },
  "active_schema_ref": {"kind": "file", "path": "…/schemas/payroll.schema.json"},
  "active_profile_ref": {"kind": "inline", "enabled_rules": ["trim_whitespace","email_format"],
                          "params": {"email_format": {"strict": true}}},
  "fix_journal": [
    {"seq": 1, "ts": "…", "txn": "bulk", "rule_id": "trim_whitespace",
     "label": "Trim whitespace (1,204 cells)", "op_count": 1204,
     "ops": [{"row": 12, "col": 3, "old": " A ", "new": "A"}]}
  ],
  "view_state": {
    "active_cell": [12, 3], "scroll_row": 0,
    "sort": [[1, "asc"]], "filters": [], "column_widths": {"0": 120},
    "hidden_columns": [], "panel_layout": {"issues": "right", "history": "bottom"}
  },
  "notes": null
}
```

Design choices:
- **References, not data.** Source content and derived data are excluded — small, portable, private.
- **`ops` may be large** for big bulk fixes; for very large journals the format supports an external
  sidecar (`fix_journal_ref` pointing to an NDJSON file) to keep the main `.iddoc` light. The
  recovery autosave always uses the NDJSON journal form (see crash-recovery doc §4).
- **Deterministic load**: because issues/health are recomputed, a session file moved to another
  machine (with the same source) reproduces identical results (ADR-001).

---

## 5. Save / load / recent

**Save (Ctrl+S / Save As).** `SessionService.capture(workspace)` → `SessionStore.save(session,
path)` (atomic write) → `add_recent(path)`. The window title clears its modified marker. Saving is
fast because no data is serialized.

**Open (Ctrl+O for files; "Open session" for `.iddoc`).** `SessionStore.load(path)` →
`SessionService.restore(session)` → workspace opens with re-validated issues.

**Recent.** A bounded recent-sessions and recent-files list (default 15 each, configurable) is
stored via the `ConfigStore` (see [10-configuration.md](10-configuration.md) keys
`recent.sessions`, `recent.files`). Each `RecentEntry` holds path, display name, last-opened
timestamp, and source existence/hash status for a "file moved/missing" indicator. Pinned entries
are supported. Entries whose files no longer exist are flagged but not auto-removed (user choice).

---

## 6. Relationship to crash recovery

Session management and crash recovery are **two consumers of one model**:

| Aspect | Explicit session (`.iddoc`) | Crash-recovery autosave |
|---|---|---|
| Trigger | User Save/Save As | Automatic (periodic + on commit) — see crash doc §5 |
| Location | User-chosen path | Recovery dir per workspace |
| Format | `Session` JSON (single file) | `session.json` snapshot + `journal.ndjson` |
| Lifetime | Until user deletes | Cleared on clean exit / after restore |
| Purpose | Portable, intentional save | Durability against crashes |

The applied-fix journal is the shared backbone: each committed transaction is appended to the
recovery journal (write-ahead, fsync) immediately, and is also serialized into any explicit session
save. Thus an explicit save is essentially a checkpoint of the same data the recovery system already
maintains. Restore logic (`SessionService.restore`) is reused verbatim by crash recovery.

---

## 7. Multi-document handling

Import Doctor supports multiple open documents (tabs/windows). Each open document is a workspace
with its own `Session` projection.

- **Workspace registry** (application layer) tracks all open workspaces by id; the `TaskManager`
  scopes mutating tasks per workspace (see [05-concurrency-and-threading.md](05-concurrency-and-threading.md)).
- **Per-document recovery directory** under `recovery/<workspace-id>/`.
- **Workspace set (project)** — optionally, the set of currently open documents can be saved as a
  *workspace bundle* (`.iddws`) that lists multiple session refs so reopening restores all tabs.
  MVP: individual sessions; bundle is a documented near-term capability.
- Schemas and profiles are shared resources referenced by multiple sessions, not copied per
  document.
- Memory across documents is bounded independently (spill per dataset; see
  [06-large-file-streaming.md](06-large-file-streaming.md)).

---

## 8. Lifecycle

```
            ┌─────────────┐  open file / restore / open .iddoc
            │   (none)    │ ───────────────────────────────────► PARSING
            └─────────────┘
PARSING ──parse ok──► READY ──validate──► VALIDATED
   │                    │                     │ edit/fix (staging)
   │ parse error        │ ◄───── apply/commit (journal append + fsync) ─────┐
   ▼                    ▼                     ▼                              │
 ERROR                MODIFIED ◄──────────────┘  (dirty; autosave + on-commit journal)
                        │ save (.iddoc)  -> CLEAN (dirty flag cleared)
                        │ close -> prompt if dirty -> CLOSED (recovery cleared on clean close)
                        ▼
                      CLOSED
```

- **Open/Restore** builds the workspace and (for restore) replays the journal then revalidates.
- **Modified** = has uncommitted staging or committed-but-unsaved transactions; sets the dirty flag
  (crash doc §7) and drives autosave.
- **Save** writes the `.iddoc` and clears the modified marker (recovery journal continues).
- **Close** prompts on unsaved changes; on clean close the recovery workspace is pruned.
- **Quit** captures and finalizes all open sessions (clean-exit marker) — see crash doc §5/§7.

---

## 9. Versioning and migration

- `format_version` is incremented on any breaking schema change to `Session`.
- A `SessionMigrator` applies ordered upgrade steps `v(n) → v(n+1)` on load; unknown future
  versions are refused with a clear "saved by a newer version" `SessionError`.
- Migration is the same pattern used for config (see [10-configuration.md](10-configuration.md) §
  migration) and recovery artifacts, for consistency.
- Forward-compatible additions (new optional fields) do not bump the version; readers ignore unknown
  fields defensively.

---

## 10. Edge cases

| Scenario | Handling |
|---|---|
| Source hash mismatch on open | Warn "file changed since save"; offer open-as-current / locate / cancel; journal replay best-effort with alignment flags. |
| Source missing | Prompt to locate; keep session metadata intact. |
| `.iddoc` from newer app version | Refuse with clear message (no silent data risk). |
| Corrupt `.iddoc` | `SessionError`; offer to recover from autosave if a matching workspace exists. |
| Huge fix journal | Use external NDJSON sidecar; lazy-load on restore. |
| Schema/profile reference missing | Fall back to inline copy if present; else warn and open without schema, user re-attaches. |
| Same source opened twice | Allowed (two workspaces); each has its own staging/journal. |
| Save over an open session of another document | Path uniqueness enforced; warn on overwrite. |

---

## 11. Open questions / Future

- **Workspace bundles** (`.iddws`) as a first-class saved multi-document project.
- **Session diff/merge** for collaboration (still fully offline / file-based).
- **Embedded source option** for fully self-contained `.iddoc` (opt-in; larger files, used when the
  source is volatile) — must respect privacy expectations.
- **Encrypted session files** for sensitive payroll/HR data.
- **Auto-named periodic snapshots** of explicit sessions (lightweight version history).
