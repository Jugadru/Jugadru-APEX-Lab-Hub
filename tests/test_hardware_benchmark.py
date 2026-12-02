import tempfile
import unittest
from pathlib import Path
import json
import struct
import zlib
import subprocess
from unittest.mock import patch
from hub import hardware_benchmark as h, local_ai as l, gateway as g

def blender_marker():
    return {"schema":1,"version":[5,3,0],"engine":"CYCLES","device":"CPU","mesh_objects":17,
            "triangles":15362,"resolution":[128,128],"samples":8,"threads":2,"setup_seconds":.1,"render_seconds":.2}

def png_bytes():
    def chunk(kind,payload):
        return struct.pack(">I",len(payload))+kind+payload+struct.pack(">I",zlib.crc32(kind+payload))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",128,128,8,2,0,0,0))
            +chunk(b"IDAT",zlib.compress(bytes(128*(128*3+1))))+chunk(b"IEND",b""))

class HardwareTests(unittest.TestCase):
    def test_actual_cpu_known_answer(self):
        x=h.cpu_run(2)
        self.assertEqual(x["status"],"PASS");self.assertEqual(len(x["measurements"]),2)
        self.assertEqual(len(x["measurements"][0]["samples"]),3);self.assertGreater(x["two_worker_speedup"],0)
    def test_cpu_timeout_is_failure(self):
        with patch.object(h.subprocess,"run",side_effect=subprocess.TimeoutExpired("worker",1)):
            with self.assertRaises(h.EvidenceFailure):h.cpu_run(2)
    def test_cpu_workload_deterministic_and_dispersions(self):
        for name in ("geometry","compression","memory_copy"):
            self.assertEqual(h.cpu_workload(name,0),h.cpu_workload(name,0))
            self.assertNotEqual(h.cpu_workload(name,0),h.cpu_workload(name,1))
        digest,row=h._cpu_measure("geometry",2,2,3)
        self.assertEqual(len(digest),64)
        self.assertGreaterEqual(row["mad_seconds"],0)
        self.assertEqual(len(row["samples"]),3)
    def test_single_cpu_and_invalid_capacity(self):
        self.assertIsNone(h.cpu_run(1)["two_worker_speedup"])
        with self.assertRaises(ValueError):h.cpu_run(0)
    def test_baseline(self):
        x=h.baseline();self.assertIn(x["status"],("PASS","INCONCLUSIVE"))
        self.assertEqual(x["identity_sha256"],g.sha_json(x["identity"]))
    def test_storage_bounded_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaises(ValueError):h.storage_probe(root,0)
            if h.shutil.disk_usage(root).free>=64*1024**2:
                receipt=h.storage_probe(root,1)
                self.assertEqual(receipt["bytes"],1024**2)
                self.assertGreater(receipt["read_seconds"],0)
                self.assertEqual(list(root.iterdir()),[])
    def test_cgroup_quota_visible_ancestors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"cg";root.mkdir();child=root/"child";child.mkdir()
            membership=Path(tmp)/"membership";membership.write_text("0::/child\n")
            (root/"cpu.max").write_text("150000 100000")
            (child/"cpu.max").write_text("max 100000")
            self.assertEqual(h.cpu_quota(root,membership),{"status":"LIMITED","cores":1.5})
            (child/"cpu.max").write_text("50000 100000")
            self.assertEqual(h.cpu_quota(root,membership)["cores"],0.5)
            (child/"cpu.max").write_text("broken")
            self.assertEqual(h.cpu_quota(root,membership)["status"],"INCONCLUSIVE")
    def test_blender_marker_and_png(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"render.png";p.write_bytes(png_bytes())
            self.assertEqual(h.blender_accept(blender_marker(),p),blender_marker())
            for bad in ({"device":"GPU"},{"version":[4,5,0]},{"render_seconds":float("nan")},{"triangles":15361}):
                with self.assertRaises(ValueError):h.blender_accept({**blender_marker(),**bad},p)
            for bad in (b"not png",png_bytes()[:-1],png_bytes()+b"x",
                        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"+struct.pack(">II",128,128)+b"x"*20):
                p.write_bytes(bad)
                with self.assertRaises(ValueError):h.blender_accept(blender_marker(),p)

    def test_failed_receipt(self):
        with tempfile.TemporaryDirectory() as t:
            x=h.Suite(Path(t)/"registry")
            with patch.object(h,"cpu_run",side_effect=h.EvidenceFailure("private path")):
                with self.assertRaises(h.RecordedFailure) as caught:x.run("cpu")
            receipt=caught.exception.receipt
            self.assertEqual(receipt["result"]["status"],"FAIL")
            self.assertEqual(x.verify(receipt["id"]),receipt)
            self.assertNotIn("private path",json.dumps(receipt))
            self.assertIn("suite_sha256",receipt["source"])
            with x.store.lock(h.rc.LOCK_ID):
                with self.assertRaises(h.RecordedFailure) as blocked:x.run("cpu")
            self.assertEqual(x.verify(blocked.exception.receipt["id"])["result"]["status"],"BLOCKED")
    def test_gpu_software_not_physical(self):
        row={"state":"PASS","id":"a"*32,"mode":"software","gpu":{"classification":"SOFTWARE","matched_device_samples":0,
             "peak_device_utilization_pct":None},"hardware":{"adapter":"llvmpipe"},"metrics":{},"cpu":{}}
        with self.assertRaises(ValueError):h.godot_result(row,True)
        row["mode"]="render"
        self.assertEqual(h.godot_result(row,True)["status"],"INCONCLUSIVE")
        row["gpu"]={"classification":"NVIDIA_OBSERVED","matched_device_samples":1,"peak_device_utilization_pct":20,
                    "identity_method":"UNIQUE_PCI_CANDIDATE"}
        row["hardware"]["adapter"]="NVIDIA GeForce GTX 1650"
        observed=h.godot_result(row,True)
        self.assertTrue(observed["reference_gtx1650"])
        self.assertEqual(observed["observation_status"],"PASS")
        self.assertEqual(observed["status"],"INCONCLUSIVE")
        row["gpu"]["candidate_pci_bus_id"]="00000000:01:00.0"
        row["process_gpu"]={"status":"PASS","positive_sm_samples":1,"pci_bus_id":"00000000:01:00.0"}
        self.assertEqual(h.godot_result(row,True)["status"],"PASS")
        row["process_gpu"]["pci_bus_id"]="00000000:02:00.0"
        self.assertEqual(h.godot_result(row,True)["status"],"INCONCLUSIVE")
        row["gpu"]["peak_device_utilization_pct"]=0
        self.assertEqual(h.godot_result(row,True)["status"],"INCONCLUSIVE")
    def test_asset_binding_requires_explicit_trust(self):
        with tempfile.TemporaryDirectory() as tmp:
            x=h.Suite(Path(tmp)/"registry")
            snapshot={"snapshot":{"ram":{"effective_available_bytes":2*1024**3}}}
            with patch.object(h,"baseline",return_value=snapshot),patch.object(h.godot.Bench,"run") as run:
                with self.assertRaises(h.RecordedFailure):
                    x.run("godot",runtime=Path("/runtime"),runtime_sha256="0"*64,mode="headless",
                          profile="eco",samples=120,asset=Path("/asset.glb"),factory=Path("/factory"))
                run.assert_not_called()
    def test_runtime_timing_optional(self):
        self.assertIsNone(l.timing(b"synthetic"))
        raw=b"llama_perf_context_print: eval time = 1000.00 ms / 50 runs (20 ms per token)\n"
        self.assertEqual(l.timing(raw)["eval_runs_per_second"],50)
        self.assertIsNone(l.timing(raw+raw))
        self.assertIsNone(l.timing(raw.replace(b"50 runs",b"300 runs")))
    def test_ai_optional_prompt_and_offload_observations(self):
        self.assertIsNone(l.prompt_timing(b"synthetic"))
        raw=b"llama_perf_context_print: prompt eval time = 100.00 ms / 10 tokens (10 ms per token)\n"
        self.assertEqual(l.prompt_timing(raw)["prompt_tokens_per_second_reported"],100)
        self.assertIsNone(l.prompt_timing(raw+raw))
        self.assertIsNone(l.prompt_timing(raw.replace(b"10 tokens",b"5000 tokens")))
        gpu=b"load_tensors: offloaded 8/33 layers to GPU\n"
        self.assertEqual(l.offload_observation(gpu)["layers_reported"],8)
        self.assertIsNone(l.offload_observation(gpu+gpu))
        self.assertIsNone(l.offload_observation(gpu.replace(b"8/33",b"40/33")))
    def test_persist_and_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            x=h.Suite(Path(t)/"registry");r=x.run("baseline")
            self.assertEqual(x.verify(r["id"]),r)
            with x.store.connect() as db:
                db.execute("UPDATE hardware_reports SET snapshot=? WHERE id=?",(json.dumps({**r,"promotion_authorized":True}),r["id"]))
            with self.assertRaises(ValueError):x.verify(r["id"])
    def test_interrupted_attempt_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            x=h.Suite(Path(tmp)/"registry");sid="a"*32
            source=h.source_identity()
            with x.store.connect() as db:
                db.execute("INSERT INTO hardware_attempts VALUES (?,?,?,?,?)",(sid,"cpu","test","RUNNING",json.dumps(source)))
            with x.store.lock(sid):
                with self.assertRaises(ValueError):x.recover(sid)
            report=x.recover(sid)
            self.assertEqual(report["result"]["reason_code"],"INTERRUPTED")
            self.assertEqual(x.attempts()[0]["state"],"BLOCKED")
            self.assertEqual(x.verify(sid),report)
            with self.assertRaises(ValueError):x.recover(sid)
    def test_resource_lock(self):
        with tempfile.TemporaryDirectory() as t:
            x=h.Suite(Path(t)/"registry")
            with x.store.lock(h.rc.LOCK_ID):
                with self.assertRaises(ValueError):x.run("cpu")
    def test_blender_missing_runtime(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);work=root/"work";work.mkdir()
            with self.assertRaises(OSError):h.blender_run(root,work,root/"missing","0"*64)
    def test_ai_rejects_nonlocal_response(self):
        with patch.object(h.av,"review",return_value={"provider":"chatgpt","integrity":"PASS"}):
            with self.assertRaises(ValueError):h.ai_result(Path("/unused"),"a"*32)
