"""Read-only comparison of bounded 047 probe reports, never a promotion gate."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics
import zipfile
from . import full_race_review as original
from . import orchestrator as o

GAME="38785ffcade8a81d685309fd0f8ab0cff437136a"
ZIP_SHA="8eb48112142f1e428c6670dc94e80d50f0ccbf5d5a9e0e688ea82c53f1585f52"
REPORT_SHA="5c1172f618432effaa74ac96a2a5d3250a738472276dbe04b19eb6546d62ef84"
PROFILE="19973693316d3a3f131efcb3ca57cd46ec6b68d9dfb616a3245572c45c969429"

def require(ok,message):
    if not ok:
        raise ValueError(message)

def baseline(path):
    require(path.stat().st_size==878143,"baseline ZIP size")
    require(hashlib.sha256(path.read_bytes()).hexdigest()==ZIP_SHA,"baseline ZIP digest")
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==["trace.json"] and z.getinfo("trace.json").file_size<=8000000,"baseline archive")
        b=json.loads(z.read("trace.json"),object_pairs_hook=o.unique_object,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    payload=dict(b)
    claimed=payload.pop("report_sha256")
    raw=json.dumps(payload,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()
    require(hashlib.sha256(raw).hexdigest()==claimed==REPORT_SHA,"baseline canonical digest")
    require(b["game_sha"]=="e15efce341fb417a499a97a4d7eba77891f6f152" and len(b["hashes"])==24037,"baseline identity")
    return b

def quantile(values,q):
    return sorted(values)[max(0,math.ceil(len(values)*q)-1)]

def validate(path,b):
    require(0<path.stat().st_size<=16000000,"probe size")
    p,file_sha=original.load(path)
    require(p["kind"]=="APEX_UNIFIED_BOUNDED_PROBE_047" and p["schema"] in (1,2) and p["expected_game_sha"]==GAME and p["full_race"] is False,"probe identity")
    require(p["variant"] in ("control","segmented") and p["mode"] in ("headless","render") and p["limit"] in (640,3000),"mode")
    require(p["schema"]==1 or p["mode"]=="render","warm render mode")
    require("startup_diagnostic" not in p,"instrumented report is diagnostic only")
    if "grid_prepare" in p:
        gp=p["grid_prepare"]
        w=p["warm_render"]
        require(p["schema"]==2 and original.integer(gp["initial_models"],0,24) and gp["prepared_models"]==24 and gp["sporting_tick"]==0 and gp["initial_state_verified"] is True,"grid prepare identity")
        require(original.integer(gp["ready_usec"],0,w["warmup_usec"]) and len(gp["draw_intervals_usec"])==w["warmup_draws"]-1 and all(original.integer(x,1,w["warmup_usec"]) for x in gp["draw_intervals_usec"]) and sum(gp["draw_intervals_usec"])==w["warmup_last_draw_usec"]-w["warmup_first_draw_usec"],"grid prepare clock")
    require(p["geometry_sha256"]==PROFILE and p["godot_hash"].startswith("ed1daf0bf"),"runtime/profile")
    require(all(p[k]==b[k] for k in ("track","laps","seed","fixture","speed_requested","initial_hash","command_hash")),"input equivalence")
    n=p["ticks"]
    require(type(n) is int and p["limit"]<=n<=p["limit"]+15 and len(p["hashes"])==n,"coverage")
    require(all(type(x) is str and original.HEX.fullmatch(x) for x in p["hashes"]) and type(p["archive_sha256"]) is str and original.HEX.fullmatch(p["archive_sha256"]),"hash format")
    first=next((i+1 for i,(a,c) in enumerate(zip(p["hashes"],b["hashes"])) if a!=c),None)
    require(p["sync_checked"]>0 and p["sync_mismatches"]==0,"handoff")
    expected=[0,300,600] if p["limit"]==640 else [0,600,1200,1500,1800,2100,2400,2700,3000]
    require(p["anchors"]==expected and p["segmented_checkpoints"]==(len(expected)-1 if p["variant"]=="segmented" else 0),"retention")
    require(original.integer(p["elapsed_usec"],1,300100000) and original.integer(p["compressed_payload_bytes"],1,2**53) and original.integer(p["archive_export_usec"],0,2**53),"measurement")
    require(original.integer(p["pid"],1,2**31-1) and original.integer(p["start_ticks"],1,2**63-1) and original.integer(p["start_uptime_ms"],1,2**63-1) and original.integer(p["end_uptime_ms"],p["start_uptime_ms"],2**63-1),"process identity")
    require([r[0] for r in p["seek_rows"]]==([299,301,599,601,121,640] if p["limit"]==640 else [599,601,1199,1201,2999,3000,121,3000]),"seek coverage")
    require(all(type(r[1]) is int and r[1]>=0 for r in p["seek_rows"]),"seek time")
    mem=p["memory_samples"]
    require(isinstance(mem,list) and 2<=len(mem)<=3602,"memory samples")
    last=-1
    for x in mem:
        require(original.integer(x["elapsed_usec"],last+1,p["elapsed_usec"]) and original.integer(x["rss_kib"],-1,2**53) and original.integer(x["hwm_kib"],-1,2**53) and original.integer(x["engine_video_memory_bytes"],0,2**53),"memory sample")
        last=x["elapsed_usec"]
    gaps=[y["elapsed_usec"]-x["elapsed_usec"] for x,y in zip(mem,mem[1:])]
    complete=mem[0]["elapsed_usec"]==0 and last==p["elapsed_usec"] and max(gaps)<=2000000 and all(x["rss_kib"]>0 and x["hwm_kib"]>=x["rss_kib"] for x in mem)
    out={"mode":p["mode"],"variant":p["variant"],"ticks":n,"first_divergence":first,"sporting":"PASS" if first is None else "FAIL","wall_usec":p["elapsed_usec"],"payload_bytes":p["compressed_payload_bytes"],"rss_peak_sample_kib":max(x["rss_kib"] for x in mem),"hwm_peak_kib":max(x["hwm_kib"] for x in mem),"memory_max_gap_usec":max(gaps),"memory_coverage":"OBSERVED" if complete else "INCONCLUSIVE","receipt_sha256":file_sha,"peak_engine_video_memory_bytes":max(x["engine_video_memory_bytes"] for x in mem),"archive_sha256":p["archive_sha256"],"archive_export_usec":p["archive_export_usec"],"seek_median_usec":statistics.median(r[1] for r in p["seek_rows"])}
    if p["mode"]=="render":
        frames=p["frames"]
        require(p["display"].lower() not in ("","headless") and p["renderer"]=="forward_plus" and bool(p["adapter"]) and p["viewport"]==[1920,1080] and isinstance(frames,list) and 2<=len(frames)<=500000,"render metadata")
        first_tick=p["first_draw_tick"]
        require(original.integer(first_tick,0,min(16,n)),"first draw tick")
        previous=first_tick
        for row in frames:
            require(isinstance(row,list) and len(row)==3 and original.integer(row[0],1,p["elapsed_usec"]) and original.integer(row[1],previous,n) and original.integer(row[2],1,10000000),"frame sequence")
            previous=row[1]
        zero=int(first_tick==0)+sum(row[1]==0 for row in frames)
        require(original.integer(p["zero_tick_draws"],0,len(frames)+1) and p["zero_tick_draws"]==zero and p["world_draw_frames"]==len(frames)+1==p["sync_checked"]+zero,"render handoff coverage")
        total=sum(row[0] for row in frames)
        require(.95*p["elapsed_usec"]<=total<=p["elapsed_usec"] and previous>=n-16,"render interval coverage")
        if p["schema"]==2:
            w=p["warm_render"]
            require(original.integer(w["setup_usec"],0,300000000) and original.integer(w["warmup_usec"],1,30000000) and original.integer(w["warmup_draws"],3,500000),"warm preparation")
            require(original.integer(w["warmup_first_draw_usec"],0,w["warmup_usec"]) and original.integer(w["warmup_last_draw_usec"],w["warmup_first_draw_usec"],w["warmup_usec"]),"warm draw bounds")
            require(original.integer(w["first_draw_usec"],0,p["elapsed_usec"]) and original.integer(w["last_draw_usec"],w["first_draw_usec"],p["elapsed_usec"]) and w["last_draw_usec"]-w["first_draw_usec"]==total,"draw clock closure")
            require(original.integer(w["prepare_to_end_usec"],w["setup_usec"]+w["warmup_usec"]+p["elapsed_usec"],600100000),"preparation wall clock")
            out.update(warm_render=w,uncovered_start_usec=w["first_draw_usec"],uncovered_end_usec=p["elapsed_usec"]-w["last_draw_usec"])
            if "grid_prepare" in p: out["grid_prepare"]=p["grid_prepare"]
        ms=[row[0]/1000 for row in frames]
        out.update(fps=1000*len(ms)/sum(ms),p50_ms=quantile(ms,.5),p95_ms=quantile(ms,.95),p99_ms=quantile(ms,.99),max_ms=max(ms),frame_coverage=total/p["elapsed_usec"],zero_tick_draws=zero)
    else:
        require(p["display"].lower()=="headless" and not p["frames"] and p["first_draw_tick"]==-1 and p["zero_tick_draws"]==0 and p["world_draw_frames"]==0 and p["sync_checked"]==1,"headless evidence")
    return p,out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline_zip",type=Path)
    parser.add_argument("control",type=Path)
    parser.add_argument("segmented",type=Path)
    a=parser.parse_args()
    try:
        b=baseline(a.baseline_zip)
        c,cm=validate(a.control,b)
        s,sm=validate(a.segmented,b)
        require(c["variant"]=="control" and s["variant"]=="segmented","pair order")
        require(all(c[k]==s[k] for k in ("schema","mode","limit","display","renderer","adapter","vendor","viewport","world_viewport","godot_hash")),"pair configuration")
        require(("grid_prepare" in c)==("grid_prepare" in s),"grid prepare pair configuration")
        same_ticks=c["ticks"]==s["ticks"]
        same_archive=c["archive_sha256"]==s["archive_sha256"] if same_ticks else None
        passed=cm["sporting"]==sm["sporting"]=="PASS" and same_archive is not False
        result={"control":cm,"segmented":sm,"sporting_and_archive":"PASS" if passed and same_ticks else "INCONCLUSIVE" if passed else "FAIL","wall_reduction":1-sm["wall_usec"]/cm["wall_usec"] if same_ticks else None,"payload_reduction":1-sm["payload_bytes"]/cm["payload_bytes"],"source_and_binary_provenance":"NOT_VERIFIED_BY_REVIEWER","physical_vram":"NOT_RUN","performance_acceptance":"NOT_RUN","promotion_authorized":False}
        print(json.dumps(result,indent=2,allow_nan=False))
        return 0 if result["sporting_and_archive"]=="PASS" else 1
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,zipfile.BadZipFile) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e),"promotion_authorized":False}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())
