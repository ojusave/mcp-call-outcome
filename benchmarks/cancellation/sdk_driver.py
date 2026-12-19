"""Local Python SDK driver. The explicit case adds one manual notification as a control."""
from datetime import timedelta
import asyncio
import importlib.metadata
import json
import os
import re
import sys
import anyio
import httpx
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client


async def exercise(mode):
    url = os.environ["MCP_TEST_URL"]
    if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}/[0-9a-f]{32}/mcp", url):
        raise ValueError("Expected a fresh local fixture URL")
    if mode not in {"task","scope","gather","timeout","explicit"}:
        raise ValueError("Pick task, scope, gather, timeout or explicit")
    ids = []
    async def observe(request):
        if request.method == "POST":
            msg = json.loads(await request.aread())
            if msg.get("method") == "tools/call":
                ids.append(msg["id"])

    async with httpx.AsyncClient(timeout=8,trust_env=False,follow_redirects=False,
                                 event_hooks={"request":[observe]}) as http:
        async with streamable_http_client(url,http_client=http) as (reader,writer,_):
            async with ClientSession(reader,writer) as session:
                init = await session.initialize()
                if init.protocolVersion != "2025-11-25":
                    raise RuntimeError("This test is pinned to MCP 2025-11-25")
                await session.list_tools()
                scope = anyio.CancelScope()
                state = {}
                async def call():
                    try:
                        timeout = timedelta(seconds=0.35) if mode=="timeout" else None
                        await session.call_tool("write_marker", {}, read_timeout_seconds=timeout)
                    except asyncio.CancelledError:
                        state["local"]="cancelled"
                        raise
                    except Exception as exc:
                        if mode!="timeout" or getattr(getattr(exc,"error",None),"code",None)!=408:
                            raise
                        state["local"]="timeout"
                    else:
                        raise RuntimeError("Tool completed before the fault")
                async def worker():
                    with scope:
                        if mode=="gather":
                            await asyncio.gather(call())
                        else:
                            await call()
                pending=asyncio.create_task(worker())
                try:
                    ack = await http.get(url+"/ready",timeout=6)
                    if ack.status_code != 200 or not ack.json().get("ready") or len(ids)!=1:
                        raise RuntimeError("Tool dispatch not observed")
                    if mode in ("scope","gather"):
                        scope.cancel()
                    elif mode!="timeout":
                        pending.cancel()
                    try:
                        await asyncio.wait_for(pending,timeout=3)
                    except asyncio.CancelledError:
                        if mode not in ("task","explicit"):
                            raise
                    if mode=="explicit":
                        # Use the actual outgoing ID. Never guess an SDK's counter.
                        note=types.CancelledNotification(method="notifications/cancelled",
                            params=types.CancelledNotificationParams(requestId=ids[0],reason="test"))
                        await session.send_notification(types.ClientNotification(note))
                    await asyncio.wait_for(session.send_ping(),timeout=3)
                finally:
                    if not pending.done():
                        pending.cancel()
                        await asyncio.gather(pending,return_exceptions=True)
    return {"driver":"mcp-python","version":importlib.metadata.version("mcp"),
            "mode":mode,"local":state["local"],"ping":True}

if __name__=="__main__":
    print(json.dumps(asyncio.run(exercise(sys.argv[1]))))
