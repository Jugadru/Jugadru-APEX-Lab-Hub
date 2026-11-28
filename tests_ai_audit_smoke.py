"""Actual read-only audit of prior hosted synthetic AI integration chain."""
import json,os,pathlib,sqlite3,subprocess,sys
from contextlib import closing
from hub import ai_audit
root=pathlib.Path(os.environ["RUNNER_TEMP"]);state=root/"cross-agent-fixture/state"
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
out=root/"hub-smoke/ai-audit";out.mkdir()
with closing(sqlite3.connect((state/"registry.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
    sid=db.execute("SELECT id FROM ai_collaborations WHERE state='REVIEWED'").fetchone()[0]
    note=db.execute("SELECT id FROM ai_memory ORDER BY rowid DESC LIMIT 1").fetchone()[0]
before=(state/"registry.sqlite3").read_bytes()
def cli():
    return subprocess.run([sys.executable,"-B","-m","hub.ai_audit","--registry",str(state),sid,"--memory-id",note],
                          capture_output=True,text=True,timeout=20)
r=cli();r.check_returncode();v=json.loads(r.stdout)
assert v["status"]=="PASS" and v["memory_check"]=="PASS" and v["operational_readiness"]=="NOT_RUN"
assert v==ai_audit.audit(state,sid,note) and (state/"registry.sqlite3").read_bytes()==before
# Negative check in a separate temporary registry copy; original remains untouched.
import shutil
copy=root/"ai-audit-negative";shutil.copytree(state,copy)
with closing(sqlite3.connect(copy/"registry.sqlite3")) as db:
    db.execute("UPDATE ai_collaboration_events SET action='tamper' WHERE id=? AND seq=2",(sid,));db.commit()
try:ai_audit.audit(copy,sid,note)
except ValueError:rejected=True
else:rejected=False
assert rejected and (state/"registry.sqlite3").read_bytes()==before
(out/"report.json").write_text(json.dumps({"revision":sha,"audit":v,"tamper_rejected":True,"source_unchanged":True},indent=2))
print("REAL_EXTERNAL_AI_INTEGRATION_AUDIT_PASS",sha,v["audit_sha256"],"SYNTHETIC_CHAIN")
