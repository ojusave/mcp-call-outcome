from copy import deepcopy
from pathlib import Path
import json
import sys
import unittest
from benchmark import verify, issues
from probe import ROOT, trial, Case, matches

def read_report(name):
    return json.loads((ROOT/"examples"/name).read_text(encoding="utf8"))

class Lifecycle(unittest.TestCase):
    def test_ids(self):
        self.assertTrue(matches(0,0))
        for value in (None,False,0.0,"0",1,{}):
            self.assertFalse(matches(0,value))

    def test_before_and_after(self):
        for phase in ("before","after"):
            for honor in (True,False):
                c=Case(False,phase,honor)
                self.addCleanup(c.db.close)
                self.assertTrue(c.begin(0))
                self.assertIsNone(c.snapshot()["marker_rows"])
                c.cancel("0")
                self.assertFalse(c.stop.is_set())
                c.cancel(0)
                c.finish()
                c.cancel(0)
                r=c.snapshot()
                self.assertEqual((r["matching"],r["late"],r["unmatched"]),(1,1,1))
                self.assertEqual(r["marker_rows"],int(not honor or phase=="after"))

    def test_bad_driver_is_unknown(self):
        row=trial([sys.executable,"-c","print('{}')"],False,"before")
        self.assertFalse(row["valid"])
        self.assertIsNone(row["marker_rows"])

class SavedReports(unittest.TestCase):
    def test_all(self):
        n=0
        for name in ("controls.json","ts-1320.json","ts-1323.json","agno-330.json","agno-335.json"):
            d=read_report(name)
            self.assertEqual(verify(d),0)
            n+=len(d["rows"])
        self.assertEqual(n,248)

    def test_missing_and_duplicate(self):
        d=read_report("ts-1320.json")
        d["rows"].pop()
        with self.assertRaises(ValueError):
            verify(d)
        d["rows"].append(d["rows"][0])
        with self.assertRaises(ValueError):
            verify(d)

    def test_inconsistent_results(self):
        d=read_report("ts-1323.json")
        for key,v in [("third_items",1),("attempted",0),("marker_rows",None),("events",[]),("barrier","maybe")]:
            copy=deepcopy(d)
            copy["rows"][0][key]=v
            if key=="barrier":
                with self.assertRaises(ValueError):
                    verify(copy)
            else:
                self.assertEqual(verify(copy),1)
        d["rows"][0]["valid"]=False
        self.assertEqual(verify(d),2)

    def test_non_matching_is_observation(self):
        row=next(r for r in read_report("agno-335.json")["rows"] if r["mode"]=="gather")
        self.assertEqual(row["matching"],0)
        self.assertFalse(issues(row,"agno"))

    def test_reported_contrasts(self):
        for prefix,names in (("typescript",["ts-1320.json","ts-1323.json"]),("agno",["agno-330.json","agno-335.json"])):
            rr=[r for name in names for r in read_report(name)["rows"]]
            self.assertTrue(all(r["marker_rows"]==1 for r in rr if r["barrier"]=="after"))
            if prefix=="typescript":
                rr=[r for r in rr if not r["session_id"]]
                expected={"close":(0,20),"drain":(20,20),"ping":(20,20)}
            else:
                expected={"task":(24,24),"gather":(0,24),"scope":(24,24),"gather-shield":(24,24)}
            for mode,pair in expected.items():
                sample=[r for r in rr if r["mode"]==mode]
                self.assertEqual((sum(r["matching"] for r in sample),len(sample)),pair)

if __name__=="__main__":
    unittest.main()
