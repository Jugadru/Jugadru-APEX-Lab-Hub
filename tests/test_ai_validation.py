import tempfile
import unittest
from pathlib import Path
from hub import ai_validation as v, ai_gateway as a, knowledge as k, gateway as g
from hub import codex_bridge as c, development as d, code_builder as b, ci_receipt as ci, orchestrator as o
from test_orchestrator import repo

class ResponseValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.h=a.Advisory(self.root/"state")
        self.k=k.Knowledge(self.root/"memory")
        with self.k.store.connect() as db:
            self.e=self.k._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
                "departments":["software"],"content":{"outcome":"PASS","revisions":{"hub":"b"*40}}}})
    def recorded(self,provider="chatgpt"):
        p=self.h.propose({"schema":1,"department":"software","provider":provider,
            "goal":"review_evidence","evidence_ids":[self.e["id"]]},self.k.store.root)
        self.h.approve(p["id"],p["plan_sha256"])
        packet=self.h.release(p["id"],p["plan_sha256"],provider)
        if provider=="chatgpt":
            return self.h.record_chatgpt(p["id"],p["plan_sha256"],{**packet["response_template"],
                "recommendation":"Review evidence.","limitations":"Historical metadata only."})
        return self.h.record(p["id"],p["plan_sha256"],"Review evidence.")
    def test_readonly_and_no_semantic_pass(self):
        r=self.recorded();before=self.h.store.db.read_bytes()
        out=v.review(self.h.store.root,"advisory",r["id"])
        self.assertEqual(out["integrity"],"PASS");self.assertEqual(out["disposition"],"REVIEW_REQUIRED")
        self.assertEqual(out["semantic_validation"],"NOT_RUN");self.assertFalse(out["execution_authorized"])
        self.assertEqual(out["report_sha256"],g.sha_json({k:x for k,x in out.items() if k!="report_sha256"}))
        self.assertEqual(before,self.h.store.db.read_bytes())
    def test_claim_match_contradiction_and_unsupported(self):
        r=self.recorded();mid=self.e["id"]
        claims={"schema":1,"claims":[
            {"id":"a","kind":"historical_outcome","memory_id":mid,"value":"PASS"},
            {"id":"b","kind":"historical_outcome","memory_id":mid,"value":"FAIL"},
            {"id":"c","kind":"historical_revision","memory_id":mid,"target":"hub","value":"b"*40},
            {"id":"d","kind":"historical_outcome","memory_id":"0"*32,"value":"PASS"},
            {"id":"e","kind":"new_test","statement":"All new tests passed"},
            {"id":"f","kind":"interpretation","statement":"Potential performance improvement"}]}
        out=v.review(self.h.store.root,"advisory",r["id"],claims)
        self.assertEqual([x["status"] for x in out["claims"]],["MATCH","CONTRADICTED","MATCH","UNSUPPORTED","UNSUPPORTED","REVIEW_REQUIRED"])
        self.assertEqual(out["disposition"],"BLOCKED")
    def test_tamper_and_unknown_case(self):
        r=self.recorded()
        with self.h.store.connect() as db:
            row=self.h._get(db,r["id"]);row["advisory"]["text"]="changed";self.h._save(db,row,"fixture")
        with self.assertRaises(ValueError):v.review(self.h.store.root,"advisory",r["id"])
        with self.assertRaises(ValueError):v.review(self.h.store.root,"advisory","0"*32)
    def test_manual_and_bad_claims(self):
        r=self.recorded("manual_ai")
        self.assertEqual(v.review(self.h.store.root,"advisory",r["id"])["integrity"],"PASS")
        for m in ({"schema":True,"claims":[]},{"schema":1,"claims":[{"id":"a","kind":"execute"}]},
                  {"schema":1,"claims":[{"id":"a","kind":"new_test","statement":"x"}]*17}):
            with self.assertRaises(ValueError):v.review(self.h.store.root,"advisory",r["id"],m)
    def test_codex_review_and_tampering(self):
        src=self.root/"source";repo(src,"hub")
        (src/"AGENTS.md").write_text("rules")
        f=src/ci.WORKFLOW;f.parent.mkdir(parents=True);f.write_text("fixed")
        b.command(src,self.root,"add",".");b.command(src,self.root,"commit","-qm","base")
        sha=o.git(src,"rev-parse","HEAD");h=c.Bridge(self.h.store.root);path="hub/features/validation_demo.py"
        p=h.dev.create("Add demo",sha,[path]);h.dev.audit(p["id"],src);h.dev.plan(p["id"],"Additive only")
        q=h.prepare(p["id"],src);h.approve(q["id"],q["plan_sha256"])
        packet=h.release(q["id"],q["plan_sha256"])
        raw={**packet["response_template"],"edits":[{"path":path,"expected_blob":None,"content":"def demo():\n return 1\n"}]}
        r=h.intake(q["id"],q["plan_sha256"],raw)
        out=v.review(h.store.root,"codex",r["id"])
        self.assertEqual(out["integrity"],"PASS");self.assertEqual(out["builder_state"],"PROPOSED")
        self.assertEqual(out["edit_count"],1);self.assertFalse(out["promotion_authorized"])
        row=h.get(r["id"]);row["response_sha256"]="0"*64;h._save(row,"fixture")
        with self.assertRaises(ValueError):v.review(h.store.root,"codex",r["id"])
    def test_uncited_reference_is_unsupported(self):
        evidence={"a"*32:{"outcome":"PASS","revisions":{"hub":"b"*40}}}
        out=v.claims({"schema":1,"claims":[{"id":"one","kind":"historical_outcome","memory_id":"a"*32,"value":"PASS"}]},evidence,[])
        self.assertEqual(out[0]["status"],"UNSUPPORTED")
