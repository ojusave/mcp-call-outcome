"""Cross-check the upstream demo's independent worker log and runner reports."""
import json
from pathlib import Path
from collections import Counter
import sys


def verify(folder, iterations, broken):
    name = "broken" if broken else "demo"
    report = json.loads((folder / f"{name}.json").read_text())
    rows = report["results"]
    expected = {"AUTH-pending": "pass", "AUTH-settled": "pass"}
    expected.update({f"ATOMIC-{n}-{i:03}": "fail" if broken else "pass"
                     for n in (2, 8) for i in range(1, iterations + 1)})
    if len(rows) != len(expected) or {r["case"]: r["status"] for r in rows} != expected:
        raise SystemExit(f"{name}: unexpected statuses, see {name}.json")
    for row in rows:
        if row["case"].startswith("ATOMIC"):
            after = row["evidence"]["after"]
            effects = 2 if broken else 1
            if (len(set(after["operation_keys"])), after["transfer_count"]) != (effects, effects):
                raise SystemExit(f"{name}: missing key or transfer evidence for {row['case']}")
    if not broken:
        events = [json.loads(s) for s in (folder / "demo-evidence.jsonl").read_text().splitlines()]
        races = [r for r in events if r["operation"] == "race"]
        if Counter(r["case"] for r in races) != Counter(k for k in expected if k.startswith("ATOMIC")):
            raise SystemExit("absent or duplicated worker records")
        for r in races:
            n = int(r["case"].split("-")[1])
            if (r["ready"], r["processes"], r["noDecision"], r["askedToSign"]) != (n, n, 0, 1):
                raise SystemExit(f"incomplete worker observations for {r['case']}")
    print(name, Counter(r["status"] for r in rows))


if __name__ == "__main__":
    verify(Path(sys.argv[1]), 10, False)
    verify(Path(sys.argv[1]), 2, True)
