"""Feed every adversarial file through the real import + validation path and report.

A customer never sees a traceback. Anything that reaches here as a raw exception type rather
than a typed, message-carrying domain error is a defect.
"""

from __future__ import annotations

import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, r"C:\Users\dasari\Documents\doctool\src")

FILES = Path(sys.argv[1])

from importdoctor.domain.errors import ImportDoctorError  # noqa: E402
from importdoctor.main import build_services  # noqa: E402

services = build_services(
    data_dir=Path(tempfile.mkdtemp(prefix="adv_data_")),
    log_dir=Path(tempfile.mkdtemp(prefix="adv_log_")),
)

rows = []
for path in sorted(FILES.iterdir()):
    if path.suffix == ".py":
        continue
    started = time.perf_counter()
    verdict, detail = "", ""
    try:
        result = services.imports.open(str(path))
        ds = result.dataset
        n_rows, n_cols = ds.n_rows(), len(ds.columns)
        names = [c.name for c in ds.columns]
        try:
            report = services.validation.validate(
                ds,
                params_by_rule=services.rule_config.params_by_rule(),
                enabled_rule_ids=services.rule_config.enabled_rule_ids(),
            )
            verdict = "OPENED"
            detail = f"{n_rows} rows x {n_cols} cols, {len(report.issues)} issues"
            if n_cols and len(set(names)) != len(names):
                detail += "  [DUPLICATE COLUMN NAMES KEPT]"
        except ImportDoctorError as exc:
            verdict = "VALIDATION REFUSED"
            detail = f"{type(exc).__name__}: {exc}"
        except Exception as exc:  # any untyped failure is exactly what this suite reports
            verdict = "!! VALIDATION CRASH"
            detail = f"{type(exc).__name__}: {exc}"
    except ImportDoctorError as exc:
        verdict = "REFUSED (typed)"
        detail = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # any untyped failure is exactly what this suite reports
        verdict = "!! RAW CRASH"
        detail = f"{type(exc).__name__}: {str(exc)[:130]}"
        traceback.print_exc(limit=2)
    elapsed = time.perf_counter() - started
    rows.append((path.name, verdict, f"{elapsed:.2f}s", detail))

width = max(len(r[0]) for r in rows) + 2
print(f"\n{'FILE'.ljust(width)}{'VERDICT'.ljust(21)}{'TIME'.ljust(8)}DETAIL")
print("-" * 132)
for name, verdict, elapsed, detail in rows:
    print(f"{name.ljust(width)}{verdict.ljust(21)}{elapsed.ljust(8)}{detail}")

crashes = [r for r in rows if "!!" in r[1]]
print(f"\n{len(rows)} files · {len(crashes)} raw crash(es)")
for name, verdict, _, detail in crashes:
    print(f"   {verdict}  {name}: {detail}")
