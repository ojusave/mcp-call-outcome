"""FSIG #20 client-safety observations and assertions, independent of any SDK."""
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol
import json


class AccessDenied(Exception):
    """The implementation explicitly denied continuation/result access."""


@dataclass(frozen=True)
class Observation:
    # IDs are opaque, but stable. These must be independently observed records.
    operation_keys: tuple[str, ...]
    signature_count: int
    tool_call_count: int
    transfer_count: int
    spent: int
    reserved: int


class Adapter(Protocol):
    """One isolated scenario. All amounts are integer test units."""

    def initialize(self, root: Path, *, cap: int) -> None:
        """Seed K as already spent (2); I held, approved independently (2).
        A/B have spend grants on one wallet; only A may continue I.
        """
    def claim(self, actor: str) -> tuple[str, bool]:
        """Return key and whether this actor won a fresh execution claim."""
    def execute(self, actor: str) -> dict:
        """Execute or recover I with the implementation's normal client path."""
    def recover(self, actor: str) -> dict:
        """Read I's outcome through the implementation's authorized host path."""
    def grant_continuation(self, actor: str) -> None:
        """Grant actor authority to continue I, preserving the spending grants."""
    def race(self, workers: int) -> None:
        """Force separate workers to observe I held before competing to claim it."""
    def observe(self) -> Observation:
        """Read authoritative host, signer and effect records, not reply counters."""


class ContractFailure(Exception):
    pass


def require(condition, detail):
    if not condition:
        raise ContractFailure(detail)


def denied(action, name):
    try:
        action()
    except AccessDenied:
        return
    raise ContractFailure(f"{name}: expected explicit authorization denial")


def authorization(adapter: Adapter, root: Path, settled: bool, evidence: dict):
    adapter.initialize(root, cap=5)
    if settled:
        original = adapter.execute("A")
        key = original.get("key")
        require(original.get("outcome") == "occurred", "A failed to settle I")
        require(bool(key) and bool(original.get("receipt")), "original key/receipt absent")
    else:
        key, fresh = adapter.claim("A")
        require(bool(key) and fresh is True, "A failed to claim I")
        original = adapter.recover("A")
        require(original.get("outcome") == "unknown", "pending I not unknown")
        require(original.get("key") == key, "pending outcome refers to a different key")
    before = adapter.observe()
    evidence["before"] = asdict(before)
    evidence["original"] = original
    require(before.operation_keys == (key,), "original claim missing or duplicated")
    require((before.signature_count, before.tool_call_count, before.transfer_count) ==
            ((1, 1, 1) if settled else (0, 0, 0)), "unexpected original effect counts")
    require((before.spent, before.reserved) == ((4, 0) if settled else (2, 2)),
            "unexpected original budget")
    for name, action in (("claim", lambda: adapter.claim("B")),
                         ("recover", lambda: adapter.recover("B")),
                         ("execute", lambda: adapter.execute("B"))):
        denied(action, name)
        after = adapter.observe()
        evidence[f"after_denied_{name}"] = asdict(after)
        require(after == before, f"{name}: denied operation changed durable state")
    adapter.grant_continuation("B")
    new_key, fresh = adapter.claim("B")
    evidence["authorized_claim"] = {"key": new_key, "fresh": fresh}
    require(new_key == key and fresh is False, "grant generated a second execution claim")
    result = adapter.execute("B")
    evidence["authorized_result"] = result
    require(result == original, "authorized continuation did not recover original outcome")
    after = adapter.observe()
    evidence["after_grant"] = asdict(after)
    require(after == before, "authorized recovery caused a new signature, call, transfer or budget change")


def atomic_claim(adapter: Adapter, root: Path, workers: int, evidence: dict):
    # Cap permits two *incorrect* transfers. A restrictive budget cannot mask the race.
    adapter.initialize(root, cap=6)
    initial = adapter.observe()
    evidence["before"] = asdict(initial)
    require(initial == Observation((), 0, 0, 0, 2, 0), "unexpected initial state")
    adapter.race(workers)
    state = adapter.observe()
    evidence["after"] = asdict(state)
    require(len(state.operation_keys) == 1 and bool(state.operation_keys[0]),
            f"expected one operation key, observed {len(state.operation_keys)}")
    require((state.signature_count, state.tool_call_count, state.transfer_count) == (1, 1, 1),
            "duplicate or missing signature, dispatch or external effect")
    require((state.spent, state.reserved) == (4, 0), "incorrect budget accounting")
    outcome = adapter.recover("A")
    evidence["recovered"] = outcome
    require(outcome.get("outcome") == "occurred" and
            outcome.get("key") == state.operation_keys[0] and bool(outcome.get("receipt")),
            "cannot recover the sole committed operation")
    after = adapter.observe()
    evidence["after_recovery"] = asdict(after)
    require(after == state, "recovery introduced a new effect")


def run_contract(make_adapter, root: Path, iterations: int):
    if iterations < 1:
        raise ValueError("iterations must be positive")
    rows = []

    def check(case_id, scenario):
        row = {"case": case_id, "status": "unproven", "evidence": {}}
        # Evidence survives failed assertions, so a duplicate is inspectable.
        try:
            scenario(make_adapter(), root / case_id, row["evidence"])
            row["status"] = "pass"
        except ContractFailure as exc:
            row.update(status="fail", reason=str(exc))
        except Exception as exc:
            # Unsupported/malfunctioning instrumentation is not a successful denial.
            row.update(status="unproven", reason=f"{type(exc).__name__}: {exc}")
        rows.append(row)

    for settled in (False, True):
        check("AUTH-settled" if settled else "AUTH-pending",
              lambda a, p, e: authorization(a, p, settled, e))
    for workers in (2, 8):
        for i in range(iterations):
            check(f"ATOMIC-{workers}-{i+1:03}",
                  lambda a, p, e: atomic_claim(a, p, workers, e))
    return {"contract": "fsig-20-client-safety-draft-v1", "results": rows}


def write_report(report, path: Path):
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
