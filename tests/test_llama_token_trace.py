import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from hub import llama_token_trace as t, ai_gateway as a, knowledge as k, local_ai as l, ai_validation as v

class TokenTraceTests(unittest.TestCase):
    def test_observed_includes_terminal_selection(self):
        line=b"APEX_SAMPLE_TRACE_V1 100 3 12:0 12:0 2:1"
        out=t.parse(b"other log\n"+line+b"\n")
        self.assertEqual(out["status"],"OBSERVED")
        self.assertEqual(out["sampled_ids"],[12,12,2])
        self.assertEqual(out["sampled_count"],3)
        self.assertEqual(out["non_eog_sampled_count"],2)
        self.assertTrue(out["final_eog"])
        self.assertFalse(out["independently_verified"])
        self.assertEqual(out["trace_sha256"],hashlib.sha256(line).hexdigest())
        t.validate(out)
        for key,value in (("sampled_count",2),("trace_sha256","0"*64),("independently_verified",True),
                          ("sampled_ids",[True,12,2])):
            with self.assertRaises(ValueError):t.validate({**out,key:value})
    def test_missing_malformed_or_truncated_trace(self):
        self.assertEqual(t.parse(b"eval time = 7 ms / 3 runs")["status"],"NOT_RUN")
        for line in (b"APEX_SAMPLE_TRACE_V1 10 2 1:0",b"APEX_SAMPLE_TRACE_V1 10 1 10:0",
                     b"APEX_SAMPLE_TRACE_V1 10 2 1:1 2:0",b"APEX_SAMPLE_TRACE_V1 10 1 01:0",
                     b"APEX_SAMPLE_TRACE_V1 10 257"+b" 1:0"*257,
                     b"APEX_SAMPLE_TRACE_V1 10 1 1:0\nAPEX_SAMPLE_TRACE_V1 10 1 1:0"):
            out=t.parse(line);self.assertEqual(out["status"],"INCONCLUSIVE");t.validate(out)
        out=t.parse(b"APEX_SAMPLE_TRACE_V1 10 1 1:0")
        self.assertFalse(out["final_eog"]);self.assertEqual(out["non_eog_sampled_count"],1)
    def test_adapter_and_receipt_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);exe=root/"llama-completion";model=root/"fixture.gguf"
            response={"outcome":"PASS","action":"RUN_TESTS","production_verified":False,
                      "deployment_authorized":False,"explanation":"Synthetic fixture."}
            exe.write_text("#!/usr/bin/python3\nimport os,sys\nassert os.environ['APEX_SAMPLE_TRACE_V1']=='1'\n"
                +"print("+repr(json.dumps(response))+")\n"
                +"print('APEX_SAMPLE_TRACE_V1 100 2 12:0 2:1',file=sys.stderr)\n")
            exe.chmod(0o700);model.write_bytes(b"GGUFfixture")
            memory=k.Knowledge(root/"memory")
            with memory.store.connect() as db:
                e=memory._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
                    "departments":["software"],"content":{"outcome":"PASS","revisions":{"hub":"b"*40}}}})
            h=a.Advisory(root/"state")
            req={"schema":1,"department":"software","provider":"local_ai","goal":"review_evidence","evidence_ids":[e["id"]]}
            p=h.propose(req,memory.store.root,l.bind(exe,model,"cpu",True))
            h.approve(p["id"],p["plan_sha256"]);row=h.run_local(p["id"],p["plan_sha256"],exe,model)
            self.assertEqual(row["state"],"RECORDED")
            self.assertEqual(row["local_run"]["sample_trace"]["sampled_count"],2)
            self.assertIsNone(row["local_run"]["runtime_timing"])
            self.assertEqual(v.review(h.store.root,"advisory",p["id"])["integrity"],"PASS")
            with h.store.connect() as db:
                row=h._get(db,p["id"]);row["local_run"]["sample_trace"]["sampled_count"]=1
                h._save(db,row,"fixture")
            with self.assertRaises(ValueError):v.review(h.store.root,"advisory",p["id"])
