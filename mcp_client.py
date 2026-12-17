"""One client process, used to kill the client while its seller remains alive."""
import asyncio
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from fixture import claim, reconcile, sign


async def main():
    root = Path(sys.argv[1])
    key, fresh = claim(root)
    if not fresh:
        raise RuntimeError("client expected a fresh operation")
    sign(root, key)
    params = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("mcp_server.py"))],
        env=dict(os.environ, FIXTURE_ROOT=str(root), FIXTURE_ACTOR="A",
                 FIXTURE_STOP="before_transfer", FIXTURE_PID=str(root / "server.pid")))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            result = await session.call_tool("payment", {"key": key})
            if result.isError:
                raise RuntimeError("payment failed")
    reconcile(root)


if __name__ == "__main__":
    asyncio.run(main())
