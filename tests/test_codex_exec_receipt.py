"""Synthetic protocol controls; no authenticated model calls."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from hub import codex_exec_receipt as m

RESPONSE = {"schema": 1, "case_id": "case", "plan_sha256": "a"*64,
            "development_sha256": "b"*64, "edits": []}
START = {"type": "thread.started", "thread_id": "synthetic"}
TURN = {"type": "turn.started"}
END = {"type": "turn.completed"}
MSG = {"type": "item.completed", "item": {"id": "x", "type": "agent_message",
                                        "text": json.dumps(RESPONSE)}}

def stream(*events):
    return ("\n".join(json.dumps(e) for e in events)+"\n").encode()

class Spy:
    def __init__(self):
        self.calls = []
    def intake(self, *args):
        self.calls.append(args)
        return {"state": "IMPORTED", "builder_id": "synthetic"}

class ReceiptTests(unittest.TestCase):
    def test_valid(self):
        receipt, response = m.inspect(stream(START, TURN, MSG, END), 0)
        self.assertEqual(response, RESPONSE)
        self.assertFalse(receipt["model_identity_verified"])
        self.assertFalse(receipt["cost_verified"])
    def test_reasoning(self):
        events = [{"type": "item."+s, "item": {"id": "r", "type": "reasoning"}}
                  for s in ("started", "updated", "completed")]
        self.assertEqual(m.inspect(stream(START, TURN, *events, MSG, END), 0)[1], RESPONSE)
    def test_nonzero(self):
        for exit_code in (1, -9, False):
            with self.assertRaises(ValueError):
                m.inspect(stream(START, TURN, MSG, END), exit_code)
    def test_incomplete(self):
        with self.assertRaises(ValueError):
            m.inspect(stream(START, TURN, MSG), 0)
    def test_failure(self):
        for kind in ("error", "turn.failed", "unknown"):
            with self.assertRaises(ValueError):
                m.inspect(stream(START, TURN, MSG, {"type": kind}, END), 0)
    def test_tools_denied(self):
        for kind in ("command_execution", "file_change", "mcp_tool_call", "web_search"):
            with self.assertRaises(ValueError):
                m.inspect(stream(START, TURN, {"type": "item.started",
                          "item": {"id": "tool", "type": kind}}, MSG, END), 0)
    def test_duplicate_and_extra_turn(self):
        for events in ((START, TURN, MSG, MSG, END), (START, TURN, MSG, END, TURN)):
            with self.assertRaises(ValueError):
                m.inspect(stream(*events), 0)
    def test_unbound_update(self):
        with self.assertRaises(ValueError):
            m.inspect(stream(START, TURN, {"type":"item.updated",
                      "item":{"id":"r","type":"reasoning"}}, MSG, END), 0)
    def test_duplicate_json(self):
        with self.assertRaises(ValueError):
            m.inspect(b'{"type":"thread.started","type":"thread.started"}\n', 0)
    def test_invalid_response(self):
        for text in ("[]", "not json", '{"x":NaN}', '{"x":1e400}', '{"x":1,"x":2}'):
            with self.assertRaises(ValueError):
                m.inspect(stream(START, TURN, {"type":"item.completed",
                          "item":{"id":"x","type":"agent_message","text":text}}, END), 0)
    def test_limits(self):
        with self.assertRaises(ValueError):
            m.inspect(b"x"*(m.MAX_TRACE+1), 0)
    def test_review_binding(self):
        spy = Spy()
        raw = stream(START, TURN, MSG, END)
        with self.assertRaises(ValueError):
            m.intake(spy, "case", "a"*64, raw, 0, "0"*64)
        self.assertEqual(spy.calls, [])
        out = m.intake(spy, "case", "a"*64, raw, 0, hashlib.sha256(raw).hexdigest())
        self.assertEqual(spy.calls, [("case", "a"*64, RESPONSE)])
        self.assertEqual(out["bridge_state"], "IMPORTED")
    def test_cli_subprocess(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"trace.jsonl"
            f.write_bytes(stream(START, TURN, MSG, END))
            cmd = [sys.executable, "-S", "-m", "hub.codex_exec_receipt",
                   "inspect", str(f), "--host-exit"]
            for code, expected in (("0", 0), ("1", 2)):
                r = subprocess.run(cmd+[code], capture_output=True, timeout=5)
                self.assertEqual(r.returncode, expected, r.stderr)
                self.assertNotIn("development_sha256", r.stdout.decode())
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"trace"
            f.write_bytes(b"test")
            link = Path(d)/"link"
            link.symlink_to(f)
            with self.assertRaises(OSError):
                m.read_trace(link)
