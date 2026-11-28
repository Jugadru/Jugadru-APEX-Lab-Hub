"""Actual CLI memory lifecycle on prior hosted synthetic collaboration."""
import json,os,pathlib,sqlite3,subprocess,sys
from contextlib import closing
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
state=root/"cross-agent-fixture/state";out=root/"hub-smoke/ai-memory";out.mkdir()
with closing(sqlite3.connect((state/"registry.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
    sid=db.execute("SELECT id FROM ai_collaborations WHERE state='REVIEWED'").fetchone()[0]
def cli(*args):
    return subprocess.run([sys.executable,"-B","-m","hub.ai_memory","--registry",str(state),*args],
                          capture_output=True,text=True,timeout=20)
def ok(*args):
    r=cli(*args);r.check_returncode();return json.loads(r.stdout)
p=ok("source",sid)
req={"schema":1,"collaboration_id":sid,"source_sha256":p["source_sha256"],"kind":"lesson",
     "department":"software","title":"Synthetic lesson","body":"Review exact scoped edits.","tags":["scope"],"supersedes":None}
f=out/"request.json";f.write_text(json.dumps({**req,"source_sha256":"0"*64}))
assert cli("remember",str(f)).returncode==2
f.write_text(json.dumps(req));v=ok("remember",str(f));assert ok("remember",str(f))==v
assert ok("audit",v["id"])["status"]=="PASS"
f.write_text(json.dumps({**req,"body":"Updated synthetic lesson.","supersedes":v["id"]}))
q=ok("remember",str(f));assert ok("search","--tag","scope")==[q]
assert cli("context","--id",v["id"]).returncode==2
ctx=ok("context","--id",q["id"])
assert ctx["notes"][0]["state"]=="DECLARED" and not ctx["automatic_transfer_authorized"]
assert ok("show",v["id"])==v
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","source_sha256":p["source_sha256"],
    "memory_digests":[v["digest"],q["digest"]],"context_sha256":ctx["context_sha256"],
    "semantic_validation":"NOT_RUN","automatic_learning":"NOT_RUN","model_exchange":"NOT_RUN"},indent=2))
print("REAL_AI_ENGINEERING_MEMORY_PASS",sha,q["id"],"DECLARED_NOT_EVIDENCE")
