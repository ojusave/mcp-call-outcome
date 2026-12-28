"""Independent test model. No real signing, money, OAuth or INITE integration."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid


@contextmanager
def db(path):
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA synchronous=FULL")
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(path):
    with db(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def init(root, cap=5, source="user", decision="separate"):
    """Integer units: K already spent 2; every new instruction costs 2."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with db(root / "host.db") as c:
        c.executescript("""
        CREATE TABLE wallet(id TEXT PRIMARY KEY, cap INTEGER, spent INTEGER);
        CREATE TABLE spenders(actor TEXT PRIMARY KEY);
        CREATE TABLE instructions(
            id TEXT PRIMARY KEY, approval TEXT UNIQUE, parent TEXT, amount INTEGER,
            source TEXT, decision TEXT, state TEXT, op_key TEXT UNIQUE);
        CREATE TABLE continuations(actor TEXT, instruction TEXT,
            PRIMARY KEY(actor,instruction));
        CREATE TABLE operations(
            op_key TEXT PRIMARY KEY, instruction TEXT, approval TEXT, amount INTEGER,
            reserved INTEGER, state TEXT, result TEXT);
        """)
        c.execute("INSERT INTO wallet VALUES('shared',?,2)", (cap,))
        c.executemany("INSERT INTO spenders VALUES(?)", [("A",), ("B",)])
        c.execute("INSERT INTO instructions VALUES('I','approval-I','K',2,?,?, 'held',NULL)",
                  (source, decision))
        c.execute("INSERT INTO continuations VALUES('A','I')")
    with db(root / "signer.db") as c:
        c.execute("CREATE TABLE signatures(op_key TEXT PRIMARY KEY, signature TEXT)")
    with db(root / "seller.db") as c:
        c.executescript("""
        CREATE TABLE invocations(op_key TEXT);
        CREATE TABLE transfers(op_key TEXT PRIMARY KEY, digest TEXT, result TEXT);
        """)


def authorize(c, actor, instruction):
    if not c.execute("SELECT 1 FROM spenders WHERE actor=?", (actor,)).fetchone():
        raise PermissionError("no wallet spending grant")
    if not c.execute("SELECT 1 FROM continuations WHERE actor=? AND instruction=?",
                     (actor, instruction)).fetchone():
        raise PermissionError("no instruction continuation grant")


def claim(root, actor="A", instruction="I", unsafe=False):
    """Only a fresh winner may sign/dispatch. Existing operations reconcile only.

    unsafe=True is deliberately broken: a caller that previously read `held`
    may mint another key even after a competing worker claimed the approval.
    Both variants persist before send and enforce the wallet budget.
    """
    with transaction(Path(root) / "host.db") as c:
        authorize(c, actor, instruction)
        row = c.execute("SELECT * FROM instructions WHERE id=?", (instruction,)).fetchone()
        if row["op_key"] and not unsafe:
            return row["op_key"], False
        if row["source"] not in ("user", "application"):
            return None, False
        if row["decision"] == "retry":
            c.execute("UPDATE instructions SET state='duplicate-of-K' WHERE id=?", (instruction,))
            return None, False
        if row["decision"] != "separate" or row["source"] != "user":
            return None, False
        wallet = c.execute("SELECT * FROM wallet").fetchone()
        reserved = c.execute("SELECT COALESCE(SUM(reserved),0) FROM operations").fetchone()[0]
        if wallet["spent"] + reserved + row["amount"] > wallet["cap"]:
            c.execute("UPDATE instructions SET state='budget-held' WHERE id=?", (instruction,))
            return None, False
        key = str(uuid.uuid4())
        c.execute("INSERT INTO operations VALUES(?,?,?,?,?,'unknown',NULL)",
                  (key, instruction, row["approval"], row["amount"], row["amount"]))
        c.execute("UPDATE instructions SET op_key=?,state='pending' WHERE id=?", (key, instruction))
        return key, True


def sign(root, key):
    # Independent durable signer invocation record; no idempotent INSERT OR IGNORE.
    # A second sign for the same key fails the test rather than hiding an invocation.
    signature = "simulated:" + key
    with transaction(Path(root) / "signer.db") as c:
        c.execute("INSERT INTO signatures VALUES(?,?)", (key, signature))
    return signature


def checkpoint(root, stage, stop):
    if stage == stop:
        Path(root, "checkpoint").write_text(stage)
        # Parent sends SIGKILL here. No finally handlers or graceful cleanup run.
        while not Path(root, "release").exists():
            time.sleep(0.1)


