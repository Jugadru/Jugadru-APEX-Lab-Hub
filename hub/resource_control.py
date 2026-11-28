"""Conservative local AI admission and resource accounting; not a hardware sandbox."""
import argparse
from contextlib import closing
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from . import ai_provider, dashboard, gateway as g, orchestrator as o
from .registry import now

MIB=1024**2
LOCK_ID="b15f92d6dca341d7bc500a1c01881838"
MAX_ATTEMPTS=8
WINDOW_HOURS=24
MIN_HEADROOM=1024*MIB
MIN_GPU_FREE=1536
MAX_ACTIVE=1

def meminfo(path=Path("/proc/meminfo")):
    values={}
    for line in path.read_text(encoding="ascii").splitlines():
        fields=line.split()
        if fields and fields[0] in ("MemTotal:","MemAvailable:"):
            o.require(len(fields)==3 and fields[1].isdigit() and fields[2]=="kB","Invalid Linux memory observation")
            values[fields[0][:-1]]=int(fields[1])*1024
    o.require(set(values)=={"MemTotal","MemAvailable"} and 0<=values["MemAvailable"]<=values["MemTotal"],
              "Missing or invalid memory counters")
    return values

def cgroup_memory():
    # cgroup v2 only; walk visible ancestors, since a parent may impose the actual limit.
    root=Path("/sys/fs/cgroup")
    try:
        line=next(x for x in Path("/proc/self/cgroup").read_text().splitlines() if x.startswith("0::"))
        group=root/line[3:].lstrip("/")
        if not group.is_dir() or not group.resolve().is_relative_to(root.resolve()):return None
        bounds=[]
        for p in (group,*group.parents):
            if not p.is_relative_to(root):break
            limit=(p/"memory.max")
            if limit.is_file():
                value=limit.read_text().strip()
                if value!="max":
                    cap=int(value);used=int((p/"memory.current").read_text().strip())
                    o.require(cap>0 and used>=0,"Invalid cgroup memory")
                    bounds.append(max(0,cap-used))
        return min(bounds) if bounds else None
    except (OSError,ValueError,StopIteration):return None

def gpu_probe():
    # Fixed OS utility, no user command or device selection. No claim of actual offload.
    binary=Path("/usr/bin/nvidia-smi")
    if not binary.is_file():return {"status":"NOT_RUN","devices":[]}
    try:
        r=subprocess.run([str(binary),"--query-gpu=memory.total,memory.free,utilization.gpu",
            "--format=csv,noheader,nounits"],stdin=subprocess.DEVNULL,capture_output=True,
            timeout=5,env={"PATH":os.defpath,"LANG":"C"},check=True)
        o.require(0<len(r.stdout)<=4096,"GPU observation too large")
        rows=[]
        for line in r.stdout.decode("ascii").splitlines():
            fields=[x.strip() for x in line.split(",")]
            o.require(len(fields)==3 and all(x.isdigit() for x in fields),"Unsupported GPU counters")
            total,free,util=map(int,fields)
            o.require(0<=free<=total and total>0 and 0<=util<=100,"Invalid GPU counters")
            rows.append({"total_mib":total,"free_mib":free,"utilization_percent":util})
        o.require(1<=len(rows)<=16,"Invalid device count")
        return {"status":"OBSERVED","devices":rows}
    except (OSError,ValueError,subprocess.SubprocessError):return {"status":"INCONCLUSIVE","devices":[]}

def probe():
    try:
        mem=meminfo();group=cgroup_memory()
        ram={"status":"OBSERVED","total_bytes":mem["MemTotal"],"available_bytes":mem["MemAvailable"],
             "cgroup_v2_available_bytes":group,"effective_available_bytes":min(mem["MemAvailable"],group) if group is not None else mem["MemAvailable"]}
    except (OSError,ValueError):ram={"status":"INCONCLUSIVE"}
    try:
        cpu={"status":"OBSERVED","affinity_threads":len(os.sched_getaffinity(0)),
             "load_average_1m":round(os.getloadavg()[0],3)}
    except (OSError,AttributeError):cpu={"status":"INCONCLUSIVE"}
    return {"at":now(),"cpu":cpu,"ram":ram,"gpu":gpu_probe(),
            "scope":"point-in-time Linux observation; cgroup v1 and hardware isolation not verified"}

