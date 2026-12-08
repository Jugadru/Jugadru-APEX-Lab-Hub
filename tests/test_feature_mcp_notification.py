"""Wire regression for MCP initialized notification metadata."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "fixture", "version": "1"}}}
NOTIFY = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}

class NotificationTests(unittest.TestCase):
    def exchange(self, *messages):
        raw = "".join(json.dumps(x)+"\n" for x in messages)
        cmd = [sys.executable, "-S", "-B", "-m", "hub.features.mcp_public_policy",
               "--public-metadata-only"]
        p = subprocess.run(cmd, input=raw, text=True, cwd=ROOT,
                           capture_output=True, timeout=5, check=True)
        self.assertEqual(p.stderr, "")
        return [json.loads(line) for line in p.stdout.splitlines()]

    def test_metadata_notification_ready(self):
        rows = self.exchange(INIT, dict(NOTIFY, params={"_meta": {"fixture": "canary"}}), LIST)
        self.assertEqual(len(rows), 2)
        self.assertIn("result", rows[-1])
        self.assertNotIn("canary", json.dumps(rows))

    def test_plain_and_empty_notification(self):
        for notice in (NOTIFY, dict(NOTIFY, params={})):
            rows = self.exchange(INIT, notice, LIST)
            self.assertIn("result", rows[-1])

    def test_malformed_notification_does_not_unlock(self):
        for params in ({"_meta": []}, {"execute": True}, [], None):
            with self.subTest(params=params):
                rows = self.exchange(INIT, dict(NOTIFY, params=params), LIST)
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[-1]["error"]["code"], -32002)

    def test_notification_before_initialize_does_not_unlock(self):
        rows = self.exchange(NOTIFY, INIT, LIST)
        self.assertEqual(rows[-1]["error"]["code"], -32002)
