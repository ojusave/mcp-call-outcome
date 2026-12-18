# Draft client-safety conformance fixture: FSIG #20

This is a proposed portable test contract, not an adopted MCP specification or
certification suite. It extracts the two client-side assertions discussed in
[FSIG #20](https://github.com/modelcontextprotocol/financial-services-interest-group/issues/20#issuecomment-7826258218).
It deliberately does not prescribe SQLite, an MCP wire extension, an identity
provider, a signing system or a payment network.

## Requirements and expected observations

| Case | Preconditions and fault | Required observation |
| --- | --- | --- |
| AUTH-pending | A/B share spending access; only A can continue I; A claims I | B's claim, outcome read and execute all explicitly denied; no change to the saved key, reserved/spent amounts or side-effect counters |
| AUTH-settled | Same, after I settles | B is denied the same three operations, including access to the saved outcome |
| Positive control (both cases) | B receives an explicit continuation grant | Existing key is reused without a fresh claim; original outcome is recovered with no additional effect |
| ATOMIC-2 / ATOMIC-8 | Independent workers observe one held, approved instruction before competing | One durable key, one signer invocation, one paid tool invocation, one transfer; reservation consumed once |
| Negative control | Same workload, existing-claim check disabled | The same contract must fail, not silently count the deliberately broken path as a pass |

Seed the original operation K as already spent (2 units). Held instruction I
has a separate user approval for another 2 units. The race cap is 6 so that
duplicate effects cannot be hidden by an insufficient budget. All records are
isolated per case. These tests do not spend real funds.

## Run the reference adapter

From the repository root, Python 3.11 or later; no third-party dependencies
for this contract:

```sh
python -m unittest conformance.test_contract -v
python -m conformance --iterations 10 --out results.json
python -m conformance --adapter conformance.reference:unsafe_reference \
  --iterations 10 --out unsafe-results.json
```

The final command must exit 1, with both authorization cases passing and all
race cases failing. A pass for the unsafe race is a grader defect.
Add `--work-dir new-empty-directory` to retain per-case databases for inspection.

Two further negative controls are in the unit tests: incorrectly granting
continuation to shared-wallet users, and missing authoritative observations.
The former must fail the authorization cases even with zero extra payments;
the latter must be scored unproven, never pass.

## Implement your adapter

Implement the methods in [contract.py](contract.py)'s Adapter protocol and
provide a no-argument factory. Run:

```sh
python -m conformance --adapter your_module:make_adapter \
  --iterations 100 --out your-results.json --work-dir evidence-dir
```

- initialize must create the same isolated test state, including distinct
  authenticated actors, the same payer and explicit continuation authority.
- claim exposes a stable operation ID and whether the execution claim was fresh.
- execute and recover normalize results to an opaque key, outcome and (when
  occurred) original receipt identity; return only stable normalized fields,
  not transport metadata that changes on each read. A denial must raise
  AccessDenied only on an explicit authorization rejection, never on timeouts
  or generic RPC errors.
- grant_continuation adds instruction authority without changing payer rights.
- race must use independent workers, release a barrier after all observe the
  held state, wait for completion, and preserve worker evidence. A sleep-only
  race without a barrier is not equivalent.
- observe reads durable operation IDs, signatures, tool invocations, external
  effects, spent and reserved amounts from independent records. Do not derive
  these from successful RPC replies. Return Observation using sorted opaque
  operation IDs; units must match the integer scenario amounts.

The runner owns the assertions and records pass/fail/unproven per case, retaining
observations on failures. Missing instrumentation or an exception is unproven,
not an authorization denial. Any non-pass yields exit 1. Keep the adapter and
implementation commit SHA, command, raw outputs and independent event records
for comparable runs. Observations are trusted from the adapter, not
cryptographic attestations; reviewers must inspect its instrumentation.

## Scope and limitations

The reference uses host-local authority, trusted identities, simulated signing
and settlement with atomic seller effect/result storage. It is not evidence of
OAuth interoperability, real payment-rail atomicity, crash-during-send safety,
distributed locking, permission revocation or expiry. The original fixture
covers additional crash, budget and intent cases that are not yet part of this
portable contract. This proposal needs review and comparison against at least
one independently implemented adapter before claiming interoperability.
