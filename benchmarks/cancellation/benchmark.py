"""Reproducible, local-only cancellation experiment. No aggregate reliability score."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import platform
from pathlib import Path
from random import Random
import subprocess
import sys

from probe import ROOT, VERSION, trial

# Each profile specifies the expected driver, executable file, modes and batch flag.
MODES = {
    "controls": ("node-fetch", "cancel-node.mjs", ("abort","bad-id","explicit"), False),
    "typescript": ("ts-sdk", "ts-sdk.mjs", ("close","ping","drain"), True),
    "agno": ("agno", "agno_driver.py", ("task","scope","gather","gather-shield"), False),
    "legacy": ("mcp-python", "sdk_driver.py", ("task","scope","gather","timeout","explicit"), False)
}

def plan(profile, repeats):
    driver,script,modes,batch = MODES[profile]
    jobs = [(mode, session, phase, honor, rep)
            for rep in range(1,repeats+1)
            for mode in modes
            for session in (False,True)
            for phase in ("before","after")
            for honor in ([True,False] if mode=="explicit" else [True])]
    Random(2055).shuffle(jobs)
    return jobs

def issues(r, profile):
    if not r.get("valid"):
        return ["incomplete trial"]
    errors=[]
    driver,_,_,batch=MODES[profile]
    mode=r["requested_mode"]
    ping=not batch or mode=="ping"
    if (r["driver"],r["mode"],r["protocol"])!=(driver,mode,VERSION):
        errors.append("unexpected driver metadata")
    if (r["local"]!=("timeout" if mode=="timeout" else "cancelled")
        or r["initialized"]!=1 or r["bad_session"] or r["calls"]!=1
        or r["follow_up_ping"]!=ping or r["ping"]!=ping
        or not r["handler_exited"] or r["third_items"] or r["first_items"]!=int(batch)):
        errors.append("unexpected lifecycle")
    if batch and (r["attempted"]!=1 or r["deletes"]!=int(r["session_id"])
                  or r["acknowledged"]>r["matching"]):
        errors.append("unexpected batch transport")
    if r["matching"]>1 or r["late"] or r["unmatched"]!=int(mode=="bad-id"):
        errors.append("unexpected notification counts")
    if profile=="controls" or mode=="explicit":
        if r["matching"]!=int(mode=="explicit"):
            errors.append("control failed")
    e=r["events"]
    stop=(r["matching"]>0 and r["notice_policy"]=="honor")
    written=int(not stop or r["barrier"]=="after")
    for evt,n in (("call_received",1),("barrier_reached",1),("matching_notice",r["matching"]),
                  ("marker_committed",written),("ping_seen",int(ping)),("unmatched_notice",r["unmatched"]),
                  ("handler_stopped",int(stop)),("handler_completed",int(not stop))):
        if e.count(evt)!=n:
            errors.append("inconsistent "+evt)
    if r["marker_rows"]!=written or r["handler"]!=("stopped" if stop else "completed"):
        errors.append("unexpected marker or handler")
    if not errors:
        barrier=e.index("barrier_reached")
        if (e.index("call_received")>=barrier
            or (r["matching"] and e.index("matching_notice")<barrier)
            or (written and (e.index("marker_committed")<barrier)!=(r["barrier"]=="after"))):
            errors.append("event order mismatch")
    return errors

def verify(report):
    profile=report["profile"]
    if report["format"]!="cancel-bench/0.1" or profile not in MODES:
        raise ValueError("unknown format")
    if type(report["repeat"]) is not int or not 1<=report["repeat"]<=25:
        raise ValueError("invalid repetitions")
    expected=set(plan(profile, report["repeat"]))
    incomplete=problems=0
    versions=set()
    for r in report["rows"]:
        if r["notice_policy"] not in ("honor","observe") or type(r["session_id"]) is not bool:
            raise ValueError("bad dimensions")
        key=(r["requested_mode"],r["session_id"],r["barrier"],r["notice_policy"]=="honor",r["round"])
        if key not in expected:
            raise ValueError("extra or duplicate row")
        expected.remove(key)
        if not r["valid"]:
            incomplete+=1
        else:
            versions.add(r["version"])
        if issues(r,profile):
            problems+=1
    if expected or len(versions)>1:
        raise ValueError("missing cases or mixed versions")
    return 2 if incomplete else int(problems>0)

def summary(report):
    buckets=defaultdict(list)
    for r in report["rows"]:
        buckets[(r["requested_mode"],r["notice_policy"],r["session_id"])].append(r)
    print("mode           policy  session  valid  matched  writes before   after")
    for (mode,policy,session),rs in sorted(buckets.items()):
        ok=[x for x in rs if not issues(x,report["profile"])]
        def rate(key,rows):
            return str(sum(bool(x[key]) for x in rows))+"/"+str(len(rows))
        print(f"{mode:14} {policy:7} {str(session):7} {str(len(ok))+'/'+str(len(rs)):6} "
              f"{rate('matching',ok):8} {rate('marker_rows',[r for r in ok if r['barrier']=='before']):15} "
              f"{rate('marker_rows',[r for r in ok if r['barrier']=='after'])}")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--profile",choices=MODES)
    g.add_argument("--verify",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--repeat",choices=range(1,26),type=int,default=1)
    p.add_argument("--workers",type=int,choices=range(1,5),default=1)
    p.add_argument("--require-notice",action="store_true",help="Opt-in gate for non-control runs")
    a=p.parse_args()
    if a.verify:
        report=json.loads(a.verify.read_text(encoding="utf8"))
    else:
        if not a.out or a.out.exists():
            p.error("provide an unused --out path")
        driver,script,_,batch=MODES[a.profile]
        exe="node" if script.endswith("mjs") else sys.executable
        env={"python":platform.python_version(),"os":platform.system(),"machine":platform.machine()}
        if exe=="node":
            env["node"]=subprocess.check_output(["node","--version"],text=True).strip()
        else:
            from importlib.metadata import version
            names=("agno","mcp","fastmcp","anyio","httpx2") if a.profile=="agno" else ("mcp","anyio","httpx","pydantic")
            env.update({name:version(name) for name in names})
        def run(job):
            mode,session,phase,honor,rep=job
            row=trial([exe,str(ROOT/script),mode],session,phase,honor,batch=batch,expect_ping=not batch or mode=="ping")
            row.update(requested_mode=mode,round=rep)
            return row
        report={"format":"cancel-bench/0.1","started_utc":datetime.now(timezone.utc).isoformat(),
                "profile":a.profile,"repeat":a.repeat,"workers":a.workers,"environment":env}
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            report["rows"]=list(pool.map(run,plan(a.profile,a.repeat)))
        with a.out.open("x",encoding="utf8") as out:
            json.dump(report,out,indent=2)
            out.write("\n")
    code=verify(report)
    summary(report)
    if not code and a.require_notice:
        if report["profile"]=="controls":
            p.error("the controls deliberately include missing notifications")
        if any(r["matching"]!=1 for r in report["rows"]):
            return 1
    return code

if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,KeyError,TypeError,OSError,ImportError) as exc:
        print("Cannot run or verify:",exc,file=sys.stderr)
        sys.exit(2)
