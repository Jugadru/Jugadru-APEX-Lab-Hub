"""Real subprocess stdio tests; no third-party MCP host or model calls."""
import json
import os
from pathlib import Path
import subprocess
import select
import sys
import tempfile
import unittest
from hub.features import mcp_public_policy as m

ROOT = Path(__file__).resolve().parents[1]
INIT = {"jsonrpc":"2.0","id":1,"method":"initialize",
        "params":{"protocolVersion":"2025-06-18","capabilities":{},
                  "clientInfo":{"name":"test","version":"1"}}}
READY = {"jsonrpc":"2.0","method":"notifications/initialized"}

def req(i, method, params=None):
    return {"jsonrpc":"2.0","id":i,"method":method,"params":params or {}}

def tool(i, name, args=None):
    return req(i,"tools/call",{"name":name,"arguments":{} if args is None else args})

def wire(*rows):
    return b"".join(json.dumps(r).encode()+b"\n" for r in rows)

class Tests(unittest.TestCase):
    def proc(self, raw, opt=True):
        cmd = [sys.executable,"-S","-B","-m","hub.features.mcp_public_policy"]
        if opt:
            cmd.append("--public-metadata-only")
        return subprocess.run(cmd,input=raw,cwd=ROOT,capture_output=True,timeout=5,
                              env={"PATH":os.defpath,"ACE_CANARY":"secret-canary-test"})

    def exchange(self,*rows):
        r=self.proc(wire(*rows))
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(r.stderr,b"")
        self.assertNotIn(b"secret-canary-test",r.stdout)
        return [json.loads(x) for x in r.stdout.splitlines()]

    def test_discovery(self):
        rows=self.exchange(INIT,READY,req(2,"tools/list"))
        self.assertEqual(rows[0]["result"]["protocolVersion"],m.VERSION)
        self.assertEqual(rows[1]["result"]["tools"],m.TOOLS)
        self.assertEqual(len(rows),2)

    def test_public_policy(self):
        r=self.exchange(INIT,READY,tool(2,"apex_public_capabilities"))[-1]["result"]
        self.assertEqual(r["structuredContent"],json.loads(r["content"][0]["text"]))
        self.assertEqual(r["structuredContent"]["supported_foundation_versions"],["0.1.0","0.2.1"])
        self.assertFalse(r["structuredContent"]["execution_authorized"])
        self.assertFalse(r["structuredContent"]["context_release_available_here"])

    def test_supported_and_unsupported(self):
        rows=self.exchange(INIT,READY,
            tool(2,"apex_foundation_compatibility",{"version":"0.2.1","capability":"foundation.validate"}),
            tool(3,"apex_foundation_compatibility",{"version":"0.8.0","capability":"foundation.validate"}),
            tool(4,"apex_foundation_compatibility",{"version":"0.2.1","capability":"unknown"}))
        a,b,c=[x["result"]["structuredContent"] for x in rows[1:]]
        self.assertTrue(a["version_supported"] and a["mapping_declared"])
        self.assertFalse(b["version_supported"])
        self.assertFalse(c["mapping_declared"])
        for x in (a,b,c):
            self.assertFalse(x["registry_verified"] or x["execution_authorized"])

    def test_preinit_and_notification(self):
        rows=self.exchange(req(2,"tools/list"),INIT,req(3,"tools/list"),READY,req(4,"tools/list"))
        self.assertEqual(rows[0]["error"]["code"],-32002)
        self.assertEqual(rows[2]["error"]["code"],-32002)
        self.assertIn("result",rows[3])

    def test_opt_in(self):
        self.assertNotEqual(self.proc(wire(INIT),False).returncode,0)

    def test_unknown_and_sensitive(self):
        rows=self.exchange(INIT,READY,*[tool(i,n) for i,n in enumerate(
            ["apex_context","shell","read_file","github_write","codex_exec"],2)])
        self.assertTrue(all(x["error"]["code"]==-32602 for x in rows[1:]))

    def test_schema_rejection(self):
        bad=[[],{"version":True,"capability":"foundation.validate"},
             {"version":"0.2.1","capability":"../secret"},
             {"version":"0.2.1","capability":"foundation.validate","path":"/tmp"},
             {"version":"0.2.1\n","capability":"foundation.validate"},
             {"version":"0.2.1","capability":"x"*81}]
        rows=self.exchange(INIT,READY,*[tool(i,"apex_foundation_compatibility",x)
                                      for i,x in enumerate(bad,2)])
        self.assertTrue(all(x["error"]["code"]==-32602 for x in rows[1:]))

    def test_no_files_or_env(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"canary";p.write_text("private-canary")
            rows=self.exchange(INIT,READY,tool(2,"apex_public_capabilities",{"path":str(p)}),
                               req(3,"resources/read",{"uri":p.as_uri()}))
            self.assertEqual(rows[1]["error"]["code"],-32602)
            self.assertEqual(rows[2]["error"]["code"],-32601)
            self.assertEqual(p.read_text(),"private-canary")
            self.assertNotIn("private-canary",json.dumps(rows))

    def test_duplicate_id_and_parse(self):
        r=self.proc(wire(INIT,READY,req(2,"ping"),req(2,"ping"))+
                    b'{"jsonrpc":"2.0","method":"ping","method":"ping","id":3}\n'+
                    b'{"jsonrpc":"2.0","method":"ping","id":4,"params":{"x":1e400}}\n')
        rows=[json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual([x["error"]["code"] for x in rows[2:]],[-32600,-32700,-32700])

    def test_framing_limits(self):
        self.assertEqual(self.proc(b"x"*(m.MAX_LINE+1)).stdout,b"")
        self.assertEqual(self.proc(wire(INIT).rstrip(b"\n")).stdout,b"")
        rows=self.exchange(INIT,READY,*[req(i,"ping") for i in range(2,42)])
        self.assertEqual(len(rows),m.MAX_MESSAGES-1)

    def test_interactive_flush(self):
        cmd=[sys.executable,"-S","-B","-m","hub.features.mcp_public_policy","--public-metadata-only"]
        with subprocess.Popen(cmd,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as p:
            try:
                for messages in ((INIT,), (READY,req(2,"tools/list")),
                                 (tool(3,"apex_public_capabilities"),)):
                    p.stdin.write(wire(*messages));p.stdin.flush()
                    self.assertTrue(select.select([p.stdout],[],[],3)[0])
                    row=json.loads(p.stdout.readline())
                    self.assertIn("result",row)
                p.stdin.close()
                self.assertEqual(p.wait(timeout=3),0)
            finally:
                if p.poll() is None:
                    p.kill()

    def test_protocol_negotiation(self):
        x=dict(INIT,params=dict(INIT["params"],protocolVersion="2025-11-25"))
        self.assertEqual(self.exchange(x)[0]["result"]["protocolVersion"],m.VERSION)

if __name__ == "__main__":
    unittest.main()
