"""Actual resource observation and persisted admission receipt from previous local fixture."""
import json,os,pathlib,subprocess,sys
root=pathlib.Path(os.environ["RUNNER_TEMP"])
sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
state=root/"cross-agent-fixture/state"
out=root/"hub-smoke/resource-control";out.mkdir()
before=(state/"registry.sqlite3").read_bytes()
r=subprocess.run([sys.executable,"-B","-m","hub.resource_control","--registry",str(state)],capture_output=True,text=True,timeout=20)
r.check_returncode();v=json.loads(r.stdout)
assert v["policy"]["hub_paid_api_budget"]==0 and v["policy"]["paid_and_remote_provider_routes_disabled"]
assert v["snapshot"]["cpu"]["status"]=="OBSERVED" and v["snapshot"]["ram"]["status"]=="OBSERVED"
assert v["usage"]["claims_last_24h"]==1 and v["usage"]["active_local_cases"]==0
assert len(v["recent_local_cases"])==1 and v["recent_local_cases"][0]["admission_sha256"]
assert (state/"registry.sqlite3").read_bytes()==before
(out/"report.json").write_text(json.dumps({"revision":sha,"status":"PASS","resource_view":v,
    "physical_user_gpu":"NOT_RUN","real_model_inference":"NOT_RUN","external_billing_verification":"NOT_RUN"},indent=2))
print("REAL_RESOURCE_COST_CONTROL_PASS",sha,"HOSTED_FIXTURE_ADMISSION")
