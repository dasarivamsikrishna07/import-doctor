# Import Doctor — Folder Structure

The concrete tree to scaffold for the MVP. Maps 1:1 to the hexagonal layers in
`architecture/01_System_Architecture.md`.

```
importdoctor/                     # top-level package
│
├── main.py                       # composition root: build registry, wire DI, launch
│
├── domain/                       # PURE core — no Qt, no pandas imports
│   ├── __init__.py
│   ├── models.py                 # Dataset(Protocol), Issue, Fix, CellRef, Severity
│   ├── ports.py                  # Parser, Rule, Fixer, Exporter protocols
│   ├── registry.py               # RuleRegistry + @register decorator
│   ├── commands.py               # Command stack for undo/redo
│   └── errors.py                 # ParseError, UnsupportedFormatError, ...
│
├── application/                  # use-case services (no Qt code)
│   ├── __init__.py
│   ├── session_service.py        # holds current dataset + issues, wires services
│   ├── import_service.py         # sniff + parse
│   ├── validation_service.py     # run rules, stream issues in batches
│   ├── fix_service.py            # apply/undo/redo (owns command stack)
│   └── export_service.py         # write out via Exporter
│
├── infrastructure/               # adapters implementing domain ports
│   ├── __init__.py
│   ├── dataset_pandas.py         # Dataset impl backed by a DataFrame
│   ├── parsers/
│   │   ├── csv_parser.py         # delimiter/encoding/header sniffing
│   │   └── xlsx_parser.py        # openpyxl / pandas, sheet selection
│   ├── rules/                    # built-in rules (each self-registers)
│   │   ├── whitespace.py
│   │   ├── encoding.py
│   │   ├── dates.py
│   │   ├── numbers_currency.py
│   │   ├── leading_zeros.py
│   │   ├── required_field.py
│   │   ├── duplicates.py         # detection only in MVP
│   │   ├── empty.py
│   │   ├── email.py
│   │   └── casing.py
│   ├── fixers/                   # paired with rules by rule_id
│   │   └── ...                   # (often co-located with the rule file is fine)
│   ├── exporters/
│   │   ├── csv_exporter.py
│   │   └── xlsx_exporter.py
│   ├── config_store.py           # QSettings-backed ConfigStore
│   └── logging_setup.py          # rotating file logger
│
├── ui/                           # PySide6 — widgets + models + workers
│   ├── __init__.py
│   ├── main_window.py            # MainWindow: menus, layout, shortcuts
│   ├── widgets/
│   │   ├── file_drop.py          # drag-drop / open area
│   │   ├── issue_table.py        # QTableView + IssueTableModel (virtualized)
│   │   ├── filter_panel.py       # severity/type/column filters + chips
│   │   ├── diff_view.py          # side-by-side before/after
│   │   ├── bulk_bar.py           # bulk actions with affected-count confirm
│   │   ├── history_pane.py       # undo/redo action list
│   │   └── export_dialog.py
│   ├── models/
│   │   └── issue_table_model.py  # QAbstractTableModel over list[Issue]
│   └── workers/
│       ├── parse_worker.py       # QThread worker: parse with progress
│       └── validate_worker.py    # QThread worker: stream issuesBatch
│
└── resources/
    ├── icons/
    └── styles.qss

tests/
├── domain/                       # fast, pure unit tests per rule
│   ├── test_whitespace.py
│   ├── test_dates.py
│   └── ...
├── application/                  # services with fake ports
│   ├── test_fix_service_undo.py
│   └── ...
├── ui/                           # pytest-qt smoke tests
│   └── test_open_file_flow.py
└── golden/                       # dirty input -> expected clean output
    ├── inputs/
    └── expected/

# project root
pyproject.toml                    # deps, build config, entry points
README.md
.gitignore                        # personal GitHub repo
```

## Conventions
- `domain/` must not `import PySide6` or `import pandas`. Enforce with a simple
  import-lint test if you want a guardrail.
- One rule per file under `infrastructure/rules/`; its fixer can live in the same file.
- UI widgets contain no business logic — they call application services and render results.
- `main.py` is the only module that imports from all layers.
