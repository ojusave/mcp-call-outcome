# Integration runs

These are maintainer reruns using test data. INITE's own [adapter commit](https://github.com/inite-ai/mcp-metered-execution/commit/171a9a4b64c8c8ec029563dbca857bf033823bbe)
and [original results](https://github.com/inite-ai/mcp-metered-execution/blob/171a9a4b64c8c8ec029563dbca857bf033823bbe/conformance-ojusave/demo-results.json)
are separate evidence. We reuse that adapter unchanged.

| Target | Local observation, December 28, 2026 |
| --- | --- |
| INITE demo, Node 24.24.0, Python 3.12.16 | 22/22 passed. Ten races each with two and eight workers. Every race recorded one key and one simulated transfer. |
| INITE stale worker | Both authorization cases passed. All four races failed with two distinct keys and two simulated transfers each. |
| Python MCP SDK 1.30.0 over stdio | 4/4 portable checks passed with one race per worker count. The original 22 pytest cases also passed. |

The [January 1, 2027 host-adapter rerun](../evidence/inite-host/2027-01-01/README.md)
retains the raw protected and broken-control reports, event records, aggregate
summaries, pinned source manifest and verification script. Its protected
aggregate matches INITE's published aggregate byte-for-byte. This is a local
rerun, separate from INITE's own published results.

The SDK adapter uses the reference host's SQLite claim and budget logic.
The winning worker calls the payment tool over stdio. Recovery uses the
outcome tool on a new connection. This tests the transport with a local
seller, not a second independent adopter. INITE uses its own Node host,
test wallet and local settlement ledger. The separate [payer comparison](../conformance/inite/README.md)
exercises a different layer. No live funds are involved.

From the checkout root with Python 3.12, uv, Node 24, npm and Git:

```sh
uv run --locked pytest -q
uv run --locked python -m conformance test --adapter tests.stdio_adapter:StdioAdapter \
  --iterations 1 --out stdio.json --junit stdio.xml
python -m unittest conformance.test_contract conformance.test_cli
```

To run INITE, start in the same checkout. This uses a fresh temporary
directory for the checkout, environment and reports. The first setup
downloads the demo's locked dependencies. The adapter runs offline.

```bash
set -eu
repo="$PWD"
work=$(mktemp -d)
python -m venv "$work/env"
source "$work/env/bin/activate"
python -m pip install --no-deps .
cd "$work"
git clone https://github.com/inite-ai/mcp-metered-execution.git inite
git -C inite checkout --detach 171a9a4b64c8c8ec029563dbca857bf033823bbe
node inite/demo/prepare.mjs
node --test inite/demo/held-store.test.mjs inite/demo/shared-budget.test.mjs
adapter="$PWD/inite/conformance-ojusave"
DEMO_EVIDENCE="$PWD/demo-evidence.jsonl" mcp-outcome-check test \
  --adapter-dir "$adapter" --adapter demo_adapter:make_adapter \
  --iterations 10 --out demo.json --junit demo.xml
status=0
mcp-outcome-check test --adapter-dir "$adapter" --adapter demo_adapter:make_broken_adapter \
  --iterations 2 --out broken.json --junit broken.xml 2> broken-stderr.log || status=$?
test "$status" = 1
python "$repo/ci/check_inite.py" .
```

The stale worker can log assertion errors when the budget stops additional
workers. The verifier checks the ledger counts and exact failed cases.
An adapter crash or an unproven observation cannot satisfy the negative control.
