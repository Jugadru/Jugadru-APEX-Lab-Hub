"""Hosted checks with explicit missing-hardware and synthetic-model classifications."""
import json,os,pathlib,shutil,sqlite3,subprocess,sys
from contextlib import closing
from hub import hardware_benchmark as h
from hub.graphics import digest
root=pathlib.Path(os.environ["RUNNER_TEMP"]);sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
out=root/"hub-smoke/hardware-suite";out.mkdir(exist_ok=True)
def cli(state,*args):
    r=subprocess.run([sys.executable,"-B","-m","hub.hardware_benchmark","--registry",str(state),*args],
                     capture_output=True,text=True,timeout=150)
    r.check_returncode();return json.loads(r.stdout)
def persist(name,value):
    (out/(name+".json")).write_text(json.dumps({"revision":sha,**value},indent=2))
stage=sys.argv[1]
if stage=="cpu":
    state=root/"hardware-suite-state"
    a=cli(state,"baseline");b=cli(state,"cpu")
    assert a["result"]["status"]==b["result"]["status"]=="PASS" and b["result"]["measurements"]
    assert cli(state,"verify",b["id"])==b
    assert b["result"]["warmup"] and b["result"]["limits"]["address_space_bytes"]==536870912
    persist("baseline",{"status":"PASS","report":a});persist("cpu",{"status":"PASS","report":b})
    print("REAL_HARDWARE_BASELINE_CPU_PASS",sha,"HOSTED_CPU")
elif stage=="blender":
    # Do not silently substitute another Blender version or invent a render.
    binary=shutil.which("blender")
    eligible=False
    if binary:
        p=subprocess.run([binary,"--version"],capture_output=True,text=True,timeout=10)
        eligible=p.returncode==0 and p.stdout.startswith("Blender 5.3.")
    if eligible:
        binary=pathlib.Path(binary).resolve()
        report=cli(root/"hardware-suite-state","blender","--runtime",str(binary),"--runtime-sha256",digest(binary),"--trusted-runtime")
        assert cli(root/"hardware-suite-state","verify",report["id"])==report
        persist("blender",{"status":"PASS","report":report})
        print("REAL_BLENDER_CPU_BENCHMARK_PASS",sha)
    else:
        # Actual contract test execution is in unittest; this is only runtime availability.
        persist("blender",{"status":"NOT_RUN","reason":"Reviewed Blender 5.3 unavailable on hosted runner"})
        print("BLENDER_RUNTIME_NOT_RUN",sha)
elif stage=="integrations":
    # Reuse exact real Godot benchmark evidence from required previous CI step.
    prev=json.loads((root/"hub-smoke/benchmark/report.json").read_text());state=root/"benchmark-state"
    head=cli(state,"godot","--benchmark-id",prev["headless"]["id"])
    soft=cli(state,"godot","--benchmark-id",prev["software"]["id"])
    assert head["result"]["metrics"]["observed_loop_fps"] is None and soft["result"]["gpu"]["classification"]=="SOFTWARE"
    assert cli(state,"verify",soft["id"])==soft
    persist("godot",{"status":"PASS","headless":head,"software":soft})
    denied=subprocess.run([sys.executable,"-B","-m","hub.hardware_benchmark","--registry",str(state),"gpu","--benchmark-id",prev["software"]["id"]],
                          capture_output=True,text=True,timeout=30)
    assert denied.returncode==2
    persist("gpu",{"status":"NOT_RUN","software_substitution_rejected":True,"reason":"Physical GPU not tested"})
    state=root/"cross-agent-fixture/state"
    with closing(sqlite3.connect((state/"registry.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
        rows=db.execute("SELECT id,snapshot FROM advisory_cases WHERE state='RECORDED'").fetchall()
        sid=next(x[0] for x in rows if json.loads(x[1])["plan"]["context"]["provider"]=="local_ai")
    a=cli(state,"ai","--case-id",sid);assert a["result"]["status"]=="PASS" and a["result"]["runtime_timing"] is None
    assert cli(state,"verify",a["id"])==a
    persist("ai",{"status":"NOT_RUN","adapter_measurement_contract":"PASS","synthetic_fixture_report":a,
                  "reason":"No real GGUF model/runtime inference executed"})
    print("REAL_GODOT_AND_AI_BENCHMARK_CONTRACT_PASS",sha,"PHYSICAL_GPU_AND_REAL_GGUF_NOT_RUN")
else:raise ValueError("unknown smoke stage")
