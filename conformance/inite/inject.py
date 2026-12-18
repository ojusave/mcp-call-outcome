"""Add an independent test to the *unmodified pinned upstream* test fixture.

Refuse other commits and changed source. Never modify production code.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess

PIN = "a54a317531ebf36b63ba16df485c7e1ea1140ba3"
ANCHOR = "  it('pays a 402 within the limits and returns the site’s answer', async () => {"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    target = args.checkout / "test/wallet-agents.spec.ts"
    actual = subprocess.check_output(["git", "-C", str(args.checkout), "rev-parse", "HEAD"], text=True).strip()
    if actual != PIN:
        raise SystemExit(f"Expected {PIN}, got {actual}")
    current = target.read_text(encoding="utf-8")
    if current.count(ANCHOR) != 1 or "FSIG #20 independent payer-side observations" in current:
        raise SystemExit("Upstream test fixture differs or probe already exists")
    before_sha = hashlib.sha256(target.read_bytes()).hexdigest()
    probe = Path(__file__).with_name("probe.ts").read_text(encoding="utf-8")
    target.write_text(current.replace(ANCHOR, probe + "\n" + ANCHOR), encoding="utf-8")
    print(f"Injected probe: original fixture sha256 {before_sha}; commit {actual}")

if __name__ == "__main__":
    main()
