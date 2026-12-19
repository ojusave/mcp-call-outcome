# Agno cancellation comparison

The practical question is whether cancellation of a group of calls reaches the right pending tool. [Agno issue 12198](https://github.com/agno-agi/agno/issues/12198) describes a lost notification under an AnyIO cancel scope. [PR 12200](https://github.com/agno-agi/agno/pull/12200) proposes protecting cleanup from repeated cancellation. This driver exercises the released Agno component in isolation. No issue or pull request code is applied.

## Run the comparison

Use a separate environment for the Agno driver. It needs a different MCP SDK from the 1.x driver. Run from the benchmark directory with Python 3.12. Use a clean working directory and environment without credentials. Driver processes inherit environment variables.

```sh
python3.12 -m venv .venv-agno
.venv-agno/bin/python -m pip install -r requirements-agno.txt
for mode in task scope gather gather-shield
do
  python3 probe.py --out "agno-${mode}.json" --driver .venv-agno/bin/python agno_driver.py "$mode" || exit 1
done
```

Each execution uses a fresh loopback server. The Agno toolkit opens a Streamable HTTP session in legacy mode, discovers the synthetic `write_marker` tool and calls its registered Python entrypoint. The driver cancels the pending call only after the server has reached the selected barrier. It then checks that the same FastMCP session can still answer a ping. Agno's own earlier health check occurs before dispatch and does not count as the follow-up ping. The driver makes no manual MCP cancellation requests.

| Mode | Cancellation path |
| --- | --- |
| task | A single direct asyncio task cancellation. |
| scope | An AnyIO scope cancellation while directly awaiting the tool. |
| gather | The same scope cancellation while awaiting the tool through asyncio.gather. |
| gather-shield | Diagnostic control. Gather awaits a shielded task. After the cancelled scope exits, the owner sends exactly one cancellation to the tool task and waits for its termination. |

## Recorded comparison

On December 19, 2026, both Agno 3.3.0 and 3.3.5 ran on Python 3.12.16 with MCP 2.3.0, FastMCP 4.2.7 and AnyIO 4.16.0. Each version completed 48 trials. All 96 follow-up pings succeeded. Each row below covers both versions. Under this fixture's policy, a correctly matched notice stops the handler and prevents only a pending write.

| Mode | Matched notices | Writes when cancelled before commit | Writes when cancelled after commit |
| --- | ---: | ---: | ---: |
| task | 24/24 | 0/12 | 12/12 |
| scope | 24/24 | 0/12 | 12/12 |
| gather | 0/24 | 12/12 | 12/12 |
| gather-shield | 24/24 | 0/12 | 12/12 |

A successful local cancellation and healthy session coexisted with an omitted notification in the gather case. The direct scope case had no such loss. Shielding also changes task scheduling and timing. The comparison cannot validate a proposed upstream patch.

## Independent replication

For a before-and-after test, rerun the unshielded gather mode in two isolated environments differing only in the Agno build. Record both revisions, actual package versions, any incomplete trials, matched notices, marker counts and follow-up pings. Keep the direct scope and task modes as controls. Use `--repeat 3` before `--driver` for additional trials.

The driver uses the actual toolkit entrypoint, a simulated write and a programmatically created gather call. It does not exercise a full agent run, live model, AgentOS disconnect, production service, new protocol revision or third-party deployment. There is no evidence here of use by the Agno maintainers.
