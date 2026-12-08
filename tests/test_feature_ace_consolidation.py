"""Coexistence and fail-closed contracts for the independent ACE modules.
No live model, remote GitHub, private repository, or release authority.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from hub import codex_exec_receipt as codex
from hub import foundation
from hub.features import github_preflight as preflight
from hub.features import runtime_probe as runtime

ROOT = Path(__file__).resolve().parents[1]


def trace(payload):
    events = [{"type":"thread.started", "thread_id":"synthetic-ace"},
              {"type":"turn.started"},
              {"type":"item.completed", "item":{"id":"a", "type":"agent_message",
                "text":json.dumps(payload, ensure_ascii=False)}},
              {"type":"turn.completed"}]
    return ("\n".join(json.dumps(x, ensure_ascii=False) for x in events)+"\n").encode()


class ConsolidationTests(unittest.TestCase):
    def test_runtime_and_mcp_metadata_as_inert_codex_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            receipt = runtime.run(root, "ok")
            self.assertEqual(receipt["state"], "PASS")
            case = root / receipt["case"]
            self.assertEqual(receipt["log_sha256"], hashlib.sha256((case/"worker.log").read_bytes()).hexdigest())
            requests = [
                {"jsonrpc":"2.0","id":1,"method":"initialize","params":{
                    "protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1"}}},
                {"jsonrpc":"2.0","method":"notifications/initialized","params":{"_meta":{"test":True}}},
                {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"apex_public_capabilities","arguments":{}}}]
            p = subprocess.run([sys.executable,"-S","-B","-m","hub.features.mcp_public_policy","--public-metadata-only"],
                input="".join(json.dumps(x)+"\n" for x in requests), text=True, cwd=ROOT,
                env={"PATH":os.defpath},capture_output=True,timeout=5,check=True)
            self.assertEqual(p.stderr, "")
            policy = json.loads(p.stdout.splitlines()[-1])["result"]["structuredContent"]
            self.assertEqual(policy["supported_foundation_versions"], sorted(foundation.VERSIONS))
            self.assertFalse(policy["execution_authorized"])
            self.assertFalse(policy["context_release_available_here"])
            payload={"runtime":receipt,"policy":policy,"note":"synthetic\u2028evidence"}
            raw=trace(payload)
            observed, parsed=codex.reviewed(raw,0,hashlib.sha256(raw).hexdigest())
            self.assertEqual(parsed,payload)
            self.assertFalse(observed["execution_authorized"])
            self.assertFalse(observed["model_identity_verified"])
            self.assertFalse(observed["cost_verified"])
            # Evidence is not a Builder response and must not be sent to intake.
            self.assertNotIn("edits",parsed)

    def test_protected_git_scope_stays_denied_after_runtime_success(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(runtime.run(Path(d),"ok")["state"],"PASS")
            calls=[]
            def reader(path):
                calls.append(path)
                raise AssertionError("protected scope must not reach reader")
            with self.assertRaises(ValueError):
                preflight.observe(reader,"a"*40,"b"*40,"feature/ace-fixture",["hub/ci_receipt.py"])
            self.assertEqual(calls,[])

    def test_failed_runtime_cannot_be_relabelled_by_trace_parser(self):
        with tempfile.TemporaryDirectory() as d:
            failed=runtime.run(Path(d),"exit")
            self.assertEqual(failed["state"],"FAIL")
            raw=trace({"runtime":failed})
            receipt, payload=codex.inspect(raw,0)
            self.assertEqual(payload["runtime"]["state"],"FAIL")
            self.assertEqual(receipt["status"],"TRACE_ACCEPTED")
            self.assertFalse(receipt["execution_authorized"])
            with self.assertRaises(ValueError):
                codex.inspect(raw,failed["exit"])
