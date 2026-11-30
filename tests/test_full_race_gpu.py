"""Synthetic GPU attribution tests; no GPU or workload in CI."""
import copy
import unittest
from hub import full_race_gpu as p
from hub import gateway as g
from tests.test_full_race_review import fixture

class FullRaceGPUTests(unittest.TestCase):
    def data(self):
        v=fixture("render");v.update(schema=2,adapter="NVIDIA GeForce GTX 1650",vendor="NVIDIA")
        v["telemetry"]={"pid":12,"start_ticks":42,"start_uptime_ms":10000,"end_uptime_ms":20000,
            "memory_samples":[{"elapsed_usec":0,"rss_kib":100,"hwm_kib":120,"engine_video_memory_bytes":0}],
            "sync_checked":11,"sync_mismatches":0,"world_draw_frames":11}
        ident={"pid":12,"start_ticks":42}
        dev={"index":0,"pci_bus_id":"00000000:01:00.0"}
        sample={"begin_ms":11000,"end_ms":13000,"devices":[{"name":v["adapter"],"pci_bus_id":dev["pci_bus_id"],"vram_used_mib":800}],
            "pmon":{"identity":ident.copy(),"device":dev,"interval_seconds":1.2,"binding":p.BINDING,
            "samples":[{"time":"12:00:01","type":"G","sm_pct":40,"memory_activity_pct":20,"framebuffer_mb":600}]}}
        obs={"schema":1,"runtime_sha256":"a"*64,"identity":ident.copy(),"attempts":1,"samples":[sample],"scope":"fixture"}
        return v,obs
    def sign(self,obs):
        obs.pop("report_sha256",None);obs["report_sha256"]=g.sha_json(obs);return obs
    def test_same_pid_and_in_window(self):
        v,obs=self.data();r=p.review(v,self.sign(obs),"a"*64)
        self.assertEqual(r["status"],"OBSERVED")
        self.assertEqual(r["process"]["peak_framebuffer_mb"],600)
        self.assertFalse(r["hardware_isolation_verified"])
        self.assertFalse(r["promotion_authorized"])
    def test_outside_window_and_missing_metrics(self):
        v,obs=self.data();obs["samples"][0]["begin_ms"]=9000
        self.assertEqual(p.review(v,self.sign(obs),"a"*64)["status"],"INCONCLUSIVE")
        v,obs=self.data();obs["samples"][0]["pmon"]["samples"][0]["framebuffer_mb"]=None
        self.assertEqual(p.review(v,self.sign(obs),"a"*64)["status"],"INCONCLUSIVE")
    def test_identity_digest_and_wrong_adapter(self):
        v,obs=self.data();self.sign(obs);obs["identity"]["start_ticks"]=43
        with self.assertRaises(ValueError):p.review(v,obs,"a"*64)
        with self.assertRaises(ValueError):p.review(v,self.sign(obs),"a"*64)
        v,obs=self.data();v["adapter"]="llvmpipe"
        self.assertEqual(p.review(v,self.sign(obs),"a"*64)["status"],"INCONCLUSIVE")
