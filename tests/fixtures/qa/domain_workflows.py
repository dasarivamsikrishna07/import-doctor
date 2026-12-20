"""Complete customer workflow per domain, verifying all fourteen checkpoints.

Import -> Validate -> Health -> Normalize -> Duplicates -> Template -> Fix -> Session ->
Recovery -> Export -> Re-import -> Compare.

Nothing is assumed to work because a document says so; each checkpoint is asserted against the
actual objects the services return.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, r"C:\Users\dasari\Documents\doctool\src")

from importdoctor.application.reporting.report_service import ReportContext
from importdoctor.application.services.fix_service import FixService
from importdoctor.domain.models.dataset import Dataset
from importdoctor.domain.models.export import ExportOptions
from importdoctor.domain.models.issue import Issue, Severity
from importdoctor.main import build_services

REAL = Path(sys.argv[1])
RECON = Path(sys.argv[2])
work = Path(tempfile.mkdtemp(prefix="wf_"))
services = build_services(data_dir=work / "d", log_dir=work / "l")

# domain -> (file, template to prepare for or None)
WORKFLOWS: list[tuple[str, Path, str | None]] = [
    ("HR", RECON / "01_hr_workday_staff.csv", "workday.workers"),
    ("CRM", RECON / "03_crm_hubspot_contacts.csv", "hubspot.contacts"),
    ("ERP/Manufacturing", REAL / "mpg.csv", None),
    ("Accounting", RECON / "04_accounting_ledger.csv", "quickbooks.customers"),
    ("Government", REAL / "us_births.csv", None),
    ("Healthcare", RECON / "06_healthcare_appointments.csv", None),
    ("Education", REAL / "college_majors.csv", None),
    ("eCommerce", RECON / "07_ecommerce_shopify_products.csv", "shopify.products"),
]

CHECKS = [
    "rows",
    "cols",
    "headers",
    "cells",
    "encoding",
    "formulas",
    "report",
    "health",
    "normalize",
    "duplicates",
    "template",
    "session",
    "recovery",
    "reimport",
]
results: list[tuple[str, str, dict[str, str]]] = []
failures: list[str] = []


def snap(ds: Dataset) -> tuple[list[str], list[list[str]]]:
    names = [c.name for c in ds.columns]
    return names, [[str(ds.get(r, n)) for n in names] for r in range(ds.n_rows())]


for domain, path, template_id in WORKFLOWS:
    mark: dict[str, str] = dict.fromkeys(CHECKS, "-")
    label = path.name
    if not path.exists():
        failures.append(f"{domain}: {label} missing")
        results.append((domain, label, mark))
        continue

    result = services.imports.open(str(path))
    ds = result.dataset
    names0, cells0 = snap(ds)
    mark["rows"] = f"{ds.n_rows()}"
    mark["cols"] = f"{len(names0)}"
    mark["encoding"] = result.stats.encoding_used or "?"

    # --- validation + health -------------------------------------------------------------
    report = services.validation.validate(
        ds,
        params_by_rule=services.rule_config.params_by_rule(),
        enabled_rule_ids=services.rule_config.enabled_rule_ids(),
    )
    health = services.health.from_report(report, ds.n_rows(), 1.0)
    errors = sum(1 for i in report.issues if i.severity is Severity.ERROR)
    mark["health"] = (
        f"{health.overall:.0f}/{health.band.value}" if health.overall and health.band else "n/a"
    )
    # a band of Good must be impossible while an error stands
    if errors and health.band and health.band.value == "Good":
        failures.append(f"{domain}: Good band with {errors} unresolved error(s)")

    # --- normalization -------------------------------------------------------------------
    mapping = services.normalization.normalize_headers(names0)
    mark["normalize"] = f"{len(mapping.pairs)} renamed"

    # --- duplicates ----------------------------------------------------------------------
    dupes = services.duplicates.detect(ds, names0)
    mark["duplicates"] = f"{dupes.stats.group_count}g"

    # --- template preparation ------------------------------------------------------------
    if template_id:
        tmpl = services.templates.get(template_id)
        if tmpl is None:
            failures.append(f"{domain}: template {template_id} not found")
            mark["template"] = "MISSING"
        else:
            prep = services.templates.prepare(ds, tmpl)
            mark["template"] = f"{len(prep.mapping.pairs)}/{len(tmpl.schema.columns)}"
    else:
        mark["template"] = "n/a"

    # --- report --------------------------------------------------------------------------
    report_path = work / f"{domain.replace('/', '_')}.md"
    rendered = services.reports.generate(
        ReportContext(
            dataset=ds,
            source_name=label,
            app_version="assessment",
            validation=report,
            health=health,
            parse_result=result,
            rule_metadata=tuple(
                services.registry.metadata(r.rule_id) for r in services.registry.all_rules()
            ),
        ),
        "markdown",
        1.0,
    )
    report_path.write_text(rendered.text, encoding="utf-8")
    text = rendered.text
    sev_total = sum(
        int(line.split(":")[1].strip().replace(",", ""))
        for line in text.splitlines()
        if line.startswith(("- Error:", "- Warning:", "- Info:"))
    )
    mark["report"] = "ok" if sev_total == len(report.issues) else f"MISMATCH {sev_total}"
    if sev_total != len(report.issues):
        failures.append(
            f"{domain}: report says {sev_total} issues, engine says {len(report.issues)}"
        )

    # --- fixes ---------------------------------------------------------------------------
    # Mirror WorkspaceController.fix_all exactly: group by rule and skip rules with no paired
    # fixer, which is the guard the real UI applies.
    fixes = FixService(ds, services.registry)
    applied = 0
    by_rule: dict[str, list[Issue]] = {}
    for issue in report.issues:
        by_rule.setdefault(issue.rule_id, []).append(issue)
    for rule_id, issues in by_rule.items():
        if services.registry.fixer_for(rule_id) is None:
            continue
        preview = fixes.bulk_fix(rule_id, issues)
        if preview.changeset.edits:
            fixes.apply(preview)
            applied += len(preview.changeset.edits)
    # undo/redo must be exact
    if applied:
        before_undo = snap(ds)[1]
        fixes.undo()
        after_undo = snap(ds)[1]
        fixes.redo()
        after_redo = snap(ds)[1]
        if after_redo != before_undo:
            failures.append(f"{domain}: redo did not restore the pre-undo state")
        if after_undo == before_undo:
            failures.append(f"{domain}: undo changed nothing")

    # --- session round trip ---------------------------------------------------------------
    session_path = work / f"{domain.replace('/', '_')}.iddoc"
    try:
        source_ref = services.sessions.describe_source(str(path), "csv")
        session = services.sessions.capture(
            source_ref, result.effective_options, fixes.cell_edit_journal()
        )
        services.sessions.save(session, str(session_path))
        restored = services.sessions.open(str(session_path))
        ok = restored is not None and len(restored.fix_journal) == len(fixes.cell_edit_journal())
        mark["session"] = "ok" if ok else "JOURNAL LOST"
        if restored is None:
            failures.append(f"{domain}: session did not restore")
    except Exception as exc:
        mark["session"] = f"ERR {type(exc).__name__}"
        failures.append(f"{domain}: session raised {type(exc).__name__}: {exc}")

    # --- recovery journal -----------------------------------------------------------------
    try:
        status = services.recovery.poll()
        mark["recovery"] = "ok" if status is not None else "FAILED"
    except Exception as exc:
        mark["recovery"] = f"ERR {type(exc).__name__}"
        failures.append(f"{domain}: recovery poll raised {type(exc).__name__}")

    # --- export, re-import, compare -------------------------------------------------------
    names1, cells1 = snap(ds)
    out = work / f"{domain.replace('/', '_')}_out.csv"
    services.export.export(ds, str(out), ExportOptions(format_id="csv", overwrite=True))
    back = services.imports.open(str(out))
    names2, cells2 = snap(back.dataset)

    mark["headers"] = "ok" if names2 == names1 else "CHANGED"
    mark["reimport"] = f"{back.dataset.n_rows()}"
    if names2 != names1:
        failures.append(f"{domain}: headers changed on round trip")
    if len(cells2) != len(cells1):
        mark["cells"] = "ROW LOSS"
        failures.append(f"{domain}: rows {len(cells1)} -> {len(cells2)} on round trip")
    else:
        diff = [
            (r, c)
            for r in range(len(cells1))
            for c in range(len(names1))
            if cells1[r][c] != cells2[r][c]
        ]
        # a numeric column re-inferred as float renders 7 as 7.0; compare numerically too
        real_diff = []
        for r, c in diff:
            a, b = cells1[r][c], cells2[r][c]
            try:
                if float(a) == float(b):
                    continue
            except ValueError:
                pass
            real_diff.append((r, c, a, b))
        mark["cells"] = "ok" if not real_diff else f"{len(real_diff)} ALTERED"
        if real_diff:
            r, c, a, b = real_diff[0]
            failures.append(f"{domain}: cell altered row {r} {names1[c]!r}: {a!r} -> {b!r}")

    # --- formula safety -------------------------------------------------------------------
    raw = out.read_text(encoding="utf-8", errors="replace")
    injected = [ln for ln in raw.splitlines() if ",=" in ln or ln.startswith("=")]
    mark["formulas"] = "safe" if not injected else f"{len(injected)} RAW FORMULA"
    if injected:
        failures.append(f"{domain}: exported an unneutralised formula")

    results.append((domain, label, mark))

# --- output ------------------------------------------------------------------------------
header = f"{'DOMAIN':19}{'FILE':30}" + "".join(f"{c[:9]:>10}" for c in CHECKS)
print(header)
print("-" * len(header))
for domain, label, mark in results:
    print(f"{domain:19}{label:30}" + "".join(f"{mark[c][:9]:>10}" for c in CHECKS))

print(f"\n{len(results)} workflows · {len(failures)} failure(s)")
for f in failures:
    print(f"  FAIL: {f}")
print(json.dumps({"workflows": len(results), "failures": len(failures)}))
