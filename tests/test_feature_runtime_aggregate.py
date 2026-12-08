"""Local receipt and policy tests; mocked context never proves kernel enforcement."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hub.features import runtime_aggregate as a
from hub.features import runtime_probe as r


def fixture():
    return {"unit": a.UNIT, "pid": 123, "uid": 1000, "euid": 1000, "cap_eff": 0,
        "no_new_privs": "1", "limits": dict(a.LIMITS), "cpu": [100000, 100000],
        "network": ["lo"], "migration_writable": False, "child_groups": False, "members": [123]}


class Tests(unittest.TestCase):
    def test_policy(self):
        self.assertEqual(a.validate(fixture()), fixture())
        for key, value in (("unit", "/"), ("uid", 0), ("euid", 0), ("cap_eff", 1),
            ("no_new_privs", "0"), ("limits", {}), ("cpu", [200000, 100000]),
            ("network", ["eth0", "lo"]), ("migration_writable", True),
            ("child_groups", True), ("members", [123, 124])):
            with self.subTest(key=key):
                row = copy.deepcopy(fixture()); row[key] = value
                with self.assertRaises(RuntimeError): a.validate(row)

    def test_actual_outside_unit(self):
        if Path("/proc/self/cgroup").read_text().splitlines() == ["0::" + a.UNIT]:
            self.skipTest("hosted dedicated unit")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError): a.run(Path(d), "ok")
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_receipt_and_original_failure(self):
        with tempfile.TemporaryDirectory() as d, patch.object(a, "context", side_effect=[fixture() for _ in range(4)]):
            for mode, state in (("ok", "PASS"), ("exit", "FAIL")):
                row = a.run(Path(d), mode)
                case = Path(d) / row["case"]
                original = json.loads((case / "result.json").read_text())
                self.assertEqual(row["state"], state)
                self.assertEqual(row["runtime_sha256"], original["sha256"])
                self.assertFalse(original["aggregate_isolation_verified"])
                self.assertFalse(row["pressure_enforcement_tested_here"])
                self.assertFalse(row["execution_authorized"])
                self.assertEqual(row, json.loads((case / "aggregate.json").read_text()))
                self.assertEqual(row, r.seal({k:v for k,v in row.items() if k != "sha256"}))

    def test_context_drift(self):
        changed = fixture(); changed["cpu"] = [50000, 50000]
        with tempfile.TemporaryDirectory() as d, patch.object(a, "context", side_effect=[fixture(), changed]):
            with self.assertRaises(RuntimeError): a.run(Path(d), "ok")
            self.assertEqual(len(list(Path(d).glob("runtime-*/result.json"))), 1)
            self.assertEqual(list(Path(d).glob("runtime-*/aggregate.json")), [])

    def test_invalid_before_context(self):
        with tempfile.TemporaryDirectory() as d, patch.object(a, "context") as ctx:
            for mode, wall in (("shell", 2), ("ok", True), ("ok", 5)):
                with self.assertRaises(ValueError): a.run(Path(d), mode, wall)
            ctx.assert_not_called()
            self.assertEqual(list(Path(d).iterdir()), [])
