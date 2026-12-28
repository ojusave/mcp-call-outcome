import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = str(Path(__file__).resolve().parents[1] / "mcp_server.py")


async def connect_call(root, tool, arguments, actor="A", stop=None):
    env = dict(os.environ, FIXTURE_ROOT=str(root), FIXTURE_ACTOR=actor,
               FIXTURE_STOP=stop or "", FIXTURE_PID=str(root / "server.pid"))
    params = StdioServerParameters(command=sys.executable, args=[SERVER], env=env)
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            return await session.call_tool(tool, arguments)


def decode(result):
    assert not result.isError, result
    return result.structuredContent or json.loads(result.content[0].text)