def usage(db,at=None):
    at=at or datetime.now(timezone.utc)
    cutoff=(at-timedelta(hours=WINDOW_HOURS)).isoformat()
    # Claims remain counted even on failure or recovery.
    count=db.execute("SELECT COUNT(*) FROM advisory_events WHERE action='local_claim' AND at>=?",(cutoff,)).fetchone()[0]
    active=db.execute("SELECT COUNT(*) FROM advisory_cases WHERE state='LOCAL_RUNNING'").fetchone()[0]
    return {"claims_last_24h":count,"active_local_cases":active}

def policy():
    providers=ai_provider.catalog()
    paid_blocked=all(not x["enabled"] for x in providers["providers"] if x["id"] in ("openai_api","other_api","remote_mcp"))
    return {"schema":1,"max_active_local_per_registry":MAX_ACTIVE,"max_claims_per_24h":MAX_ATTEMPTS,
            "minimum_headroom_bytes":MIN_HEADROOM,"hybrid_minimum_free_vram_mib":MIN_GPU_FREE,
            "hub_paid_api_budget":0,"paid_and_remote_provider_routes_disabled":paid_blocked,
            "external_host_cost_enforced":False,"physical_gpu_usage_verified":False}

def admit(binding,snapshot,counters):
    # Binding is separately checked by local_ai before this gate.
    rules=policy();reasons=[]
    if not rules["paid_and_remote_provider_routes_disabled"]:reasons.append("PAID_OR_REMOTE_ROUTE_ENABLED")
    if counters["active_local_cases"]>=MAX_ACTIVE:reasons.append("ACTIVE_LOCAL_CASE")
    if counters["claims_last_24h"]>=MAX_ATTEMPTS:reasons.append("ROLLING_CLAIM_LIMIT")
    cpu=snapshot["cpu"];ram=snapshot["ram"];gpu=snapshot["gpu"]
    required=2*binding["model"]["bytes"]+MIN_HEADROOM
    if cpu["status"]!="OBSERVED" or cpu["affinity_threads"]<binding["threads"]:reasons.append("CPU_CAPACITY_UNAVAILABLE")
    if ram["status"]!="OBSERVED" or ram["effective_available_bytes"]<required:reasons.append("RAM_HEADROOM_UNAVAILABLE")
    if binding["profile"]=="hybrid":
        if gpu["status"]!="OBSERVED" or len(gpu["devices"])!=1 or gpu["devices"][0]["free_mib"]<MIN_GPU_FREE:
            reasons.append("GPU_CAPACITY_UNAVAILABLE")
    report={"schema":1,"status":"BLOCKED" if reasons else "PASS","reasons":reasons,"policy":rules,
            "snapshot":snapshot,"usage_before_claim":counters,"binding_sha256":g.sha_json(binding),
            "requested_ram_headroom_bytes":required,"scope":"admission only; not RAM/VRAM reservation or performance certification"}
    return {**report,"receipt_sha256":g.sha_json(report)}

def status(root):
    path=dashboard.checked_db(root)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row;db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        exists={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if {"advisory_cases","advisory_events"}<=exists:
            counts=usage(db);history=[]
            for row in db.execute("SELECT id,state,snapshot FROM advisory_cases ORDER BY rowid DESC LIMIT 128"):
                v=dashboard.unpack(row["snapshot"])
                if v["plan"]["context"]["provider"]!="local_ai" or v["releases"]!=1:continue
                o.require(v["id"]==row["id"] and v["state"]==row["state"] and v["plan_sha256"]==g.sha_json(v["plan"]),"Local case mismatch")
                adm=v.get("resource_admission")
                if adm is not None:
                    o.require(adm["receipt_sha256"]==g.sha_json({k:x for k,x in adm.items() if k!="receipt_sha256"})
                              and adm["binding_sha256"]==g.sha_json(v["plan"]["local_runtime"]),"Admission receipt mismatch")
                history.append({"id":v["id"],"state":v["state"],"profile":v["plan"]["local_runtime"]["profile"],
                    "admission_sha256":adm["receipt_sha256"] if adm else None,
                    "elapsed_seconds":v.get("local_run",{}).get("elapsed_seconds")})
                if len(history)==20:break
        else:counts={"claims_last_24h":0,"active_local_cases":0};history=[]
    return {"policy":policy(),"snapshot":probe(),"usage":counts,"recent_local_cases":history,
            "history_scope":"up to 20 local claimed cases among latest 128 advisory records; not billing data"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",type=Path);a=p.parse_args()
    try:
        out=status(a.registry) if a.registry else {"policy":policy(),"snapshot":probe()}
        print(json.dumps(out,indent=2,ensure_ascii=True));return 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):
        print("APEX_RESOURCE_CONTROL_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
