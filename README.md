# MCP call outcome: client handoff fixture

[![Fixture tests](https://github.com/ojusave/mcp-call-outcome/actions/workflows/tests.yml/badge.svg)](https://github.com/ojusave/mcp-call-outcome/actions/workflows/tests.yml)

An independent, reproducible experiment for [FSIG issue #20](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20). It tests how a held instruction becomes a separately approved operation under concurrent workers and process crashes.

The central invariant: **atomically claim the approved instruction, persist its operation key and reserve its budget before signing or dispatch.** A replacement worker uses the saved key for reconciliation. Merely persisting each worker's independently generated key is insufficient.

This follows Mikefluff's [sequential handoff results](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20#issuecomment-7817492524) and [concurrent/interrupted-send results](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20#issuecomment-7823798381). It also includes the latter comment's requested negative control: sharing wallet spending authority does not grant continuation of another worker's instruction or access to its saved answer. This is independent corroboration and a negative control, not a claim that those scenarios remain untested upstream.

## Reproduce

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

## Cases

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

## Model and boundaries

`fixture.py` uses three SQLite files: client state, simulated signer records, and simulated seller settlement. The host uses `BEGIN IMMEDIATE` and `synchronous=FULL`. Its claim transaction checks continuation authority, evidence and available budget, then writes the operation's approval reference, key, reservation and instruction transition together. Each instruction also retains its parent K and evidence source.

Only the fresh claim winner signs and dispatches. A contender or replacement reconciles. The seller binds a key to a parameter digest and stores its simulated effect and result in one transaction. Reconciliation converts reserved budget to spent budget atomically and idempotently. The unsafe variant deliberately removes the existing-claim check while still persisting before send and checking budget.

`mcp_server.py` and `mcp_client.py` use the official Python MCP SDK over stdio. The integration tests run real client/server processes and send SIGKILL at durable checkpoints. The client-death test leaves the original seller alive, obtains an unknown lookup, then releases the original request to settle.

**Limits:** this is a test model, not a production payment implementation or INITE integration. Signatures, receipts and settlement are simulated; the seller's effect/result atomicity is an explicit assumption, not a solution to atomicity with an external payment rail. Local SQLite tests do not prove safety under network partitions, disk failure or independent host databases. SIGKILL is process-failure testing, not power-loss testing. No distributed fencing, lease expiry, key expiry or revocation race is modeled.

The authority checks are a host-local ACL. In SDK tests the trusted launcher supplies identity through an environment variable; no actor field is accepted from tool arguments. This tests separation of wallet and continuation grants, **not OAuth authentication or a production seller authorization design**. The local test seller can inspect the host store; real deployments must enforce their own authenticated scope without that assumption.

**Safety costs liveness here:** after a crash between claim and dispatch, an absent seller record remains unknown. The operation and reservation can remain pending indefinitely. The fixture does not redispatch or release budget on absence alone. A production system needs authoritative reconciliation or an explicitly safe recovery protocol.

## Evidence and contributing upstream

[Local raw output](evidence/local.log), [JUnit report](evidence/local.xml), and [environment/source manifest](evidence/manifest.json) accompany the implementation. GitHub Actions runs the full suite on Linux and macOS and retains its own logs and JUnit artifacts. Consult each run's status; a configured workflow is not itself evidence of a pass.

The intended next step is to agree on a shared-fixture location and adapt these assertions to it, including comparison against INITE. No upstream PR is implied by this repository.


### Portable client safety contract

The experimental [conformance harness](conformance/README.md) extracts
continuation authority and atomic claim assertions behind a replaceable adapter.
Run it without dependencies using `python -m conformance --out results.json`.
It includes explicit negative controls and reports each case independently;
no claim of upstream adoption or third-party conformance is made.
