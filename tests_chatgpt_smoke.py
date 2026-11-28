"""Real CLI/registry round trip with synthetic response; no model or network."""
import json,os,pathlib,subprocess,sys
from hub.ai_gateway import Advisory
from hub.gateway import sha_json
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
source=json.loads((root/"hub-smoke/knowledge/report.json").read_text())["evidence"][0]
h=Advisory(root/"chatgpt-bridge-state")
p=h.propose({"schema":1,"department":"software","provider":"chatgpt","goal":"review_evidence",
             "evidence_ids":[source["id"]]},root/"knowledge-state")
h.approve(p["id"],p["plan_sha256"])
def run(mode,*args):
    return subprocess.run([sys.executable,"-B","-m","hub.ai_gateway","--registry",str(h.store.root),
        mode,p["id"],"--plan-sha256",p["plan_sha256"],*args],capture_output=True,text=True,timeout=20)
export=run("chatgpt-export");export.check_returncode()
packet=json.loads(export.stdout)
assert packet["context"]==p["plan"]["context"] and not packet["execution_authorized"]
assert run("chatgpt-export").returncode==2
out=root/"hub-smoke/chatgpt-bridge";out.mkdir()
response=out/"synthetic-response.json"
raw={**packet["response_template"],"recommendation":"Inspect the recorded revision.",
     "limitations":"Synthetic response; no live model."}
response.write_text(json.dumps({**raw,"context_sha256":"0"*64}))
assert run("chatgpt-import",str(response)).returncode==2
response.write_text(json.dumps(raw))
imp=run("chatgpt-import",str(response));imp.check_returncode()
row=json.loads(imp.stdout)
assert row["state"]=="RECORDED" and row["advisory"]["response_sha256"]==sha_json(raw)
assert not row["advisory"]["execution_authorized"] and run("chatgpt-import",str(response)).returncode==2
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","response_origin":"synthetic",
    "model_exchange":"NOT_RUN","packet_sha256":sha_json(packet),"response_sha256":sha_json(raw),
    "replay_rejected":True,"wrong_context_rejected":True},indent=2))
print("REAL_CHATGPT_BRIDGE_CLI_PASS",sha,p["id"],"SYNTHETIC_RESPONSE")
