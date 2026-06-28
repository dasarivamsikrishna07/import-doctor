# Crash Recovery

**Document:** 02-architecture/08-crash-recovery.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [09-session-management.md](09-session-management.md), [07-error-handling-and-logging.md](07-error-handling-and-logging.md), [10-configuration.md](10-configuration.md), [../03-engine/06-fix-engine.md](../03-engine/06-fix-engine.md), [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)

## Purpose
Import Doctor protects in-progress work against crashes, power loss, and forced termination through
write-ahead journaling of the session and the applied-fix journal, periodic and on-commit autosave,
atomic writes, abnormal-exit detection, and a restore-on-restart flow. This document specifies the
mechanism, storage format and location, what is and isn't recoverable, and corruption handling.

## Table of Contents
1. [Goals and guarantees](#1-goals-and-guarantees)
2. [What is recoverable vs not](#2-what-is-recoverable-vs-not)
3. [Recovery artifacts and storage](#3-recovery-artifacts-and-storage)
4. [Write-ahead journaling model](#4-write-ahead-journaling-model)
5. [Autosave cadence](#5-autosave-cadence)
6. [Atomic writes](#6-atomic-writes)
7. [Abnormal-exit detection](#7-abnormal-exit-detection)
8. [Restore-on-restart UX](#8-restore-on-restart-ux)
9. [Corruption handling](#9-corruption-handling)
10. [Sequence flows](#10-sequence-flows)
11. [Edge cases](#11-edge-cases)
12. [Open questions / Future](#12-open-questions--future)

---

## 1. Goals and guarantees

1. **No silent loss of applied work.** Every committed fix transaction is durable before the UI
   reports it as applied (write-ahead).
2. **Bounded reconstruction.** After an abnormal exit, the app can rebuild a session to its last
   committed state by replaying the applied-fix journal against a re-parse of the (untouched)
   source.
3. **Source is never the recovery medium.** The original file is never modified; recovery never
   risks the source (see [11-security-and-privacy.md](11-security-and-privacy.md)).
4. **Cheap during steady state.** Journaling appends small records; full snapshots are infrequent.
5. **Offline & local.** All recovery artifacts live on the local disk; nothing is uploaded.

---

## 2. What is recoverable vs not

| State | Recoverable? | How |
|---|---|---|
| Open document(s) + source reference | Yes | Session record stores source path, hash, size, mtime |
| Parse options (delimiter, encoding, sheet, JSON/XML mapping) | Yes | Stored in session |
| Active schema | Yes | Stored/referenced in session |
| Applied fixes (committed transactions) | Yes | Replayed from applied-fix journal |
| Active profile + enabled/disabled rules | Yes | Stored in session |
| View/filter/sort state, active cell, scroll | Best-effort | Stored in session view-state on autosave |
| **Uncommitted staging edits** (not yet Applied) | No (by design) | Staging is explicitly provisional; only committed transactions are journaled |
| Redo stack beyond last committed state | No | Redo is transient; undo is reconstructable up to committed history |
| Validation issue list | Not persisted; **recomputed** | Re-validate after restore (deterministic — same input → same issues, ADR-001) |
| Health score | Recomputed | Derived from re-validation |
| The source file changed/deleted since crash | Partial | Detected via hash/mtime; user prompted (see §8) |
| In-flight (not committed) export | No | Temp output discarded; export re-run |

Rationale: issues and health score are **deterministic functions** of (source + applied fixes +
profile/schema), so we journal inputs and recompute outputs rather than persisting large derived
data — keeping recovery files tiny.

---

## 3. Recovery artifacts and storage

Stored in the OS user-**data** directory (distinct from the cache/spill dir and the log dir):

- Windows: `%APPDATA%\ImportDoctor\recovery\`
- macOS: `~/Library/Application Support/ImportDoctor/recovery/`
- Linux: `${XDG_DATA_HOME:-~/.local/share}/ImportDoctor/recovery/`

Layout (one subdirectory per live document/session workspace):

```
recovery/
  app.lock                      # process lock + pid + start time (see §7)
  <workspace-id>/
    session.json                # last full session snapshot (see session-management doc format)
    journal.ndjson              # append-only applied-fix journal (write-ahead log)
    meta.json                   # source hash/size/mtime, schema/profile refs, format version
    dirty.flag                  # present while the workspace has unsaved committed state
    view.json                   # last view/filter/scroll snapshot (best-effort)
```

- **Format:** JSON for snapshots and meta; **NDJSON** (newline-delimited JSON) for the journal so
  records append atomically and a partial trailing line can be detected and dropped.
- All files carry a `format_version` for migration (see [10-configuration.md](10-configuration.md)
  migration approach).

---

## 4. Write-ahead journaling model

The journal is a **write-ahead log of committed fix transactions** plus periodic checkpoints.

A journal record (one NDJSON line) describes one committed transaction (a single fix or a bulk fix
= one transaction; see [../03-engine/07-undo-redo.md](../03-engine/07-undo-redo.md)):

```jsonc
// journal.ndjson — one line per committed transaction
{"seq": 41, "ts": "2026-06-28T14:05:01Z", "txn": "bulk",
 "rule_id": "trim_whitespace", "label": "Trim whitespace (1,204 cells)",
 "ops": [{"row": 12, "col": 3, "old": " A ", "new": "A"}, "..."],
 "op_count": 1204, "checksum": "sha256:..."}
```

Write-ahead ordering for an Apply:
1. FixService produces the transaction in the staging layer (in memory).
2. **Append** the journal record and `fsync` (durability point).
3. Promote staging → committed in memory; push onto the undo stack.
4. Update the UI to "applied".

If the process dies between (2) and (4), restart replays the journal and reaches the same committed
state — the transaction is not lost. If it dies before (2), the transaction was never "applied" and
is correctly absent.

**Checkpointing.** Periodically (and on session save) a full `session.json` snapshot is written and
the journal is truncated to records after the snapshot's `seq` (log compaction), bounding journal
size and replay time.

**Replay** on restore:
```
state = load(session.json snapshot)                  # base committed state ref
for line in journal.ndjson where seq > snapshot.seq: # in order
    if checksum_ok(line): apply_committed(line)
    else: stop, mark recovery PARTIAL at last good seq
```
Replay applies committed transactions to a freshly re-parsed `Dataset`; it does not re-run rules
(those are recomputed afterward).

---

## 5. Autosave cadence

Autosave is triggered by multiple events; the union guarantees durability without excessive I/O.

| Trigger | What is written | Notes |
|---|---|---|
| **On commit** (every Apply / bulk Apply) | Journal append + fsync | Write-ahead; the durability point |
| **Periodic timer** | View-state + lightweight session meta; checkpoint if due | Default `recovery.autosave_interval_sec = 30`; only writes if dirty |
| **On significant view change** (debounced) | `view.json` | Filter/sort/scroll; coalesced, ~2 s debounce |
| **On checkpoint interval** | Full `session.json` snapshot + journal compaction | Default every `recovery.checkpoint_interval_sec = 300` or every N transactions |
| **On clean operations boundary** (parse done, schema change) | Session meta | Keeps source/schema refs current |
| **On app quit / window close** | Final snapshot; clear dirty flag; release lock | Clean-exit path (see §7) |
| **On fatal crash hook** | Best-effort final journal/snapshot flush | From global excepthook (see error doc §8) |

The periodic autosave runs as a short `TaskManager` micro-task or a main-thread `QTimer` that
serializes small JSON; it never blocks on heavy data because issues/health are not persisted.

Cadence is fully configurable (intervals, enable/disable) via `ConfigStore`
(see [10-configuration.md](10-configuration.md)).

---

## 6. Atomic writes

All recovery writes (and all app file writes generally) use **temp + fsync + atomic rename**:

```python
def atomic_write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + f".tmp-{os.getpid()}-{uuid4().hex}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)                 # atomic on POSIX and Windows (same volume)
    # optionally fsync the directory on POSIX for metadata durability
```

- `os.replace` is atomic within a filesystem; recovery dir and temp files are always on the same
  volume to guarantee atomicity.
- The journal uses **append + fsync** (not rename) for each record; a torn final line is detected
  and dropped on replay (NDJSON is line-recoverable).
- This guarantees a reader never sees a half-written snapshot: either the old or the new complete
  file exists.

---

## 7. Abnormal-exit detection

The app distinguishes a clean shutdown from a crash using three corroborating signals:

1. **Process lock + pid file** (`recovery/app.lock`): on start, the app writes its pid and start
   time and takes an OS advisory lock (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX). On
   clean exit it releases and removes the lock.
2. **Dirty flag** (`<workspace>/dirty.flag`): created when a workspace has committed-but-unsaved
   state; removed on clean save/exit.
3. **Clean-shutdown marker** in `session.json` meta (`clean_exit: true` set only by the normal quit
   path).

Decision matrix on startup:

| app.lock present & stale (pid not alive) | dirty.flag present | Interpretation |
|---|---|---|
| yes | yes | **Abnormal exit with unsaved work** → offer restore |
| yes | no | Abnormal exit, no unsaved work → clean stale lock, no prompt |
| no | yes | Crash before lock cleanup edge → offer restore |
| no | no | Clean previous exit → normal start |
| present & **pid alive** | — | **Another instance running** → single-instance handling (focus existing or open new window) |

A stale lock (pid not running / start-time mismatch) is safely reclaimed.

---

## 8. Restore-on-restart UX

If abnormal exit with recoverable work is detected, before opening the main window the app shows a
**Recovery** dialog:

> **Recover your work?**
> Import Doctor closed unexpectedly. We can restore your session for *Q2-payroll.csv* with
> *1,204 applied fixes* from *2026-06-28 14:05*.
> [ Restore ]  [ Discard ]  [ Show details ]

Restore flow:
1. Verify the source via `meta.json` hash/size/mtime.
   - **Unchanged:** re-parse → replay journal → recompute validation/health → open at saved view.
   - **Changed/missing:** warn ("the source file changed since the crash"); offer to (a) locate the
     file, (b) restore the applied-fix journal against the *new* content best-effort (ops keyed by
     row/col may not align — flagged), or (c) discard recovery.
2. On success the workspace is live; the dirty flag and lock are reset to normal operating state.
3. Discard removes the recovery workspace after confirmation.

Multiple recoverable workspaces (multi-document) are listed; the user restores all, some, or none.

---

## 9. Corruption handling

Recovery files are themselves validated; corruption never crashes startup.

| Artifact | Corruption detection | Recovery action |
|---|---|---|
| `session.json` | JSON parse + `format_version` + schema check + per-file checksum | Fall back to last good snapshot, else journal-only replay from genesis, else offer Discard |
| `journal.ndjson` | Per-line `checksum`; torn trailing line | Drop trailing partial line; replay up to last valid `seq`; mark **PARTIAL recovery** and inform the user how many fixes were recovered |
| `meta.json` | JSON + required fields | If unreadable, prompt user to re-confirm source file before replay |
| `app.lock` | pid/start-time sanity | Reclaim if stale |

A recovery that completes only partially is clearly communicated ("Recovered 1,180 of 1,204
fixes"); the user can continue from there. Corrupt artifacts are moved aside to
`recovery/.corrupt/` (not deleted) for support inspection — locally only.

---

## 10. Sequence flows

### 10.1 Steady-state commit (write-ahead)

```
User: Apply bulk fix
  FixService: build transaction in staging
  RecoveryService: append journal record  -> fsync   [DURABILITY POINT]
  FixService: promote staging->committed, push undo
  UI: mark "Applied", update counts
  (periodic timer later: maybe checkpoint -> snapshot + compact journal)
```

### 10.2 Crash and restore

```
[crash / kill / power loss]   (lock + dirty.flag remain; clean_exit=false)
App start:
  detect abnormal exit (lock stale + dirty.flag)
  show Recovery dialog -> Restore
  verify source hash == meta.hash
    re-parse source -> Dataset
    replay journal.ndjson (seq-ordered, checksum-verified)
    recompute validation + health (deterministic)
    open at saved view-state
  reset dirty/lock to running state
```

---

## 11. Edge cases

| Scenario | Handling |
|---|---|
| Crash during journal append (torn line) | Last line dropped on replay; that one transaction lost (it was never confirmed applied). |
| Source file edited externally after crash | Hash mismatch → user prompted; offsets may not align → best-effort + flags. |
| Source moved/renamed | Prompt to relocate; meta retains original filename. |
| Recovery dir not writable | Disable journaling, warn once; app still runs (no recovery guarantee) — logged. |
| Disk full during autosave | Atomic write fails safely (old file intact); user warned; retry on next tick. |
| Two app instances | Single-instance lock handling; second instance focuses/opens window, doesn't fight over recovery. |
| User declines restore | Recovery workspace retained until next clean session start, then pruned, unless user discards immediately. |
| Very large applied-fix history | Checkpoint compaction bounds journal; snapshots keep replay fast. |
| Plugin that produced a fix is now disabled/missing | Replay of that op still works (op stores old/new values, not plugin code); a note flags the missing plugin. |

---

## 12. Open questions / Future

- **Continuous staging snapshot** (recover *uncommitted* edits too) behind an opt-in, accepting the
  extra I/O.
- **Encrypted recovery artifacts** when a future "secure workspace" mode is enabled.
- **Cross-version replay** guarantees as the `FixCommand` schema evolves (op format versioning).
- **Background integrity scrub** of recovery files on idle.
- **Cloud-less sync** of recovery between machines is explicitly out of scope (offline guarantee).
