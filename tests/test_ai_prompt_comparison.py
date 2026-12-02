"""Synthetic stored-case fixtures; no GGUF inference, no resource admission bypass in production."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hub import ai_gateway as a, ai_prompt_comparison as c, ai_validation as v, gateway as g, local_ai as l

class PromptComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.h=a.Advisory(self.root/"state")
        self.model=self.root/"fixture.gguf";self.model.write_bytes(b"GGUFfixture")
        self.exe=self.root/"llama-completion";self.exe.write_text("fixture");self.exe.chmod(0o700)
        self.binding=l.bind(self.exe,self.model,"cpu",True)
        self.data={"schema":1,"baseline_adapter_sha256":"1"*64,"candidate_adapter_sha256":"2"*64,"pairs":{}}
        for i,outcome in enumerate(c.OUTCOMES):
            ctx={"provider":"local_ai","department":"software","evidence":[{"memory_id":f"{i+1:032x}",
                 "memory_sha256":"a"*64,"outcome":outcome,"revisions":{"hub":"b"*40}}]}
            self.data["pairs"][outcome]={}
            for j,role in enumerate(("baseline","candidate")):
                sid=f"{10+i*2+j:032x}";self.data["pairs"][outcome][role]=sid
                plan={"context":ctx,"local_runtime":self.binding}
                digest=g.sha_json(plan);text=json.dumps({"outcome":outcome,"action":l.DECISIONS[outcome],
                    "production_verified":False,"deployment_authorized":False,"explanation":"Synthetic review fixture."})
                prompt=(outcome+role).encode()
                row={"id":sid,"state":"PROPOSED","plan":plan,"plan_sha256":digest,"releases":0}
                with self.h.store.connect() as db:
                    self.h._save(db,row,"propose",True)
                    row.update(state="APPROVED",approval={"sha256":digest});self.h._save(db,row,"approve")
                    row.update(state="LOCAL_RUNNING",releases=1,resource_admission={"status":"PASS"})
                    self.h._save(db,row,"local_claim")
                    row.update(state="RECORDED",advisory={"text":text,"sha256":g.sha_json(text),
                        "execution_authorized":False,"model_identity_verified":False},
                        local_run={"status":"PASS","runtime_sha256":self.binding["runtime"]["sha256"],
                        "model_sha256":self.binding["model"]["sha256"],"profile":"cpu",
                        "structured_policy":l.structured_receipt(ctx,text),"prompt_observation":{
                            "schema":1,"prompt_sha256":hashlib.sha256(prompt).hexdigest(),"prompt_bytes":len(prompt),
                            "context_sha256":g.sha_json(ctx),"adapter_sha256":self.data[role+"_adapter_sha256"],
                            "scope":"adapter input file; not runtime chat template or sampled token IDs"}})
                    self.h._save(db,row,"local_finish")
    def compare(self):
        # Domain source verification has its own integration tests; these rows are synthetic.
        with patch.object(v,"reverify_sources",return_value=[{"status":"PASS"}]):
            return c.compare(self.h.store.root,self.data,self.root,self.root)
    def test_pairing_and_readonly(self):
        before=self.h.store.db.read_bytes();out=self.compare()
        self.assertEqual(out["pairing_integrity"],"PASS")
        self.assertEqual(out["disposition"],"REVIEW_REQUIRED")
        self.assertEqual(out["semantic_validation"],"NOT_RUN")
        self.assertFalse(out["sampled_tokens_verified"]);self.assertFalse(out["prompt_only_causation_verified"])
        self.assertEqual([x["outcome"] for x in out["pairs"]],list(c.OUTCOMES))
        self.assertEqual(out["report_sha256"],g.sha_json({k:x for k,x in out.items() if k!="report_sha256"}))
        self.assertEqual(before,self.h.store.db.read_bytes())
    def test_manifest_and_adapter_mismatch(self):
        self.data["candidate_adapter_sha256"]="3"*64
        with self.assertRaises(ValueError):self.compare()
        self.data["candidate_adapter_sha256"]="2"*64
        self.data["pairs"]["FAIL"]["candidate"]=self.data["pairs"]["PASS"]["candidate"]
        with self.assertRaises(ValueError):self.compare()
    def test_context_change_rejected(self):
        sid=self.data["pairs"]["PASS"]["candidate"]
        with self.h.store.connect() as db:
            row=self.h._get(db,sid);ctx=row["plan"]["context"];ctx["department"]="quality"
            row["plan_sha256"]=g.sha_json(row["plan"]);row["approval"]["sha256"]=row["plan_sha256"]
            row["local_run"]["structured_policy"]=l.structured_receipt(ctx,row["advisory"]["text"])
            row["local_run"]["prompt_observation"]["context_sha256"]=g.sha_json(ctx)
            db.execute("UPDATE advisory_cases SET snapshot=? WHERE id=?",(json.dumps(row),sid))
            db.execute("UPDATE advisory_events SET snapshot=? WHERE id=? AND seq=4",(json.dumps(row),sid))
        with self.assertRaisesRegex(ValueError,"Paired contexts"):self.compare()
    def test_missing_provenance_and_source_rejected(self):
        with patch.object(v,"reverify_sources",return_value=[{"status":"BLOCKED"}]):
            with self.assertRaises(ValueError):c.compare(self.h.store.root,self.data,self.root,self.root)
        sid=self.data["pairs"]["NOT_RUN"]["candidate"]
        with self.h.store.connect() as db:
            row=self.h._get(db,sid);del row["local_run"]["prompt_observation"]
            db.execute("UPDATE advisory_cases SET snapshot=? WHERE id=?",(json.dumps(row),sid))
        with self.assertRaisesRegex(ValueError,"Pinned prompt"):self.compare()
