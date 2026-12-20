"""Full customer workflow over every dataset, verifying nothing silently changes.

Import -> validate -> duplicates -> normalize -> repair -> undo -> redo -> session ->
recovery -> export -> re-import -> compare every value.

Trust rule: a difference is only acceptable if it is a fix the product recorded. Anything else
is silent corruption and a release blocker.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, r"C:\Users\dasari\Documents\doctool\src")

from importdoctor.application.services.fix_service import FixService
from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.main import build_services

DIRS = [Path(p) for p in sys.argv[1:-1]]
DEEP_LIMIT_MB = float(sys.argv[-1])
work = Path(tempfile.mkdtemp(prefix="f500_"))
services = build_services(data_dir=work / "d", log_dir=work / "l")

blockers: list[str] = []
notes: list[str] = []
stats = {
    "files": 0,
    "opened": 0,
    "refused": 0,
    "crashed": 0,
    "rows": 0,
    "cells": 0,
    "deep": 0,
    "issues": 0,
    "fixed": 0,
}


def snap(ds: Dataset) -> tuple[list[str], list[list[str]]]:
    names = [c.name for c in ds.columns]
    return names, [[str(ds.get(r, n)) for n in names] for r in range(ds.n_rows())]


def numeric_equal(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)
    except (ValueError, OverflowError):
        return False


files = sorted(
    p for d in DIRS for p in d.iterdir() if p.suffix.lower() in {".csv", ".tsv", ".xlsx", ".xls"}
)
started_all = time.perf_counter()

for path in files:
    stats["files"] += 1
    size_mb = path.stat().st_size / 1024 / 1024
    try:
        result = services.imports.open(str(path))
    except ImportDoctorError:
        stats["refused"] += 1
        notes.append(f"{path.name}: refused (typed)")
        continue
    except Exception as exc:
        stats["crashed"] += 1
        blockers.append(f"{path.name}: RAW CRASH {type(exc).__name__}: {str(exc)[:80]}")
        continue

    stats["opened"] += 1
    ds = result.dataset
    stats["rows"] += ds.n_rows()
    stats["cells"] += ds.n_rows() * len(ds.columns)

    # Reader integrity findings are only acceptable if the file really is malformed; on this
    # corpus of published data they are suspicious, so they are recorded.
    for issue in result.issues:
        if issue.severity is Severity.ERROR:
            notes.append(f"{path.name}: reader ERROR {issue.rule_id}")

    if size_mb > DEEP_LIMIT_MB:
        continue
    stats["deep"] += 1

    names0, cells0 = snap(ds)

    # --- export with no changes: must be byte-faithful in content -------------------------
    out0 = work / f"a_{path.stem}.csv"
    try:
        services.export.export(ds, str(out0), ExportOptions(format_id="csv", overwrite=True))
        back0 = services.imports.open(str(out0))
    except Exception as exc:
        blockers.append(f"{path.name}: export/reimport raised {type(exc).__name__}")
        continue
    n1, c1 = snap(back0.dataset)
    if n1 != names0:
        blockers.append(f"{path.name}: HEADERS changed on round trip")
    elif len(c1) != len(cells0):
        blockers.append(f"{path.name}: ROWS {len(cells0)} -> {len(c1)} with no changes applied")
    else:
        bad = [
            (r, c)
            for r in range(len(cells0))
            for c in range(len(names0))
            if cells0[r][c] != c1[r][c] and not numeric_equal(cells0[r][c], c1[r][c])
        ]
        if bad:
            r, c = bad[0]
            blockers.append(
                f"{path.name}: {len(bad)} CELL(S) altered untouched, "
                f"row {r} {names0[c]!r}: {cells0[r][c]!r} -> {c1[r][c]!r}"
            )

    # --- validate, duplicates, normalize --------------------------------------------------
    report = services.validation.validate(
        ds,
        params_by_rule=services.rule_config.params_by_rule(),
        enabled_rule_ids=services.rule_config.enabled_rule_ids(),
    )
    stats["issues"] += len(report.issues)
    health = services.health.from_report(report, ds.n_rows(), 1.0)
    errs = sum(1 for i in report.issues if i.severity is Severity.ERROR)
    if errs and health.band and health.band.value == "Good":
        blockers.append(f"{path.name}: health says Good with {errs} unresolved error(s)")
    services.duplicates.detect(ds, names0)
    services.normalization.normalize_headers(names0)

    # --- repair, undo, redo ---------------------------------------------------------------
    fixes = FixService(ds, services.registry)
    by_rule: dict[str, list[Issue]] = {}
    for issue in report.issues:
        by_rule.setdefault(issue.rule_id, []).append(issue)
    applied = 0
    for rule_id, issues in by_rule.items():
        if services.registry.fixer_for(rule_id) is None:
            continue
        preview = fixes.bulk_fix(rule_id, issues)
        if preview.changeset.edits:
            fixes.apply(preview)
            applied += len(preview.changeset.edits)
    stats["fixed"] += applied

    if applied:
        pre = snap(ds)[1]
        if not fixes.undo():
            blockers.append(f"{path.name}: undo refused after applying {applied} edit(s)")
        mid = snap(ds)[1]
        if mid == pre:
            blockers.append(f"{path.name}: undo changed nothing")
        if not fixes.redo():
            blockers.append(f"{path.name}: redo refused")
        if snap(ds)[1] != pre:
            blockers.append(f"{path.name}: redo did not restore the pre-undo state")

    # --- session + recovery ----------------------------------------------------------------
    try:
        ref = services.sessions.describe_source(str(path), "csv")
        session = services.sessions.capture(
            ref, result.effective_options, fixes.cell_edit_journal()
        )
        spath = work / f"{path.stem}.iddoc"
        services.sessions.save(session, str(spath))
        restored = services.sessions.open(str(spath))
        if restored is None or len(restored.fix_journal) != len(fixes.cell_edit_journal()):
            blockers.append(f"{path.name}: session lost its fix journal")
        services.recovery.poll()
    except Exception as exc:
        blockers.append(f"{path.name}: session/recovery raised {type(exc).__name__}: {exc}")

    # --- export the repaired data and re-import -------------------------------------------
    names2, cells2 = snap(ds)
    out1 = work / f"b_{path.stem}.csv"
    services.export.export(ds, str(out1), ExportOptions(format_id="csv", overwrite=True))
    back1 = services.imports.open(str(out1))
    n3, c3 = snap(back1.dataset)
    if n3 != names2 or len(c3) != len(cells2):
        blockers.append(f"{path.name}: repaired export changed shape")
    else:
        bad = [
            (r, c)
            for r in range(len(cells2))
            for c in range(len(names2))
            if cells2[r][c] != c3[r][c] and not numeric_equal(cells2[r][c], c3[r][c])
        ]
        if bad:
            r, c = bad[0]
            blockers.append(
                f"{path.name}: repaired value not preserved, row {r} {names2[c]!r}: "
                f"{cells2[r][c]!r} -> {c3[r][c]!r}"
            )
    # --- exported file must never carry a live formula -------------------------------------
    head = out1.read_text(encoding="utf-8", errors="replace")[:200_000]
    for line in head.splitlines():
        for field in line.split(","):
            if field[:1] in {"=", "@"}:
                blockers.append(f"{path.name}: exported a live formula field {field[:30]!r}")
                break

    out0.unlink(missing_ok=True)
    out1.unlink(missing_ok=True)

elapsed = time.perf_counter() - started_all
print(json.dumps(stats, indent=2))
print(f"elapsed {elapsed:.0f}s")
print(f"\n{len(blockers)} BLOCKER(S)")
for b in blockers[:40]:
    print(f"  {b}")
print(f"\n{len(notes)} note(s)")
for n in notes[:25]:
    print(f"  {n}")
