"""Verify the grader against working, unsafe and unobservable implementations."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .contract import run_contract
from .reference import (
    ReferenceAdapter, BrokenObservationReference, WalletOnlyReference,
    unsafe_reference,
)


class ContractTests(unittest.TestCase):
    def run_adapter(self, adapter):
        with TemporaryDirectory() as root:
            report = run_contract(adapter, Path(root), 1)
        return {row["case"]: row for row in report["results"]}

    def test_reference(self):
        rows = self.run_adapter(ReferenceAdapter)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r["status"] == "pass" for r in rows.values()))

    def test_duplicate_payment_is_failed_not_passed(self):
        rows = self.run_adapter(unsafe_reference)
        for key in ("ATOMIC-2-001", "ATOMIC-8-001"):
            self.assertEqual(rows[key]["status"], "fail")
            self.assertEqual(rows[key]["evidence"]["after"]["transfer_count"], 2)
        self.assertEqual(rows["AUTH-pending"]["status"], "pass")

    def test_wallet_only_authorization_is_failed(self):
        rows = self.run_adapter(WalletOnlyReference)
        for key in ("AUTH-pending", "AUTH-settled"):
            self.assertEqual(rows[key]["status"], "fail")
            self.assertIn("authorization denial", rows[key]["reason"])
        self.assertEqual(rows["ATOMIC-2-001"]["status"], "pass")

    def test_missing_observer_is_unproven(self):
        rows = self.run_adapter(BrokenObservationReference)
        self.assertTrue(all(row["status"] == "unproven" for row in rows.values()))


if __name__ == "__main__":
    unittest.main()
