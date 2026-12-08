"""Real Bridge/Builder contract integration; pending full-suite execution."""
import hashlib
import json
import unittest
import test_codex_bridge
from hub import codex_exec_receipt as m, orchestrator as o

class ExecReceiptIntegration(unittest.TestCase):
    def test_reviewed_trace_to_proposal(self):
        fixture = test_codex_bridge.CodexBridgeTests("test_unapproved_builder_handoff")
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        response = fixture.release()
        events = [{"type": "thread.started", "thread_id": "synthetic"},
                  {"type": "turn.started"},
                  {"type": "item.completed", "item": {"id": "x", "type": "agent_message",
                   "text": json.dumps(response)}},
                  {"type": "turn.completed"}]
        raw = ("\n".join(json.dumps(x) for x in events)+"\n").encode()
        digest = hashlib.sha256(raw).hexdigest()
        with self.assertRaises(ValueError):
            m.intake(fixture.h, fixture.id, fixture.digest, raw, 0, "0"*64)
        self.assertEqual(fixture.h.get(fixture.id)["state"], "RELEASED")
        out = m.intake(fixture.h, fixture.id, fixture.digest, raw, 0, digest)
        self.assertEqual(out["bridge_state"], "IMPORTED")
        candidate = fixture.h.builder.get(out["builder_id"])
        self.assertEqual(candidate["state"], "PROPOSED")
        self.assertEqual(candidate["attempts"], 0)
        with self.assertRaises(ValueError):
            m.intake(fixture.h, fixture.id, fixture.digest, raw, 0, digest)
        self.assertEqual(o.git(fixture.src, "rev-parse", "HEAD"), fixture.sha)
