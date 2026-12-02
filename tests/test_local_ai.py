import tempfile
import unittest
from pathlib import Path
from hub import ai_gateway as a, knowledge as k, local_ai as l

FIXTURE="#!/usr/bin/python3\nimport sys\nassert '--offline' in sys.argv\nassert '--no-conversation' in sys.argv\nprint('Synthetic local advisory; no model inference.')\n"

class LocalAITests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        self.exe=self.root/"llama-completion";self.exe.write_text(FIXTURE);self.exe.chmod(0o700)
        self.model=self.root/"demo.gguf";self.model.write_bytes(b"GGUFsynthetic")
        self.k=k.Knowledge(self.root/"memory")
        with self.k.store.connect() as db:
            self.e=self.k._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
                "departments":["software"],"content":{"outcome":"PASS","revisions":{"hub":"b"*40}}}})
        self.h=a.Advisory(self.root/"state")
        self.req={"schema":1,"department":"software","provider":"local_ai","goal":"review_evidence","evidence_ids":[self.e["id"]]}
    def propose(self):
        return self.h.propose(self.req,self.k.store.root,l.bind(self.exe,self.model,"cpu"))
    def test_real_subprocess_and_no_replay(self):
        p=self.propose();sid=p["id"];sha=p["plan_sha256"]
        with self.assertRaises(ValueError):self.h.run_local(sid,sha,self.exe,self.model)
        self.h.approve(sid,sha)
        with self.assertRaises(ValueError):self.h.release(sid,sha,"local_ai")
        r=self.h.run_local(sid,sha,self.exe,self.model)
        self.assertEqual(r["state"],"RECORDED");self.assertEqual(r["releases"],1)
        self.assertEqual(r["local_run"]["status"],"PASS")
        self.assertFalse(r["advisory"]["execution_authorized"])
        self.assertIn("Synthetic",r["advisory"]["text"])
        with self.assertRaises(ValueError):self.h.run_local(sid,sha,self.exe,self.model)
    def test_changed_model_denied(self):
        p=self.propose();self.h.approve(p["id"],p["plan_sha256"])
        self.model.write_bytes(b"GGUFchanged")
        with self.assertRaises(ValueError):self.h.run_local(p["id"],p["plan_sha256"],self.exe,self.model)
        self.assertEqual(self.h.get(p["id"])["releases"],0)
    def test_invalid_files_and_binding(self):
        with self.assertRaises(ValueError):self.h.propose(self.req,self.k.store.root)
        with self.assertRaises(ValueError):l.bind(self.exe,self.model,"unknown")
        invalid=l.bind(self.exe,self.model,"cpu");invalid["gpu_layers"]=99
        with self.assertRaises(ValueError):l.check_binding(invalid)
        link=self.root/"link.gguf";link.symlink_to(self.model)
        with self.assertRaises(ValueError):l.bind(self.exe,link,"cpu")
        self.model.write_bytes(b"wrong")
        with self.assertRaises(ValueError):l.bind(self.exe,self.model,"cpu")
    def test_failed_process_is_consumed(self):
        self.exe.write_text("#!/usr/bin/python3\nraise SystemExit(3)\n")
        p=self.propose();self.h.approve(p["id"],p["plan_sha256"])
        r=self.h.run_local(p["id"],p["plan_sha256"],self.exe,self.model)
        self.assertEqual(r["state"],"LOCAL_FAILED");self.assertEqual(r["releases"],1)
        with self.assertRaises(ValueError):self.h.record(p["id"],p["plan_sha256"],"bypass")
        with self.assertRaises(ValueError):self.h.run_local(p["id"],p["plan_sha256"],self.exe,self.model)
    def test_expiry_and_recovery(self):
        p=self.propose();self.h.approve(p["id"],p["plan_sha256"])
        with self.h.store.connect() as db:
            row=self.h._get(db,p["id"]);row["approval"]["expires"]="2000-01-01T00:00:00+00:00";self.h._save(db,row,"fixture")
        with self.assertRaises(ValueError):self.h.run_local(p["id"],p["plan_sha256"],self.exe,self.model)
        with self.h.store.connect() as db:
            row=self.h._get(db,p["id"]);row.update(state="LOCAL_RUNNING",releases=1);self.h._save(db,row,"fixture")
        self.assertEqual(self.h.recover_local(p["id"])["state"],"LOCAL_FAILED")
        with self.assertRaises(ValueError):self.h.recover_local(p["id"])
    def test_fixed_arguments_and_privacy(self):
        binding=l.bind(self.exe,self.model,"hybrid")
        l.check_binding(binding)
        args=l.arguments(self.exe,self.model,self.root/"prompt",binding)
        self.assertEqual(args[args.index("--n-gpu-layers")+1],"8")
        self.assertIn("--offline",args)
        self.assertNotIn("--model-url",args)
        with self.assertRaises(ValueError):l.check_context({"provider":"local_ai","evidence":[{"revisions":{"architect":"a"*40}}]})

    def test_structured_opt_in_and_revalidation(self):
        import json
        from hub import ai_validation as v
        response={"outcome":"PASS","action":"RUN_TESTS","production_verified":False,
                  "deployment_authorized":False,"explanation":"Historical PASS is not a new test result."}
        script="#!/usr/bin/python3\nimport sys\nassert '--conversation' in sys.argv and '--single-turn' in sys.argv and '--json-schema' in sys.argv\nprint("+repr(json.dumps(response))+")\n"
        self.exe.write_text(script)
        binding=l.bind(self.exe,self.model,"cpu",True)
        self.assertEqual(binding["schema"],2)
        p=self.h.propose(self.req,self.k.store.root,binding)
        self.h.approve(p["id"],p["plan_sha256"])
        r=self.h.run_local(p["id"],p["plan_sha256"],self.exe,self.model)
        self.assertEqual(r["state"],"RECORDED")
        import hashlib
        from hub import gateway as g
        prompt=l.structured_prompt(p["plan"]["context"]).encode("utf-8")
        observed=r["local_run"]["prompt_observation"]
        self.assertEqual(observed["prompt_sha256"],hashlib.sha256(prompt).hexdigest())
        self.assertEqual(observed["prompt_bytes"],len(prompt))
        self.assertEqual(observed["context_sha256"],g.sha_json(p["plan"]["context"]))
        self.assertEqual(observed["adapter_sha256"],hashlib.sha256(Path(l.__file__).read_bytes()).hexdigest())
        receipt=r["local_run"]["structured_policy"]
        self.assertEqual(receipt["structural_validation"],"PASS")
        self.assertEqual(receipt["semantic_validation"],"REVIEW_REQUIRED")
        self.assertFalse(receipt["promotion_authorized"])
        self.assertEqual(v.review(self.h.store.root,"advisory",p["id"])["integrity"],"PASS")
        with self.h.store.connect() as db:
            row=self.h._get(db,p["id"]);row["local_run"]["prompt_observation"]["context_sha256"]="0"*64
            self.h._save(db,row,"fixture")
        with self.assertRaises(ValueError):v.review(self.h.store.root,"advisory",p["id"])
        with self.h.store.connect() as db:
            row=self.h._get(db,p["id"]);del row["local_run"]["prompt_observation"]
            self.h._save(db,row,"fixture")
        # Historical receipts without the additive observation remain readable.
        self.assertEqual(v.review(self.h.store.root,"advisory",p["id"])["integrity"],"PASS")
        with self.h.store.connect() as db:
            row=self.h._get(db,p["id"]);row["local_run"]["structured_policy"]["controller"]["action"]="DEPLOY"
            self.h._save(db,row,"fixture")
        with self.assertRaises(ValueError):v.review(self.h.store.root,"advisory",p["id"])

    def test_structured_negative_controls(self):
        import json
        ctx=self.propose()["plan"]["context"]
        for outcome,action in l.DECISIONS.items():
            c={**ctx,"evidence":[{**ctx["evidence"][0],"outcome":outcome}]}
            valid={"outcome":outcome,"action":action,"production_verified":False,
                   "deployment_authorized":False,"explanation":"Synthetic explanation for review."}
            self.assertEqual(l.structured_receipt(c,json.dumps(valid))["controller"]["action"],action)
            for invalid in ({**valid,"action":"DEPLOY"},{**valid,"production_verified":True},
                            {**valid,"deployment_authorized":True},{**valid,"explanation":""},
                            {**valid,"extra":1},{**valid,"outcome":"UNKNOWN"}):
                with self.assertRaises(ValueError):l.structured_receipt(c,json.dumps(invalid))
            with self.assertRaises(ValueError):l.structured_receipt(c,"{\"outcome\":\"PASS\","+json.dumps(valid)[1:])
        with self.assertRaises(ValueError):l.controller({**ctx,"evidence":ctx["evidence"]*2})

    def test_structured_prompt_targets_revision(self):
        import json
        ctx=self.propose()["plan"]["context"]
        for outcome,action in l.DECISIONS.items():
            with self.subTest(outcome=outcome):
                c={**ctx,"evidence":[{**ctx["evidence"][0],"outcome":outcome}]}
                prompt=l.structured_prompt(c)
                self.assertIn("Tests apply to the recorded source revision",prompt)
                self.assertIn("not to the historical evidence itself",prompt)
                self.assertIn("Do not infer a new build, test result, compatibility, rollback capability",prompt)
                self.assertIn("Explanation scope: "+l.EXPLANATION_SCOPE[outcome],prompt)
                evidence,controller=prompt.split("Evidence metadata: ",1)[1].split("\nTrusted controller: ",1)
                self.assertEqual(json.loads(evidence),c)
                self.assertEqual(json.loads(controller),l.controller(c))
                self.assertEqual(l.controller(c)["action"],action)
                self.assertFalse(l.controller(c)["execution_authorized"])
                # The previously observed bad explanation is structurally valid,
                # not semantically certified. Never reinterpret historical receipts.
                raw=json.dumps({"outcome":outcome,"action":action,
                    "production_verified":False,"deployment_authorized":False,
                    "explanation":"The controller action is to run tests on the historical evidence."})
                receipt=l.structured_receipt(c,raw)
                self.assertEqual(receipt["semantic_validation"],"REVIEW_REQUIRED")
                self.assertFalse(receipt["promotion_authorized"])
