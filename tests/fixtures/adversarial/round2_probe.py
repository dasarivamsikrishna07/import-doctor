"""Round two: attack the fixes themselves, and check nothing that worked has broken.

The en dash below is the fixture: a cp1252 file has to contain a cp1252-specific character
for the encoding check to mean anything.
"""

# ruff: noqa: RUF001

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, r"C:\Users\dasari\Documents\doctool\src")

from importdoctor.domain.errors import ImportDoctorError
from importdoctor.domain.models.issue import Severity
from importdoctor.main import build_services

OUT = Path(tempfile.mkdtemp(prefix="round2_"))
services = build_services(data_dir=OUT / "d", log_dir=OUT / "l")

# (name, bytes, what a correct reader should do)
CASES: list[tuple[str, bytes, str]] = [
    # --- attacks on the new quote check ---
    ("quote_in_header.csv", b'id,"na"me\n1,Ada\n', "header quote is balanced -> quiet"),
    ("quote_at_eof_no_newline.csv", b'id,name\n1,"Ada', "open quote -> ERROR"),
    ("three_quotes.csv", b'id,n\n1,"a"\n2,"b\n', "odd parity -> ERROR"),
    ("all_quoted_clean.csv", b'"id","name"\n"1","Ada"\n"2","Grace"\n', "balanced -> quiet"),
    ("quote_then_escape.csv", b'id,n\n1,"say ""hi"" now"\n', "escapes balanced -> quiet"),
    # --- attacks on the new row reconciliation ---
    ("crlf_line_endings.csv", b"id,name\r\n1,Ada\r\n2,Grace\r\n", "2 rows, no mismatch"),
    ("blank_lines_between.csv", b"id,name\n1,Ada\n\n2,Grace\n", "blank line must not read as loss"),
    (
        "trailing_blank_lines.csv",
        b"id,name\n1,Ada\n\n\n\n",
        "trailing blanks must not read as loss",
    ),
    ("no_trailing_newline.csv", b"id,name\n1,Ada\n2,Grace", "2 rows counted"),
    # --- attacks on the new text gate ---
    ("utf8_emoji.csv", "id,name\n1,Ada 🎉\n".encode(), "emoji is text"),
    ("utf8_cjk.csv", "id,name\n1,山田太郎\n".encode(), "CJK is text"),
    ("utf8_rtl.csv", "id,name\n1,محمد\n".encode(), "Arabic is text"),
    ("tsv_tabs.tsv", b"id\tname\n1\tAda\n", "tabs are text"),
    ("one_control_char.csv", b"id,name\n1,Ada\x07\n", "a single bell must not reject the file"),
    # --- attacks on the delimiter check ---
    ("single_col_file.csv", b"email\na@b.com\nc@d.com\n", "1 column is legitimate -> quiet"),
    ("semicolon_throughout.csv", b"id;name\n1;Ada\n2;Grace\n", "consistent ; -> quiet"),
    ("pipe_throughout.csv", b"id|name\n1|Ada\n", "consistent | -> quiet"),
    # --- other ---
    ("only_header_no_newline.csv", b"id,name", "header only"),
    ("windows_1252_dash.csv", "id,note\n1,en–dash\n".encode("cp1252"), "cp1252 text"),
    ("numeric_ids_leading_zero.csv", b"id,code\n1,00123\n2,00456\n", "leading zeros preserved"),
]

print(f"{'FILE':32}{'RESULT':10}{'ROWS':>5} {'SKIP':>5}  ISSUES / EXPECTATION")
print("-" * 122)
problems: list[str] = []
for name, data, expectation in CASES:
    path = OUT / name
    path.write_bytes(data)
    started = time.perf_counter()
    try:
        result = services.imports.open(str(path))
        ids = [i.rule_id.replace("parser.csv.", "") for i in result.issues]
        worst = max((i.severity for i in result.issues), key=lambda s: s.rank, default=None)
        tag = "ERROR" if worst is Severity.ERROR else ("warn" if result.issues else "clean")
        print(
            f"{name:32}{tag:10}{result.dataset.n_rows():>5} {result.stats.rows_skipped:>5}  "
            f"{','.join(ids) or '-':38} | {expectation}"
        )
        if "quiet" in expectation and worst is Severity.ERROR:
            problems.append(f"{name}: expected quiet, got ERROR {ids}")
        if "ERROR" in expectation and worst is not Severity.ERROR:
            problems.append(f"{name}: expected ERROR, got {tag}")
        if "preserved" in expectation:
            got = result.dataset.get(0, "code")
            if got != "00123":
                problems.append(f"{name}: leading zero lost -> {got!r}")
    except ImportDoctorError as exc:
        print(f"{name:32}{'refused':10}{'-':>5} {'-':>5}  {type(exc).__name__:38} | {expectation}")
        if "quiet" in expectation or "text" in expectation:
            problems.append(f"{name}: wrongly refused ({exc})")
    except Exception as exc:
        print(f"{name:32}{'!!CRASH':10}{'-':>5} {'-':>5}  {type(exc).__name__}: {exc}")
        problems.append(f"{name}: RAW CRASH {type(exc).__name__}: {exc}")
    _ = time.perf_counter() - started

print()
if problems:
    print(f"{len(problems)} PROBLEM(S):")
    for p in problems:
        print(f"   - {p}")
else:
    print("No problems: every case behaved as a correct reader should.")