def pay(root, key, amount=2, stop=None):
    root = Path(root)
    digest = hashlib.sha256(json.dumps({"amount": amount, "payee": "seller"},
                                      sort_keys=True).encode()).hexdigest()
    with transaction(root / "seller.db") as c:
        c.execute("INSERT INTO invocations VALUES(?)", (key,))
    checkpoint(root, "before_transfer", stop)
    with transaction(root / "seller.db") as c:
        old = c.execute("SELECT * FROM transfers WHERE op_key=?", (key,)).fetchone()
        if old:
            if old["digest"] != digest:
                raise ValueError("operation key parameter mismatch")
            result = json.loads(old["result"])
        else:
            result = {"outcome": "occurred", "key": key, "amount": amount,
                      "receipt": "receipt:" + key, "digest": digest}
            c.execute("INSERT INTO transfers VALUES(?,?,?)", (key, digest, json.dumps(result)))
    checkpoint(root, "after_transfer", stop)
    return result


def lookup(root, key):
    with db(Path(root) / "seller.db") as c:
        row = c.execute("SELECT result FROM transfers WHERE op_key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else {"outcome": "unknown", "key": key}


def reconcile(root, actor="A", instruction="I", *, read_result=lookup):
    # Host-local authorization happens BEFORE lookup or returning any saved result.
    with db(Path(root) / "host.db") as c:
        authorize(c, actor, instruction)
        row = c.execute("SELECT op_key FROM instructions WHERE id=?", (instruction,)).fetchone()
        key = row[0]
    if not key:
        return {"outcome": "held"}
    result = read_result(root, key)
    with transaction(Path(root) / "host.db") as c:
        authorize(c, actor, instruction)
        op = c.execute("SELECT * FROM operations WHERE op_key=?", (key,)).fetchone()
        if result["outcome"] == "occurred":
            if result["key"] != key or result["amount"] != op["amount"]:
                raise ValueError("mismatched result")
            if op["state"] != "occurred":
                c.execute("UPDATE wallet SET spent=spent+?", (op["amount"],))
                c.execute("UPDATE operations SET state='occurred',reserved=0,result=? WHERE op_key=?",
                          (json.dumps(result), key))
                c.execute("UPDATE instructions SET state='occurred' WHERE id=?", (instruction,))
    return result


def run(root, actor="A", instruction="I", stop=None, unsafe=False):
    key, fresh = claim(root, actor, instruction, unsafe)
    if not key:
        return {"outcome": "held"}
    if not fresh:
        return reconcile(root, actor, instruction)
    checkpoint(root, "after_claim", stop)
    sign(root, key)
    checkpoint(root, "after_sign", stop)
    pay(root, key, stop=stop)
    return reconcile(root, actor, instruction)


def snapshot(root):
    root = Path(root)
    with db(root / "host.db") as c:
        state = {"instructions": [dict(r) for r in c.execute("SELECT * FROM instructions ORDER BY id")],
                 "operations": [dict(r) for r in c.execute("SELECT * FROM operations")],
                 "spent": c.execute("SELECT spent FROM wallet").fetchone()[0]}
    with db(root / "signer.db") as c:
        state["signatures"] = c.execute("SELECT COUNT(*) FROM signatures").fetchone()[0]
    with db(root / "seller.db") as c:
        state["calls"] = c.execute("SELECT COUNT(*) FROM invocations").fetchone()[0]
        state["transfers"] = c.execute("SELECT COUNT(*) FROM transfers").fetchone()[0]
    return state


def main(execute=run):
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--actor", default="A")
    p.add_argument("--instruction", default="I")
    p.add_argument("--stop")
    p.add_argument("--gate", action="store_true")
    p.add_argument("--unsafe", action="store_true")
    args = p.parse_args()
    if args.gate:
        # Every process observes the same held instruction before the gate opens.
        with db(args.root / "host.db") as c:
            authorize(c, args.actor, args.instruction)
            assert c.execute("SELECT state FROM instructions WHERE id=?",
                             (args.instruction,)).fetchone()[0] == "held"
        Path(args.root, f"ready-{os.getpid()}").touch()
        deadline = time.monotonic() + 30
        while not Path(args.root, "go").exists():
            if time.monotonic() > deadline:
                raise TimeoutError("gate")
            time.sleep(0.005)
    print(json.dumps(execute(args.root, args.actor, args.instruction, args.stop, args.unsafe)))


if __name__ == "__main__":
    main()
