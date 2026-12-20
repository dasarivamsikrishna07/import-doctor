"""Evaluate Import Doctor against every dataset, as a buyer would.

Per dataset: open, record findings, verify rows and columns survived, export, re-read the export
and compare every cell against what was first read. Anything lost, invented or altered without a
recorded fix is a defect.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, r"C:\Users\dasari\Documents\doctool\src")

from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.domain.types import CellValue
from importdoctor.main import build_services

DATA = Path(sys.argv[1])
WORK = Path(tempfile.mkdtemp(prefix="qa_"))
truth = json.loads((DATA / "_ground_truth.json").read_text(encoding="utf-8"))
services = build_services(data_dir=WORK / "d", log_dir=WORK / "l")

defects: list[str] = []
summary: list[tuple[str, str, str, str, str]] = []


def cells(dataset: Dataset) -> list[list[CellValue]]:
    names = [c.name for c in dataset.columns]
    return [[dataset.get(r, n) for n in names] for r in range(dataset.n_rows())]


for path in sorted(DATA.iterdir()):
    if path.name.startswith("_") or path.suffix not in {".csv", ".xlsx"}:
        continue
    name = path.name
    expected = truth.get(name)
    print("=" * 100)
    print(name)

    # 1. open
    try:
        result = services.imports.open(str(path))
    except ImportDoctorError as exc:
        print(f"  REFUSED: {type(exc).__name__}: {exc}")
        defects.append(f"{name}: refused a legitimate file - {exc}")
        summary.append((name, "REFUSED", "-", "-", "defect"))
        continue
    except Exception as exc:
        print(f"  RAW CRASH: {type(exc).__name__}: {exc}")
        defects.append(f"{name}: RAW CRASH {type(exc).__name__}: {exc}")
        summary.append((name, "CRASH", "-", "-", "defect"))
        continue

    ds = result.dataset
    n_rows, n_cols = ds.n_rows(), len(ds.columns)
    print(
        f"  parsed        : {n_rows} rows x {n_cols} cols, encoding={result.stats.encoding_used!r}"
    )

    # 2/3. reader findings, and row/column preservation against ground truth
    reader = [(i.severity.value, i.rule_id) for i in result.issues]
    print(f"  reader findings: {reader or 'none'}")
    status = "ok"
    if expected:
        if n_rows != expected["rows"]:
            defects.append(f"{name}: expected {expected['rows']} rows, parsed {n_rows}")
            status = "ROW MISMATCH"
        if n_cols != expected["cols"]:
            defects.append(f"{name}: expected {expected['cols']} cols, parsed {n_cols}")
            status = "COL MISMATCH"
        print(f"  ground truth  : {expected['rows']} rows x {expected['cols']} cols -> {status}")

    # 4. validation
    report = services.validation.validate(
        ds,
        params_by_rule=services.rule_config.params_by_rule(),
        enabled_rule_ids=services.rule_config.enabled_rule_ids(),
    )
    by_sev: dict[str, int] = {}
    for issue in report.issues:
        by_sev[issue.severity.value] = by_sev.get(issue.severity.value, 0) + 1
    fired = sorted({i.rule_id for i in report.issues})
    print(f"  validation    : {len(report.issues)} issues {by_sev}")
    print(f"  rules fired   : {fired or 'none'}")

    # 5/6. export and round-trip every cell
    before = cells(ds)
    out = WORK / f"rt_{path.stem}.csv"
    services.export.export(ds, str(out), ExportOptions(format_id="csv", overwrite=True))
    reread = services.imports.open(str(out))
    after = cells(reread.dataset)

    if len(before) != len(after):
        defects.append(f"{name}: round trip changed row count {len(before)} -> {len(after)}")
        status = "ROUNDTRIP ROWS"
    else:
        changed = [
            (r, c, before[r][c], after[r][c])
            for r in range(len(before))
            for c in range(min(len(before[r]), len(after[r])))
            if str(before[r][c]) != str(after[r][c])
        ]
        if changed:
            status = "ROUNDTRIP CELLS"
            defects.append(f"{name}: {len(changed)} cell(s) altered by export/re-import")
            for r, c, b, a in changed[:4]:
                print(f"    ALTERED row {r} col {c}: {b!r} -> {a!r}")
        else:
            print(f"  round trip    : {len(before)} rows, every cell identical")

    errors = by_sev.get("error", 0)
    summary.append(
        (
            name,
            f"{n_rows}x{n_cols}",
            str(len(report.issues)),
            str(errors),
            status,
        )
    )

print("\n" + "=" * 100)
print(f"{'DATASET':38}{'SHAPE':>10}{'ISSUES':>8}{'ERRORS':>8}  STATUS")
print("-" * 100)
for row in summary:
    print(f"{row[0]:38}{row[1]:>10}{row[2]:>8}{row[3]:>8}  {row[4]}")

print(f"\n{len(summary)} datasets, {len(defects)} defect(s)")
for d in defects:
    print(f"  DEFECT: {d}")
