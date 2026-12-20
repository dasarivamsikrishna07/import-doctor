# ruff: noqa: S310  - the repository list is a fixed literal of https endpoints
"""Fetch 100+ real public datasets by enumerating public dataset repositories."""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

REPOS = [
    ("mwaskom/seaborn-data", "", "research/social"),
    ("vega/vega-datasets", "data", "mixed public"),
    ("plotly/datasets", "", "mixed public"),
]


def get(url: str, timeout: int = 60) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "qa-eval"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body: bytes = response.read()
    return body


wanted: list[tuple[str, str, str]] = []
for repo, subdir, domain in REPOS:
    api = f"https://api.github.com/repos/{repo}/contents/{subdir}".rstrip("/")
    try:
        listing = json.loads(get(api))
    except Exception as exc:
        print(f"  listing failed for {repo}: {exc}")
        continue
    for entry in listing:
        name = entry.get("name", "")
        if entry.get("type") != "file":
            continue
        if not name.lower().endswith((".csv", ".tsv", ".xlsx", ".xls")):
            continue
        size = entry.get("size", 0)
        if size < 200 or size > 90 * 1024 * 1024:
            continue
        wanted.append((f"{repo.split('/')[0][:4]}_{name}", entry["download_url"], domain))
    print(f"  {repo}: {len([w for w in wanted])} cumulative candidates")

print(f"\ndownloading {len(wanted)} files...")
ok = 0
for name, url, _domain in wanted:
    target = OUT / name
    if target.exists():
        ok += 1
        continue
    try:
        target.write_bytes(get(url))
        ok += 1
    except Exception as exc:
        print(f"  FAIL {name}: {type(exc).__name__}")

total_bytes = sum(p.stat().st_size for p in OUT.iterdir() if p.is_file())
print(f"\n{ok} files, {total_bytes / 1024 / 1024:.1f} MB in {OUT}")
