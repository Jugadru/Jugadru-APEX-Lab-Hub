"""Real CLI and Builder proposal; synthetic response, no model or execution."""
import json,os,pathlib,subprocess,sys
from hub.codex_bridge import Bridge
from hub.gateway import sha_json
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
h=Bridge(root/"codex-bridge-state")
path="hub/features/codex_demo_smoke.py"
d=h.dev.create("Synthetic Codex task",sha,[path])
h.dev.audit(d["id"],pathlib.Path.cwd());h.dev.plan(d["id"],"Add bounded demo only")
def cli(mode,*args):
    return subprocess.run([sys.executable,"-B","-m","hub.codex_bridge","--registry",str(h.store.root),mode,*args],
        capture_output=True,text=True,timeout=20)
r=cli("prepare",d["id"],"--checkout",str(pathlib.Path.cwd()));r.check_returncode()
p=json.loads(r.stdout)
args=[p["id"],"--plan-sha256",p["plan_sha256"]]
assert cli("export",*args).returncode==2
cli("approve",*args).check_returncode()
r=cli("export",*args);r.check_returncode();packet=json.loads(r.stdout)
assert cli("export",*args).returncode==2
out=root/"hub-smoke/codex-bridge";out.mkdir()
response=out/"synthetic-response.json"
raw={**packet["response_template"],"edits":[{"path":path,"expected_blob":None,"content":"def demo():\n return 1\n"}]}
response.write_text(json.dumps({**raw,"plan_sha256":"0"*64}))
assert cli("import",*args,str(response)).returncode==2
response.write_text(json.dumps(raw))
r=cli("import",*args,str(response));r.check_returncode()
v=json.loads(r.stdout);q=h.builder.get(v["builder_id"])
assert v["state"]=="IMPORTED" and q["state"]=="PROPOSED" and q["attempts"]==0
assert cli("import",*args,str(response)).returncode==2
assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==sha
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","response_origin":"synthetic",
    "model_exchange":"NOT_RUN","execution":"NOT_RUN","packet_sha256":sha_json(packet),
    "response_sha256":sha_json(raw),"builder_state":q["state"],"replay_rejected":True},indent=2))
print("REAL_CODEX_BRIDGE_CLI_PASS",sha,p["id"],"SYNTHETIC_RESPONSE")
