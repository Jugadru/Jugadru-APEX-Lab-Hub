import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from hub import resource_diagnostics as d

class ResourceDiagnosticsTests(unittest.TestCase):
    def test_mount_subroot_and_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "with space"
            group = mount / "child"
            group.mkdir(parents=True)
            (group / "cgroup.procs").write_text("123\n456\n")
            line = "1 2 0:1 /user.slice " + str(mount).replace(" ", r"\040") + " rw - cgroup2 cgroup rw"
            self.assertEqual(d.locate("0::/user.slice/child", line, 123), (group, mount, False))
            with self.assertRaises(ValueError):
                d.locate("0::/user.slice/child", line, 999)
            with self.assertRaises(ValueError):
                d.locate("0::/user.slice/../child", line, 123)

    def test_quota_and_group_counters(self):
        self.assertEqual(d.parse("cpu.max", "25000 50000"), {"quota_usec": 25000, "period_usec": 50000})
        self.assertEqual(d.parse("cpu.max", "max 100000")["quota_usec"], None)
        self.assertEqual(d.parse("memory.max", "max"), "max")
        with self.assertRaises(ValueError):
            d.parse("cpu.max", "500 0")
        with self.assertRaises(ValueError):
            d.parse("cpu.stat", "nr_throttled 2\nnr_throttled 3")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            group = base / "child"
            group.mkdir()
            (group / "cpu.stat").write_text("usage_usec 20\nnr_throttled 2\n")
            before = d.snapshot(group, base)
            (group / "cpu.stat").write_text("usage_usec 40\nnr_throttled 3\n")
            after = d.snapshot(group, base)
            delta = d.deltas(before, after)
            self.assertEqual(delta[0]["counter_deltas"]["cpu.stat"], {"usage_usec": 20, "nr_throttled": 1})
            self.assertIsNone(delta[1]["counter_deltas"]["cpu.stat"])
            self.assertIsNone(d.deltas(after, before)[0]["counter_deltas"]["cpu.stat"])

    def test_visible_ancestor_bounds_and_partial_values(self):
        def row(**kw):
            return {"values": {**{name:None for name in d.FILES},**kw}}
        leaf=row(**{"cpu.max":{"quota_usec":50000,"period_usec":100000},
                    "memory.max":1000,"memory.current":700,"memory.swap.max":0,"memory.swap.current":0,
                    "pids.max":100,"pids.current":5})
        parent=row(**{"cpu.max":{"quota_usec":20000,"period_usec":100000},
                    "memory.max":2000,"memory.current":1900,"memory.swap.max":"max",
                    "pids.max":200,"pids.current":199})
        report={"status":"OBSERVED","configuration_changed":False,"affinity_threads":4,
                "scheduler_policy":0,"groups":[leaf,parent]}
        limits=d.visible_limits(report)
        self.assertEqual(limits["cpu"]["observed_upper_bound_cores"],.2)
        self.assertEqual(limits["memory"]["visible_cap"],1000)
        self.assertEqual(limits["memory"]["visible_headroom"],100)
        self.assertEqual(limits["swap"]["visible_headroom"],0)
        self.assertEqual(limits["tasks"]["visible_headroom"],1)
        self.assertEqual(limits["enforcement"],"NOT_VERIFIED")
        parent["values"]["memory.current"]=None
        limits=d.visible_limits(report)
        self.assertTrue(limits["memory"]["finite_cap_without_usage"])
        self.assertEqual(limits["memory"]["status"],"INCONCLUSIVE")
        parent["values"]["memory.max"]=None
        self.assertEqual(d.visible_limits(report)["memory"]["status"],"PARTIAL")
        report["configuration_changed"]=True
        self.assertIsNone(d.visible_limits(report)["memory"]["visible_headroom"])
        self.assertFalse(d.visible_limits(report)["membership_observed"])

    def test_live_read_only_observation(self):
        report = d.observe()
        digest = report.pop("report_sha256")
        self.assertEqual(digest, hashlib.sha256(json.dumps(report, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True).encode()).hexdigest())
        self.assertIn(report["status"], {"OBSERVED", "INCONCLUSIVE", "BLOCKED"})
        self.assertEqual(report["enforcement"], "NOT_VERIFIED")
        self.assertIsNone(report["counter_deltas"])
        self.assertNotIn("/sys/fs/cgroup", json.dumps(report))
        self.assertNotIn("/proc/self", json.dumps(report))
        with self.assertRaises(ValueError):
            d.observe(11)

if __name__ == "__main__":
    unittest.main()
