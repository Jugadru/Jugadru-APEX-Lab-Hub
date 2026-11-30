"""Offline review of paired full-race UI receipts, not physical GPU certification."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from . import gateway as g, orchestrator as o

MAX_BYTES=32*1024*1024
MAX_FRAMES=500000
HEX=re.compile(r"[0-9a-f]{64}\Z")
FIELDS={"schema","mode","track","laps","seed","fixture","speed_requested","explicit_3d","finished","ticks",
        "initial_hash","command_hash","last_hash","final_state_hash","hashes","elapsed_usec","frames","first_draw_tick",
        "viewport","world_viewport","godot_version","display","renderer","adapter","vendor"}

def load(path):
    with Path(path).open("rb") as stream:raw=stream.read(MAX_BYTES+1)
    o.require(0<len(raw)<=MAX_BYTES,"Receipt size invalid")
    data=json.loads(raw,object_pairs_hook=o.unique_object,
                    parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    return data,hashlib.sha256(raw).hexdigest()

def integer(v,lo,hi):
    return type(v) is int and lo<=v<=hi

def validate(v,mode):
    o.require(isinstance(v,dict) and set(v)==FIELDS and type(v["schema"]) is int and v["schema"]==1
              and v["mode"]==mode and v["track"]=="ITA" and v["laps"]==53 and v["seed"]==660
              and v["fixture"]=="stock_ui_v1" and v["speed_requested"]==32 and v["explicit_3d"] is True
              and v["finished"] is True and v["godot_version"]==[4,7,2],"Full Monza fixture required")
    ticks=v["ticks"];hashes=v["hashes"]
    o.require(integer(ticks,1,100000) and integer(v["elapsed_usec"],1,3601000000)
              and isinstance(hashes,list) and len(hashes)==ticks and all(type(h) is str and HEX.fullmatch(h) for h in hashes)
              and all(type(v[k]) is str and HEX.fullmatch(v[k]) for k in ("initial_hash","command_hash","last_hash","final_state_hash"))
              and v["last_hash"]==hashes[-1],"Invalid sporting trace")
    for name in ("viewport","world_viewport"):
        o.require(isinstance(v[name],list) and len(v[name])==2 and all(integer(i,1,16384) for i in v[name]),"Invalid viewport")
    for k in ("display","renderer","adapter","vendor"):
        o.require(type(v[k]) is str and len(v[k])<=256,"Invalid adapter metadata")
    frames=v["frames"]
    if mode=="headless":
        o.require(v["display"].lower()=="headless" and frames==[] and v["first_draw_tick"]==-1,"Not headless evidence")
        return None
    o.require(v["display"].lower() not in ("","headless") and v["viewport"]==[1920,1080]
              and v["renderer"]=="forward_plus" and bool(v["adapter"])
              and isinstance(frames,list) and 2<=len(frames)<=MAX_FRAMES
              and integer(v["first_draw_tick"],0,ticks),"Rendered evidence required")
    previous=v["first_draw_tick"];times=[];draws=[]
    for row in frames:
        o.require(isinstance(row,list) and len(row)==3 and integer(row[0],1,v["elapsed_usec"])
                  and integer(row[1],previous,ticks) and integer(row[2],0,10000000),"Invalid frame sequence")
        times.append(row[0]);draws.append(row[2]);previous=row[1]
    total=sum(times)
    o.require(total<=v["elapsed_usec"] and total>=.95*v["elapsed_usec"]
              and v["first_draw_tick"]<=16 and previous>=ticks-16 and min(draws)>0,
              "Insufficient rendered interval coverage or no draw calls")
    ordered=sorted(times)
    return {"intervals":len(times),"covered_usec":total,"observed_frame_loop_fps":len(times)*1000000/total,
            "mean_frame_usec":total/len(times),"p95_frame_usec":ordered[math.ceil(.95*len(times))-1],
            "p99_frame_usec":ordered[math.ceil(.99*len(times))-1],"max_frame_usec":ordered[-1],
            "draw_calls_min":min(draws),"draw_calls_max":max(draws),
            "scope":"CPU-observed post-draw signal intervals, not GPU duration or displayed FPS"}

def compare(base,render):
    validate(base,"headless");metrics=validate(render,"render")
    same_input=all(base[k]==render[k] for k in ("initial_hash","command_hash","fixture","seed","speed_requested"))
    o.require(same_input,"Different initial sporting fixture or commands")
    first=next((i+1 for i,(a,b) in enumerate(zip(base["hashes"],render["hashes"])) if a!=b),None)
    if first is None and base["ticks"]!=render["ticks"]:first=min(base["ticks"],render["ticks"])+1
    same=first is None and base["final_state_hash"]==render["final_state_hash"]
    return {"schema":1,"sporting_trace_comparison":"PASS" if same else "FAIL",
            "first_divergent_tick":first,"headless_ticks":base["ticks"],"render_ticks":render["ticks"],
            "headless_final_hash":base["last_hash"],"render_final_hash":render["last_hash"],"render_observation":metrics,
            "physical_gpu_verified":False,"ram_vram_verified":False,"source_revision_verified":False,
            "performance_acceptance":"NOT_RUN","promotion_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("headless",type=Path);p.add_argument("render",type=Path)
    a=p.parse_args()
    try:
        b,bsha=load(a.headless);r,rsha=load(a.render);out=compare(b,r)
        out.update(headless_receipt_sha256=bsha,render_receipt_sha256=rsha)
        out["report_sha256"]=g.sha_json(out)
        print(json.dumps(out,indent=2,ensure_ascii=True));return 0 if out["sporting_trace_comparison"]=="PASS" else 1
    except (ValueError,OSError,KeyError,TypeError,AttributeError):
        print("APEX_FULL_RACE_REVIEW_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
