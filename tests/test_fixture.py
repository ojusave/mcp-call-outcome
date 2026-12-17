import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from fixture import (claim, db, init, lookup, pay, reconcile, run, sign,
                     snapshot, transaction)

SCRIPT = str(Path(__file__).resolve().parents[1] / "fixture.py")


def worker(root, *args):
    return subprocess.Popen([sys.executable, SCRIPT, str(root), *args],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def wait_for(predicate, processes=(), timeout=30):
    deadline = time.monotonic() + timeout
    while not predicate():
        for proc in processes:
            if proc.poll() is not None:
                raise AssertionError(f"worker exited early: {proc.communicate()}")
        if time.monotonic() > deadline:
            raise AssertionError("checkpoint timeout")
        time.sleep(0.005)


def finish(proc, expected=0):
    out, err = proc.communicate(timeout=30)
    assert proc.returncode == expected, (out, err)
    return json.loads(out) if out else None


def cleanup(processes):
    for p in processes:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=10)


@pytest.mark.parametrize("workers,unsafe", [(2, False), (8, False), (2, True)])
def test_process_races(tmp_path, workers, unsafe, record_property):
    iterations = int(os.environ.get("RACE_ITERATIONS", "100"))
    assert iterations > 0
    effects = []
    for i in range(iterations):
        root = tmp_path / str(i)
        init(root, cap=6)
        args = ["--gate"] + (["--unsafe"] if unsafe else [])
        processes = [worker(root, *args) for _ in range(workers)]
        try:
            wait_for(lambda: len(list(root.glob("ready-*"))) == workers, processes)
            (root / "go").touch()
            for p in processes:
                finish(p)
        finally:
            cleanup(processes)
        s = snapshot(root)
        count = workers if unsafe else 1
        assert (s["signatures"], s["calls"], s["transfers"]) == (count, count, count)
        assert len(s["operations"]) == count
        assert len({r["op_key"] for r in s["operations"]}) == count
        if not unsafe:
            assert s["spent"] == 4
            assert s["operations"][0]["reserved"] == 0
            assert s["instructions"][0]["state"] == "occurred"
        effects.append(s["transfers"])
    report = {"workers": workers, "unsafe": unsafe, "races": iterations,
              "transfers_per_race": effects}
    record_property("race_report", json.dumps(report))
    print(json.dumps(report), flush=True)


@pytest.mark.parametrize("stage,signatures,calls,transfers", [
    ("after_claim", 0, 0, 0), ("after_sign", 1, 0, 0),
    ("before_transfer", 1, 1, 0), ("after_transfer", 1, 1, 1),
])
def test_sigkill_and_replacement(tmp_path, stage, signatures, calls, transfers):
    init(tmp_path)
    proc = worker(tmp_path, "--stop", stage)
    try:
        wait_for(lambda: (tmp_path / "checkpoint").exists(), [proc])
        assert (tmp_path / "checkpoint").read_text() == stage
        proc.kill()
        proc.wait(timeout=10)
        assert proc.returncode == -9
        before = snapshot(tmp_path)
        key = before["instructions"][0]["op_key"]
        for _ in range(3):
            result = finish(worker(tmp_path))
            assert result["outcome"] == ("occurred" if transfers else "unknown")
            s = snapshot(tmp_path)
            assert (s["signatures"], s["calls"], s["transfers"]) == (signatures, calls, transfers)
            assert len(s["instructions"]) == len(s["operations"]) == 1
            assert s["instructions"][0]["op_key"] == key
            assert s["instructions"][0]["source"] == "user"
            assert s["operations"][0]["reserved"] == (0 if transfers else 2)
            assert s["spent"] == (4 if transfers else 2)
            if transfers:
                assert result == lookup(tmp_path, key)
    finally:
        cleanup([proc])


