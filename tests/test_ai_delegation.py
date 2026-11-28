import tempfile
import unittest
from pathlib import Path
from hub import ai_delegation as t, ai_gateway as a, codex_bridge as c, local_ai as l
from hub import knowledge as k, development as d, code_builder as b, ci_receipt as ci, orchestrator as o
from test_orchestrator import repo

class DelegationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.h=t.Delegation(self.root/"state")
        self.k=k.Knowledge(self.root/"memory")
        with self.k.store.connect() as db:
            self.e=self.k._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
                "departments":["software","quality"],"content":{"outcome":"PASS","revisions":{"hub":"b"*40}}}})
        self.req={"schema":1,"kind":"advisory","department":"software","goal":"review_plan","evidence_ids":[self.e["id"]]}
    def proposal(self):
        return self.h.propose(self.req,["chatgpt"],source=self.k.store.root)
    def test_routing_and_unavailable(self):
        self.assertEqual(t.route(self.req,["local_ai","chatgpt"])["provider"],"chatgpt")
        quality={**self.req,"department":"quality","goal":"review_evidence"}
        self.assertEqual(t.route(quality,["chatgpt","local_ai"])["provider"],"local_ai")
        self.assertEqual(t.route(quality,["chatgpt"])["provider"],"chatgpt")
        with self.assertRaises(ValueError):t.route(self.req,["codex"])
        with self.assertRaises(ValueError):self.h.propose(self.req,["openai_api"],source=self.k.store.root)
        with self.assertRaises(ValueError):self.h.propose({**self.req,"command":"ls"},["chatgpt"],source=self.k.store.root)
    def test_advisory_handoff_no_authority(self):
        p=self.proposal();sid=p["id"];sha=p["plan_sha256"]
        with self.assertRaises(ValueError):self.h.handoff(sid,sha,source=self.k.store.root)
        with self.assertRaises(ValueError):self.h.approve(sid,"0"*64)
        self.h.approve(sid,sha)
        v=self.h.handoff(sid,sha,source=self.k.store.root)
        self.assertEqual(v["state"],"HANDED_OFF")
        q=a.Advisory(self.h.store.root).get(v["handoff"]["id"])
        self.assertEqual(q["state"],"PROPOSED");self.assertEqual(q["releases"],0)
        self.assertEqual(q["plan"]["context"],p["plan"]["downstream"]["context"])
        with self.assertRaises(ValueError):self.h.handoff(sid,sha,source=self.k.store.root)
        with self.assertRaises(ValueError):a.Advisory(self.h.store.root).release(q["id"],q["plan_sha256"],"chatgpt")
    def test_local_binding_and_no_fallback(self):
        req={**self.req,"department":"quality","goal":"review_evidence"}
        with self.assertRaises(ValueError):self.h.propose(req,["chatgpt","local_ai"],source=self.k.store.root)
        exe=self.root/"llama-completion";exe.write_text("#!/bin/false\n");exe.chmod(0o700)
        model=self.root/"demo.gguf";model.write_bytes(b"GGUFfixture")
        binding=l.bind(exe,model,"cpu")
        p=self.h.propose(req,["chatgpt","local_ai"],source=self.k.store.root,runtime=binding)
        self.h.approve(p["id"],p["plan_sha256"])
        v=self.h.handoff(p["id"],p["plan_sha256"],source=self.k.store.root)
        q=a.Advisory(self.h.store.root).get(v["handoff"]["id"])
        self.assertEqual(q["plan"]["local_runtime"],binding);self.assertEqual(q["releases"],0)
        self.assertEqual(q["plan"]["context"]["provider"],"local_ai")
    def test_stale_context_rejected(self):
        p=self.proposal();self.h.approve(p["id"],p["plan_sha256"])
        other=k.Knowledge(self.root/"other")
        with self.assertRaises(ValueError):self.h.handoff(p["id"],p["plan_sha256"],source=other.store.root)
        self.assertEqual(self.h.get(p["id"])["attempts"],0)
        with self.assertRaises(ValueError):a.Advisory(self.h.store.root).propose(
            p["plan"]["downstream"]["request"],self.k.store.root,expected_context={})
    def test_codex_handoff(self):
        src=self.root/"source";repo(src,"hub")
        (src/"AGENTS.md").write_text("rules")
        f=src/ci.WORKFLOW;f.parent.mkdir(parents=True);f.write_text("fixed")
        b.command(src,self.root,"add",".");b.command(src,self.root,"commit","-qm","base")
        sha=o.git(src,"rev-parse","HEAD");dev=d.Development(self.h.store.root)
        r=dev.create("Add demo",sha,["hub/features/delegation_demo.py"])
        dev.audit(r["id"],src);dev.plan(r["id"],"Reviewed additive scope")
        req={"schema":1,"kind":"development","development_id":r["id"]}
        p=self.h.propose(req,["codex","chatgpt"],checkout=src)
        self.h.approve(p["id"],p["plan_sha256"])
        v=self.h.handoff(p["id"],p["plan_sha256"],checkout=src)
        self.assertEqual(v["state"],"HANDED_OFF")
        q=c.Bridge(self.h.store.root).get(v["handoff"]["id"])
        self.assertEqual(q["state"],"PROPOSED");self.assertEqual(q["releases"],0)
        self.assertEqual(o.git(src,"rev-parse","HEAD"),sha)
        with self.assertRaises(ValueError):c.Bridge(self.h.store.root).prepare(r["id"],src,expected_plan={})
    def test_expiry_cancel_and_recovery(self):
        p=self.proposal();sid=p["id"];sha=p["plan_sha256"]
        self.h.approve(sid,sha);v=self.h.get(sid);v["approval"]["expires"]="2000-01-01T00:00:00+00:00";self.h._save(v,"fixture")
        with self.assertRaises(ValueError):self.h.handoff(sid,sha,source=self.k.store.root)
        self.assertEqual(self.h.cancel(sid)["state"],"CANCELLED")
        p=self.proposal();v=self.h.get(p["id"]);v["state"]="HANDING_OFF";v["attempts"]=1;self.h._save(v,"fixture")
        self.assertEqual(self.h.recover(v["id"])["state"],"BLOCKED")
        with self.assertRaises(ValueError):self.h.recover(v["id"])
    def test_private_reference_denied(self):
        with self.k.store.connect() as db:
            e=self.k._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"c"*32,
                "departments":["software"],"content":{"outcome":"PASS","revisions":{"architect":"d"*40}}}})
        with self.assertRaises(ValueError):self.h.propose({**self.req,"evidence_ids":[e["id"]]},["chatgpt"],source=self.k.store.root)
