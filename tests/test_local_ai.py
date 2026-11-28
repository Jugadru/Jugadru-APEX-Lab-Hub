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
