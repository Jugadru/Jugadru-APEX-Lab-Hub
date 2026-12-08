"""Regression: direct observations must share Development's scope policy."""
import unittest
from hub.features import github_preflight as m
from hub.development import scope

class ScopePolicyTests(unittest.TestCase):
    def test_direct_protected_scope_before_api(self):
        for path in ("hub/ci_receipt.py", "hub/development.py", "hub/registry.py",
                     ".github/workflows/hub-ci.yml", "AGENTS.md", "../outside"):
            with self.subTest(path=path):
                calls=[]
                def reader(route):
                    calls.append(route)
                    raise AssertionError("API called before scope rejection")
                with self.assertRaises(ValueError):
                    m.observe(reader, "a"*40, "b"*40, "feature/test", [path])
                self.assertEqual(calls, [])

    def test_allowed_scope_reaches_reader(self):
        calls=[]
        def reader(route):
            calls.append(route)
            return {"ref":"refs/heads/main","object":{"type":"commit","sha":"c"*40}}
        self.assertEqual(scope(["hub/features/example.py"]),["hub/features/example.py"])
        with self.assertRaisesRegex(ValueError,"stale refs"):
            m.observe(reader,"a"*40,"b"*40,"feature/test",["hub/features/example.py"])
        self.assertEqual(calls,["/git/ref/heads/main"])
