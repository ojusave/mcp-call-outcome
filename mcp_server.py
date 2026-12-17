"""Local stdio test seller. Identity is supplied by the trusted test launcher.

Not a deployable authentication boundary. No OAuth/remote multi-user server.
"""
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from fixture import authorize, db, lookup, pay

root = Path(os.environ["FIXTURE_ROOT"])
actor = os.environ.get("FIXTURE_ACTOR", "A")
stop = os.environ.get("FIXTURE_STOP")
mcp = FastMCP("call-outcome-fixture")


def check(key):
    with db(root / "host.db") as c:
        row = c.execute("SELECT instruction,amount FROM operations WHERE op_key=?", (key,)).fetchone()
        if row is None:
            raise PermissionError("no accessible operation")
        authorize(c, actor, row[0])
        return row[1]


@mcp.tool()
def payment(key: str, amount: int = 2) -> dict:
    """Execute a simulated payment with a stable operation key."""
    approved_amount = check(key)
    if amount != approved_amount:
        raise ValueError("amount does not match approval")
    return pay(root, key, amount, stop)


@mcp.tool()
def get_outcome(key: str) -> dict:
    """Recover the original result; absence is unknown, never proof of no effect."""
    check(key)
    return lookup(root, key)


if __name__ == "__main__":
    if os.environ.get("FIXTURE_PID"):
        Path(os.environ["FIXTURE_PID"]).write_text(str(os.getpid()))
    mcp.run(transport="stdio")
