"""Synthetic comparator controls; the real pinned CI trace is not synthesized."""
import unittest
from unittest.mock import patch
from hub import full_race_baseline as p, gateway as g
from test_full_race_review import fixture

class FullRaceBaselineTests(unittest.TestCase):
    def inputs(self):
        v=fixture("render")
        v.update(schema=2)
        v["telemetry"]={"pid":12,"start_ticks":42,"start_uptime_ms":1000,"end_uptime_ms":1100,
            "memory_samples":[{"elapsed_usec":0,"rss_kib":100,"hwm_kib":120,"engine_video_memory_bytes":0},
                              {"elapsed_usec":100000,"rss_kib":110,"hwm_kib":140,"engine_video_memory_bytes":1000}],
            "sync_checked":11,"sync_mismatches":0,"world_draw_frames":11}
        pin=dict(p.PIN)
        for k in ("ticks","elapsed_usec","initial_hash","command_hash","last_hash","final_state_hash"):
            pin[k]=v[k]
        finish={**p.FINISH,"last_hash":v["last_hash"],"ticks":v["ticks"]}
        b={**pin,"hashes":v["hashes"][:],"finish":finish,"memory_observation":{}}
        b["report_sha256"]=g.sha_json(b)
        return b,v,pin,finish
    def test_pair_and_divergence(self):
        b,v,pin,finish=self.inputs()
        with patch.multiple(p,PIN=pin,FINISH=finish,REPORT_SHA256=b["report_sha256"]):
            out=p.compare(b,v)
            self.assertEqual(out["sporting_trace_comparison"],"PASS")
            self.assertEqual(out["review_status"],"OBSERVED")
            self.assertFalse(out["promotion_authorized"])
            v["hashes"][7]="d"*64
            out=p.compare(b,v)
            self.assertEqual(out["first_divergent_tick"],8)
            self.assertEqual(out["review_status"],"FAIL")
    def test_pinned_digest_rejects_fabricated_reference(self):
        b,v,pin,finish=self.inputs()
        with self.assertRaises(ValueError):p.compare(b,v)
        with patch.multiple(p,PIN=pin,FINISH=finish,REPORT_SHA256=b["report_sha256"]):
            b["hashes"][0]="e"*64
            b.pop("report_sha256");b["report_sha256"]=g.sha_json(b)
            with self.assertRaises(ValueError):p.compare(b,v)
    def test_match_does_not_hide_handoff_failure(self):
        b,v,pin,finish=self.inputs()
        with patch.multiple(p,PIN=pin,FINISH=finish,REPORT_SHA256=b["report_sha256"]):
            v["telemetry"]["sync_mismatches"]=1
            out=p.compare(b,v)
            self.assertEqual(out["sporting_trace_comparison"],"PASS")
            self.assertEqual(out["review_status"],"FAIL")
            v["telemetry"]["sync_mismatches"]=0
            v["telemetry"]["memory_samples"][0]["rss_kib"]=-1
            self.assertEqual(p.compare(b,v)["review_status"],"INCONCLUSIVE")
