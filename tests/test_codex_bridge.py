import tempfile
from pathlib import Path
import unittest
from hub import codex_bridge as c, code_builder as b, development as d, ci_receipt as ci, orchestrator as o
from test_orchestrator import repo

class CodexBridgeTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);self.src=self.root/"source";repo(self.src,"hub")
        (self.src/"AGENTS.md").write_text("rules")
        f=self.src/ci.WORKFLOW;f.parent.mkdir(parents=True);f.write_text("fixed")
        b.command(self.src,self.root,"add",".");b.command(self.src,self.root,"commit","-qm","base")
        self.sha=o.git(self.src,"rev-parse","HEAD")
        self.h=c.Bridge(self.root/"state");self.d=self.h.dev
        self.path="hub/features/codex_demo.py"
        self.sid=self.d.create("Add demo",self.sha,[self.path])["id"]
        self.d.audit(self.sid,self.src);self.d.plan(self.sid,"Additive feature only")
        self.p=self.h.prepare(self.sid,self.src)
        self.id=self.p["id"];self.digest=self.p["plan_sha256"]
    def release(self):
        self.h.approve(self.id,self.digest)
        packet=self.h.release(self.id,self.digest)
        return {**packet["response_template"],"edits":[{"path":self.path,"expected_blob":None,"content":"def demo():\n return 1\n"}]}
    def test_unapproved_builder_handoff(self):
        with self.assertRaises(ValueError):self.h.release(self.id,self.digest)
        raw=self.release()
        with self.assertRaises(ValueError):self.h.release(self.id,self.digest)
        v=self.h.intake(self.id,self.digest,raw)
        self.assertEqual(v["state"],"IMPORTED")
        q=self.h.builder.get(v["builder_id"])
        self.assertEqual(q["state"],"PROPOSED");self.assertEqual(q["attempts"],0)
        self.assertEqual(q["plan_sha256"],v["builder_plan_sha256"])
        self.assertFalse(v["execution_authorized"])
        with self.assertRaises(ValueError):self.h.builder.build(q["id"],q["plan_sha256"],self.src)
        with self.assertRaises(ValueError):self.h.intake(self.id,self.digest,raw)
        self.assertEqual(o.git(self.src,"rev-parse","HEAD"),self.sha)
    def test_wrong_binding_scope_blob_syntax(self):
        raw=self.release();e=raw["edits"][0]
        for change in ({"case_id":"0"*32},{"plan_sha256":"0"*64},{"development_sha256":"0"*64},{"command":"ls"},
                       {"edits":[{**e,"path":"hub/registry.py"}]},{"edits":[{**e,"expected_blob":"b"*40}]},
                       {"edits":[{**e,"content":"def broken("}]}):
            with self.subTest(change=change),self.assertRaises(ValueError):self.h.intake(self.id,self.digest,{**raw,**change})
        self.assertEqual(self.h.get(self.id)["state"],"RELEASED")
    def test_stale_development_denied(self):
        raw=self.release()
        self.d.change(self.sid,{"PLANNED"},"fixture",lambda r:r.update(plan="Different plan"))
        with self.assertRaises(ValueError):self.h.intake(self.id,self.digest,raw)
    def test_expired_cancelled(self):
        self.h.approve(self.id,self.digest)
        v=self.h.get(self.id);v["approval"]["expires"]="2000-01-01T00:00:00+00:00";self.h._save(v,"fixture")
        with self.assertRaises(ValueError):self.h.release(self.id,self.digest)
        self.assertEqual(self.h.cancel(self.id)["state"],"CANCELLED")
    def test_strict_json_and_recovery(self):
        path=self.root/"response.json"
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'x'*(c.MAX_RESPONSE_BYTES+1)):
            path.write_bytes(raw)
            with self.assertRaises(ValueError):c.read_response(path)
        self.release()
        v=self.h.get(self.id);v["state"]="IMPORTING";self.h._save(v,"fixture")
        self.assertEqual(self.h.recover(self.id)["state"],"BLOCKED")
        with self.assertRaises(ValueError):self.h.recover(self.id)
    def test_scope_rejected_at_prepare(self):
        sid=self.d.create("Outside builder",self.sha,["README.md"])["id"]
        self.d.audit(sid,self.src);self.d.plan(sid,"Not supported")
        with self.assertRaises(ValueError):self.h.prepare(sid,self.src)
