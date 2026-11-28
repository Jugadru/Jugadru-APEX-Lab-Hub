"""Real local subprocess/CLI integration with fixture executable, not a real LLM."""
import json,os,pathlib,subprocess,sys
from hub.ai_gateway import Advisory
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
source=json.loads((root/"hub-smoke/knowledge/report.json").read_text())["evidence"][0]
h=Advisory(root/"local-ai-state")
fixture=root/"local-ai-fixture";fixture.mkdir()
exe=fixture/"llama-completion"
exe.write_text("#!/usr/bin/python3\nimport sys\nassert '--offline' in sys.argv\nprint('Synthetic local inference fixture; no LLM.')\n");exe.chmod(0o700)
model=fixture/"synthetic.gguf";model.write_bytes(b"GGUFsynthetic")
manifest=fixture/"request.json"
manifest.write_text(json.dumps({"schema":1,"department":"software","provider":"local_ai","goal":"review_evidence","evidence_ids":[source["id"]]}))
def cli(*args):
    return subprocess.run([sys.executable,"-B","-m","hub.ai_gateway","--registry",str(h.store.root),*args],capture_output=True,text=True,timeout=30)
files=["--runtime",str(exe),"--model",str(model)]
r=cli("local-propose",str(manifest),"--source",str(root/"knowledge-state"),"--profile","cpu",*files);r.check_returncode()
p=json.loads(r.stdout);args=[p["id"],"--plan-sha256",p["plan_sha256"]]
assert cli("local-run",*args,*files,"--trusted-runtime").returncode==2
cli("approve",*args).check_returncode()
r=cli("local-run",*args,*files,"--trusted-runtime");r.check_returncode()
v=json.loads(r.stdout)
assert v["state"]=="RECORDED" and v["local_run"]["status"]=="PASS" and not v["advisory"]["execution_authorized"]
assert cli("local-run",*args,*files,"--trusted-runtime").returncode==2
out=root/"hub-smoke/local-ai";out.mkdir()
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","runtime_origin":"synthetic executable",
    "real_model_inference":"NOT_RUN","physical_gpu":"NOT_RUN","local_run":v["local_run"],"replay_rejected":True},indent=2))
print("REAL_LOCAL_AI_ADAPTER_PASS",sha,p["id"],"SYNTHETIC_EXECUTABLE")
