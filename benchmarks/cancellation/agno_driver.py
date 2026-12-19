"""Exercise the registered Agno MCPTools entrypoint on a loopback MCP server."""
import asyncio
from importlib.metadata import version
import json
import os
import re
import sys

# Set these in this driver process before importing the framework.
os.environ.update(AGNO_TELEMETRY="false", FASTMCP_TELEMETRY_MODE="off",
                  FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true",
                  NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")

import anyio
import httpx2
from agno.tools.mcp import MCPTools


async def exercise(mode):
    if mode not in {"task", "scope", "gather", "gather-shield"}:
        raise ValueError("Choose task, scope, gather or gather-shield")
    url = os.environ["MCP_TEST_URL"]
    if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}/[0-9a-f]{32}/mcp", url):
        raise ValueError("Expected a fresh loopback fixture URL")

    async with MCPTools(url=url, transport="streamable-http", protocol_mode="legacy") as toolkit:
        entrypoint = toolkit.functions["write_marker"].entrypoint
        session = toolkit.session
        if session.protocol_version != "2025-11-25":
            raise RuntimeError("Expected protocol 2025-11-25")
        scope = anyio.CancelScope()
        cancelled = False
        protected = None

        async def invoke():
            nonlocal cancelled
            try:
                await entrypoint()
            except asyncio.CancelledError:
                cancelled = True
                raise
            raise RuntimeError("Expected an in-flight tool at cancellation")

        async def worker():
            nonlocal protected
            with scope:
                if mode == "gather":
                    await asyncio.gather(invoke())
                elif mode == "gather-shield":
                    # Diagnostic control. Keep the inner task separate from
                    # repeated cancellation of gather. Its owner drains it below.
                    protected = asyncio.create_task(invoke())
                    await asyncio.gather(asyncio.shield(protected))
                else:
                    await invoke()

        async with httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=6) as client:
            pending = asyncio.create_task(worker())
            try:
                response = await client.get(url + "/ready")
                if response.status_code != 200 or response.json().get("ready") is not True:
                    raise RuntimeError("No tool dispatch")
                if mode == "task":
                    pending.cancel()
                else:
                    scope.cancel()
                try:
                    await asyncio.wait_for(pending, timeout=3)
                except asyncio.CancelledError:
                    if mode != "task":
                        raise
                if mode == "gather-shield":
                    if protected is None or protected.done() or protected.cancelling():
                        raise RuntimeError("Inner task was not isolated")
                    protected.cancel()
                    done, _ = await asyncio.wait({protected}, timeout=3)
                    if protected not in done or not protected.cancelled() or protected.cancelling() != 1:
                        raise RuntimeError("Expected one cancellation of the isolated tool")
                if not cancelled:
                    raise RuntimeError("Cancellation did not reach the registered tool")
                if not await asyncio.wait_for(session.ping(), timeout=3):
                    raise RuntimeError("MCP ping failed")
            finally:
                tasks = [t for t in (pending, protected) if t is not None]
                for t in tasks:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    return {"driver": "agno", "version": version("agno"), "mode": mode,
            "local": "cancelled", "ping": True}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(exercise(sys.argv[1]))))
