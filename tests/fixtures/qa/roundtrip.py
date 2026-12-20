"""Phase 4 on real data: import -> validate -> fix -> export -> import -> compare everything.

Two independent round trips per dataset.

  A. No fixes. The export must reproduce every cell exactly. Any difference is corruption.
  B. All fixes applied. The re-imported file must match the fixed in-memory state exactly.
     Any difference means a fix was not written, or the writer altered it on the way out.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, r"C:\Users\dasari\Documents\doctool\src")

from importdoctor.application.services.fix_service import FixService
from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.main import build_services

DATA = Path(sys.argv[1])
LIMIT_MB = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
work = Path(tempfile.mkdtemp(prefix="rt_"))
services = build_services(data_dir=work / "d", log_dir=work / "l")

defects: list[str] = []
rows_out: list[tuple[str, str, str, str, str, str]] = []


def snapshot(ds: Dataset) -> tuple[list[str], list[list[str]]]:
    names = [c.name for c in ds.columns]
    return names, [[str(ds.get(r, n)) for n in names] for r in range(ds.n_rows())]


for path in sorted(DATA.iterdir()):
    if path.suffix.lower() not in {".csv", ".xlsx"}:
        continue
    size_mb = path.stat().st_size / 1024 / 1024
    name = path.name
    try:
        started = time.perf_counter()
        result = services.imports.open(str(path))
        import_s = time.perf_counter() - started
    except ImportDoctorError as exc:
        defects.append(f"{name}: refused - {exc}")
        rows_out.append((name, f"{size_mb:.1f}", "REFUSED", "-", "-", str(exc)[:40]))
        continue
    except Exception as exc:
        defects.append(f"{name}: RAW CRASH {type(exc).__name__}: {exc}")
        rows_out.append((name, f"{size_mb:.1f}", "CRASH", "-", "-", type(exc).__name__))
        continue

    ds = result.dataset
    names0, cells0 = snapshot(ds)
    reader = [i.rule_id for i in result.issues]
    status = "ok"

    # --- A. round trip with no fixes -------------------------------------------------------
    out_a = work / f"a_{path.stem}.csv"
    services.export.export(ds, str(out_a), ExportOptions(format_id="csv", overwrite=True))
    back_a = services.imports.open(str(out_a))
    names_a, cells_a = snapshot(back_a.dataset)

    if names_a != names0:
        defects.append(f"{name}: headers changed on export/import")
        status = "HEADERS"
    elif len(cells_a) != len(cells0):
        defects.append(f"{name}: rows {len(cells0)} -> {len(cells_a)} with no fixes applied")
        status = "ROWS"
    else:
        diffs = [
            (r, c)
            for r in range(len(cells0))
            for c in range(len(names0))
            if cells0[r][c] != cells_a[r][c]
        ]
        if diffs:
            r, c = diffs[0]
            defects.append(
                f"{name}: {len(diffs)} cell(s) altered with no fixes applied, "
                f"e.g. row {r} {names0[c]!r}: {cells0[r][c]!r} -> {cells_a[r][c]!r}"
            )
            status = "CELLS"

    # --- B. round trip with every fix applied ----------------------------------------------
    fix_status = "-"
    if size_mb <= LIMIT_MB and status == "ok":
        report = services.validation.validate(
            ds,
            params_by_rule=services.rule_config.params_by_rule(),
            enabled_rule_ids=services.rule_config.enabled_rule_ids(),
        )
        fixable = [i for i in report.issues if i.suggested_fix is not None]
        if not fixable:
            fix_status = "no fixes"
        else:
            fixes = FixService(ds, services.registry)
            previews = [fixes.auto_fix(i) for i in fixable]
            applied = 0
            for preview in previews:
                if preview is not None and preview.changeset.edits:
                    fixes.apply(preview)
                    applied += len(preview.changeset.edits)
            names1, cells1 = snapshot(ds)
            out_b = work / f"b_{path.stem}.csv"
            services.export.export(ds, str(out_b), ExportOptions(format_id="csv", overwrite=True))
            back_b = services.imports.open(str(out_b))
            names_b, cells_b = snapshot(back_b.dataset)
            if names_b != names1 or len(cells_b) != len(cells1):
                defects.append(f"{name}: fixed export changed shape")
                fix_status = "SHAPE"
            else:
                diffs = [
                    (r, c)
                    for r in range(len(cells1))
                    for c in range(len(names1))
                    if cells1[r][c] != cells_b[r][c]
                ]
                if diffs:
                    r, c = diffs[0]
                    defects.append(
                        f"{name}: {len(diffs)} fixed cell(s) not preserved, "
                        f"e.g. row {r} {names1[c]!r}: {cells1[r][c]!r} -> {cells_b[r][c]!r}"
                    )
                    fix_status = "LOST FIX"
                else:
                    fix_status = f"{applied} fixed ok"
    elif size_mb > LIMIT_MB:
        fix_status = "skipped (large)"

    rows_out.append(
        (
            name,
            f"{size_mb:.1f}",
            f"{ds.n_rows()}x{len(names0)}",
            f"{import_s:.2f}s",
            status,
            fix_status if not reader else f"{fix_status} | reader:{','.join(reader)}",
        )
    )

print(f"{'DATASET':26}{'MB':>7}{'SHAPE':>14}{'IMPORT':>9}  {'RT-A':10}RT-B / NOTES")
print("-" * 118)
for row in rows_out:
    print(f"{row[0]:26}{row[1]:>7}{row[2]:>14}{row[3]:>9}  {row[4]:10}{row[5]}")

print(f"\n{len(rows_out)} datasets · {len(defects)} defect(s)")
for d in defects:
    print(f"  DEFECT: {d}")
