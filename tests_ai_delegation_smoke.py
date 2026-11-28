"""Actual CLI and both proposal handoffs; no external model or execution."""
import json,os,pathlib,subprocess,sys
from hub.ai_delegation import Delegation
from hub.ai_gateway import Advisory
from hub.codex_bridge import Bridge
from hub.development import Development
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
source=json.loads((root/"hub-smoke/knowledge/report.json").read_text())["evidence"][0]
h=Delegation(root/"ai-delegation-state")
out=root/"hub-smoke/ai-delegation";out.mkdir()
def cli(*args):
    return subprocess.run([sys.executable,"-B","-m","hub.ai_delegation","--registry",str(h.store.root),*args],capture_output=True,text=True,timeout=30)
def exchange(name,req,available,bindings):
    path=out/(name+".json");path.write_text(json.dumps(req))
    r=cli("propose",str(path),"--available",available,*bindings);r.check_returncode()
    p=json.loads(r.stdout);args=[p["id"],"--plan-sha256",p["plan_sha256"]]
    assert cli("handoff",*args,*bindings).returncode==2
    cli("approve",*args).check_returncode()
    r=cli("handoff",*args,*bindings);r.check_returncode();v=json.loads(r.stdout)
    assert v["state"]=="HANDED_OFF" and cli("handoff",*args,*bindings).returncode==2
    return v
a=exchange("advisory",{"schema":1,"kind":"advisory","department":"software","goal":"review_plan","evidence_ids":[source["id"]]},
           "chatgpt",["--source",str(root/"knowledge-state")])
q=Advisory(h.store.root).get(a["handoff"]["id"]);assert q["state"]=="PROPOSED" and q["releases"]==0
d=Development(h.store.root);p=d.create("Synthetic delegation",sha,["hub/features/delegation_smoke.py"])
d.audit(p["id"],pathlib.Path.cwd());d.plan(p["id"],"Additive feature proposal only")
c=exchange("development",{"schema":1,"kind":"development","development_id":p["id"]},
           "codex",["--checkout",str(pathlib.Path.cwd())])
q=Bridge(h.store.root).get(c["handoff"]["id"]);assert q["state"]=="PROPOSED" and q["releases"]==0
assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==sha
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","handoffs":[a["handoff"],c["handoff"]],
    "model_exchange":"NOT_RUN","execution":"NOT_RUN"},indent=2))
print("REAL_AI_DELEGATION_PASS",sha,a["id"],c["id"],"UNAPPROVED_PROPOSALS")
