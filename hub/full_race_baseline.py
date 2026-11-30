"""Compare a private render receipt to the exact public Monza hosted baseline."""
import argparse
import json
from pathlib import Path
import sys
from . import full_race_review as r, gateway as g, orchestrator as o

RUN_ID=46534188628
ARTIFACT_ID=15435210772
REPORT_SHA256="f5897032817191a53940a05798233b1818b2e70a989306ec322657f01e702553"
PIN={
    "schema":2,"mode":"headless","track":"ITA","laps":53,"seed":660,"fixture":"stock_ui_v1",
    "speed_requested":32,"finished":True,"ticks":24037,"elapsed_usec":419085977,
    "initial_hash":"8b732a9c1888acba2f49dffdadf8a493832c35148f0afc6cfadb36dc17a91bff",
    "command_hash":"468c369cfc29fc47c9a3bba8dc8df17bb14d02b1e465f2c67cf35d54cc7abe90",
    "last_hash":"ac930382950238851354777ff16cc56a97366c29613632380f791545f6799026",
    "final_state_hash":"ac930382950238851354777ff16cc56a97366c29613632380f791545f6799026",
    "game_sha":"9869ca56399803bf062a5b19940d9968091e7535",
    "hub_sha":"cf4a44ed4767edb9de572b784f1d7903e4fd3476",
    "harness_sha256":"a848ce3402f9db48e63bfdd92902d191d12f996c111ada15dfa9d8d576ab1d51",
    "godot_sha256":"8d106cbe6144c2dc7e881d61d2429c1a8a76e6b22ef48bd5e48dcf934953f71e",
    "raw_receipt_sha256":"05275a9fdf9278dbb9dfd39277a6412c5479a207435b8340eb085ce382e69071",
    "short_prefix":"PASS","physical_gpu":"NOT_RUN","full_render":"NOT_RUN"
}
FINISH={"actual_finishers":24,"cars":24,"classification_validated":True,"commands_consumed":2,
        "full_distance_finishers":20,"last_hash":PIN["last_hash"],"max_completed_laps":53,"ticks":24037}

def validate_baseline(base):
    o.require(isinstance(base,dict) and set(base)==set(PIN)|{"hashes","finish","memory_observation","report_sha256"},
              "Unexpected public trace schema")
    digest=g.sha_json({k:v for k,v in base.items() if k!="report_sha256"})
    o.require(base["report_sha256"]==REPORT_SHA256==digest,"Baseline does not match pinned CI report")
    o.require(all(type(base[k]) is type(v) and base[k]==v for k,v in PIN.items()) and base["finish"]==FINISH,
              "Baseline metadata mismatch")
    hashes=base["hashes"]
    o.require(isinstance(hashes,list) and len(hashes)==base["ticks"]
              and all(type(h) is str and r.HEX.fullmatch(h) for h in hashes)
              and hashes[-1]==base["last_hash"],"Invalid full baseline trace")
    return digest

def compare(base,render):
    digest=validate_baseline(base)
    metrics=r.validate(render,"render")
    o.require(render["schema"]==base["schema"],"Different measurement policy")
    memory=r.telemetry(render,"render")
    same,first=r.compare_trace(base,render)
    # These are separate gates. A sporting match cannot erase a visual failure.
    observation_ok=memory["status"]=="OBSERVED" and memory["sync_observation"]=="OBSERVED"
    result={"schema":1,"baseline_run_id":RUN_ID,"baseline_artifact_id":ARTIFACT_ID,
            "baseline_report_sha256":digest,"baseline_game_sha":PIN["game_sha"],
            "baseline_hub_sha":PIN["hub_sha"],"baseline_harness_sha256":PIN["harness_sha256"],
            "baseline_godot_sha256":PIN["godot_sha256"],
            "sporting_trace_comparison":"PASS" if same else "FAIL","first_divergent_tick":first,
            "baseline_ticks":base["ticks"],"render_ticks":render["ticks"],
            "baseline_last_hash":base["last_hash"],"render_last_hash":render["last_hash"],
            "render_observation":metrics,"render_telemetry":memory,
            "review_status":"FAIL" if not same or memory["sync_observation"]=="FAIL" else "OBSERVED" if observation_ok else "INCONCLUSIVE",
            "render_source_revision_verified":False,"render_runtime_verified":False,
            "physical_gpu_verified":False,"visual_position_equivalence_verified":False,
            "performance_acceptance":"NOT_RUN","promotion_authorized":False}
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("public_trace",type=Path);p.add_argument("private_render",type=Path)
    a=p.parse_args()
    try:
        base,bsha=r.load(a.public_trace);render,rsha=r.load(a.private_render)
        out=compare(base,render)
        out.update(baseline_file_sha256=bsha,render_receipt_sha256=rsha)
        out["report_sha256"]=g.sha_json(out)
        print(json.dumps(out,indent=2,ensure_ascii=True))
        return 0 if out["review_status"]=="OBSERVED" else 1
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
        print("APEX_PINNED_MONZA_REVIEW_BLOCKED",file=sys.stderr);return 2

if __name__=="__main__":raise SystemExit(main())
