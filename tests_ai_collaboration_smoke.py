"""Actual existing bridge handoffs and collaboration CLI; all model outputs synthetic."""
import json,os,pathlib,subprocess,sys
from hub import ai_collaboration as coll, ai_delegation as deleg, ai_gateway as ai
from hub import codex_bridge as codex, development, knowledge, local_ai
from hub.gateway import sha_json

def fixture(root,checkout,sha):
    root.mkdir(exist_ok=True)
    mem=knowledge.Knowledge(root/"memory")
    with mem.store.connect() as db:
        e=mem._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
            "departments":["software"],"content":{"outcome":"PASS","revisions":{"hub":sha}}}})
    h=deleg.Delegation(root/"state");a=ai.Advisory(h.store.root);c=codex.Bridge(h.store.root)
    exe=root/"llama-completion";exe.write_text("#!/usr/bin/python3\nprint('Synthetic advisory; no model inference.')\n");exe.chmod(0o700)
    model=root/"fixture.gguf";model.write_bytes(b"GGUFsynthetic")
    binding=local_ai.bind(exe,model,"cpu")
    dev=development.Development(h.store.root);path="hub/features/collaboration_demo.py"
    p=dev.create("Synthetic collaboration",sha,[path]);dev.audit(p["id"],checkout);dev.plan(p["id"],"Additive demo only")
    ids={};cases={}
    for role in coll.ORDER:
        if role=="codex":
            req={"schema":1,"kind":"development","development_id":p["id"]};args={"checkout":checkout};proposal=args
        else:
            req={"schema":1,"kind":"advisory","department":"software","goal":"review_plan" if role=="chatgpt" else "review_evidence","evidence_ids":[e["id"]]}
            args={"source":mem.store.root};proposal={**args,**({"runtime":binding} if role=="local_ai" else {})}
        v=h.propose(req,[role],**proposal);h.approve(v["id"],v["plan_sha256"])
        v=h.handoff(v["id"],v["plan_sha256"],**args);assert v["state"]=="HANDED_OFF"
        ids[role]=v["id"];cases[role]=v["handoff"]["id"]
    return h.store.root,{"schema":1,"delegations":ids},cases,exe,model,e["id"],path

def responses(state,cases,exe,model,path):
    a=ai.Advisory(state);c=codex.Bridge(state)
    q=a.get(cases["chatgpt"]);a.approve(q["id"],q["plan_sha256"])
    packet=a.release(q["id"],q["plan_sha256"],"chatgpt")
    a.record_chatgpt(q["id"],q["plan_sha256"],{**packet["response_template"],"recommendation":"Synthetic plan review.","limitations":"No live model."})
    q=c.get(cases["codex"]);c.approve(q["id"],q["plan_sha256"]);packet=c.release(q["id"],q["plan_sha256"])
    r=c.intake(q["id"],q["plan_sha256"],{**packet["response_template"],"edits":[{"path":path,"expected_blob":None,"content":"def demo():\n return 1\n"}]})
    assert r["state"]=="IMPORTED"
    q=a.get(cases["local_ai"]);a.approve(q["id"],q["plan_sha256"])
    r=a.run_local(q["id"],q["plan_sha256"],exe,model);assert r["state"]=="RECORDED"

def main():
    root=pathlib.Path(os.environ["RUNNER_TEMP"]);checkout=pathlib.Path.cwd()
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    state,req,cases,exe,model,mid,path=fixture(root/"cross-agent-fixture",checkout,sha)
    out=root/"hub-smoke/ai-collaboration";out.mkdir()
    manifest=out/"request.json";manifest.write_text(json.dumps(req))
    claims=out/"claims.json";claims.write_text(json.dumps({"schema":1,"claims":[]}))
    def cli(*args):
        return subprocess.run([sys.executable,"-B","-m","hub.ai_collaboration","--registry",str(state),*args],
                              capture_output=True,text=True,timeout=20)
    def ok(*args):
        r=cli(*args);r.check_returncode();return json.loads(r.stdout)
    p=ok("propose",str(manifest));args=[p["id"],"--plan-sha256",p["plan_sha256"]]
    ok("approve",*args)
    assert cli("collect",*args,"--role","chatgpt","--claims",str(claims)).returncode==2
    responses(state,cases,exe,model,path)
    assert cli("collect",*args,"--role","codex","--claims",str(claims)).returncode==2
    for role in coll.ORDER:v=ok("collect",*args,"--role",role,"--claims",str(claims))
    assert v["state"]=="QA_REQUIRED"
    v=ok("finalize",*args,"--bundle-sha256",v["bundle_sha256"],"--decision","accept","--note","Synthetic QA only")
    assert v["state"]=="REVIEWED" and not v["execution_authorized"] and not v["qa"]["semantic_certification"]
    assert cli("propose",str(manifest)).returncode==2
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==sha
    (out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","bundle_sha256":v["bundle_sha256"],
        "roles":list(coll.ORDER),"reports":{k:x["report"]["report_sha256"] for k,x in v["contributions"].items()},
        "model_exchange":"NOT_RUN","candidate_execution":"NOT_RUN","semantic_validation":"NOT_RUN"},indent=2))
    print("REAL_CROSS_AGENT_COLLABORATION_PASS",sha,v["id"],"SYNTHETIC_CONTRIBUTIONS")
if __name__=="__main__":main()
