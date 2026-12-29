# MCP Outcome Check

Can two workers spend the same approval? Can a second actor read the first
actor's result just because they share a wallet? Run the same checks against
a local example or your own host. The runner records durable effects and
writes JSON and JUnit XML. It is an experimental test contract for
[FSIG #20](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20).

## Try the runner

Use Python 3.11+ on Linux or macOS in a fresh virtual environment.
The wheel has no runtime dependencies. To install version 0.1.0 from PyPI
once published, use `python -m pip install mcp-outcome-check==0.1.0`.
You can also install the latest source directly from GitHub:

```sh
python -m pip install "https://github.com/ojusave/mcp-call-outcome/archive/refs/heads/main.zip"
mcp-outcome-check test --iterations 1 --out reference.json --junit reference.xml
```

Or run directly from a checkout with `python -m conformance --iterations 1 --out reference.json`.
Both commands run **only the bundled SQLite example**. Expect two authorization
cases and two races to pass. Each iteration adds one two-worker race and one
eight-worker race. To verify that the checks catch a real double execution:

```sh
mcp-outcome-check test --adapter conformance.reference:unsafe_reference --iterations 1 --out broken.json
```

Expect exit 1, two passing authorization cases and two failed races. Inspect
`evidence.after.transfer_count` in each failed row. Both should be 2.

## Test your own host

```sh
mcp-outcome-check init
# Implement the seven methods in outcome_adapter.py against your test host.
mcp-outcome-check test --adapter-dir . --adapter outcome_adapter:Host \
  --iterations 10 --out reports/host.json --junit reports/host.xml
```

The starter returns **unproven** until implemented. Only load trusted adapter
code and use an isolated ledger with simulated payments. The runner needs
observations from your host, signer and settlement records. An MCP endpoint
URL alone cannot supply them. See the [adapter contract](https://github.com/ojusave/mcp-call-outcome/blob/main/conformance/README.md)
and [INITE's external example](https://github.com/inite-ai/mcp-metered-execution/tree/171a9a4b64c8c8ec029563dbca857bf033823bbe/conformance-ojusave).

| Result | Meaning | JUnit |
| --- | --- | --- |
| pass | All assertions for this case held | passing case |
| fail | An observation contradicted the contract | failure |
| unproven | An adapter or observation was unavailable | error |

Exit 0 requires every case to pass. Any failed or unproven case exits 1.
Invalid CLI arguments exit 2. Reports overwrite the specified files. Keep
identifiers opaque and review reports before sharing them.

## GitHub Actions

After checking out your repository, setting up Python 3.11+ and installing
your adapter's dependencies, add this step to a Linux or macOS job. For version 0.1.0 use the release tag `v0.1.0` once available.
For repeatable builds, pin the action to a reviewed commit SHA.

```yaml
- uses: ojusave/mcp-call-outcome@main
  with:
    adapter: outcome_adapter:Host
    adapter-dir: .
    iterations: '10'
    report-dir: outcome-reports
```

The action requires an explicit adapter. It writes `results.json` and
`results.xml` in the report directory even when a case fails. It needs no
write permissions, live wallet or repository secrets. The
[repository CI](https://github.com/ojusave/mcp-call-outcome/blob/main/.github/workflows/client-conformance.yml) exercises wheel
installation, the composite action, the reference controls and INITE's pinned
adapter. [SDK CI](https://github.com/ojusave/mcp-call-outcome/blob/main/.github/workflows/tests.yml) runs the crash suite and the
same portable contract over stdio.

## Scope and prior work

- [Zambo's A1–A5 contract](https://github.com/zambodotdev/lost-response-test-contract/blob/main/CONTRACT.md)
  covers recovery after a committed response is lost. [OpenAdapt's prototype](https://github.com/OpenAdaptAI/mcp-backend-state-poc)
  counts backend writes after denial and retry. [MCP conformance #663](https://github.com/modelcontextprotocol/conformance/pull/663)
  concerns a proposed call-statement client scenario. This runner does not
  repeat those protocol or gateway tests.
- The portable suite reuses the existing [draft v1 contract](https://github.com/ojusave/mcp-call-outcome/tree/b211a55cef8ab185355b21fbb6d5a93ff0674cc2/conformance).
  Its subject is a host that claims an independently approved instruction
  under contention and enforces who can continue it. The host profile expects
  one signer invocation. It cannot grade a payer designed to re-sign the same
  operation directly. Multiple signer calls alone do not prove multiple transfers.
- See [integration results and reproduction](https://github.com/ojusave/mcp-call-outcome/blob/main/ci/README.md). These experiments
  do not certify compliance with MCP or demonstrate live payment safety.

## Original crash and handoff experiment


[![Fixture tests](https://github.com/ojusave/mcp-call-outcome/actions/workflows/tests.yml/badge.svg)](https://github.com/ojusave/mcp-call-outcome/actions/workflows/tests.yml)

An independent, reproducible experiment for [FSIG issue #20](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20). It tests how a held instruction becomes a separately approved operation under concurrent workers and process crashes.

The central invariant: **atomically claim the approved instruction, persist its operation key and reserve its budget before signing or dispatch.** A replacement worker uses the saved key for reconciliation. Merely persisting each worker's independently generated key is insufficient.

This follows Mikefluff's [sequential handoff results](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20#issuecomment-7817492524) and [concurrent/interrupted-send results](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20#issuecomment-7823798381). It also includes the latter comment's requested negative control: sharing wallet spending authority does not grant continuation of another worker's instruction or access to its saved answer. This is independent corroboration and a negative control, not a claim that those scenarios remain untested upstream.

### Reproduce

Requires Python 3.11+ on macOS or Linux and [uv](https://docs.astral.sh/uv/). CI uses Python 3.12 and the committed lockfile (MCP Python SDK 1.30.0, the SDK's 1.x API).

```sh
uv sync --locked
uv run pytest -q -s --junitxml=test-results.xml
```

The default runs 22 pytest cases, including 300 process races. To check setup quickly:

```sh
RACE_ITERATIONS=2 uv run pytest -q
```

The negative-control test **passes when the deliberately unsafe implementation produces two transfers**. It is not a skipped or expected-failure test. Every race launches fresh Python interpreters; no shared in-memory lock protects the claim. A gate makes every racing worker read the held state before any worker proceeds.

### Cases

| Scenario | Asserted outcome |
| --- | --- |
| 100 races, two protected workers | One key, signature, paid tool invocation and transfer per approval |
| 100 races, eight protected workers | Same |
| 100 forced races, two unsafe workers | Two distinct keys and two transfers despite persisting both keys before send |
| SIGKILL after claim | Same key and reservation retained; unknown; no signature or transfer |
| SIGKILL after signing | No additional signing or send; unknown; reservation retained |
| SIGKILL after tool invocation, before transfer | Unknown; reservation retained |
| SIGKILL after transfer commitment | Recover original result; count budget once |
| Delayed original request after replacement lookup | Reconcile original key; no replacement payment |
| Three successive processes, five intent/budget branches | Preserve instruction visibility, evidence source and link to K |
| Shared wallet, missing continuation grant | Deny claim and result access, both pending and settled |
| Explicit continuation grant, positive control | Access existing operation without new signing or dispatch |
| Two distinct approvals, shared cap 3 / 5 | One transfer / two transfers, each costing 2 |
| Same key, changed parameters | Reject mismatch; preserve original result |
| SDK replay and authorization | Recover same result, reject unauthorized reads/sends and unapproved amount |
| SDK server SIGKILL before / after transfer | Unknown / original result after server restart |
| SDK client SIGKILL with original server alive | Replacement sees unknown, original server later settles, lookup recovers it |

The five intent branches are undecided, model-suggested retry, application-confirmed retry, user-approved separate instruction with insufficient budget, and the same instruction with sufficient budget. K is already recorded as spent (2 units); caps are 3 and 5. Tests never move real funds.

### Model and boundaries

`fixture.py` uses three SQLite files: client state, simulated signer records, and simulated seller settlement. The host uses `BEGIN IMMEDIATE` and `synchronous=FULL`. Its claim transaction checks continuation authority, evidence and available budget, then writes the operation's approval reference, key, reservation and instruction transition together. Each instruction also retains its parent K and evidence source.

Only the fresh claim winner signs and dispatches. A contender or replacement reconciles. The seller binds a key to a parameter digest and stores its simulated effect and result in one transaction. Reconciliation converts reserved budget to spent budget atomically and idempotently. The unsafe variant deliberately removes the existing-claim check while still persisting before send and checking budget.

`mcp_server.py` and `mcp_client.py` use the official Python MCP SDK over stdio. The integration tests run real client/server processes and send SIGKILL at durable checkpoints. The client-death test leaves the original seller alive, obtains an unknown lookup, then releases the original request to settle.

**Limits:** this is a test model, not a production payment implementation or INITE integration. Signatures, receipts and settlement are simulated; the seller's effect/result atomicity is an explicit assumption, not a solution to atomicity with an external payment rail. Local SQLite tests do not prove safety under network partitions, disk failure or independent host databases. SIGKILL is process-failure testing, not power-loss testing. No distributed fencing, lease expiry, key expiry or revocation race is modeled.

The authority checks are a host-local ACL. In SDK tests the trusted launcher supplies identity through an environment variable; no actor field is accepted from tool arguments. This tests separation of wallet and continuation grants, **not OAuth authentication or a production seller authorization design**. The local test seller can inspect the host store; real deployments must enforce their own authenticated scope without that assumption.

**Safety costs liveness here:** after a crash between claim and dispatch, an absent seller record remains unknown. The operation and reservation can remain pending indefinitely. The fixture does not redispatch or release budget on absence alone. A production system needs authoritative reconciliation or an explicitly safe recovery protocol.

### Original evidence

[Local raw output](https://github.com/ojusave/mcp-call-outcome/blob/main/evidence/local.log), [JUnit report](https://github.com/ojusave/mcp-call-outcome/blob/main/evidence/local.xml), and [environment/source manifest](https://github.com/ojusave/mcp-call-outcome/blob/main/evidence/manifest.json) accompany the implementation. GitHub Actions runs the full suite on Linux and macOS and retains its own logs and JUnit artifacts. Consult each run's status; a configured workflow is not itself evidence of a pass.