def test_late_original_arrival(tmp_path):
    init(tmp_path)
    key, fresh = claim(tmp_path)
    assert fresh
    sign(tmp_path, key)
    assert finish(worker(tmp_path))["outcome"] == "unknown"
    # Original request arrives after replacement already reconciled once.
    original = pay(tmp_path, key)
    assert finish(worker(tmp_path)) == original
    assert finish(worker(tmp_path)) == original
    s = snapshot(tmp_path)
    assert (s["signatures"], s["calls"], s["transfers"], s["spent"]) == (1, 1, 1, 4)
    assert len(s["operations"]) == 1


@pytest.mark.parametrize("source,decision,cap,state,effects", [
    ("nobody", "undecided", 5, "held", 0),
    ("model", "retry", 5, "held", 0),
    ("application", "retry", 5, "duplicate-of-K", 0),
    ("user", "separate", 3, "budget-held", 0),
    ("user", "separate", 5, "occurred", 1),
])
def test_intent_survives_three_processes(tmp_path, source, decision, cap, state, effects):
    init(tmp_path, cap, source, decision)
    for _ in range(3):
        finish(worker(tmp_path))
        s = snapshot(tmp_path)
        assert len(s["instructions"]) == 1
        instruction = s["instructions"][0]
        assert (instruction["state"], instruction["source"], instruction["parent"]) == (state, source, "K")
        assert (s["signatures"], s["calls"], s["transfers"]) == (effects, effects, effects)


@pytest.mark.parametrize("settled", [False, True])
def test_shared_wallet_does_not_grant_continuation_or_result_access(tmp_path, settled):
    init(tmp_path)
    if settled:
        run(tmp_path)
    else:
        claim(tmp_path)
    before = snapshot(tmp_path)
    # B has a spending grant on the same wallet, but no grant for I.
    with pytest.raises(PermissionError, match="continuation"):
        claim(tmp_path, "B")
    with pytest.raises(PermissionError, match="continuation"):
        reconcile(tmp_path, "B")
    proc = worker(tmp_path, "--actor", "B")
    out, err = proc.communicate(timeout=30)
    assert proc.returncode != 0 and not out
    assert "no instruction continuation grant" in err
    assert snapshot(tmp_path) == before
    # Positive control: explicit continuation grant permits the same saved key.
    with transaction(tmp_path / "host.db") as c:
        c.execute("INSERT INTO continuations VALUES('B','I')")
    result = finish(worker(tmp_path, "--actor", "B"))
    assert result["outcome"] == ("occurred" if settled else "unknown")
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("cap,expected", [(3, 1), (5, 2)])
def test_distinct_approvals_share_budget(tmp_path, cap, expected):
    # This scenario starts with zero spent: two new 2-unit approvals share a cap.
    init(tmp_path, cap)
    with transaction(tmp_path / "host.db") as c:
        c.execute("UPDATE wallet SET spent=0")
        c.execute("INSERT INTO instructions VALUES('J','approval-J','K',2,'user','separate','held',NULL)")
        c.execute("INSERT INTO continuations VALUES('B','J')")
    processes = [worker(tmp_path, "--gate"),
                 worker(tmp_path, "--gate", "--actor", "B", "--instruction", "J")]
    try:
        wait_for(lambda: len(list(tmp_path.glob("ready-*"))) == 2, processes)
        (tmp_path / "go").touch()
        for p in processes:
            finish(p)
    finally:
        cleanup(processes)
    s = snapshot(tmp_path)
    assert (s["signatures"], s["calls"], s["transfers"]) == (expected,) * 3
    assert len(s["operations"]) == expected
    assert s["spent"] == expected * 2
    assert len({o["op_key"] for o in s["operations"]}) == expected
    if expected == 1:
        assert sorted(i["state"] for i in s["instructions"]) == ["budget-held", "occurred"]


def test_same_key_replay_and_parameter_mismatch(tmp_path):
    init(tmp_path)
    key, _ = claim(tmp_path)
    result = pay(tmp_path, key)
    assert pay(tmp_path, key) == result
    with pytest.raises(ValueError, match="mismatch"):
        pay(tmp_path, key, amount=3)
    assert snapshot(tmp_path)["transfers"] == 1
