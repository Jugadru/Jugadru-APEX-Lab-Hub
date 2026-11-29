import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from hub import knowledge as k, departments as d, gateway as g, research
from test_gateway import task
from test_orchestrator import repo

class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        self.source=self.root/"source"
        self.k=k.Knowledge(self.root/"memory")
        self.bindings=[repo(self.root/"hub","hub"),repo(self.root/"game","game")]
        self.d=d.Departments(self.source)
    def record(self):
        t=task("revision","software","repo.revision","hub")
        del t["department"];t["topic"]="auto"
        req={"schema":1,"objective":"Review source","targets":{"hub":self.bindings[0][2]},"tasks":[t]}
        p=self.d.propose(req);self.d.review(p["id"],p["plan_sha256"],"quality","accept","Reviewed")
        row=self.d.delegate(p["id"],p["plan_sha256"]);gateway=g.Gateway(self.source)
        case=gateway.get(row["gateway_id"]);gateway.approve(case["id"],case["plan_sha256"],"Execute")
        result=gateway.run(case["id"],case["plan_sha256"],self.bindings[:1])
        self.assertEqual(result["state"],"PASS")
        self.d.observe(p["id"])
        return p["id"],result
    def annotation(self,e):
        return {"schema":1,"kind":"decision","department":"software","title":"Keep exact revisions","body":"Operator declaration",
                "tags":["architecture"],"evidence_ids":[e["id"]],"supersedes":None,"provenance":None}
    def test_real_ingest_dedup_search_audit(self):
        sid,_=self.record();e=self.k.ingest("department",self.source,sid)
        self.assertEqual(e["state"],"VERIFIED")
        self.assertEqual(e,self.k.ingest("department",self.source,sid))
        self.assertEqual(self.k.search("repo.revision","software"),[e])
        self.assertEqual(self.k.search("repo.revision","graphics"),[])
        self.assertEqual(self.k.audit(e["id"],self.source)["status"],"PASS")
        self.assertEqual(k.Knowledge(self.root/"memory").get(e["id"]),e)
    def test_tamper_blocks_ingest_and_reaudit(self):
        sid,result=self.record();e=self.k.ingest("department",self.source,sid)
        (self.source/result["receipt"]["path"]).write_text("{}")
        with self.assertRaises(ValueError):self.k.ingest("department",self.source,sid)
        self.assertEqual(self.k.audit(e["id"],self.source)["status"],"FAIL")
        self.assertEqual(self.k.get(e["id"]),e)
    def test_advisory_source_reverification(self):
        from hub import ai_gateway as a, ai_validation as v, local_ai as l
        sid,result=self.record();e=self.k.ingest("department",self.source,sid)
        h=a.Advisory(self.root/"advisory")
        # Synthetic subprocess for contract tests; not a real GGUF inference.
        exe=self.root/"llama-completion";model=self.root/"fixture.gguf"
        response={"outcome":"PASS","action":"RUN_TESTS","production_verified":False,
                  "deployment_authorized":False,"explanation":"Check the recorded source revision."}
        exe.write_text("#!/usr/bin/python3\nprint("+repr(json.dumps(response))+")\n");exe.chmod(0o700)
        model.write_bytes(b"GGUFfixture")
        req={"schema":1,"department":"software","provider":"local_ai","goal":"review_evidence",
             "evidence_ids":[e["id"]]}
        p=h.propose(req,self.k.store.root,l.bind(exe,model,"cpu",True))
        h.approve(p["id"],p["plan_sha256"])
        run=h.run_local(p["id"],p["plan_sha256"],exe,model)
        self.assertEqual(run["state"],"RECORDED")
        roots={"memory_root":self.k.store.root,"source_root":self.source}
        dbs=[h.store.db,self.k.store.db,self.source/"registry.sqlite3"]
        before=[f.read_bytes() for f in dbs]
        out=v.review(h.store.root,"advisory",p["id"],**roots)
        self.assertEqual(out["source_evidence_reverification"],"PASS")
        self.assertEqual(out["source_checks"],[{"memory_id":e["id"],"status":"PASS",
            "scope":"Gateway report and domain artifact bytes"}])
        self.assertEqual(out["disposition"],"REVIEW_REQUIRED")
        self.assertEqual(out["semantic_validation"],"NOT_RUN")
        self.assertFalse(out["promotion_authorized"])
        self.assertEqual(out["report_sha256"],g.sha_json({k:x for k,x in out.items() if k!="report_sha256"}))
        self.assertEqual(before,[f.read_bytes() for f in dbs])
        self.assertEqual(v.review(h.store.root,"advisory",p["id"])["source_evidence_reverification"],"NOT_RUN")
        with self.assertRaises(ValueError):
            v.review(h.store.root,"advisory",p["id"],memory_root=self.k.store.root)
        context=p["plan"]["context"]
        changed={**context,"evidence":[{**context["evidence"][0],"outcome":"FAIL"}]}
        self.assertEqual(v.reverify_sources(changed,self.k.store.root,self.source)[0]["status"],"FAIL")
        (self.source/result["receipt"]["path"]).write_text("{}")
        out=v.review(h.store.root,"advisory",p["id"],**roots)
        self.assertEqual(out["source_evidence_reverification"],"BLOCKED")
        self.assertEqual(out["disposition"],"BLOCKED")
        self.assertEqual(out["integrity"],"PASS")
    def test_annotation_supersession_and_untrusted_provenance(self):
        sid,_=self.record();e=self.k.ingest("department",self.source,sid)
        a=self.k.annotate(self.annotation(e));self.assertEqual(a["state"],"DECLARED")
        n=self.annotation(e);n["supersedes"]=a["id"];n["body"]="Revised declaration"
        b=self.k.annotate(n)
        self.assertEqual(self.k.search("Keep exact revisions"),[b])
        self.assertEqual(len(self.k.search("Keep exact revisions",include_superseded=True)),2)
        with self.assertRaises(ValueError):self.k.annotate(n)
        n=self.annotation(e);n["evidence_ids"]=[a["id"]]
        with self.assertRaises(ValueError):self.k.annotate(n)
        n=self.annotation(e);n["kind"]="asset_reference"
        with self.assertRaises(ValueError):self.k.annotate(n)
        n["provenance"]={"source":"reference","author":"declared","license":"unknown","revision":"unknown"}
        self.assertFalse(self.k.annotate(n)["promotion_authorized"])
    def test_unobserved_source_and_bad_input(self):
        t=task("rev","software","repo.revision","hub");del t["department"];t["topic"]="auto"
        p=self.d.propose({"schema":1,"objective":"Review","targets":{"hub":self.bindings[0][2]},"tasks":[t]})
        with self.assertRaises(ValueError):self.k.ingest("department",self.source,p["id"])
        with self.assertRaises(ValueError):self.k.ingest("shell",self.source,p["id"])
        with self.assertRaises(ValueError):self.k.search(limit=101)
    def test_reviewed_plan_not_run_and_separate_completed_record(self):
        from hub import ai_gateway as a, ai_validation as v, local_ai as l
        t=task("rev","software","repo.revision","hub");del t["department"];t["topic"]="auto"
        p=self.d.propose({"schema":1,"objective":"Review source","targets":{"hub":self.bindings[0][2]},"tasks":[t]})
        sid=p["id"]
        with self.assertRaises(ValueError):self.k.ingest("department_plan",self.source,sid)
        self.d.review(sid,p["plan_sha256"],"quality","accept","Reviewed")
        with self.assertRaises(ValueError):self.k.ingest("department",self.source,sid)
        e=self.k.ingest("department_plan",self.source,sid)
        self.assertEqual(e["evidence"]["content"]["outcome"],"NOT_RUN")
        self.assertEqual(e["evidence"]["content"]["execution_evidence"],"NOT_RUN")
        self.assertEqual(self.k.ingest("department_plan",self.source,sid),e)
        self.assertEqual(self.k.audit(e["id"],self.source)["status"],"PASS")
        req={"schema":1,"department":"software","provider":"local_ai","goal":"review_evidence",
             "evidence_ids":[e["id"]]}
        ctx=a.build(req,a.ReadOnlyMemory(self.k.store.root))
        self.assertEqual(ctx["evidence"][0]["scope"],k.PLAN_SCOPE)
        self.assertEqual(l.controller(ctx)["outcome"],"NOT_RUN")
        self.assertEqual(l.controller(ctx)["action"],"COLLECT_EVIDENCE")
        self.assertIn(k.PLAN_SCOPE,l.structured_prompt(ctx))
        self.assertEqual(v.reverify_sources(ctx,self.k.store.root,self.source)[0]["status"],"PASS")
        row=self.d.delegate(sid,p["plan_sha256"])
        with self.assertRaises(ValueError):self.k.ingest("department_plan",self.source,sid)
        self.assertEqual(self.k.audit(e["id"],self.source)["status"],"FAIL")
        self.assertEqual(v.reverify_sources(ctx,self.k.store.root,self.source)[0]["status"],"BLOCKED")
        gateway=g.Gateway(self.source)
        case=gateway.get(row["gateway_id"]);gateway.approve(case["id"],case["plan_sha256"],"Execute")
        result=gateway.run(case["id"],case["plan_sha256"],self.bindings[:1])
        self.assertEqual(result["state"],"PASS");self.d.observe(sid)
        actual=self.k.ingest("department",self.source,sid)
        self.assertNotEqual(actual["id"],e["id"])
        self.assertEqual(actual["evidence"]["content"]["outcome"],"PASS")
        self.assertEqual(self.k.get(e["id"]),e)
        with self.assertRaises(ValueError):self.k.ingest("department_plan",self.source,sid)

    def test_reviewed_plan_history_tamper(self):
        t=task("rev","software","repo.revision","hub");del t["department"];t["topic"]="auto"
        p=self.d.propose({"schema":1,"objective":"Review source","targets":{"hub":self.bindings[0][2]},"tasks":[t]})
        self.d.review(p["id"],p["plan_sha256"],"quality","accept","Reviewed")
        e=self.k.ingest("department_plan",self.source,p["id"])
        with self.d.store.connect() as db:
            db.execute("UPDATE department_events SET action='delegate' WHERE id=? AND seq=2",(p["id"],))
        self.assertEqual(self.k.audit(e["id"],self.source)["status"],"FAIL")
        with self.assertRaises(ValueError):self.k.ingest("department_plan",self.source,p["id"])

    def test_research_comparison_preserves_negative_status(self):
        r=research.Research(self.source);sid="a"*32
        folder=self.source/("research-"+sid);folder.mkdir()
        name="physics_aero";spec={"hypothesis":"fixture","sources":["REF-001"],"config":{"seed":42},
                                "criteria":{"x":{"op":"le","threshold":1,"unit":"m"}}}
        # This is a synthetic stored comparison fixture, not a new scientific result.
        from unittest.mock import patch
        plan={"revisions":research.PINS,"promotion":"NOT_AUTHORIZED","execution_authorized":False,"experiments":{name:spec}}
        comp={"status":"FAIL","promotion":"NOT_AUTHORIZED","experiments":[{"experiment":name,"status":"FAIL",
              "metrics":[{"metric":"x","observed":2,"op":"le","threshold":1,"unit":"m","criterion_met":False}]}]}
        for filename,value in (("frozen-plan.json",plan),("comparison.json",comp)):
            (folder/filename).write_text(json.dumps(value))
        row={"id":sid,"state":"FAIL","attempts":1,"promotion":"NOT_AUTHORIZED","scientific_validation":"NOT_PERFORMED",
             "revisions":research.PINS,"experiments":[name],"completed":[{"experiment":name,"status":"FAIL"}],
             "plan_sha256":hashlib.sha256((folder/"frozen-plan.json").read_bytes()).hexdigest(),
             "comparison_sha256":hashlib.sha256((folder/"comparison.json").read_bytes()).hexdigest()}
        r.save(row,"fixture",True)
        with patch.object(research,"check_spec",return_value=spec):
            e=self.k.ingest("research",self.source,sid)
        self.assertEqual(e["evidence"]["content"]["outcome"],"FAIL")
        self.assertFalse(e["promotion_authorized"])
    def test_memory_digest_tamper(self):
        sid,_=self.record();e=self.k.ingest("department",self.source,sid)
        e["evidence"]["content"]["outcome"]="FAIL"
        with self.k.store.connect() as db:db.execute("UPDATE knowledge_entries SET snapshot=? WHERE id=?",(json.dumps(e),e["id"]))
        with self.assertRaises(ValueError):self.k.get(e["id"])

if __name__=="__main__":unittest.main()
