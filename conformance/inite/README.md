# Independent INITE payer comparison

Pinned [INITE Billing commit a54a317](https://github.com/inite-ai/inite-billing-service/commit/a54a317531ebf36b63ba16df485c7e1ea1140ba3),
which implements shared funding-wallet caps and MCP operation ownership. This
comparison does not modify INITE production code or use any live credentials.
It injects an independent test into the upstream wallet E2E fixture, running
its actual AgentPaymentsService against real PostgreSQL with the same mocked
identity entry, signer and network boundaries used by that fixture.

The experiment records the actual reservation rows and counts signer calls
under a barrier for two different agents sharing an operation key and for
two/eight concurrent requests by a single agent sharing a key. It also seeds
the paid status on the original payer row and checks another agent's signing
attempt. The seeded state is not a performed payment or proof of result access.

The full portable contract remains **unproven** against INITE: the payer is not
a host exposing a held instruction claim, continuation grant, original saved
result or independently observed committed transfers. The probe reports the
single-signer criterion independently of reservation uniqueness; re-signing
the same nonce may be intentional in INITE and does not establish duplicate
settlement. There is no assertion that a behavior differing from this stricter
draft is a vulnerability.

## Reproduce

Start the upstream test PostgreSQL/Redis services, install with npm ci, run
the upstream Prisma migrations, then from this repository:

```sh
python conformance/inite/inject.py /path/to/pinned-inite-checkout
cd /path/to/pinned-inite-checkout
FSIG_INITE_REPORT=/tmp/inite-observations.json npx jest --runInBand --forceExit test/wallet-agents.spec.ts
```

The full existing suite is necessary because its setup tests establish the
wallet before the independent probe runs. The dedicated GitHub workflow
provisions isolated services, runs the pinned source and retains the raw
report and Jest results. No money is moved.
