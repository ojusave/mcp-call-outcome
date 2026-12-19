# Did Stop reach the tool?

**Cancellation benchmark 0.1** · December 19, 2026 · Ordinary MCP 2025-11-25 tool calls

A canceled client call, a cancellation delivered to the server, a stopped handler and a prevented write are four different observations. This benchmark records them independently. Use it to check a client update or shutdown path without a model, a vendor account or live tools.

Open **Results.html** locally to inspect the bundled runs. The five HTTP reports cover 248 trials, including 32 controls. The separate stdio smoke test is outside that count. These are assisted local experiments with transient markers. No independent user, endorsement, deployment or production incident is established.

## What changed the outcome

| Path | Correct notice | Pending writes that went through | Earlier writes that remained |
|---|---:|---:|---:|
| TypeScript, no session ID, close immediately | 0/20 | 10/10 | 10/10 |
| Same path, ping before close | 20/20 | 0/10 | 10/10 |
| Same path, wait for the notice's HTTP acknowledgment | 20/20 | 0/10 | 10/10 |
| TypeScript, session ID, close with session termination | 20/20 | 0/10 | 10/10 |
| Agno, direct AnyIO scope cancellation | 24/24 | 0/12 | 12/12 |
| Agno, same scope with asyncio.gather | 0/24 | 12/12 | 12/12 |
| Agno, shielded inner task canceled once outside the scope | 24/24 | 0/12 | 12/12 |

The table shows selected comparisons. Each TypeScript row pools versions 1.32.0 and 1.32.3. Each Agno row pools 3.3.0 and 3.3.5 using MCP 2.3.0, FastMCP 4.2.7 and AnyIO 4.16.0. Results were consistent across both tested versions in each pair. Each notice denominator spans both write timings. Timings split 50/50.

**Practical finding.** Adding a health check to a teardown test can hide a missed cancellation. Test the production close sequence first. Then compare it with a ping and a bounded wait for actual acknowledgment. A ping provides a timing comparison and cannot prove delivery. In the session-ID path the SDK also attempts DELETE and the test server replies 405. That adds work before close, so these experiments do not isolate a causal effect of the ID alone.

**What these trials cannot tell you.** Timing can vary with the scheduler and network. These are controlled contrasts on one machine. The server deliberately holds an unfinished write until a matching cancellation is honored or the driver exits. When the client exits without delivery the fixture allows the write to finish. Neither the resulting write rate nor the cancellation frequency estimates a real service's failure rate. The [protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation) makes cancellation optional. The [transport guidance](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports#sending-messages-to-the-server) distinguishes disconnects from cancellation. No compliance ranking is inferred.

## Reproduce

Use a clean environment. Tested with Python 3.12.16 on Linux x86-64 and Node 24.24.0. Installation fetches packages. All bundled measurements use localhost or pipes. Use only trusted drivers, since subprocesses inherit the environment. No credentials are needed.

**Fast offline check** with Python 3.12. The unit tests also run the stdio fixture over real pipes.

```sh
python3 -B -m unittest -v
python3 benchmark.py --verify examples/ts-1320.json
python3 benchmark.py --verify examples/agno-335.json
```

**HTTP controls** with Node 22+ and Python. No package installation needed. Numeric 0 and string "0" must not match. With observe-only policy the server records a correct notice and completes the write.

```sh
python3 benchmark.py --profile controls --repeat 2 --out controls-run.json
```

**Three-item batch** using the TypeScript SDK. The first item completes. The second reaches a known barrier, then its own abort signal fires. The driver ends the loop and the server checks that no third item arrived. The client performs the selected cleanup. No extra ping occurs on the immediate-close or acknowledgment paths. The fetch observer counts cancellation requests and 202 acknowledgments seen by the time of its final sample. The fixture separately counts matching deliveries. A response may arrive too late for the observer.

```sh
npm ci --ignore-scripts --no-audit --no-fund
python3 benchmark.py --profile typescript --repeat 5 --out sdk-1320.json
```

To run SDK 1.32.3, use a second clean copy of this directory. Copy the two package files in locks/ts-1323 over that copy's package files before npm ci, then use a new output name. The [n8n report](https://github.com/n8n-io/n8n/issues/47388#issuecomment-7718277967), [dependency pin](https://github.com/n8n-io/n8n/blob/51a1e384065dee75257fb14c660a43f416024f45/pnpm-workspace.yaml) and [pending change](https://github.com/n8n-io/n8n/pull/47392) motivated this test. The benchmark runs the SDK and its own loop. It cannot establish how the n8n application handles later items.

**Agno** using the installed MCPTools entrypoint. Repeat in separate environments. The supplied Linux package lists differ only in Agno version.

```sh
for build in 330 335
do
  python3.12 -m venv ".venv-$build" || exit 1
  ".venv-$build/bin/python" -m pip install -r "locks/agno-$build.txt" || exit 1
  ".venv-$build/bin/python" benchmark.py --profile agno --workers 2 --repeat 3 --out "agno-$build.json" || exit 1
done
```

See [AGNO.md](AGNO.md) for the four paths and the [existing PR](https://github.com/agno-agi/agno/pull/12200). The shielded variant is a diagnostic control. Neither a complete agent nor the proposed patch ran here.

**Desktop clients.** Use [STDIO.md](STDIO.md) to run the inspector, overlap calls, cancel one and check late replies. This addresses part of the [Jan reporter's request](https://github.com/janhq/jan/issues/9816). Jan Desktop itself has not been tested. The optional legacy SDK measurement uses requirements-legacy.txt in its own venv. Run `python test_stdio_lab.py --sdk-smoke` or `python benchmark.py --profile legacy --out legacy.json`. The [SDK maintainer](https://github.com/modelcontextprotocol/python-sdk/issues/3990#issuecomment-7597739938) has already addressed expectations for 1.x.

## Use in CI

Each run shuffles the full matrix with a fixed seed and refuses to overwrite a result. The server checks the ID type and value and enforces session headers. Each HTTP case runs with its own fixture. Incomplete trials are reported separately. Exit 0 means the observations and controls are internally consistent. Exit 1 indicates a control or consistency failure. Exit 2 indicates an incomplete or unreadable run. Add `--require-notice` for a client policy requiring a matching notice in every non-control case. Expect exit 1 for the included TypeScript and Agno comparisons under that policy. It is deliberately stricter than the protocol.

For an independent run, keep both positive and negative results. Record exact client commit, configuration, OS, package versions, command, raw JSON and observed difference. A runner can compare a released build and a candidate on one machine. Report the handling of pending and already committed markers separately. Count a project as using the benchmark only once it confirms a run or incorporates a check. Raw logs and customer data are unnecessary.

To add a new client, use the command after `python3 probe.py --driver`. It gets MCP_TEST_URL for a random loopback fixture. Initialize, call write_marker with empty arguments, wait for GET on MCP_TEST_URL plus /ready, cancel the tool, ping on the original session, and print a single JSON object like `{"driver":"demo","version":"1","mode":"task","local":"cancelled","ping":true}` within 14 seconds. Do not add a ping to study immediate teardown. Use the batch path in benchmark.py and ts-sdk.mjs for a teardown comparison.
