import asyncio
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pytest

from fixture import claim, init, lookup, reconcile, sign, snapshot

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


def test_sdk_replay_mismatch_and_authorization(tmp_path):
    init(tmp_path)
    key, _ = claim(tmp_path)
    sign(tmp_path, key)
    invalid = asyncio.run(connect_call(tmp_path, "payment", {"key": key, "amount": 3}))
    assert invalid.isError
    assert snapshot(tmp_path)["transfers"] == 0
    original = decode(asyncio.run(connect_call(tmp_path, "payment", {"key": key})))
    assert decode(asyncio.run(connect_call(tmp_path, "payment", {"key": key}))) == original
    assert decode(asyncio.run(connect_call(tmp_path, "get_outcome", {"key": key}))) == original
    mismatch = asyncio.run(connect_call(tmp_path, "payment", {"key": key, "amount": 3}))
    assert mismatch.isError
    before = snapshot(tmp_path)
    for tool in ("get_outcome", "payment"):
        denied = asyncio.run(connect_call(tmp_path, tool, {"key": key}, actor="B"))
        assert denied.isError
        assert "receipt:" not in str(denied)
    assert snapshot(tmp_path) == before
    assert before["transfers"] == 1


@pytest.mark.parametrize("stage,expected", [("before_transfer", "unknown"),
                                           ("after_transfer", "occurred")])
def test_sdk_server_sigkill(tmp_path, stage, expected):
    init(tmp_path)
    key, _ = claim(tmp_path)
    sign(tmp_path, key)

    async def crash():
        task = asyncio.create_task(connect_call(tmp_path, "payment", {"key": key}, stop=stage))
        try:
            async with asyncio.timeout(30):
                while not (tmp_path / "checkpoint").exists():
                    if task.done():
                        await task
                        raise AssertionError("server returned before crash point")
                    await asyncio.sleep(0.01)
            assert (tmp_path / "checkpoint").read_text() == stage
            os.kill(int((tmp_path / "server.pid").read_text()), signal.SIGKILL)
            try:
                await asyncio.wait_for(task, 10)
            except Exception:
                pass  # A lost transport response is expected after observed SIGKILL.
            else:
                raise AssertionError("killed server unexpectedly answered")
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(crash())
    result = decode(asyncio.run(connect_call(tmp_path, "get_outcome", {"key": key})))
    assert result["outcome"] == expected
    assert result == lookup(tmp_path, key)
    assert reconcile(tmp_path) == result
    s = snapshot(tmp_path)
    assert (s["signatures"], s["calls"], s["transfers"]) == (1, 1, int(expected == "occurred"))
    assert s["operations"][0]["reserved"] == (2 if expected == "unknown" else 0)


def test_sdk_client_killed_while_original_server_settles(tmp_path):
    init(tmp_path)
    client = Path(SERVER).with_name("mcp_client.py")
    proc = subprocess.Popen([sys.executable, str(client), str(tmp_path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    server_pid = None
    try:
        deadline = time.monotonic() + 30
        while not (tmp_path / "checkpoint").exists():
            assert proc.poll() is None, "client exited before checkpoint"
            assert time.monotonic() < deadline
            time.sleep(0.01)
        server_pid = int((tmp_path / "server.pid").read_text())
        assert server_pid != proc.pid
        proc.kill()
        proc.wait(timeout=10)
        assert proc.returncode == -9
        os.kill(server_pid, 0)  # The original server is still alive.
        key = snapshot(tmp_path)["operations"][0]["op_key"]
        assert reconcile(tmp_path)["outcome"] == "unknown"
        assert snapshot(tmp_path)["operations"][0]["reserved"] == 2
        (tmp_path / "release").touch()
        deadline = time.monotonic() + 30
        while lookup(tmp_path, key)["outcome"] != "occurred":
            assert time.monotonic() < deadline
            time.sleep(0.01)
        result = decode(asyncio.run(connect_call(tmp_path, "get_outcome", {"key": key})))
        assert reconcile(tmp_path) == result
        s = snapshot(tmp_path)
        assert (s["signatures"], s["calls"], s["transfers"], s["spent"]) == (1, 1, 1, 4)
        assert len(s["operations"]) == 1
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)
        if server_pid is not None:
            try:
                os.kill(server_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
