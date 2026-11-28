"""Actual read-only CLI review of existing synthetic ChatGPT and Codex exchanges."""
import json,os,pathlib,subprocess,sys,sqlite3
from contextlib import closing
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
out=root/"hub-smoke/ai-validation";out.mkdir()
def first(path,table,state):
    with closing(sqlite3.connect((path/"registry.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
        return json.loads(db.execute("SELECT snapshot FROM "+table+" WHERE state=?",(state,)).fetchone()[0])
def cli(path,kind,sid,*args):
    return subprocess.run([sys.executable,"-B","-m","hub.ai_validation","--registry",str(path),kind,sid,*args],
                          capture_output=True,text=True,timeout=20)
chat=root/"chatgpt-bridge-state";codex=root/"codex-bridge-state"
a=first(chat,"advisory_cases","RECORDED");c=first(codex,"codex_cases","IMPORTED")
before=[(p/"registry.sqlite3").read_bytes() for p in (chat,codex)]
reports=[]
for path,kind,row in ((chat,"advisory",a),(codex,"codex",c)):
    r=cli(path,kind,row["id"]);r.check_returncode();report=json.loads(r.stdout)
    assert report["integrity"]=="PASS" and report["disposition"]=="REVIEW_REQUIRED" and not report["execution_authorized"]
    reports.append(report)
m=a["plan"]["context"]["evidence"][0]
claim={"schema":1,"claims":[{"id":"match","kind":"historical_outcome","memory_id":m["memory_id"],"value":m["outcome"]},
    {"id":"unsupported","kind":"new_test","statement":"New tests passed"}]}
f=out/"claims.json";f.write_text(json.dumps(claim))
r=cli(chat,"advisory",a["id"],"--claims",str(f));assert r.returncode==1
report=json.loads(r.stdout);assert report["disposition"]=="BLOCKED" and [x["status"] for x in report["claims"]]==["MATCH","UNSUPPORTED"]
assert before==[(p/"registry.sqlite3").read_bytes() for p in (chat,codex)]
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","reviews":reports,"negative":report,
    "semantic_validation":"NOT_RUN","model_exchange":"NOT_RUN"},indent=2))
print("REAL_AI_RESPONSE_VALIDATION_PASS",sha,"SYNTHETIC_RESPONSES")
