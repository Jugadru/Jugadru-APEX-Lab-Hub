"""Synthetic acceptance controls; no host load or cgroup writes in CI."""
import hashlib
import json
import unittest
from unittest.mock import patch
from hub import cpu_enforcement_probe as p

class CPUEnforcementTests(unittest.TestCase):
    def test_classification(self):
        delta={"usage_usec":760000,"nr_periods":60,"nr_throttled":55,"throttled_usec":2000000}
        args=(12500,50000,3000000,750000)
        self.assertEqual(p.assess(*args,delta,True,True)["status"],"PASS")
        self.assertEqual(p.assess(*args,{**delta,"nr_throttled":0},True,True)["status"],"INCONCLUSIVE")
        self.assertEqual(p.assess(*args,delta,False,True)["status"],"INCONCLUSIVE")
        self.assertEqual(p.assess(*args,delta,True,False)["status"],"INCONCLUSIVE")
        self.assertEqual(p.assess(12500,50000,3000000,1200000,{**delta,"usage_usec":1200000},True,True)["status"],"FAIL")
        self.assertEqual(p.assess(*args,{**delta,"usage_usec":-1},True,True)["status"],"INCONCLUSIVE")
        self.assertEqual(p.assess(12500,50000,3000000,100000,delta,True,True)["status"],"INCONCLUSIVE")
    def test_no_execution_without_opt_in(self):
        with patch.object(p.d,"read",side_effect=AssertionError("unexpected read")):
            report=p.observe(12500,50000)
        self.assertEqual(report["status"],"NOT_RUN")
        self.assertFalse(report["hardware_isolation_verified"])
        digest=report.pop("report_sha256")
        self.assertEqual(digest,hashlib.sha256(json.dumps(report,sort_keys=True,separators=(",",":")).encode()).hexdigest())
        for quota,period in ((50000,50000),(0,50000),(12500,0),(1000,1000000)):
            with self.assertRaises(ValueError):p.observe(quota,period)
    def test_blocked_preflight_does_not_generate_load(self):
        with patch.object(p.d,"read",side_effect=OSError("fixture")),patch.object(p.time,"process_time_ns",side_effect=AssertionError("load attempted")):
            report=p.observe(12500,50000,True)
        self.assertEqual(report["status"],"BLOCKED")
        self.assertNotIn("process_cpu_usec",report)
