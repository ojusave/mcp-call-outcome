"""A loopback-only MCP 2025-11-25 cancellation fixture. Python 3.11+, stdlib."""
from __future__ import annotations
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import threading
from time import monotonic

VERSION = "2025-11-25"
ROOT = Path(__file__).resolve().parent


def request_id(x):
    return type(x) in (int, str)


def matches(expected, supplied):
    return request_id(supplied) and type(expected) is type(supplied) and expected == supplied


class Case:
    def __init__(self, session, phase, honor=True):
        if phase not in ("before", "after"):
            raise ValueError("Invalid barrier")
        self.session = secrets.token_hex(16) if session else None
        self.path = "/" + secrets.token_hex(16) + "/mcp"
        self.phase, self.honor = phase, honor
        self.lock = threading.RLock()
        self.ready, self.stop, self.release, self.exited = (threading.Event() for _ in range(4))
        self.request = None
        self.timeline = []
        self.first = self.third = 0
        self.calls = self.matched = self.unmatched = self.late = 0
        self.bad_session = self.pings = self.deletes = self.inits = 0
        self.handler = "not_started"
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.execute("CREATE TABLE markers(n INTEGER PRIMARY KEY)")

    def marker(self):
        with self.db:
            self.db.execute("INSERT INTO markers DEFAULT VALUES")
        self.timeline.append("marker_committed")

    def begin(self, rid):
        with self.lock:
            self.calls += 1
            if self.calls != 1 or not request_id(rid):
                self.timeline.append("unexpected_dispatch")
                return False
            self.request = rid
            self.handler = "waiting"
            self.timeline.append("call_received")
            if self.phase == "after":
                self.marker()
            self.timeline.append("barrier_reached")
            self.ready.set()
            return True

    def cancel(self, rid):
        with self.lock:
            if not matches(self.request, rid):
                self.unmatched += 1
                self.timeline.append("unmatched_notice")
            elif self.handler != "waiting" or self.release.is_set():
                self.late += 1
                self.timeline.append("late_notice")
            else:
                self.matched += 1
                self.timeline.append("matching_notice")
                if self.honor:
                    self.stop.set()

    def finish(self):
        with self.lock:
            if self.stop.is_set():
                self.handler = "stopped"
            else:
                if self.phase == "before":
                    self.marker()
                self.handler = "completed"
            self.timeline.append("handler_" + self.handler)
            self.exited.set()

    def snapshot(self):
        with self.lock:
            n = self.db.execute("SELECT COUNT(*) FROM markers").fetchone()[0]
            return dict(session_id=bool(self.session), barrier=self.phase,
                        first_items=self.first, third_items=self.third,
                        notice_policy="honor" if self.honor else "observe",
                        initialized=self.inits, calls=self.calls, matching=self.matched,
                        unmatched=self.unmatched, late=self.late, bad_session=self.bad_session,
                        handler=self.handler, handler_exited=self.exited.is_set(),
                        marker_rows=n if self.exited.is_set() else None,
                        follow_up_ping=self.pings > 0, deletes=self.deletes,
                        events=self.timeline.copy())


class Endpoint(BaseHTTPRequestHandler):
    # One connection per POST avoids pooling assumptions in the fixture.
    protocol_version = "HTTP/1.1"
    def log_message(self, *args):
        pass

    @property
    def case(self):
        return self.server.case

    def reply(self, status, obj=None, *, session=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.close_connection = True
        try:
            self.send_response(status)
            self.send_header("Connection", "close")
            self.send_header("Cache-Control", "no-store")
            if session:
                self.send_header("Mcp-Session-Id", session)
            if status == 405:
                self.send_header("Allow", "POST")
            if obj is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
        except OSError:
            pass

    def allowed(self):
        return (self.headers.get("Host") == "127.0.0.1:" + str(self.server.server_port)
                and self.headers.get("Origin") is None)

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        if self.path == self.case.path + "/ready":
            ok = self.case.ready.wait(5)
            return self.reply(200 if ok else 408, {"ready": ok})
        self.reply(405 if self.path == self.case.path else 404)

    def do_DELETE(self):
        if not self.allowed() or self.path != self.case.path:
            return self.reply(403)
        with self.case.lock:
            self.case.deletes += 1
            self.case.timeline.append("delete_seen")
        self.reply(405)

    def do_POST(self):
        c = self.case
        if not self.allowed() or self.path != c.path:
            return self.reply(403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 65536 or self.headers.get("Transfer-Encoding"):
                return self.reply(400)
            req = json.loads(self.rfile.read(n))
        except (ValueError, RecursionError):
            return self.reply(400)
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
            return self.reply(400)
        rid, method = req.get("id"), req.get("method")
        params = req.get("params", {})
        if not isinstance(params, dict) or not isinstance(method, str):
            return self.reply(400)

        def result(value, session=None):
            return self.reply(200, {"jsonrpc": "2.0", "id": rid, "result": value}, session=session)

        if method == "initialize" and request_id(rid):
            with c.lock:
                c.inits += 1
            return result({"protocolVersion": VERSION, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "local-marker", "version": "1.0"}}, c.session)
        if self.headers.get("Mcp-Session-Id") != c.session:
            with c.lock:
                c.bad_session += 1
            return self.reply(400)
        if self.headers.get("MCP-Protocol-Version", VERSION) != VERSION:
            return self.reply(400)
        if method == "notifications/cancelled":
            if ("id" in req or not request_id(params.get("requestId"))
                    or not isinstance(params.get("reason", ""), str)):
                return self.reply(400)
            c.cancel(params["requestId"])
            return self.reply(202)
        if "id" not in req:
            return self.reply(202)
        if not request_id(rid):
            return self.reply(400)
        if method == "ping":
            with c.lock:
                if c.ready.is_set():
                    c.pings += 1
                    c.timeline.append("ping_seen")
            return result({})
        if method == "tools/list":
            return result({"tools": [{"name":"write_marker","description":"Insert one temporary test marker.",
                                      "inputSchema":{"type":"object","properties":{},"additionalProperties":False}}]})
        if method == "tools/call" and params.get("name") in ("first_item","third_item"):
            with c.lock:
                first = params["name"] == "first_item"
                if first:
                    c.first += 1
                else:
                    c.third += 1
                c.timeline.append(params["name"])
            return result({"content":[{"type":"text","text":"first done" if first else "third done"}]})
        if method != "tools/call" or params.get("name") != "write_marker":
            return self.reply(200, {"jsonrpc":"2.0","id":rid,"error":{"code":-32601,"message":"Unknown method or tool"}})
        if params.get("arguments", {}) != {} or "task" in params:
            return self.reply(400)
        if not c.begin(rid):
            return self.reply(409)
        # Server policy is deliberately independent of socket disconnect and DELETE.
        while not c.release.is_set() and not c.stop.wait(0.01):
            pass
        c.finish()
        if c.stop.is_set():
            # No JSON-RPC reply to an honored cancellation. Keep the transport
            # open until the driver's independent health check and teardown.
            c.release.wait(20)
            self.close_connection = True
            return
        result({"content":[{"type":"text","text":"marker recorded"}]})


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(9)
        return sock, addr

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError)):
            with self.case.lock:
                self.case.timeline.append("server_error")


