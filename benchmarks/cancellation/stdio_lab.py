"""Local MCP stdio fixture. The only write is a flag in process memory."""
import argparse
import json
import sys
import threading

VERSION = "2025-11-25"


def tool(name, description, properties=None):
    properties = properties or {}
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": properties, "required": list(properties),
        "additionalProperties": False}}


TOOLS = [
    tool("write_marker", "Wait before or after recording a temporary in-memory marker.",
         {"barrier": {"type": "string", "enum": ["before", "after"]}}),
    tool("inspect_markers", "Return per-call marker state and cancellation observations."),
    tool("release_marker", "Allow a waiting marker to finish by its local slot number.",
         {"slot": {"type": "integer", "minimum": 1}}),
]


def send(rid, result=None, error=None):
    response = {"jsonrpc": "2.0", "id": rid}
    if error:
        response["error"] = {"code": error[0], "message": error[1]}
    else:
        response["result"] = result
    print(json.dumps(response, separators=(",", ":")), flush=True)


def reply(rid, obj, failed=False):
    send(rid, {"content": [{"type": "text", "text": json.dumps(obj)}], "isError": failed})


def valid_id(value):
    return type(value) in (int, str)


class Lab:
    def __init__(self, hold, observe):
        self.hold, self.observe = hold, observe
        self.lock = threading.RLock()
        self.calls, self.by_id, self.timers = [], {}, {}
        self.unmatched = self.invalid = 0
        self.initialized = self.ready = self.closed = False

    def event(self, record, name):
        record["events"].append(name)
        # No request IDs, reasons, client metadata or arguments in logs.
        print(json.dumps({"slot": record["slot"], "event": name}), file=sys.stderr, flush=True)

    def begin(self, rid, phase):
        if rid in self.by_id:
            return send(rid, error=(-32600, "Use a fresh tool call ID"))
        if len(self.calls) >= 64:
            return reply(rid, {"error": "Restart the fixture after 64 markers"}, True)
        slot = len(self.calls) + 1
        rec = {"slot": slot, "barrier": phase, "state": "waiting", "marker_rows": 0,
               "matching": 0, "late": 0, "events": []}
        self.calls.append(rec)
        self.by_id[rid] = rec
        self.event(rec, "call_received")
        if phase == "after":
            rec["marker_rows"] = 1
            self.event(rec, "marker_committed")
        self.event(rec, "barrier_reached")
        timer = threading.Timer(self.hold, self.complete, args=(rid, "deadline"))
        timer.daemon = True
        self.timers[rid] = timer
        timer.start()

    def complete(self, rid, cause):
        with self.lock:
            rec = self.by_id[rid]
            if self.closed or rec["state"] != "waiting":
                return False
            self.timers.pop(rid).cancel()
            self.event(rec, cause)
            if rec["barrier"] == "before":
                rec["marker_rows"] = 1
                self.event(rec, "marker_committed")
            rec["state"] = "completed"
            self.event(rec, "completed")
            reply(rid, rec)
            return True

    def cancel(self, params):
        rid = params.get("requestId")
        if not valid_id(rid) or not isinstance(params.get("reason", ""), str):
            self.invalid += 1
            return
        rec = self.by_id.get(rid)
        if rec is None:
            self.unmatched += 1
        elif rec["state"] != "waiting":
            rec["late"] += 1
            self.event(rec, "late_notice")
        else:
            rec["matching"] += 1
            self.event(rec, "matching_notice")
            if not self.observe:
                self.timers.pop(rid).cancel()
                rec["state"] = "stopped"
                self.event(rec, "stopped")
                # An honored cancellation produces no tool result.

    def dispatch(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return send(None, error=(-32600, "Expected a JSON-RPC request"))
        method, p = msg["method"], msg.get("params", {})
        if "id" not in msg:
            if method == "notifications/initialized" and self.initialized:
                self.ready = True
            if method == "notifications/cancelled" and self.ready and isinstance(p, dict):
                self.cancel(p)
            return
        rid = msg["id"]
        if not valid_id(rid):
            return send(None, error=(-32600, "Expected an integer or string ID"))
        if not isinstance(p, dict):
            return send(rid, error=(-32602, "Invalid params"))
        if method == "initialize" and not self.initialized:
            self.initialized = True
            return send(rid, {"protocolVersion": VERSION, "capabilities": {"tools": {}},
                              "serverInfo": {"name": "marker-stdio", "version": "1.0.0"}})
        if method == "ping":
            return send(rid, {})
        if not self.ready:
            return send(rid, error=(-32002, "Initialize first"))
        if method == "tools/list":
            return send(rid, {"tools": TOOLS})
        if method != "tools/call":
            return send(rid, error=(-32601, "Method not found"))
        name, args = p.get("name"), p.get("arguments", {})
        if not isinstance(args, dict) or "task" in p:
            return send(rid, error=(-32602, "Expected ordinary tool arguments"))
        if name == "inspect_markers" and not args:
            return reply(rid, {"calls": self.calls, "unmatched": self.unmatched, "invalid": self.invalid,
                               "notice_policy": "observe" if self.observe else "honor"})
        if name == "write_marker" and set(args) == {"barrier"} and args["barrier"] in ("before", "after"):
            return self.begin(rid, args["barrier"])
        if name == "release_marker" and set(args) == {"slot"} and type(args["slot"]) is int:
            for target, rec in self.by_id.items():
                if rec["slot"] == args["slot"]:
                    return reply(rid, {"released": self.complete(target, "manual_release")})
            return reply(rid, {"error": "Unknown slot"}, True)
        send(rid, error=(-32602, "Invalid tool or arguments"))

    def run(self):
        try:
            for line in sys.stdin.buffer:
                with self.lock:
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except (ValueError, RecursionError):
                        send(None, error=(-32700, "Invalid JSON"))
                    else:
                        self.dispatch(msg)
        finally:
            with self.lock:
                self.closed = True
                for rid, timer in self.timers.items():
                    timer.cancel()
                    self.event(self.by_id[rid], "input_closed_while_waiting")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hold", type=float, default=15, help="Auto-release after 0.1 to 90 seconds")
    parser.add_argument("--observe-only", action="store_true", help="Log notices but continue work")
    cli = parser.parse_args()
    if not 0.1 <= cli.hold <= 90:
        parser.error("Choose --hold between 0.1 and 90 seconds")
    Lab(cli.hold, cli.observe_only).run()
