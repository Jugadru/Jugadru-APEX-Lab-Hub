"""Opt-in short single-process quota experiment in an already configured exclusive leaf."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import time

from . import resource_diagnostics as d

WALL_SECONDS=3
CPU_SECONDS=2
REQUIRED=("usage_usec","nr_periods","nr_throttled","throttled_usec")

def require(ok,message):
    if not ok:raise ValueError(message)

def config(quota,period):
    require(type(quota) is int and type(period) is int and 10000<=period<=100000
            and 1000<=quota and .1<=quota/period<=.5,"unsupported bounded quota")
    return {"quota_usec":quota,"period_usec":period}

def assess(quota,period,wall_usec,process_usec,delta,stable,completed):
    config(quota,period)
    if not stable or not completed:
        return {"status":"INCONCLUSIVE","reason":"MEMBERSHIP_CONFIGURATION_OR_WINDOW_CHANGED"}
    if (type(wall_usec) is not int or not 3000000<=wall_usec<=4000000
            or type(process_usec) is not int or not 0<=process_usec<=wall_usec
            or not isinstance(delta,dict)
            or any(type(delta.get(k)) is not int or delta[k]<0 for k in REQUIRED)):
        return {"status":"INCONCLUSIVE","reason":"INVALID_OR_INCOMPLETE_COUNTERS"}
    # Permit boundary periods and modest accounting overhead. This is a
    # conservative experimental criterion, not a universal kernel invariant.
    upper=(math.ceil(wall_usec/period)+2)*quota+20000
    lower=.7*wall_usec*quota/period
    result={"usage_upper_usec":upper,"demand_lower_usec":math.ceil(lower)}
    if process_usec>upper and delta["usage_usec"]>upper:
        return {**result,"status":"FAIL","reason":"OBSERVED_CPU_USAGE_ABOVE_EXPERIMENTAL_BOUND"}
    if (delta["usage_usec"]<=upper and lower<=process_usec<=upper
            and abs(delta["usage_usec"]-process_usec)<=max(30000,process_usec*.1)
            and delta["nr_periods"]>=max(10,math.floor(wall_usec/period)-3)
            and delta["nr_throttled"]>=3 and delta["throttled_usec"]>0):
        return {**result,"status":"PASS","reason":"BOUNDED_QUOTA_AND_THROTTLING_OBSERVED"}
    return {**result,"status":"INCONCLUSIVE","reason":"INSUFFICIENT_DEMAND_OR_ATTRIBUTION"}

def identity(group,base,expected):
    require(group!=base,"mount root is not a dedicated leaf")
    require(d.read(group/"cgroup.type")=="domain","domain cgroup required")
    require(d.read(group/"cgroup.procs").split()==[str(os.getpid())]
            and d.read(group/"cgroup.threads").split()==[str(os.getpid())],
            "exclusive single-process single-thread leaf required")
    require(not any(x.is_dir() for x in group.iterdir()),"child groups not permitted")
    require(os.sched_getscheduler(0)==os.SCHED_OTHER,"fair scheduler required")
    require(d.parse("cpu.max",d.read(group/"cpu.max"))==expected
            and d.read(group/"cpu.max.burst")=="0","exact quota and zero burst required")
    st=group.stat()
    return (st.st_dev,st.st_ino,tuple(sorted(os.sched_getaffinity(0))))

def observe(quota,period,execute=False):
    expected=config(quota,period)
    report={"schema":1,"status":"NOT_RUN","scope":"one dedicated leaf, one short CPU-only experiment",
            "quota":expected,"wall_seconds_max_requested":WALL_SECONDS,"cpu_seconds_guard":CPU_SECONDS,
            "aggregate_other_resources_verified":False,"hardware_isolation_verified":False,
            "cgroup_writes":False,"execution_authorized":False}
    if execute:
        report.update(status="BLOCKED",reason="PREFLIGHT_UNAVAILABLE")
        try:
            proc=Path("/proc/self")
            membership=d.read(proc/"cgroup")
            group,base,_=d.locate(membership,d.read(proc/"mountinfo"),os.getpid())
            start_id=identity(group,base,expected)
            before=d.parse("cpu.stat",d.read(group/"cpu.stat"))
            require(before is not None and all(k in before for k in REQUIRED),"CPU counters unavailable")
            cpu_start=time.process_time_ns()
            start=time.monotonic_ns()
            deadline=start+WALL_SECONDS*10**9
            # No allocations proportional to time, subprocesses or file writes.
            x=1
            while time.monotonic_ns()<deadline and time.process_time_ns()-cpu_start<CPU_SECONDS*10**9:
                for _ in range(256):x=(x*1664525+1013904223)&0xffffffff
            end=time.monotonic_ns()
            cpu_end=time.process_time_ns()
            after=d.parse("cpu.stat",d.read(group/"cpu.stat"))
            stable=membership==d.read(proc/"cgroup") and start_id==identity(group,base,expected)
            wall=(end-start)//1000;used=(cpu_end-cpu_start)//1000
            delta={k:after[k]-before[k] for k in REQUIRED}
            report.update(wall_usec=wall,process_cpu_usec=used,counter_delta=delta,
                          membership_and_configuration_stable=stable)
            # A failed quota can hit the CPU guard early. Keep that observation
            # distinct from a completed 3-second acceptance window.
            if end<deadline:
                report.update(status="INCONCLUSIVE",reason="CPU_GUARD_REACHED_BEFORE_WINDOW")
            else:
                report.update(assess(quota,period,wall,used,delta,stable,True))
        except (OSError,ValueError,AttributeError,KeyError,TypeError):
            report.update(status="BLOCKED",reason="PREFLIGHT_OR_POSTCHECK_UNAVAILABLE")
    report["report_sha256"]=hashlib.sha256(json.dumps(report,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--quota-usec",required=True,type=int);p.add_argument("--period-usec",required=True,type=int)
    p.add_argument("--execute",action="store_true",help="explicitly run in an already approved exclusive leaf")
    a=p.parse_args()
    try:
        report=observe(a.quota_usec,a.period_usec,a.execute)
    except ValueError:
        print("APEX_CPU_PROBE_BLOCKED: unsupported bounded quota");return 2
    print(json.dumps(report,indent=2,sort_keys=True))
    return 0 if report["status"]=="PASS" else 2 if report["status"]=="BLOCKED" else 1

if __name__=="__main__":raise SystemExit(main())