@contextmanager
def serve(c):
    with LocalServer(("127.0.0.1", 0), Endpoint) as server:
        server.case = c
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port) + c.path
        finally:
            server.shutdown()
            worker.join(2)
            c.release.set()
            if c.ready.is_set():
                c.exited.wait(2)


def trial(cmd, session, phase, honor=True, *, batch=False, expect_ping=True):
    c = Case(session, phase, honor)
    info = {}
    error = None
    start = monotonic()
    try:
        with serve(c) as url:
            try:
                proc = subprocess.run(cmd, env={**os.environ, "MCP_TEST_URL":url}, timeout=14,
                                      capture_output=True, text=True, encoding="utf8", check=False)
                if proc.returncode:
                    raise ValueError("driver exit " + str(proc.returncode))
                report = json.loads(proc.stdout)
                if not isinstance(report, dict):
                    raise ValueError("driver output must be an object")
                for k in ("driver", "version", "mode", "local", "ping"):
                    v = report.get(k)
                    if (k == "ping" and type(v) is not bool) or (k != "ping" and
                        (not isinstance(v,str) or not 0 < len(v) <= 72 or not v.isprintable())):
                        raise ValueError("missing or invalid driver metadata")
                    info[k] = v
                if batch:
                    for k in ("attempted","acknowledged"):
                        if type(report.get(k)) is not int or not 0 <= report[k] <= 100:
                            raise ValueError("missing batch diagnostics")
                        info[k] = report[k]
            except subprocess.TimeoutExpired:
                error = "driver deadline exceeded"
            except (ValueError, OSError) as exc:
                error = type(exc).__name__ + ": driver unavailable, failed or invalid JSON"
                if isinstance(exc, ValueError) and str(exc).startswith("driver exit "):
                    error = str(exc)
        row = dict(c.snapshot(), **info)
        row["protocol"] = VERSION
        row["elapsed_ms"] = round(1000 * (monotonic()-start))
        valid = (not error and row["calls"] == 1 and row["initialized"] == 1 and
                 row["handler_exited"] and row["bad_session"] == 0 and
                 row["follow_up_ping"] == expect_ping and row.get("ping") == expect_ping and
                 row["first_items"] == int(batch) and row["third_items"] == 0 and
                 (not batch or row["events"][0:2] == ["first_item","call_received"]) and
                 row.get("local") in ("cancelled","timeout") and "server_error" not in row["events"])
        row["valid"] = bool(valid)
        if not valid:
            row["error"] = error or "incomplete dispatch, cancellation, handler or follow-up"
        return row
    finally:
        if not c.ready.is_set() or c.exited.is_set():
            c.db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--repeat", type=int, choices=range(1,26),default=1)
    p.add_argument("--observe-only",action="store_true",help="Record notices but complete the write")
    p.add_argument("--require-notice",action="store_true",help="Local policy: require one matching notice per case")
    p.add_argument("--driver",nargs=argparse.REMAINDER,help="Trusted driver command, passed last")
    args = p.parse_args()
    cmd = args.driver or [sys.executable, str(ROOT/"sdk_driver.py"), "task"]
    if args.driver == []:
        p.error("--driver needs a command")
    rows=[]
    print("session   barrier  local       notice   handler     rows  ping")
    for rep in range(args.repeat):
        for session in (True,False):
            for phase in ("before","after"):
                x=trial(cmd,session,phase,honor=not args.observe_only)
                x["round"]=rep+1
                rows.append(x)
                print(f"{'issued' if session else 'none':9} {phase:8} {x.get('local','?'):11} "
                      f"{x['matching']:<8} {x['handler']:11} {str(x['marker_rows']):5} {x.get('ping',False)}",flush=True)
                if "error" in x:
                    print("  INCOMPLETE",x["error"])
    if args.out:
        args.out.write_text(json.dumps(rows,indent=2)+"\n",encoding="utf8")
    if not all(x["valid"] for x in rows):
        return 2
    if args.require_notice and not all(x["matching"]==1 and not x["unmatched"] and not x["late"] for x in rows):
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
