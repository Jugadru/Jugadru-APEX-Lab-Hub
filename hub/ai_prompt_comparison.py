"""Read-only paired review of five recorded structured local AI outcomes."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from . import ai_validation as validation, dashboard, gateway as g, local_ai, orchestrator as o
from .registry import ident

OUTCOMES=tuple(local_ai.DECISIONS)

def manifest(data):
    o.require(isinstance(data,dict) and set(data)=={"schema","baseline_adapter_sha256","candidate_adapter_sha256","pairs"}
              and type(data["schema"]) is int and data["schema"]==1,"Invalid comparison manifest")
    adapters=[data[k] for k in ("baseline_adapter_sha256","candidate_adapter_sha256")]
    o.require(all(type(x) is str and local_ai.HEX.fullmatch(x) for x in adapters)
              and adapters[0]!=adapters[1],"Distinct pinned adapter digests required")
    pairs=data["pairs"]
    o.require(isinstance(pairs,dict) and set(pairs)==set(OUTCOMES),"Exactly five outcomes required")
    ids=[]
    for pair in pairs.values():
        o.require(isinstance(pair,dict) and set(pair)=={"baseline","candidate"},"Invalid case pair")
        ids.extend(ident(pair[k]) for k in ("baseline","candidate"))
    o.require(len(set(ids))==10,"Ten distinct approved cases required")
    return data

def record(db,sid,outcome,adapter,memory_root,source_root):
    row=validation.stored(db,"advisory",sid)
    ctx=row["plan"]["context"];binding=row["plan"]["local_runtime"]
    o.require(ctx["provider"]=="local_ai" and binding["schema"]==2,"Structured local case required")
    c=local_ai.controller(ctx)
    o.require(c["outcome"]==outcome,"Case outcome mismatch")
    report=validation.review_db(db,"advisory",sid,memory_root=memory_root,source_root=source_root)
    o.require(report["integrity"]=="PASS" and report["source_evidence_reverification"]=="PASS"
              and report["disposition"]=="REVIEW_REQUIRED","Original evidence review required")
    r=row["local_run"];p=r.get("prompt_observation")
    o.require(isinstance(p,dict) and p["adapter_sha256"]==adapter,"Pinned prompt provenance required")
    o.require(row["resource_admission"]["status"]=="PASS","Recorded resource admission required")
    # Verify the one-shot lifecycle without rerunning a runtime or approving any case.
    events=db.execute("SELECT seq,action,snapshot FROM advisory_events WHERE id=? ORDER BY seq",(sid,)).fetchall()
    o.require([e["seq"] for e in events]==[1,2,3,4]
              and [e["action"] for e in events]==["propose","approve","local_claim","local_finish"]
              and dashboard.unpack(events[-1]["snapshot"])==row,"One-shot history mismatch")
    raw=json.loads(row["advisory"]["text"].strip().removesuffix("[end of text]").strip(),
                   object_pairs_hook=o.unique_object)
    return ctx,binding,{"case_id":sid,"plan_sha256":row["plan_sha256"],
        "review_sha256":report["report_sha256"],"response_sha256":r["structured_policy"]["response_sha256"],
        "prompt_sha256":p["prompt_sha256"],"prompt_bytes":p["prompt_bytes"],"adapter_sha256":adapter,
        "explanation":raw["explanation"],"structural_validation":"PASS","semantic_validation":"REVIEW_REQUIRED",
        "runtime_timing":r.get("runtime_timing")}

def compare_db(db,data,memory_root,source_root):
    data=manifest(data);pairs=[];common=None
    for outcome in OUTCOMES:
        pair=data["pairs"][outcome]
        old,old_binding,baseline=record(db,pair["baseline"],outcome,data["baseline_adapter_sha256"],memory_root,source_root)
        new,new_binding,candidate=record(db,pair["candidate"],outcome,data["candidate_adapter_sha256"],memory_root,source_root)
        o.require(old==new,"Paired contexts must be identical")
        o.require(old_binding==new_binding and (common is None or common==old_binding),
                  "Same runtime, model and requested profile required across all cases")
        common=old_binding
        o.require(baseline["prompt_sha256"]!=candidate["prompt_sha256"],"Prompt inputs did not differ")
        pairs.append({"outcome":outcome,"context_sha256":g.sha_json(old),
                      "baseline":baseline,"candidate":candidate})
    report={"schema":1,"manifest_sha256":g.sha_json(data),"pairing_integrity":"PASS",
            "disposition":"REVIEW_REQUIRED","semantic_validation":"NOT_RUN","model_identity_verified":False,
            "sampled_tokens_verified":False,"prompt_only_causation_verified":False,
            "execution_authorized":False,"promotion_authorized":False,"runtime_binding":common,"pairs":pairs,
            "scope":"Private recorded case comparison; adapter and input hashes do not prove exclusive prompt causation"}
    return {**report,"report_sha256":g.sha_json(report)}

def compare(root,data,memory_root,source_root):
    with closing(sqlite3.connect(dashboard.checked_db(root).as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF");db.execute("BEGIN")
        o.require(db.execute("PRAGMA user_version").fetchone()[0]==1,"Unsupported registry")
        return compare_db(db,data,memory_root,source_root)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry",required=True,type=Path);p.add_argument("--memory",required=True,type=Path)
    p.add_argument("--source",required=True,type=Path);p.add_argument("manifest",type=Path)
    a=p.parse_args()
    try:
        report=compare(a.registry,g.read_request(a.manifest),a.memory,a.source)
        print(json.dumps(report,indent=2,ensure_ascii=True));return 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):
        print("APEX_AI_PROMPT_COMPARISON_BLOCKED: missing or noncomparable recorded evidence",file=sys.stderr);return 2

if __name__=="__main__":raise SystemExit(main())
