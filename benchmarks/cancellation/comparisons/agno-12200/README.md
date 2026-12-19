# Does the cancellation reach the server with the change in Agno PR 12200?

December 19, 2026 · [Issue](https://github.com/agno-agi/agno/issues/12198) · [Proposed fix by somuai](https://github.com/agno-agi/agno/pull/12200) · [Benchmark snapshot](https://github.com/ojusave/mcp-call-outcome/tree/cd7bd71a7546f4d1165337ed8ebce9b254f7b244/benchmarks/cancellation)

The main check was an AnyIO scope canceling a call through `asyncio.gather`. The client stopped waiting and the follow-up ping worked in both environments. The server saw a matching notice in 0 of 12 trials with the base module and 12 of 12 with the proposed module.

| Outcome in the plain gather case | Base | Proposed |
|---|---:|---:|
| Matching notice without a session ID | 0/6 | 6/6 |
| Matching notice with a session ID | 0/6 | 6/6 |
| Pending write went through | 6/6 | 0/6 |
| Earlier write remained committed | 6/6 | 6/6 |
| Subsequent ping succeeded | 12/12 | 12/12 |

The other three modes each saw 12/12 matching notices on both sides. There were 48 valid trials per environment. The 96 trials here are separate from the original 248 HTTP trials.

## What changed

Two fresh environments used the same [Agno 3.3.5 dependency list](../../locks/agno-335.txt). Only the installed file `agno/utils/mcp.py` differed. The source was checked against the exact Git blob on each side of the pull request. The JSON package version identifies the underlying distribution. The extra `module_overlay` field identifies the substituted file.

| Input | Source | Git blob | Local observations |
|---|---|---|---|
| Base | [a37fce7](https://github.com/agno-agi/agno/blob/a37fce7c4357962f1224f350927aa82e492b4e5b/libs/agno/agno/utils/mcp.py) | e996e6d9eae5e46c0efea6391f963d278286fc00 | [base.json](base.json) |
| Proposed | [9a8703e](https://github.com/somuai/agno/blob/9a8703e6a6182bf417ad41fd7972e477a73e5d08/libs/agno/agno/utils/mcp.py) | 13e885256757cbf3febc10392fb78c2edd72bd17 | [head.json](head.json) |

## Recheck

From the [benchmark directory](../../), validate the saved runs with Python 3.12.

```sh
python3 benchmark.py --verify comparisons/agno-12200/base.json
python3 benchmark.py --verify comparisons/agno-12200/head.json --require-notice
```

For an independent check, install the complete base and candidate builds separately. In each environment, run the following command from the benchmark directory with a fresh output filename. Compare plain gather first. The shielded row is a separate control.

```sh
python benchmark.py --profile agno --repeat 3 --workers 2 --out replication.json
```

These local measurements used a registered MCPTools entrypoint, a loopback HTTP fixture, and disposable SQLite markers. They do not exercise a full source build, an AgentOS disconnect, or a deployed agent. Timing and scheduler behavior can differ. The server was configured to stop only on a matching notice, and a prior commit was never rolled back. No independent team run or maintainer approval is implied.
