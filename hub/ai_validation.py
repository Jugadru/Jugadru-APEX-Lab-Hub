"""Read-only response integrity and explicit metadata claim review; no semantic certification."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from . import dashboard, gateway as g, orchestrator as o, chatgpt_bridge as chat
from . import codex_bridge as codex, code_builder as b, knowledge, local_ai
from .registry import ident
from . import ai_gateway, llama_token_trace

SCHEMA=1
MAX_CLAIMS=16
TABLES={"advisory":"advisory_cases","codex":"codex_cases","builder":"code_candidates"}

def stored(db,kind,sid):
    row=db.execute("SELECT state,snapshot FROM "+TABLES[kind]+" WHERE id=?",(ident(sid),)).fetchone()
    o.require(row is not None,"Unknown response case")
    v=dashboard.unpack(row["snapshot"])
    o.require(v["id"]==sid and v["state"]==row["state"] and
              v["plan_sha256"]==g.sha_json(v["plan"]),"Stored case integrity mismatch")
    return v

def approved(v):
    o.require(v["releases"]==1 and v["approval"]["sha256"]==v["plan_sha256"],
              "Exact approved release required")

def advisory(v):
    o.require(v["state"]=="RECORDED","Recorded response required")
    approved(v)
    ctx=v["plan"]["context"];p=ctx["provider"];a=v["advisory"]
    o.require(a["execution_authorized"] is False and a["sha256"]==g.sha_json(a["text"])
              and type(a["text"]) is str and 0<len(a["text"].strip())<=4000,
              "Advisory digest or authority mismatch")
    refs=[]
    if p=="chatgpt":
        o.require(v["bridge_packet_sha256"]==g.sha_json(chat.packet(v)),"ChatGPT packet mismatch")
        raw=chat.response(v,a["response"])
        o.require(a["response_sha256"]==g.sha_json(raw) and raw["recommendation"]==a["text"]
                  and a["model_identity_verified"] is False,"ChatGPT response digest mismatch")
        refs=raw["evidence_ids"]
    elif p=="local_ai":
        binding=v["plan"]["local_runtime"];local_ai.check_binding(binding);local_ai.check_context(ctx)
        r=v["local_run"]
        o.require(r["status"]=="PASS" and r["runtime_sha256"]==binding["runtime"]["sha256"] and
                  r["model_sha256"]==binding["model"]["sha256"] and r["profile"]==binding["profile"]
                  and a["model_identity_verified"] is False,"Local runtime binding mismatch")
        # Optional additive provenance; never reconstruct an old prompt with new code.
        if "prompt_observation" in r:
            observed=r["prompt_observation"]
            o.require(isinstance(observed,dict) and set(observed)=={"schema","prompt_sha256","prompt_bytes",
                      "context_sha256","adapter_sha256","scope"} and type(observed["schema"]) is int
                      and observed["schema"]==1 and type(observed["prompt_bytes"]) is int
                      and 0<observed["prompt_bytes"]<=10000 and observed["context_sha256"]==g.sha_json(ctx)
                      and all(type(observed[k]) is str and local_ai.HEX.fullmatch(observed[k]) for k in
                              ("prompt_sha256","adapter_sha256","context_sha256"))
                      and observed["scope"]=="adapter input file; not runtime chat template or sampled token IDs",
                      "Local prompt observation mismatch")
        if "sample_trace" in r:
            o.require(binding["schema"]==2,"Unexpected sampler trace mode")
            llama_token_trace.validate(r["sample_trace"])
        if binding["schema"]==2:
            o.require(r.get("structured_policy")==local_ai.structured_receipt(ctx,a["text"]),
                      "Structured advisory receipt mismatch")
    else:
        o.require(p in ("manual_ai","mcp_stdio"),"Unsupported advisory provider")
    evidence={}
    for e in ctx["evidence"]:
        mid=ident(e["memory_id"]);knowledge.sha(e["memory_sha256"])
        o.require(mid not in evidence and e["outcome"] in knowledge.OUTCOMES,"Invalid evidence metadata")
        knowledge.revisions(e["revisions"]);evidence[mid]=e
    # These are historical stored metadata, not new source or scientific verification.
    return p,evidence,refs,a.get("response_sha256",a["sha256"])

def development_snapshot(db,sid,digest):
    rows=db.execute("SELECT snapshot FROM development_events WHERE id=? ORDER BY seq",(ident(sid),))
    for item in rows:
        v=dashboard.unpack(item["snapshot"])
        if g.sha_json(v)==digest:
            o.require(v["id"]==sid,"Development history identity mismatch")
            return v
    raise ValueError("Original development snapshot missing")

def code(db,v):
    o.require(v["state"]=="IMPORTED","Imported Codex response required")
    approved(v)
    o.require(v["packet_sha256"]==g.sha_json(codex.packet(v)) and v["execution_authorized"] is False
              and v["model_identity_verified"] is False,"Codex packet or authority mismatch")
    q=stored(db,"builder",v["builder_id"])
    o.require(q["plan_sha256"]==v["builder_plan_sha256"],"Builder plan digest mismatch")
    plan=q["plan"];task=v["plan"]
    row=development_snapshot(db,task["development_id"],task["development_sha256"])
    raw={**codex.packet(v)["response_template"],"edits":plan["edits"]}
    o.require(v["response_sha256"]==g.sha_json(raw),"Codex response digest mismatch")
    req=codex.validate(v,raw,row)
    o.require(b.manifest(req,row)==plan and plan["remote_write_authorized"] is False
              and plan["merge_authorized"] is False,"Builder policy mismatch")
    return v["response_sha256"],len(plan["edits"]),q["state"]

def claims(data,evidence,refs):
    o.require(isinstance(data,dict) and set(data)=={"schema","claims"} and type(data["schema"]) is int
              and data["schema"]==SCHEMA and isinstance(data["claims"],list) and len(data["claims"])<=MAX_CLAIMS,
              "Invalid claim manifest")
    results=[];seen=set()
    for claim in data["claims"]:
        o.require(isinstance(claim,dict),"Invalid claim")
        cid=claim.get("id");kind=claim.get("kind")
        o.require(type(cid) is str and o.ID.fullmatch(cid) and cid not in seen,"Invalid or duplicate claim ID");seen.add(cid)
        if kind in ("historical_outcome","historical_revision"):
            fields={"id","kind","memory_id","value"}|({"target"} if kind=="historical_revision" else set())
            o.require(set(claim)==fields,"Invalid historical claim fields")
            mid=ident(claim["memory_id"]);value=claim["value"]
            if kind=="historical_outcome":
                o.require(type(value) is str and value in knowledge.OUTCOMES,"Invalid claimed outcome")
            else:
                o.require(type(claim["target"]) is str and claim["target"] in o.REPOSITORIES
                          and type(value) is str and o.SHA.fullmatch(value),"Invalid claimed revision")
            e=evidence.get(mid)
            actual=None if e is None else e["outcome"] if kind=="historical_outcome" else e["revisions"].get(claim["target"])
            if actual is None or (refs is not None and mid not in refs):
                status="UNSUPPORTED"
            else:status="MATCH" if value==actual else "CONTRADICTED"
        elif kind in ("new_test","interpretation"):
            o.require(set(claim)=={"id","kind","statement"} and type(claim["statement"]) is str
                      and 0<len(claim["statement"].strip())<=1000,"Invalid claim text")
            status="UNSUPPORTED" if kind=="new_test" else "REVIEW_REQUIRED"
        else:raise ValueError("Unknown claim kind")
        results.append({"id":cid,"kind":kind,"status":status})
    return results

def reverify_sources(context,memory_root,source_root):
    """Reproject preserved evidence through the existing domain validators, without execution."""
    memory=ai_gateway.ReadOnlyMemory(memory_root)
    results=[]
    for item in context["evidence"]:
        mid=item["memory_id"]
        result={"memory_id":mid,"status":"BLOCKED","scope":None}
        try:
            row=memory.get(mid)
            if ai_gateway.summarize(row,context["department"])!=item:
                result["status"]="FAIL"
            else:
                e=row["evidence"]
                actual=knowledge.project(e["kind"],source_root,e["source_id"])
                if actual==e:
                    result["scope"]=actual["content"]["verification_scope"]
                    result["status"]="PASS"
                else:
                    result["status"]="FAIL"
        except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):
            # Missing, invalid or tampered input cannot support a successful review.
            pass
        results.append(result)
    return results

def review_db(db,kind,sid,manifest=None,*,memory_root=None,source_root=None):
    o.require(kind in ("advisory","codex"),"Unsupported response kind")
    o.require((memory_root is None)==(source_root is None) and
              (memory_root is None or kind=="advisory"),"Paired advisory memory and source roots required")
    v=stored(db,kind,sid)
    if kind=="advisory":
        provider,evidence,refs,digest=advisory(v)
        extra={"reference_count":len(refs),"context_evidence_count":len(evidence)}
        cited=refs if provider=="chatgpt" else None
    else:
        digest,count,state=code(db,v);provider="codex";evidence={};cited=None
        extra={"edit_count":count,"builder_state":state}
    checked=claims(manifest if manifest is not None else {"schema":1,"claims":[]},evidence,cited)
    blocked=any(x["status"] in ("CONTRADICTED","UNSUPPORTED") for x in checked)
    source_status="NOT_RUN"
    if memory_root is not None:
        verified=reverify_sources(v["plan"]["context"],memory_root,source_root)
        source_status=("PASS" if verified and all(x["status"]=="PASS" for x in verified)
                       else "FAIL" if any(x["status"]=="FAIL" for x in verified) else "BLOCKED")
        blocked=blocked or source_status!="PASS"
        extra["source_checks"]=verified
    report={"schema":SCHEMA,"kind":kind,"case_id":sid,"provider":provider,"plan_sha256":v["plan_sha256"],
            "source_snapshot_sha256":g.sha_json(v),"response_sha256":digest,"integrity":"PASS",
            "claims":checked,"claim_manifest_sha256":g.sha_json(manifest) if manifest is not None else None,
            "disposition":"BLOCKED" if blocked else "REVIEW_REQUIRED",
            "semantic_validation":"NOT_RUN","claim_extraction":"OPERATOR_DECLARED_NOT_VERIFIED",
            "source_evidence_reverification":source_status,"model_identity_verified":False,
            "execution_authorized":False,"promotion_authorized":False,"memory_adoption_authorized":False,**extra}
    return {**report,"report_sha256":g.sha_json(report)}

def review(root,kind,sid,manifest=None,*,memory_root=None,source_root=None):
    o.require(kind in ("advisory","codex"),"Unsupported response kind")
    with closing(sqlite3.connect(dashboard.checked_db(root).as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF");db.execute("BEGIN")
        o.require(db.execute("PRAGMA user_version").fetchone()[0]==1,"Unsupported registry")
        return review_db(db,kind,sid,manifest,memory_root=memory_root,source_root=source_root)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",type=Path,required=True)
    p.add_argument("kind",choices=("advisory","codex"));p.add_argument("id");p.add_argument("--claims",type=Path)
    p.add_argument("--memory",type=Path);p.add_argument("--source",type=Path)
    a=p.parse_args()
    try:
        r=review(a.registry,a.kind,a.id,g.read_request(a.claims) if a.claims is not None else None,
                 memory_root=a.memory,source_root=a.source)
        print(json.dumps(r,indent=2,ensure_ascii=True))
        return 1 if r["disposition"]=="BLOCKED" else 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):
        print("APEX_AI_VALIDATION_BLOCKED: invalid case, integrity or claim schema",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
