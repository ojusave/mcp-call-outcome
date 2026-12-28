"""CLI for the FSIG #20 draft. Keep the original flag-only invocation working."""
import argparse
from collections import Counter
import importlib
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

from .contract import run_contract, write_report

TEMPLATE = '''"""Implement these methods against isolated test infrastructure only."""
from pathlib import Path

from conformance.contract import AccessDenied, Observation


class Host:
    def initialize(self, root: Path, *, cap: int):
        # Seed spent=2, a separate held instruction costing 2, shared wallet,
        # and only A delegated. Raise AccessDenied only for explicit refusals.
        raise NotImplementedError("Connect an isolated test host first")

    def claim(self, actor: str) -> tuple[str, bool]:
        """Return the stable key and whether this worker won the claim."""
        raise NotImplementedError

    def execute(self, actor: str) -> dict:
        """Run the host's ordinary execute-or-recover path."""
        raise NotImplementedError

    def recover(self, actor: str) -> dict:
        """Return key, outcome (unknown/occurred) and original receipt if settled."""
        raise NotImplementedError

    def grant_continuation(self, actor: str):
        raise NotImplementedError

    def race(self, workers: int):
        """Gate separate workers after all see held, then run and join them."""
        raise NotImplementedError

    def observe(self) -> Observation:
        """Read the ledger and counters independently of response messages."""
        raise NotImplementedError
'''


def write_junit(report, path):
    rows = report["results"]
    counts = Counter(row["status"] for row in rows)
    suite = ET.Element("testsuite", name=report["contract"], tests=str(len(rows)),
                       failures=str(counts["fail"]), errors=str(counts["unproven"]))
    for row in rows:
        case = ET.SubElement(suite, "testcase", classname=report["adapter"], name=row["case"])
        if row["status"] != "pass":
            kind = "failure" if row["status"] == "fail" else "error"
            reason = re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]",
                            "?", row["reason"])
            ET.SubElement(case, kind, message=reason, type=row["status"])
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(
        description="Check delegated recovery and single execution under contention.",
        epilog="Use init to generate an adapter, or test without flags to run the SQLite example.")
    p.add_argument("command", nargs="?", choices=["test", "init"], default="test")
    p.add_argument("--adapter", default="conformance.reference:ReferenceAdapter",
                   help="trusted Python module:factory (default: bundled SQLite example)")
    p.add_argument("--adapter-dir", type=Path, help="directory containing a trusted adapter")
    p.add_argument("--iterations", default=10, type=int, help="races per worker count (default 10)")
    p.add_argument("--out", type=Path, default=Path("results.json"), help="JSON report path")
    p.add_argument("--junit", type=Path, help="also emit JUnit XML")
    p.add_argument("--work-dir", type=Path, help="retain case records in an empty directory")
    a = p.parse_args(args)
    if a.command == "init":
        if args != ["init"]:
            p.error("init takes no test options")
        try:
            with Path("outcome_adapter.py").open("x", encoding="utf-8") as out:
                out.write(TEMPLATE)
        except OSError as exc:
            p.error(str(exc))
        print("Edit outcome_adapter.py, then run:")
        print("mcp-outcome-check test --adapter-dir . --adapter outcome_adapter:Host")
        return 0

    if a.iterations < 1:
        p.error("--iterations must be positive")
    if a.junit and a.out.resolve() == a.junit.resolve():
        p.error("use separate paths for JSON and JUnit")
    if a.adapter_dir and not a.adapter_dir.is_dir():
        p.error("--adapter-dir must be a directory")
    module, sep, factory = a.adapter.partition(":")
    if not sep or not factory.isidentifier() or not all(s.isidentifier() for s in module.split(".")):
        p.error("--adapter must be module:factory")
    if a.adapter_dir:
        sys.path.insert(0, str(a.adapter_dir.resolve()))
    try:
        make_adapter = getattr(importlib.import_module(module), factory)
    except (ImportError, AttributeError) as exc:
        p.error(f"cannot load {a.adapter}: {exc}")
    if not callable(make_adapter):
        p.error("adapter factory must be callable")
    try:
        if a.work_dir:
            root = a.work_dir.resolve()
            root.mkdir(parents=True, exist_ok=True)
            if any(root.iterdir()):
                p.error("--work-dir must be empty")
            report = run_contract(make_adapter, root, a.iterations)
        else:
            with tempfile.TemporaryDirectory(prefix="fsig20-") as d:
                report = run_contract(make_adapter, Path(d), a.iterations)
        report["adapter"] = a.adapter
        for path in (a.out, a.junit):
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
        write_report(report, a.out)
        if a.junit:
            write_junit(report, a.junit)
    except OSError as exc:
        p.error(str(exc))
    counts = Counter(r["status"] for r in report["results"])
    print(f"{a.adapter}  pass={counts['pass']} fail={counts['fail']} "
          f"unproven={counts['unproven']}  {a.out}")
    return 1 if counts["fail"] or counts["unproven"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
