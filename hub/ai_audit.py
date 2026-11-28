"""Read-only audit of one exact AI collaboration and optional declared memory."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from . import ai_provider, ai_validation as v, resource_control as r, knowledge as k
from . import dashboard, gateway as g, orchestrator as o, local_ai
from .registry import ident

ORDER=("chatgpt","codex","local_ai")
TABLES={"collaboration":("ai_collaborations","ai_collaboration_events"),
        "delegation":("ai_delegations","ai_delegation_events"),
        "advisory":("advisory_cases","advisory_events"),
        "codex":("codex_cases","codex_events"),
        "builder":("code_candidates","code_candidate_events")}
LIMITATIONS={"real_chatgpt_exchange":"NOT_RUN","real_codex_exchange":"NOT_RUN",
    "real_local_model_inference":"NOT_RUN","physical_gpu_benchmark":"NOT_RUN",
    "independent_semantic_validation":"NOT_RUN","external_billing_verification":"NOT_RUN",
    "hardware_or_network_isolation":"NOT_RUN","independent_reviewer_identity":"NOT_RUN"}

def check(ok,msg):
    o.require(ok,msg)

def chain(db,kind,sid,actions,states):
    table,events=TABLES[kind]
    x=db.execute("SELECT state,snapshot FROM "+table+" WHERE id=?",(ident(sid),)).fetchone()
    check(x is not None,"Missing source case")
    q=dashboard.unpack(x["snapshot"])
    check(q["id"]==sid and q["state"]==x["state"] and q["plan_sha256"]==g.sha_json(q["plan"]),"Case mismatch")
    rows=db.execute("SELECT seq,action,snapshot FROM "+events+" WHERE id=? ORDER BY seq LIMIT 32",(sid,)).fetchall()
    check([x["seq"] for x in rows]==list(range(1,len(actions)+1)) and
          [x["action"] for x in rows]==list(actions),"Unexpected event sequence")
    history=[dashboard.unpack(x["snapshot"]) for x in rows]
    check([x["state"] for x in history]==list(states) and history[-1]==q,"Event state or terminal snapshot mismatch")
    check(all(x["id"]==sid and x["plan"]==q["plan"] and x["plan_sha256"]==q["plan_sha256"] for x in history),
          "Event plan changed")
    return q,history

def approval(q):
    check(q["approval"]["sha256"]==q["plan_sha256"],"Approval mismatch")

def admission(q,claim):
    a=q["resource_admission"];binding=q["plan"]["local_runtime"];local_ai.check_binding(binding)
    check(claim["resource_admission"]==a and claim["releases"]==1 and
          a["receipt_sha256"]==g.sha_json({k:x for k,x in a.items() if k!="receipt_sha256"}),
          "Resource admission receipt changed")
    check(a==r.admit(binding,a["snapshot"],a["usage_before_claim"]) and a["status"]=="PASS",
          "Admission no longer matches reviewed policy")
    metrics=q["local_run"]
    check(metrics["hub_paid_model_calls"]==0 and metrics["gpu_usage_verified"] is False and
          metrics["network_sandbox"] is False,"Unexpected local run authority")
    return a["receipt_sha256"]

def memory(db,sid,source,base,bundle,evidence,reports,plan,collaboration_id):
    row=db.execute("SELECT snapshot,annotation_sha256,supersedes FROM ai_memory WHERE id=?",(ident(sid),)).fetchone()
    check(row is not None,"Unknown declared memory")
    m=dashboard.unpack(row["snapshot"]);a=m["annotation"];p=m["provenance"]
    check(m["id"]==sid and m["state"]=="DECLARED" and m["digest"]==g.sha_json({k:x for k,x in m.items() if k!="digest"})
          and g.sha_json(a)==row["annotation_sha256"] and a["supersedes"]==row["supersedes"],"Memory digest mismatch")
    check(a["collaboration_id"]==collaboration_id and a["source_sha256"]==source and
          p=={"collaboration_id":collaboration_id,"source_sha256":source,"plan_sha256":plan,
              "bundle_sha256":bundle,"base":base,"evidence_sha256":evidence,"qa_state":"REVIEWED",
              "reports":reports,"semantic_validation":"NOT_RUN","source_evidence_reverification":"NOT_RUN",
              "candidate_execution":"NOT_RUN_AT_REVIEW"},"Memory provenance mismatch")
    check(all(m[x] is False for x in ("execution_authorized","promotion_authorized","automatic_transfer_authorized")),
          "Unexpected memory authority")
    return {"id":sid,"digest":m["digest"],"state":"DECLARED",
            "superseded":db.execute("SELECT 1 FROM ai_memory WHERE supersedes=?",(sid,)).fetchone() is not None}

def audit(root,sid,note=None):
    catalog=ai_provider.catalog();policy=r.policy()
    check({p["id"] for p in catalog["providers"] if p["enabled"]}=={"mcp_stdio","manual_ai","chatgpt","local_ai"}
          and catalog["external_agents_connected"] is False and catalog["automatic_fallback"] is False
          and catalog["development_bridge"]["execution_authorized"] is False
          and policy["hub_paid_api_budget"]==0 and policy["paid_and_remote_provider_routes_disabled"] is True,
          "Provider policy mismatch")
    with closing(sqlite3.connect(dashboard.checked_db(root).as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row;db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF");db.execute("BEGIN")
        check(db.execute("PRAGMA user_version").fetchone()[0]==1,"Unsupported registry")
        q,h=chain(db,"collaboration",sid,("propose","approve","collect_chatgpt","collect_codex","collect_local_ai","qa"),
                  ("PROPOSED","COLLECTING","COLLECTING","COLLECTING","QA_REQUIRED","REVIEWED"))
        approval(q);p=q["plan"];items=q["contributions"];bundle=g.sha_json(items);source=g.sha_json(q)
        check(set(items)==set(ORDER) and set(p["links"])==set(ORDER) and p["order"]==list(ORDER)
              and q["bundle_sha256"]==q["qa"]["bundle_sha256"]==bundle and q["qa"]["decision"]=="accept"
              and q["qa"]["semantic_certification"] is False and q["qa"]["execution_authorized"] is False
              and all(q[x] is False for x in ("execution_authorized","promotion_authorized"))
              and all(p[x] is False for x in ("execution_authorized","promotion_authorized","external_transfer_authorized","memory_adoption_authorized")),
              "QA bundle or authority mismatch")
        for i,event in enumerate(h[2:5],1):
            check(event["contributions"]=={role:items[role] for role in ORDER[:i]},"Contribution history mismatch")
        reports={};roles={};contexts={};base=p["base"]
        check(o.SHA.fullmatch(base),"Invalid base revision")
        for role in ORDER:
            link=p["links"][role]
            d,dh=chain(db,"delegation",link["delegation_id"],("propose","approve","claim","handoff"),
                       ("PROPOSED","APPROVED","HANDING_OFF","HANDED_OFF"))
            approval(d);dp=d["plan"];hand=d["handoff"]
            check(g.sha_json(d)==link["delegation_sha256"] and d["attempts"]==1 and dh[2]["attempts"]==1
                  and dp["route"]["provider"]==role and p["request"]["delegations"][role]==d["id"]
                  and hand["id"]==link["case_id"] and hand["plan_sha256"]==link["plan_sha256"]
                  and hand["state_at_handoff"]=="PROPOSED" and hand["separate_approval_required"] is True
                  and hand["execution_authorized"] is False and dp["automatic_fallback"] is False
                  and all(dp[x] is False for x in ("execution_authorized","external_transfer_authorized","merge_authorized")),
                  "Delegation binding mismatch")
            check(db.execute("SELECT collaboration_id FROM ai_collaboration_members WHERE delegation_id=?",(d["id"],)).fetchone()[0]==sid,
                  "Delegation membership mismatch")
            if role=="codex":
                check(link["kind"]=="codex" and hand["module"]=="codex_bridge","Wrong code route")
                b,bh=chain(db,"codex",link["case_id"],("prepare","approve","release","import_claim","import"),
                           ("PROPOSED","APPROVED","RELEASED","IMPORTING","IMPORTED"))
                check(b["plan"]==dp["downstream"]["plan"] and b["plan"]["base"]==base and b["plan"]["target"]=="hub","Code scope mismatch")
                builder,_=chain(db,"builder",b["builder_id"],("propose",),("PROPOSED",))
                check(builder["plan_sha256"]==b["builder_plan_sha256"],"Builder binding mismatch")
            else:
                check(link["kind"]=="advisory" and hand["module"]=="ai_gateway","Wrong advisory route")
                actions=("propose","approve","release","record_chatgpt") if role=="chatgpt" else ("propose","approve","local_claim","local_finish")
                states=("PROPOSED","APPROVED","RELEASED" if role=="chatgpt" else "LOCAL_RUNNING","RECORDED")
                b,bh=chain(db,"advisory",link["case_id"],actions,states)
                ctx=b["plan"]["context"];contexts[role]={x["memory_id"]:x for x in ctx["evidence"]}
                check(ctx==dp["downstream"]["context"] and ctx["provider"]==role and
                      b["plan"].get("local_runtime")==dp["downstream"]["runtime"] and
                      all("architect" not in x["revisions"] for x in ctx["evidence"]),"Advisory scope mismatch")
                if role=="local_ai":receipt=admission(b,bh[2])
            approval(b)
            check(b["plan_sha256"]==link["plan_sha256"] and b["releases"]==1,"Response binding mismatch")
            report=v.review_db(db,link["kind"],link["case_id"],items[role]["manifest"])
            check(report==items[role]["report"] and report["provider"]==role and report["integrity"]=="PASS"
                  and report["disposition"]=="REVIEW_REQUIRED" and report["semantic_validation"]=="NOT_RUN"
                  and all(report[x] is False for x in ("execution_authorized","promotion_authorized","memory_adoption_authorized")),
                  "Response validation mismatch")
            reports[role]={"report_sha256":report["report_sha256"],"response_sha256":report["response_sha256"]}
            roles[role]={"delegation_sha256":g.sha_json(d),"case_sha256":g.sha_json(b),**reports[role]}
        check(contexts["chatgpt"]==contexts["local_ai"] and g.sha_json(contexts["chatgpt"])==p["evidence_sha256"],
              "Common evidence mismatch")
        revisions=[x["revisions"]["hub"] for x in contexts["chatgpt"].values() if "hub" in x["revisions"]]
        check(bool(revisions) and all(x==base for x in revisions),"Common revision mismatch")
        m=memory(db,note,source,base,bundle,p["evidence_sha256"],reports,q["plan_sha256"],sid) if note else None
    report={"schema":1,"status":"PASS","scope":"selected reviewed local collaboration contract and event integrity only",
            "collaboration_id":sid,"source_sha256":source,"base":base,"bundle_sha256":bundle,"roles":roles,
            "local_resource_receipt_sha256":receipt,"memory":m,"memory_check":"PASS" if m else "NOT_RUN",
            "hub_paid_api_policy_budget":0,"operational_readiness":"NOT_RUN","limitations":LIMITATIONS.copy(),
            "execution_authorized":False,"promotion_authorized":False,"automatic_transfer_authorized":False}
    return {**report,"audit_sha256":g.sha_json(report)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",type=Path,required=True)
    p.add_argument("id");p.add_argument("--memory-id");a=p.parse_args()
    try:
        print(json.dumps(audit(a.registry,a.id,a.memory_id),indent=2,ensure_ascii=True));return 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,IndexError,sqlite3.Error):
        print("APEX_EXTERNAL_AI_AUDIT_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
