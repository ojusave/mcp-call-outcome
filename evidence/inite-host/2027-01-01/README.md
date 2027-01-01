# INITE host adapter reproduction (2027-01-01)

This is a local reproduction of [Mikefluff's INITE adapter and published results](https://github.com/inite-ai/mcp-metered-execution/tree/171a9a4b64c8c8ec029563dbca857bf033823bbe/conformance-ojusave), using the [pinned draft FSIG #20 fixture](https://github.com/ojusave/mcp-call-outcome/tree/b211a55cef8ab185355b21fbb6d5a93ff0674cc2). The positive and negative tests here are reruns, not new third-party results. The earlier December 28 run is described in [the integration notes](../../../ci/README.md).

| Variant | Cases | Result | Keys / signer calls / tool calls / simulated transfers per race |
| --- | ---: | --- | --- |
| Protected, 2 workers | 10 | 10 pass | 1 / 1 / 1 / 1 |
| Protected, 8 workers | 10 | 10 pass | 1 / 1 / 1 / 1 |
| Protected authorization | 2 | 2 pass | No new effects from denied reads or recovery |
| Broken, 2 workers | 2 | 2 fail (expected) | 2 / 2 / 2 / 2 |
| Broken, 8 workers | 2 | 2 fail (expected) | 2 / 2 / 2 / 2 |
| Broken authorization | 2 | 2 pass | No new effects |

The protected run exited 0. Its aggregate matches the [published INITE aggregate](https://github.com/inite-ai/mcp-metered-execution/blob/171a9a4b64c8c8ec029563dbca857bf033823bbe/conformance-ojusave/demo-summary.json) byte-for-byte. The broken run exited 1 as required; all four concurrency failures resulted in two commits and two simulated effects. Both authorization controls passed. All workers reached the barrier; six of eight stale workers exited on the budget assertion. In each authorized recovery, the same opaque operation key and (where settled) receipt were returned with no extra payment effect.

Host denials reported zero seller lookups and no disclosure. The separate seller-side probe used a different buyer account: one lookup returned `unknown` with no disclosed answer or receipt. This does not establish seller isolation between agents sharing a buyer account.

## Reproduce from pinned source

Requires Python 3.11+ and Node 22+ with npm. This run used Python 3.12.16, Node 24.24.0 and npm 11.21.3 on Linux x86_64. Dependency preparation downloads the pinned lockfile's dependencies; the actual demo runs against isolated local test doubles.

```sh
work=$(mktemp -d)
git clone https://github.com/ojusave/mcp-call-outcome "$work/fixture"
git -C "$work/fixture" checkout --detach b211a55cef8ab185355b21fbb6d5a93ff0674cc2
git clone https://github.com/inite-ai/mcp-metered-execution "$work/inite"
git -C "$work/inite" checkout --detach 171a9a4b64c8c8ec029563dbca857bf033823bbe
(cd "$work/inite/demo"; node --input-type=module -e 'import {prepareBilling} from "./runtime.mjs"; console.log(prepareBilling())')
cd "$work/inite/conformance-ojusave"
DEMO_EVIDENCE="$work/positive-evidence.jsonl" python3 -I run.py "$work/fixture" \
  --adapter demo_adapter:make_adapter --iterations 10 --out "$work/positive-results.json"
status=0
DEMO_EVIDENCE="$work/broken-evidence.jsonl" python3 -I run.py "$work/fixture" \
  --adapter demo_adapter:make_broken_adapter --iterations 2 --out "$work/broken-results.json" || status=$?
test "$status" -eq 1
python3 -I summarize.py "$work/positive-results.json" "$work/positive-evidence.jsonl" > "$work/positive-summary.json"
python3 -I summarize.py "$work/broken-results.json" "$work/broken-evidence.jsonl" > "$work/broken-summary.json"
cmp "$work/positive-summary.json" demo-summary.json
```

The original INITE runner and adapter were unchanged. The [Billing dependency](https://github.com/inite-ai/inite-billing-service/tree/a54a317531ebf36b63ba16df485c7e1ea1140ba3) was installed using INITE's original lockfile. The separate `check_records.py` verifies that the raw reports and event records have the expected case coverage, measurements and negative outcomes, rather than treating a runner exit code as sufficient evidence. From this directory:

```sh
python3 check_records.py inite-positive-results.json inite-positive-evidence.jsonl --iterations 10
python3 check_records.py inite-broken-results.json inite-broken-evidence.jsonl --iterations 2 --broken
sha256sum -c SHA256SUMS
```

The published positive record also passed the same raw-record checker. See `manifest.json` for pinned revisions, source blob IDs, environment and exit codes. Random simulated operation and receipt identifiers are represented only by opaque digests in INITE's raw outputs. No settlement happened outside the local test rig and no real money moved.

## Scope

This run covers the draft v1 concurrency and continuation-authorization contract. It is not a test of real payment-rail settlement, independent production deployment, formal MCP adoption, OAuth interoperability, or interrupted-send recovery. The earlier [payer-only comparison](../../../conformance/inite/README.md) measures a distinct layer. INITE's own separate raw broken-control output was not present in the pinned adapter directory; the broken-run files here document this local rerun, not an additional external publication. Credit Mikefluff and INITE for the adapter and original published measurements.
