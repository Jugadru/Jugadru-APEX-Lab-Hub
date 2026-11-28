import tempfile
import unittest
from pathlib import Path
import json
from hub import ai_audit as audit, ai_collaboration as c, ai_memory as m, ai_gateway as a
from hub import code_builder as b, ci_receipt as ci, orchestrator as o, gateway as g, codex_bridge as codex
from tests_ai_collaboration_smoke import fixture,responses
from test_orchestrator import repo

class IntegrationAuditTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
        self.src=self.root/"source";repo(self.src,"hub")
        (self.src/"AGENTS.md").write_text("rules");f=self.src/ci.WORKFLOW;f.parent.mkdir(parents=True);f.write_text("fixed")
        b.command(self.src,self.root,"add",".");b.command(self.src,self.root,"commit","-qm","base")
        self.sha=o.git(self.src,"rev-parse","HEAD")
        self.state,req,self.cases,exe,model,mid,path=fixture(self.root/"fixture",self.src,self.sha)
        self.h=c.Collaboration(self.state);p=self.h.propose(req);self.sid=p["id"];self.h.approve(self.sid,p["plan_sha256"])
        responses(self.state,self.cases,exe,model,path)
        for role in c.ORDER:v=self.h.collect(self.sid,p["plan_sha256"],role,{"schema":1,"claims":[]})
        self.v=self.h.finalize(self.sid,v["plan_sha256"],v["bundle_sha256"],"accept","Synthetic QA")
        self.mem=m.Memory(self.state);p=self.mem.source(self.sid)
        self.note=self.mem.remember({"schema":1,"collaboration_id":self.sid,"source_sha256":p["source_sha256"],
            "kind":"lesson","department":"software","title":"Review","body":"Synthetic note","tags":["scope"],"supersedes":None})
    def test_end_to_end_read_only(self):
        before=self.h.store.db.read_bytes()
        r=audit.audit(self.state,self.sid,self.note["id"])
        self.assertEqual(r["status"],"PASS");self.assertEqual(r["operational_readiness"],"NOT_RUN")
        self.assertEqual(r["memory"]["state"],"DECLARED");self.assertFalse(r["execution_authorized"])
        self.assertEqual(r["audit_sha256"],g.sha_json({k:x for k,x in r.items() if k!="audit_sha256"}))
        self.assertEqual(r,audit.audit(self.state,self.sid,self.note["id"]))
        self.assertEqual(before,self.h.store.db.read_bytes())
    def test_optional_memory(self):
        self.assertEqual(audit.audit(self.state,self.sid)["memory_check"],"NOT_RUN")
        with self.assertRaises(ValueError):audit.audit(self.state,self.sid,"0"*32)
    def test_event_tamper(self):
        with self.h.store.connect() as db:
            db.execute("UPDATE advisory_events SET action='changed' WHERE id=? AND seq=2",(self.cases["chatgpt"],))
        with self.assertRaises(ValueError):audit.audit(self.state,self.sid)
    def test_resource_tamper(self):
        h=a.Advisory(self.state);sid=self.cases["local_ai"];q=h.get(sid)
        q["resource_admission"]["receipt_sha256"]="0"*64
        with h.store.connect() as db:
            db.execute("UPDATE advisory_cases SET snapshot=? WHERE id=?",(json.dumps(q),sid))
            db.execute("UPDATE advisory_events SET snapshot=? WHERE id=? AND seq=4",(json.dumps(q),sid))
        with self.assertRaises(ValueError):audit.audit(self.state,self.sid)
    def test_builder_advanced(self):
        h=codex.Bridge(self.state);q=h.get(self.cases["codex"])
        h.builder.approve(q["builder_id"],q["builder_plan_sha256"])
        with self.assertRaises(ValueError):audit.audit(self.state,self.sid)
    def test_memory_tamper(self):
        with self.h.store.connect() as db:
            db.execute("UPDATE ai_memory SET snapshot=? WHERE id=?",(json.dumps({**self.note,"state":"VERIFIED"}),self.note["id"]))
        with self.assertRaises(ValueError):audit.audit(self.state,self.sid,self.note["id"])
