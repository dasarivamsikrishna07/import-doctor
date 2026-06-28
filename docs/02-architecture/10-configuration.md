# Configuration

**Document:** 02-architecture/10-configuration.md
**Status:** Draft v1.0
**Last updated:** 2026-06-28
**Related:** [09-session-management.md](09-session-management.md), [08-crash-recovery.md](08-crash-recovery.md), [07-error-handling-and-logging.md](07-error-handling-and-logging.md), [11-security-and-privacy.md](11-security-and-privacy.md), [../05-ui-ux/02-design-system-and-theming.md](../05-ui-ux/02-design-system-and-theming.md), [../05-ui-ux/04-keyboard-shortcuts.md](../05-ui-ux/04-keyboard-shortcuts.md), [../04-plugins/01-plugin-architecture.md](../04-plugins/01-plugin-architecture.md)

## Purpose
This document specifies how Import Doctor stores user and application configuration: a
`ConfigStore` port backed by `QSettings`, typed accessors with defaults, the full catalog of
configuration keys, per-OS storage locations, and configuration versioning/migration. Configuration
is local, plain, and never transmitted.

## Table of Contents
1. [Principles](#1-principles)
2. [ConfigStore port](#2-configstore-port)
3. [Typed accessors](#3-typed-accessors)
4. [Backing store and per-OS locations](#4-backing-store-and-per-os-locations)
5. [Configuration key catalog](#5-configuration-key-catalog)
6. [Defaults policy](#6-defaults-policy)
7. [Versioning and migration](#7-versioning-and-migration)
8. [Change notification](#8-change-notification)
9. [Edge cases](#9-edge-cases)
10. [Open questions / Future](#10-open-questions--future)

---

## 1. Principles

1. **Port-isolated.** The application/domain layers depend on a `ConfigStore` port, never on
   `QSettings`. Only the infrastructure adapter knows Qt.
2. **Typed, not stringly.** Callers read/write through typed accessors with explicit defaults; no
   raw string parsing scattered across the codebase.
3. **Local & private.** Config lives in the OS-native config store; nothing is uploaded (see
   [11-security-and-privacy.md](11-security-and-privacy.md)).
4. **Safe defaults.** A missing or corrupt value falls back to a documented default; the app always
   starts.
5. **Versioned.** Config carries a schema version and migrates forward deterministically.

Configuration is distinct from **Session** (per-document work state — see
[09-session-management.md](09-session-management.md)) and from **profiles** (saved rule sets).
Config is global app/user preferences.

---

## 2. ConfigStore port

```python
# domain/ports.py (excerpt)
class ConfigStore(Protocol):
    def get(self, key: str, default: T) -> T: ...           # type inferred from default
    def set(self, key: str, value: object) -> None: ...
    def has(self, key: str) -> bool: ...
    def remove(self, key: str) -> None: ...
    def all_keys(self) -> list[str]: ...
    def sync(self) -> None: ...                              # flush to disk
    def begin_group(self, prefix: str) -> "ConfigStore": ...  # scoped view, e.g. "ui/"
```

The infrastructure adapter (`infrastructure/config/qsettings_store.py`) wraps `QSettings`:

```python
class QSettingsConfigStore(ConfigStore):
    def __init__(self) -> None:
        QCoreApplication.setOrganizationName("IT Resonance")
        QCoreApplication.setApplicationName("ImportDoctor")
        self._s = QSettings()           # native format per-OS (registry/plist/ini)
```

A higher-level **typed settings facade** (`application/settings.py`) exposes named, documented
accessors so callers never use raw keys:

```python
class Settings:
    def __init__(self, store: ConfigStore) -> None: self._c = store
    @property
    def theme(self) -> Theme: return Theme(self._c.get("ui/theme", Theme.SYSTEM.value))
    @theme.setter
    def theme(self, v: Theme) -> None: self._c.set("ui/theme", v.value)
    # ... one accessor per key in §5
```

---

## 3. Typed accessors

- Each accessor declares its type and default; reads coerce/validate and fall back on mismatch.
- Enums (theme, log level, locale) are stored as their string value and parsed defensively.
- Complex values (geometry, recent lists, shortcut overrides) are stored as JSON strings or
  `QByteArray` (geometry/state) and (de)serialized in the accessor.
- Booleans handle `QSettings`' platform quirk (values sometimes round-trip as `"true"`/`0`); the
  accessor normalizes.

```python
def get_bool(c: ConfigStore, key: str, default: bool) -> bool:
    v = c.get(key, default)
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1","true","yes","on")
```

---

## 4. Backing store and per-OS locations

`QSettings` with native format resolves to:

| OS | Location | Format |
|---|---|---|
| Windows | `HKEY_CURRENT_USER\Software\IT Resonance\ImportDoctor` | Registry |
| macOS | `~/Library/Preferences/com.itresonance.ImportDoctor.plist` | plist |
| Linux | `${XDG_CONFIG_HOME:-~/.config}/IT Resonance/ImportDoctor.conf` | INI |

Related directories (referenced elsewhere, not the config store itself):
- **Data / recovery / sessions:** OS user-data dir (see [08-crash-recovery.md](08-crash-recovery.md) §3).
- **Cache / spill:** OS user-cache dir (see [06-large-file-streaming.md](06-large-file-streaming.md) §9).
- **Logs / crashes:** OS log/state dir (see [07-error-handling-and-logging.md](07-error-handling-and-logging.md) §6).

A portable mode (config stored next to the executable in an INI) is a documented option for
USB/locked-down deployments — see §10.

---

## 5. Configuration key catalog

Keys are grouped by `prefix/`. `T` denotes the stored/typed shape.

### `meta/`
| Key | Type | Default | Description |
|---|---|---|---|
| `meta/config_version` | int | current | Config schema version (migration) |
| `meta/first_run` | bool | true | Triggers first-run setup; cleared after |
| `meta/install_id` | str(uuid) | generated | Local-only id (NOT sent anywhere; for log correlation) |

### `ui/` (theming, layout, locale)
| Key | Type | Default | Description |
|---|---|---|---|
| `ui/theme` | enum `light`/`dark`/`system` | `system` | Active theme (see theming doc) |
| `ui/accent` | str(hex) | token default | Optional accent override |
| `ui/density` | enum `comfortable`/`compact` | `comfortable` | Row/spacing density |
| `ui/font_scale` | float | 1.0 | Accessibility scaling (0.8–2.0) |
| `ui/locale` | str (BCP-47) | system | UI language/format locale |
| `ui/window_geometry` | QByteArray | unset | Main window geometry (saveGeometry) |
| `ui/window_state` | QByteArray | unset | Dock/toolbar state (saveState) |
| `ui/last_view_state` | json | unset | Last grid view defaults |
| `ui/show_welcome` | bool | true | Show welcome screen on start |
| `ui/high_contrast` | bool | false | High-contrast mode (accessibility) |

### `recent/`
| Key | Type | Default | Description |
|---|---|---|---|
| `recent/files` | json list | `[]` | Recently opened source files (paths + meta) |
| `recent/sessions` | json list | `[]` | Recently opened `.iddoc` sessions |
| `recent/max` | int | 15 | Max entries per recent list |
| `recent/pinned` | json list | `[]` | Pinned recent entries |

### `import/` (parse defaults)
| Key | Type | Default | Description |
|---|---|---|---|
| `import/default_encoding` | str/`auto` | `auto` | Default text encoding (auto = charset-normalizer) |
| `import/csv_delimiter` | str/`auto` | `auto` | Default CSV delimiter (auto = sniff) |
| `import/has_header_default` | bool | true | Assume header row |
| `import/sample_bytes` | int | 1048576 | Bytes sampled for sniff/inference |

### `export/` (last/default export settings)
| Key | Type | Default | Description |
|---|---|---|---|
| `export/last_format` | enum | `csv` | Last export format |
| `export/last_dir` | str(path) | home | Last export directory |
| `export/encoding` | str | `utf-8` | Output encoding default |
| `export/csv_delimiter` | str | `,` | Output delimiter |
| `export/xlsx_sheet_name` | str | `Sheet1` | Default sheet name |
| `export/json_shape` | enum `records`/`lines` | `records` | JSON output shape |
| `export/include_changelog` | bool | false | Also export applied-fix change-log |
| `export/profiles` | json list | `[]` | Saved export profiles |

### `engine/` (validation/rules)
| Key | Type | Default | Description |
|---|---|---|---|
| `engine/validate_on_open` | bool | true | Auto-validate after parse |
| `engine/default_profile` | str | `built-in default` | Default rule profile |
| `engine/health_weights` | json | dimension defaults | Health-score dimension weights |
| `engine/dedup_fuzzy_threshold` | float | 0.85 | Default fuzzy similarity threshold |
| `engine/max_issues_per_rule` | int | 100000 | Cap to protect memory (rollup beyond) |

### `performance/` (streaming/threads)
| Key | Type | Default | Description |
|---|---|---|---|
| `performance/chunk_rows` | int | 65536 | Dataset chunk size (streaming doc) |
| `performance/chunk_target_bytes` | int | 16777216 | Adaptive chunk byte budget |
| `performance/spill_threshold_bytes` | int | 536870912 | Resident size before spill |
| `performance/max_workers` | int | `min(4,cpu)` | Max concurrent background tasks |
| `performance/issue_batch_size` | int | 500 | Issues per UI batch |

### `recovery/` (autosave)
| Key | Type | Default | Description |
|---|---|---|---|
| `recovery/enabled` | bool | true | Enable crash-recovery journaling |
| `recovery/autosave_interval_sec` | int | 30 | Periodic autosave interval |
| `recovery/checkpoint_interval_sec` | int | 300 | Snapshot+compaction interval |
| `recovery/dir_override` | str(path) | unset | Custom recovery location |

### `logging/`
| Key | Type | Default | Description |
|---|---|---|---|
| `logging/level` | enum | `info` | File log level |
| `logging/max_bytes` | int | 5242880 | Rotating handler size |
| `logging/backup_count` | int | 5 | Rotated backups |
| `privacy/redact_paths` | bool | true | Redact directories in logs/crash reports |

### `plugins/`
| Key | Type | Default | Description |
|---|---|---|---|
| `plugins/enabled` | json list | built-ins | Enabled plugin ids |
| `plugins/disabled` | json list | `[]` | Explicitly disabled plugin ids |
| `plugins/permissions` | json map | `{}` | Per-plugin granted permissions (fs/net) |
| `plugins/allow_network` | bool | false | Master gate for any plugin network use |

### `shortcuts/`
| Key | Type | Default | Description |
|---|---|---|---|
| `shortcuts/overrides` | json map | `{}` | command-id → key sequence overrides |
| `shortcuts/scheme` | enum `default`/`custom` | `default` | Active keymap scheme |

### `update/` (auto-update — the only optional network feature)
| Key | Type | Default | Description |
|---|---|---|---|
| `update/check_enabled` | bool | true | Enable signed update check (user-controllable) |
| `update/channel` | enum `stable`/`beta` | `stable` | Update channel |
| `update/last_check_ts` | float | 0 | Last check time |
| `update/skipped_version` | str | unset | Version user chose to skip |

### `license/`
| Key | Type | Default | Description |
|---|---|---|---|
| `license/file_path` | str(path) | unset | Path to signed license file |
| `license/tier_cache` | enum | `trial` | Last validated tier (re-verified at start) |
| `license/trial_start` | float | first run | Trial start timestamp |

> License *secrets* are not stored beyond the signed file path; validation is local and
> cryptographic (see [11-security-and-privacy.md](11-security-and-privacy.md) and
> [../08-delivery/03-licensing.md](../08-delivery/03-licensing.md)).

---

## 6. Defaults policy

- Defaults are declared **once** in a central `DEFAULTS` registry that the typed accessors consume,
  so the catalog above and code stay in sync (a test asserts parity).
- A value present but type-invalid is treated as missing → default, and a WARNING is logged.
- Out-of-range numerics are clamped to documented bounds (e.g. `font_scale` 0.8–2.0).
- "auto" sentinels (`encoding`, `delimiter`) defer to runtime detection rather than a fixed value.

---

## 7. Versioning and migration

- `meta/config_version` records the schema version.
- On startup, a `ConfigMigrator` runs ordered steps `v(n) → v(n+1)` (rename keys, change shapes,
  move values), then writes the new version. Steps are idempotent and logged.
- Unknown **newer** versions are not downgraded; the app loads with caution and avoids overwriting
  keys it doesn't understand (forward-compatible reads ignore unknown keys).
- The same migration pattern is used for sessions and recovery artifacts for consistency
  (see [09-session-management.md](09-session-management.md) §9).

```python
MIGRATIONS: list[Callable[[ConfigStore], None]] = [migrate_v1_to_v2, migrate_v2_to_v3]
def migrate(store: ConfigStore) -> None:
    cur = store.get("meta/config_version", 1)
    for step in MIGRATIONS[cur-1:]:
        step(store); cur += 1; store.set("meta/config_version", cur)
    store.sync()
```

---

## 8. Change notification

- The settings facade emits a `settingChanged(key, value)` signal (Qt) so live-affected subsystems
  (theme switch, font scale, log level, shortcut rebinds) react at runtime without restart.
- Theme and shortcut changes apply immediately; performance/recovery changes apply to subsequent
  operations.
- Writes are debounced and flushed via `sync()` on change-quiet and on app quit.

---

## 9. Edge cases

| Scenario | Handling |
|---|---|
| Corrupt config store | Detected on read; affected keys fall back to defaults; a backup of the corrupt store is kept; user notified once. |
| Read-only config location (locked-down OS) | Switch to in-memory config for the session; warn that settings won't persist. |
| Config written by newer version | Forward-compatible read; don't clobber unknown keys. |
| Conflicting `enabled`/`disabled` plugin lists | `disabled` wins; logged. |
| Geometry from a now-disconnected monitor | Window re-centered on a valid screen on restore. |
| Reset to defaults | A "Restore defaults" action clears the store (optionally per-group) and re-applies `DEFAULTS`. |

---

## 10. Open questions / Future

- **Portable mode** (INI alongside the executable) for USB/enterprise locked deployments.
- **Per-profile / per-workspace overrides** layered over global config.
- **Import/export settings** as a JSON file for IT to push standardized defaults (offline, no MDM
  network dependency).
- **Settings search** in a unified preferences UI.
- **Policy lock** allowing an administrator to pin certain keys (e.g. force `update/check_enabled`
  off) read-only.
