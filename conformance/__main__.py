"""Run any adapter factory via 'module:factory'; non-pass results exit 1."""
import argparse
from collections import Counter
import importlib
from pathlib import Path
import tempfile

from .contract import run_contract, write_report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--adapter", default="conformance.reference:ReferenceAdapter")
    p.add_argument("--iterations", default=10, type=int)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--work-dir", type=Path, help="retain isolated scenario records in an empty directory")
    a = p.parse_args()
    module, factory = a.adapter.split(":", 1)
    make_adapter = getattr(importlib.import_module(module), factory)
    if a.work_dir:
        a.work_dir.mkdir(parents=True, exist_ok=True)
        if any(a.work_dir.iterdir()):
            p.error("--work-dir must be empty")
        report = run_contract(make_adapter, a.work_dir, a.iterations)
    else:
        with tempfile.TemporaryDirectory(prefix="fsig20-") as d:
            report = run_contract(make_adapter, Path(d), a.iterations)
    report["adapter"] = a.adapter
    write_report(report, a.out)
    counts = Counter(r["status"] for r in report["results"])
    print(dict(counts))
    return 0 if counts["pass"] == len(report["results"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
