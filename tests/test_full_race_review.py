"""Synthetic receipt controls only, not native race execution."""
import copy
import unittest
from hub import full_race_review as r

def fixture(mode):
    render=mode=="render"
    return {"schema":1,"mode":mode,"track":"ITA","laps":53,"seed":660,"fixture":"stock_ui_v1","speed_requested":32,
        "explicit_3d":True,"finished":True,"ticks":24,"initial_hash":"a"*64,"command_hash":"b"*64,
        "last_hash":"c"*64,"final_state_hash":"c"*64,"hashes":["c"*64]*24,"elapsed_usec":100000,
        "frames":[[10000,i*2,50] for i in range(1,11)] if render else [],"first_draw_tick":0 if render else -1,
        "viewport":[1920,1080],"world_viewport":[1200,800],"godot_version":[4,7,2],"display":"X11" if render else "headless",
        "renderer":"forward_plus","adapter":"fixture","vendor":"fixture"}

class FullRaceReviewTests(unittest.TestCase):
    def test_pair_and_metrics(self):
        b,v=fixture("headless"),fixture("render")
        out=r.compare(b,v)
        self.assertEqual(out["sporting_trace_comparison"],"PASS")
        self.assertEqual(out["render_observation"]["observed_frame_loop_fps"],100)
        self.assertEqual(out["render_observation"]["p95_frame_usec"],10000)
        self.assertFalse(out["physical_gpu_verified"]);self.assertEqual(out["performance_acceptance"],"NOT_RUN")
    def test_first_tick_divergence_not_just_last_hash(self):
        b,v=fixture("headless"),fixture("render")
        v["hashes"][7]="d"*64
        self.assertEqual(r.compare(b,v)["first_divergent_tick"],8)
        self.assertEqual(r.compare(b,v)["sporting_trace_comparison"],"FAIL")
        v=fixture("render");v["final_state_hash"]="e"*64
        self.assertEqual(r.compare(b,v)["sporting_trace_comparison"],"FAIL")
    def test_telemetry_observation_and_negative_controls(self):
        b,v=fixture("headless"),fixture("render")
        samples=[{"elapsed_usec":0,"rss_kib":100,"hwm_kib":120,"engine_video_memory_bytes":0},
                 {"elapsed_usec":100000,"rss_kib":110,"hwm_kib":140,"engine_video_memory_bytes":2000}]
        for x in (b,v):
            x["schema"]=2;x["telemetry"]={"pid":12,"start_ticks":42,"start_uptime_ms":1000,"end_uptime_ms":1100,
                "memory_samples":copy.deepcopy(samples),"sync_checked":0,"sync_mismatches":0,"world_draw_frames":0}
        v["telemetry"].update(sync_checked=11,world_draw_frames=11)
        result=r.compare(b,v)
        self.assertEqual(result["render_telemetry"]["sync_observation"],"OBSERVED")
        self.assertEqual(result["render_telemetry"]["peak_observed_hwm_kib"],140)
        self.assertEqual(result["headless_telemetry"]["sync_observation"],"NOT_RUN")
        self.assertFalse(result["physical_gpu_verified"])
        v["telemetry"]["sync_mismatches"]=1
        self.assertEqual(r.compare(b,v)["render_telemetry"]["sync_observation"],"FAIL")
        v["telemetry"]["memory_samples"][0]["rss_kib"]=-1
        self.assertEqual(r.compare(b,v)["render_telemetry"]["status"],"INCONCLUSIVE")
        v["telemetry"]["world_draw_frames"]=12
        with self.assertRaises(ValueError):r.compare(b,v)
        with self.assertRaises(ValueError):r.compare(fixture("headless"),v)

    def test_negative_controls(self):
        b,v=fixture("headless"),fixture("render")
        for k,x in (("finished",False),("laps",3),("explicit_3d",False),("viewport",[1600,900]),
                    ("display","headless"),("renderer","gl_compatibility"),("initial_hash","d"*64),
                    ("frames",[[10000,0,0]]*10),("frames",[[10000,0,50]]*2)):
            with self.subTest(field=k),self.assertRaises(ValueError):r.compare(b,{**v,k:x})
        bad=copy.deepcopy(v);bad["frames"][2][1]=0
        with self.assertRaises(ValueError):r.compare(b,bad)
