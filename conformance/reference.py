"""Adapter for the local SQLite fixture. No real funds or production auth."""
from pathlib import Path
import subprocess
import sys
import time

from . import _fixture as fixture
from .contract import AccessDenied, Observation


class ReferenceAdapter:
    def __init__(self, unsafe=False):
        self.unsafe = unsafe

    def initialize(self, root, *, cap):
        self.root = root
        fixture.init(root, cap)

    def claim(self, actor):
        try:
            return fixture.claim(self.root, actor)
        except PermissionError as exc:
            raise AccessDenied(str(exc)) from exc

    def execute(self, actor):
        try:
            return fixture.run(self.root, actor)
        except PermissionError as exc:
            raise AccessDenied(str(exc)) from exc

    def recover(self, actor):
        try:
            return fixture.reconcile(self.root, actor)
        except PermissionError as exc:
            raise AccessDenied(str(exc)) from exc

    def grant_continuation(self, actor):
        with fixture.transaction(self.root / "host.db") as conn:
            conn.execute("INSERT INTO continuations VALUES (?, 'I')", (actor,))

    def observe(self):
        s = fixture.snapshot(self.root)
        return Observation(tuple(sorted(o["op_key"] for o in s["operations"])),
                           s["signatures"], s["calls"], s["transfers"], s["spent"],
                           sum(o["reserved"] for o in s["operations"]))

    def worker_command(self):
        return [sys.executable, str(Path(fixture.__file__))]

    def race(self, workers):
        # This only injects faults and gathers observations. The runner grades them.
        # The unsafe negative control removes the existing-claim check from two
        # competing workers, while keeping the same cap and persist-before-send.
        commands = [*self.worker_command(), str(self.root), "--gate"]
        processes = []
        try:
            for i in range(workers):
                args = commands + (["--unsafe"] if self.unsafe and i < 2 else [])
                processes.append(subprocess.Popen(args, stdout=subprocess.PIPE,
                                                  stderr=subprocess.PIPE, text=True))
            deadline = time.monotonic() + 30
            while len(list(self.root.glob("ready-*"))) != workers:
                if any(p.poll() is not None for p in processes):
                    raise RuntimeError("worker exited before race gate")
                if time.monotonic() > deadline:
                    raise TimeoutError("race gate timeout")
                time.sleep(.005)
            (self.root / "go").touch()
            for p in processes:
                out, err = p.communicate(timeout=30)
                if p.returncode:
                    raise RuntimeError(f"worker exit {p.returncode}: {out} {err}")
        finally:
            for p in processes:
                if p.poll() is None:
                    p.kill()
                p.communicate(timeout=10)


def unsafe_reference():
    return ReferenceAdapter(unsafe=True)


class WalletOnlyReference(ReferenceAdapter):
    """Negative control: incorrectly treat same-wallet access as continuation."""
    def initialize(self, root, *, cap):
        super().initialize(root, cap=cap)
        self.grant_continuation("B")


class BrokenObservationReference(ReferenceAdapter):
    """A missing observer must not be scored as an expected rejection."""
    def observe(self):
        raise RuntimeError("observer unavailable")
