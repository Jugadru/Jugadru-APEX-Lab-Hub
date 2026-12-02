"""Read-only comparison of bounded 047 probe reports, never a promotion gate."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics
import zipfile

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
        b=json.loads(z.read("trace.json"))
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
    p=json.loads(path.read_text())
    require(p["kind"]=="APEX_UNIFIED_BOUNDED_PROBE_047" and p["schema"]==1 and p["expected_game_sha"]==GAME and p["full_race"] is False,"probe identity")
    require(p["variant"] in ("control","segmented") and p["mode"] in ("headless","render") and p["limit"] in (640,3000),"mode")
    require(p["geometry_sha256"]==PROFILE and p["godot_hash"].startswith("ed1daf0bf"),"runtime/profile")
    require(all(p[k]==b[k] for k in ("track","laps","seed","fixture","speed_requested","initial_hash","command_hash")),"input equivalence")
    n=p["ticks"]
    require(type(n) is int and p["limit"]<=n<=p["limit"]+15 and len(p["hashes"])==n,"coverage")
    first=next((i+1 for i,(a,c) in enumerate(zip(p["hashes"],b["hashes"])) if a!=c),None)
    require(p["sync_checked"]>0 and p["sync_mismatches"]==0,"handoff")
    expected=[0,300,600] if p["limit"]==640 else [0,600,1200,1500,1800,2100,2400,2700,3000]
    require(p["anchors"]==expected and p["segmented_checkpoints"]==(len(expected)-1 if p["variant"]=="segmented" else 0),"retention")
    require(p["elapsed_usec"]>0 and p["compressed_payload_bytes"]>0 and p["archive_export_usec"]>=0,"measurement")
    require([r[0] for r in p["seek_rows"]]==([299,301,599,601,121,640] if p["limit"]==640 else [599,601,1199,1201,2999,3000,121,3000]),"seek coverage")
    require(all(type(r[1]) is int and r[1]>=0 for r in p["seek_rows"]),"seek time")
    mem=p["memory_samples"]
    require(len(mem)>=2 and all(type(x["rss_kib"]) is int and x["rss_kib"]>0 and x["hwm_kib"]>=x["rss_kib"] for x in mem),"memory")
    gaps=[y["elapsed_usec"]-x["elapsed_usec"] for x,y in zip(mem,mem[1:])]
    require(all(x>=0 for x in gaps),"memory order")
    out={"mode":p["mode"],"variant":p["variant"],"ticks":n,"first_divergence":first,"sporting":"PASS" if first is None else "FAIL","wall_usec":p["elapsed_usec"],"payload_bytes":p["compressed_payload_bytes"],"rss_peak_sample_kib":max(x["rss_kib"] for x in mem),"hwm_peak_kib":max(x["hwm_kib"] for x in mem),"memory_max_gap_usec":max(gaps),"memory_coverage":"OBSERVED" if max(gaps)<=2000000 else "INCONCLUSIVE","archive_sha256":p["archive_sha256"],"archive_export_usec":p["archive_export_usec"],"seek_median_usec":statistics.median(r[1] for r in p["seek_rows"])}
    if p["mode"]=="render":
        frames=p["frames"]
        require(p["viewport"]==[1920,1080] and len(frames)>0 and p["world_draw_frames"]==len(frames)+1==p["sync_checked"],"render coverage")
        require(all(len(r)==3 and all(type(x) is int for x in r) and r[0]>0 and r[2]>0 and 0<=r[1]<=n for r in frames),"frame rows")
        ms=[r[0]/1000 for r in frames]
        out.update(fps=1000*len(ms)/sum(ms),p50_ms=quantile(ms,.5),p95_ms=quantile(ms,.95),p99_ms=quantile(ms,.99),max_ms=max(ms))
    else:
        require(not p["frames"],"headless frame rows")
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
        require(all(c[k]==s[k] for k in ("mode","limit","display","renderer","adapter","vendor","viewport","world_viewport","godot_hash")),"pair configuration")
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
