"""Exercise a fresh process over real pipes for each test, without a model."""
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import unittest


class StdioTests(unittest.TestCase):
    def connect(self, *opts):
        self.p = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("stdio_lab.py")), *opts],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, encoding="utf8")
        self.addCleanup(self.close)
        self.q = queue.Queue()
        self.thread = threading.Thread(target=self.read_pipe, daemon=True)
        self.thread.start()
        self.req(100, "initialize", protocolVersion="2025-11-25", capabilities={},
                 clientInfo={"name": "local", "version": "1"})
        self.assertEqual(self.take(100)["protocolVersion"], "2025-11-25")
        self.req(None, "notifications/initialized")

    def read_pipe(self):
        for line in self.p.stdout:
            self.q.put(json.loads(line))

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
            self.fail("Fixture stayed alive after EOF")
        finally:
            self.thread.join(1)
            self.p.stdout.close()
            self.p.stderr.close()
        self.assertEqual(self.p.returncode, 0)

    def req(self, rid, method, **params):
        obj = {"jsonrpc": "2.0", "method": method, "params": params}
        if rid is not None:
            obj["id"] = rid
        self.p.stdin.write(json.dumps(obj) + "\n")
        self.p.stdin.flush()

    def take(self, rid):
        msg = self.q.get(timeout=3)
        self.assertEqual(msg["id"], rid)
        self.assertIs(type(msg["id"]), type(rid))
        self.assertIn("result", msg)
        return msg["result"]

    def read_tool(self, rid):
        result = self.take(rid)
        self.assertFalse(result["isError"])
        return json.loads(result["content"][0]["text"])

    def call(self, rid, name, **arguments):
        self.req(rid, "tools/call", name=name, arguments=arguments)

    def inspect(self, rid):
        self.call(rid, "inspect_markers")
        return self.read_tool(rid)

    def cancel(self, rid):
        self.req(None, "notifications/cancelled", requestId=rid)

    def test_id_types_overlap_and_repeat(self):
        self.connect()
        self.call(0, "write_marker", barrier="before")
        self.call("0", "write_marker", barrier="after")
        self.cancel(False)
        self.cancel(11)
        self.cancel(0)
        self.cancel(0)
        view = self.inspect(101)
        self.assertEqual((view["invalid"], view["unmatched"]), (1, 1))
        a, b = view["calls"]
        self.assertEqual((a["matching"], a["late"], a["state"], a["marker_rows"]), (1, 1, "stopped", 0))
        self.assertEqual((b["matching"], b["state"], b["marker_rows"]), (0, "waiting", 1))
        self.cancel("0")
        b = self.inspect(102)["calls"][1]
        self.assertEqual((b["matching"], b["state"], b["marker_rows"]), (1, "stopped", 1))
        self.req(103, "ping")
        self.assertEqual(self.take(103), {})

    def test_late_reply_keeps_original_id(self):
        self.connect("--observe-only")
        self.call("a", "write_marker", barrier="before")
        self.cancel("a")
        self.call("b", "write_marker", barrier="after")
        self.call(104, "release_marker", slot=1)
        a = self.read_tool("a")
        self.assertEqual((a["state"], a["matching"], a["marker_rows"]), ("completed", 1, 1))
        self.assertTrue(self.read_tool(104)["released"])
        self.assertEqual(self.inspect(105)["calls"][1]["state"], "waiting")
        self.call(106, "release_marker", slot=2)
        self.assertEqual(self.read_tool("b")["slot"], 2)
        self.assertTrue(self.read_tool(106)["released"])

    def test_fallback_and_late_cancel(self):
        self.connect("--hold", "0.15")
        self.call(7, "write_marker", barrier="before")
        self.assertIn("deadline", self.read_tool(7)["events"])
        self.cancel(7)
        a = self.inspect(107)["calls"][0]
        self.assertEqual((a["late"], a["matching"], a["marker_rows"]), (1, 0, 1))

    def test_discover_wrong_id_and_shutdown(self):
        self.connect("--hold", "90")
        self.req(108, "tools/list")
        self.assertEqual({t["name"] for t in self.take(108)["tools"]},
                         {"write_marker", "inspect_markers", "release_marker"})
        self.call(5, "write_marker", barrier="before")
        self.cancel("5")
        view = self.inspect(109)
        self.assertEqual(view["unmatched"], 1)
        self.assertEqual(view["calls"][0]["state"], "waiting")
        # Cleanup closes stdin with a live operation. The process must exit promptly.


async def sdk_smoke():
    """Optional measurement against an installed MCP SDK. No expected outcome."""
    import asyncio
    from importlib.metadata import version
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    path = Path(__file__).resolve().with_name("stdio_lab.py")
    params = StdioServerParameters(command=sys.executable, args=["-B", str(path), "--hold", "1.5"])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            async def inspect():
                return json.loads((await client.call_tool("inspect_markers", {})).content[0].text)
            info = await client.initialize()
            await client.list_tools()
            pending = asyncio.create_task(client.call_tool("write_marker", {"barrier": "before"}))
            try:
                while not (await inspect())["calls"]:
                    await asyncio.sleep(.01)
                pending.cancel()
                try:
                    await pending
                except asyncio.CancelledError:
                    pass
                else:
                    raise RuntimeError("Missed the cancellation window")
                while (snapshot := await inspect())["calls"][0]["state"] == "waiting":
                    await asyncio.sleep(.05)
                await client.send_ping()
                print(json.dumps({"driver": "mcp-python", "version": version("mcp"),
                                  "protocol": info.protocolVersion, "transport": "stdio",
                                  "local": "cancelled", "ping": True, **snapshot}, indent=2))
            finally:
                if not pending.done():
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sdk-smoke"]:
        import asyncio
        asyncio.run(asyncio.wait_for(sdk_smoke(), timeout=12))
    else:
        unittest.main()
