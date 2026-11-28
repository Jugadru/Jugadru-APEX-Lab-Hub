import tempfile
from pathlib import Path
import unittest
from hub import ai_memory as m, ai_collaboration as c, ai_gateway as a, codex_bridge as codex
from hub import code_builder as b, ci_receipt as ci, orchestrator as o, gateway as g, knowledge as k
from tests_ai_collaboration_smoke import fixture,responses
from test_orchestrator import repo

class AIMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.src=self.root/"source";repo(self.src,"hub")
        (self.src/"AGENTS.md").write_text("rules");f=self.src/ci.WORKFLOW;f.parent.mkdir(parents=True);f.write_text("fixed")
        b.command(self.src,self.root,"add",".");b.command(self.src,self.root,"commit","-qm","base")
        self.sha=o.git(self.src,"rev-parse","HEAD")
        self.state,req,self.cases,exe,model,mid,path=fixture(self.root/"fixture",self.src,self.sha)
        self.c=c.Collaboration(self.state);p=self.c.propose(req);self.sid=p["id"];self.h=m.Memory(self.state)
        self.c.approve(self.sid,p["plan_sha256"]);responses(self.state,self.cases,exe,model,path)
        for role in c.ORDER:self.v=self.c.collect(self.sid,p["plan_sha256"],role,{"schema":1,"claims":[]})
    def finish(self,decision="accept"):
        v=self.v
        self.c.finalize(self.sid,v["plan_sha256"],v["bundle_sha256"],decision,"Fixture QA")
        source=self.h.source(self.sid)
        return {"schema":1,"collaboration_id":self.sid,"source_sha256":source["source_sha256"],"kind":"lesson",
                "department":"software","title":"Review candidate","body":"Review scope before execution.","tags":["scope"],"supersedes":None}
    def test_declared_immutable_and_idempotent(self):
        req=self.finish();v=self.h.remember(req)
        self.assertEqual(v["state"],"DECLARED");self.assertFalse(v["execution_authorized"])
        self.assertEqual(self.h.remember(req),v)
        self.assertEqual(self.h.audit(v["id"])["status"],"PASS")
        self.assertEqual(k.Knowledge(self.state).search(),[])
        self.assertEqual(self.h.search("review",department="software",kind="lesson",tag="scope",base=self.sha),[v])
    def test_pending_and_wrong_digest(self):
        with self.assertRaises(ValueError):self.h.source(self.sid)
        req=self.finish()
        with self.assertRaises(ValueError):self.h.remember({**req,"source_sha256":"0"*64})
        with self.assertRaises(ValueError):self.h.remember({**req,"command":"ls"})
        with self.assertRaises(ValueError):self.h.remember({**req,"body":"\x00"})
    def test_rejected_only_lessons_and_failures(self):
        req=self.finish("reject")
        with self.assertRaises(ValueError):self.h.remember({**req,"kind":"solution"})
        r=self.h.remember({**req,"kind":"failure"})
        self.assertEqual(r["provenance"]["qa_state"],"REJECTED")
        self.assertEqual(r["state"],"DECLARED")
    def test_supersession_and_search(self):
        req=self.finish();v=self.h.remember(req)
        q=self.h.remember({**req,"body":"Updated review note.","supersedes":v["id"]})
        self.assertEqual(self.h.search(),[q]);self.assertEqual(self.h.get(v["id"]),v)
        self.assertEqual(len(self.h.search(include_superseded=True)),2)
        with self.assertRaises(ValueError):self.h.context([v["id"]])
        with self.assertRaises(ValueError):self.h.remember({**req,"body":"Different update","supersedes":v["id"]})
    def test_context_explicit_and_no_authority(self):
        v=self.h.remember(self.finish());r=self.h.context([v["id"]])
        self.assertEqual(r["notes"][0]["state"],"DECLARED")
        self.assertFalse(r["automatic_transfer_authorized"]);self.assertFalse(r["promotion_authorized"])
        self.assertEqual(r["context_sha256"],g.sha_json({k:x for k,x in r.items() if k!="context_sha256"}))
        with self.assertRaises(ValueError):self.h.context([v["id"],v["id"]])
    def test_changed_source_preserves_history(self):
        req=self.finish();v=self.h.remember(req)
        c=codex.Bridge(self.state);q=c.get(self.cases["codex"]);c.builder.approve(q["builder_id"],q["builder_plan_sha256"])
        self.assertEqual(self.h.audit(v["id"])["status"],"FAIL")
        self.assertEqual(self.h.get(v["id"]),v)
        with self.assertRaises(ValueError):self.h.context([v["id"]])
        with self.assertRaises(ValueError):self.h.remember(req)
    def test_tamper_detection(self):
        v=self.h.remember(self.finish())
        with self.h.store.connect() as db:
            db.execute("UPDATE ai_memory SET snapshot=? WHERE id=?",(__import__("json").dumps({**v,"state":"VERIFIED"}),v["id"]))
        with self.assertRaises(ValueError):self.h.get(v["id"])
