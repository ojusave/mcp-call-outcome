"""Exercise CLI exit codes and parse the reports as a downstream CI job would."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, status, *args):
        p = subprocess.run([sys.executable, "-m", "conformance", *args],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, status, p.stdout + p.stderr)
        return p

    def test_legacy(self):
        output = self.root / "legacy.json"
        self.cli(0, "--iterations", "1", "--out", output)
        self.assertEqual(len(json.loads(output.read_text())["results"]), 4)

    def test_duplicate(self):
        xml = self.root / "sub/results.xml"
        report = self.root / "r.json"
        self.cli(1, "test", "--iterations", "1", "--junit", xml, "--out", report,
                 "--adapter", "conformance.reference:unsafe_reference")
        suite = ET.parse(xml).getroot()
        self.assertEqual((suite.get("failures"), suite.get("errors")), ("2", "0"))
        failed = [r for r in json.loads(report.read_text())["results"] if r["status"] == "fail"]
        self.assertEqual([r["evidence"]["after"]["transfer_count"] for r in failed], [2, 2])

    def test_unobserved(self):
        (self.root / "custom.py").write_text(
            "def make(): raise RuntimeError('unavailable <&>\\x00')\n")
        xml = self.root / "report.xml"
        self.cli(1, "test", "--adapter-dir", self.root, "--adapter", "custom:make",
                 "--iterations", "1", "--junit", xml, "--out", self.root / "r.json")
        self.assertEqual(ET.parse(xml).getroot().get("errors"), "4")

    def test_invalid(self):
        self.cli(2, "test", "--iterations", "0")
        self.cli(2, "--adapter", "not-a-factory")
        self.cli(2, "--out", "same", "--junit", "./same")
        self.cli(2, "--adapter", "conformance.reference:absent")
        (self.root / "keep").touch()
        self.cli(2, "--work-dir", self.root)


if __name__ == "__main__":
    unittest.main()
