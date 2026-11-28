import tempfile
from pathlib import Path
import unittest
from hub import ai_collaboration as coll, ai_gateway as ai, codex_bridge as codex, code_builder as b
from hub import ci_receipt as ci, orchestrator as o, gateway as g
from tests_ai_collaboration_smoke import fixture,responses
from test_orchestrator import repo

EMPTY={"schema":1,"claims":[]}
class CrossAgentTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
        self.src=self.root/"source";repo(self.src,"hub")
        (self.src/"AGENTS.md").write_text("rules");f=self.src/ci.WORKFLOW;f.parent.mkdir(parents=True);f.write_text("fixed")
        b.command(self.src,self.root,"add",".");b.command(self.src,self.root,"commit","-qm","base")
        self.sha=o.git(self.src,"rev-parse","HEAD")
        self.state,self.req,self.cases,self.exe,self.model,self.mid,self.path=fixture(self.root/"fixture",self.src,self.sha)
        self.h=coll.Collaboration(self.state)
    def start(self):
        p=self.h.propose(self.req);return self.h.approve(p["id"],p["plan_sha256"])
    def complete(self):
        p=self.start();responses(self.state,self.cases,self.exe,self.model,self.path)
        for role in coll.ORDER:v=self.h.collect(p["id"],p["plan_sha256"],role,EMPTY)
        return v
    def test_complete_no_authority(self):
        v=self.complete();self.assertEqual(v["state"],"QA_REQUIRED")
        r=self.h.finalize(v["id"],v["plan_sha256"],v["bundle_sha256"],"accept","Synthetic QA")
        self.assertEqual(r["state"],"REVIEWED");self.assertFalse(r["execution_authorized"])
        self.assertFalse(r["qa"]["semantic_certification"])
        with self.assertRaises(ValueError):self.h.finalize(v["id"],v["plan_sha256"],v["bundle_sha256"],"accept","again")
    def test_exact_approval_order_and_pending(self):
        p=self.h.propose(self.req);sid=p["id"];sha=p["plan_sha256"]
        with self.assertRaises(ValueError):self.h.approve(sid,"0"*64)
        with self.assertRaises(ValueError):self.h.collect(sid,sha,"chatgpt",EMPTY)
        self.h.approve(sid,sha)
        for role in ("chatgpt","codex"):
            with self.assertRaises(ValueError):self.h.collect(sid,sha,role,EMPTY)
        self.assertEqual(self.h.get(sid)["contributions"],{})
    def test_blocked_claim_terminal(self):
        p=self.start();responses(self.state,self.cases,self.exe,self.model,self.path)
        r=self.h.collect(p["id"],p["plan_sha256"],"chatgpt",{"schema":1,"claims":[{"id":"fake","kind":"new_test","statement":"New tests passed"}]})
        self.assertEqual(r["state"],"BLOCKED")
        with self.assertRaises(ValueError):self.h.collect(p["id"],p["plan_sha256"],"codex",EMPTY)
    def test_duplicate_and_wrong_role(self):
        p=self.h.propose(self.req)
        with self.assertRaises(ValueError):self.h.propose(self.req)
        ids=dict(self.req["delegations"]);ids["chatgpt"],ids["codex"]=ids["codex"],ids["chatgpt"]
        with self.assertRaises(ValueError):self.h.propose({"schema":1,"delegations":ids})
        self.assertEqual(self.h.cancel(p["id"])["state"],"CANCELLED")
    def test_bundle_and_tampered_response(self):
        v=self.complete()
        with self.assertRaises(ValueError):self.h.finalize(v["id"],v["plan_sha256"],"0"*64,"accept","wrong")
        a=ai.Advisory(self.state)
        with a.store.connect() as db:
            q=a._get(db,self.cases["chatgpt"]);q["advisory"]["text"]="changed";a._save(db,q,"fixture")
        with self.assertRaises(ValueError):self.h.finalize(v["id"],v["plan_sha256"],v["bundle_sha256"],"accept","stale")
    def test_builder_must_remain_unapproved(self):
        p=self.start();responses(self.state,self.cases,self.exe,self.model,self.path)
        self.h.collect(p["id"],p["plan_sha256"],"chatgpt",EMPTY)
        c=codex.Bridge(self.state);q=c.get(self.cases["codex"])
        c.builder.approve(q["builder_id"],q["builder_plan_sha256"])
        with self.assertRaises(ValueError):self.h.collect(p["id"],p["plan_sha256"],"codex",EMPTY)
    def test_qa_rejection(self):
        v=self.complete();r=self.h.finalize(v["id"],v["plan_sha256"],v["bundle_sha256"],"reject","Manual concern")
        self.assertEqual(r["state"],"REJECTED");self.assertFalse(r["promotion_authorized"])
