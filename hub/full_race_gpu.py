"""Private, opt-in observation of an already-running full race under GNU time."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
from . import benchmark as b, full_race_review as race, gateway as g, orchestrator as o

MAX_SAMPLES=1800
BINDING="GNU time direct child executable and start ticks before/after; unique NVIDIA index/PCI before/after"

def boot_ms():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)//1000000

def collect(parent,binary,expected_sha,seconds):
    o.require(type(parent) is int and parent>1 and type(seconds) is int and 1<=seconds<=3600,"Invalid observation bounds")
    binary=Path(binary).resolve(strict=True)
    o.require(race.HEX.fullmatch(expected_sha) and o.digest(binary)==expected_sha,"Runtime digest mismatch")
    o.require((Path("/proc")/str(parent)/"exe").resolve(strict=True)==Path("/usr/bin/time").resolve(strict=True),"GNU time parent required")
    identity=b.runtime_child(parent,binary)
    o.require(identity is not None,"Runtime child unavailable")
    start=boot_ms();samples=[];attempts=0
    while boot_ms()-start<seconds*1000 and attempts<MAX_SAMPLES:
        if b.runtime_child(parent,binary)!=identity:break
        begin=boot_ms()
        devices=b.nvidia()
        capture=b.pmon_observe(parent,binary)
        end=boot_ms()
        attempts+=1
        if capture is not None and capture["identity"]==identity and b.runtime_child(parent,binary)==identity:
            samples.append({"begin_ms":begin,"end_ms":end,"devices":devices,"pmon":capture})
        # Never create load or change the observed process. No blind retries:
        # samples are periodic observations, not reruns of failed experiments.
        if b.runtime_child(parent,binary)!=identity:break
        remaining=seconds-(boot_ms()-start)/1000
        if remaining>0:time.sleep(min(2,remaining))
    o.require(o.digest(binary)==expected_sha,"Runtime file changed")
    report={"schema":1,"runtime_sha256":expected_sha,"identity":identity,"attempts":attempts,
            "samples":samples,"scope":"sampled graphics process; no isolation, launch or full-race acceptance"}
    report["report_sha256"]=g.sha_json(report)
    return report

def review(receipt,observation,expected_sha):
    race.validate(receipt,"render")
    race.telemetry(receipt,"render")
    o.require(receipt["schema"]==2,"Schema 2 race receipt required")
    o.require(isinstance(observation,dict) and set(observation)=={"schema","runtime_sha256","identity","attempts","samples","scope","report_sha256"}
              and observation["schema"]==1 and race.HEX.fullmatch(expected_sha)
              and observation["runtime_sha256"]==expected_sha
              and observation["report_sha256"]==g.sha_json({k:v for k,v in observation.items() if k!="report_sha256"}),"Observation digest or runtime mismatch")
    t=receipt["telemetry"]
    identity={"pid":t["pid"],"start_ticks":t["start_ticks"]}
    o.require(t["start_ticks"]>0 and 0<=t["start_uptime_ms"]<t["end_uptime_ms"]
              and observation["identity"]==identity,"Race PID or time window mismatch")
    samples=observation["samples"]
    o.require(isinstance(samples,list) and race.integer(observation["attempts"],len(samples),MAX_SAMPLES),"Invalid observation count")
    accepted=[];last=-1
    for row in samples:
        o.require(isinstance(row,dict) and set(row)=={"begin_ms","end_ms","devices","pmon"}
                  and race.integer(row["begin_ms"],last+1,2**63-1)
                  and race.integer(row["end_ms"],row["begin_ms"]+1,row["begin_ms"]+10000)
                  and isinstance(row["devices"],list) and len(row["devices"])<=16,"Invalid sample interval")
        last=row["end_ms"]
        capture=row["pmon"]
        o.require(isinstance(capture,dict) and capture["identity"]==identity and capture["binding"]==BINDING,
                  "Process identity changed")
        # proc/uptime has centisecond granularity. Keep a conservative 20 ms margin
        # at each end and reject captures spanning initialization or finalization.
        if row["begin_ms"]>=t["start_uptime_ms"]+20 and row["end_ms"]<=t["end_uptime_ms"]-20:
            accepted.append(row)
    gpu=b.gpu_summary("render",receipt,accepted)
    process=b.process_gpu_summary("render",accepted,gpu)
    observed=process["status"]=="PASS" and (process["peak_framebuffer_mb"] or 0)>0
    result={"schema":1,"status":"OBSERVED" if observed else "INCONCLUSIVE",
            "runtime_sha256":expected_sha,"in_window_samples":len(accepted),"excluded_samples":len(samples)-len(accepted),
            "device":gpu,"process":process,"scope":"matched PID/start ticks and in-race samples, not continuous throughput or isolated VRAM",
            "source_revision_verified":False,"hardware_isolation_verified":False,"promotion_authorized":False}
    result["report_sha256"]=g.sha_json(result)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("collect");c.add_argument("--parent-pid",type=int,required=True)
    c.add_argument("--godot",type=Path,required=True);c.add_argument("--godot-sha256",required=True)
    c.add_argument("--seconds",type=int,default=3600);c.add_argument("--output",type=Path,required=True)
    c.add_argument("--approved",action="store_true")
    v=sub.add_parser("review");v.add_argument("receipt",type=Path);v.add_argument("observation",type=Path)
    v.add_argument("--godot-sha256",required=True)
    a=p.parse_args()
    try:
        if a.command=="collect":
            o.require(a.approved and not a.output.exists(),"Explicit approval and new private output required")
            out=collect(a.parent_pid,a.godot,a.godot_sha256,a.seconds)
            fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"w") as stream:json.dump(out,stream,indent=2)
            print("APEX_GPU_OBSERVATION_RECORDED",len(out["samples"]))
            return 0 if out["samples"] else 1
        receipt,rsha=race.load(a.receipt);obs,osha=race.load(a.observation)
        out=review(receipt,obs,a.godot_sha256)
        out.pop("report_sha256")
        out.update(race_receipt_sha256=rsha,observation_file_sha256=osha)
        out["report_sha256"]=g.sha_json(out)
        print(json.dumps(out,indent=2));return 0 if out["status"]=="OBSERVED" else 1
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):
        print("APEX_FULL_RACE_GPU_BLOCKED",file=sys.stderr);return 2

if __name__=="__main__":raise SystemExit(main())
