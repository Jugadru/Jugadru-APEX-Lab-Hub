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
