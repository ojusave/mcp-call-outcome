# Did Stop reach the tool over stdio?

[Jan Desktop issue 9816](https://github.com/janhq/jan/issues/9816) describes a local stop while an MCP tool kept running. This fixture tests the transport boundary with disposable in-memory markers. No model, network or API key is required. Jan Desktop itself has not been tested here.

## Automated controls

From this directory, run `python3 -B -m unittest -v test_stdio_lab.py` with Python 3.12. Four tests start real subprocesses and send JSON-RPC messages over pipes. They cover overlapping calls, integer versus string identifiers, duplicate notices, a late response, a fallback deadline and shutdown with pending work.

If the MCP Python SDK is already installed, run `python3 -B test_stdio_lab.py --sdk-smoke` to measure its local task cancellation. This optional check uses the real client and emits JSON on stdout. A local run with SDK 1.29.0 on December 19, 2026 observed zero matching notices, one completed marker after the deadline and a successful follow-up ping. Other versions may differ. A successful exit means the observation completed.

## Exercise a desktop client

Use a separate test profile with no private tools or inputs. For hosts that read an MCP server map, replace the two absolute paths in this example. Other hosts can use the same executable and arguments in their settings.

```json
{
  "mcpServers": {
    "marker-test": {
      "command": "/absolute/path/to/python3",
      "args": ["-B", "/absolute/path/to/stdio_lab.py", "--hold", "15"]
    }
  }
}
```

1. Connect using MCP 2025-11-25. Invoke `write_marker` with `{"barrier":"before"}`. Wait for the server's `barrier_reached` event on stderr or a waiting slot from `inspect_markers` with `{}`.
2. Press Stop while the call is active. Keep the same server process connected. Call `inspect_markers` again and check the slot's events, state, matching count and marker count. If the host serializes tool calls, wait for the deadline before inspecting.
3. Repeat with `{"barrier":"after"}`. For a deliberate late reply, restart the fixture with `--observe-only`. Start a second operation while the first is waiting. Check whether the host incorrectly shows the first operation's result in place of the second. Use `release_marker` with `{"slot":1}` to finish the first operation early or wait for automatic release.
4. Record the client build, settings, action, barrier, slot events and outcome of the next call. Keep all traces local. A restarted server loses its in-memory results. Treat a missing trace as inconclusive.

| Observation | Interpretation |
|---|---|
| Matching notice, stopped, before | The server honored cancellation before the marker. |
| Matching notice, stopped, after | The marker survived the stop. |
| Matching notice, completed | The observer recorded the request and let work finish. |
| Zero matches, completed | No matching notice arrived during the wait. Check unmatched, invalid and late counts. |
| Input closed while waiting | The connection ended. The cancellation outcome remains unresolved. |

The server compares request ID type and value within one process. The inspector identifies each call by local slot and omits raw IDs and client metadata. Repeated notices after settlement count as late. A waiting marker finishes after 15 seconds by default, configurable from 0.1 through 90. Restart after 64 markers. Only ordinary tools are supported. This fixture does not assess UI behavior, production writes or general conformance. See [MCP cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation) and [stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).
