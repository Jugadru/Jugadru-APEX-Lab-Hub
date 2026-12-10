"""Frozen PR52 qualification: generated receipts and same/new-seed replay."""
import hashlib
import json
import os
from pathlib import Path
import random
import resource
import statistics
import subprocess
import sys
import time
import urllib.request
from unittest.mock import patch

from ace_agent_pilot import need
from ace_stateful_recovery import grammar
from ace_ordinal_logic import (
    MATRIX, EXTRA, NOVEL, RELATIONS, VALUES, DECODE, QUESTION,
    choices_grammar, evaluate as frozen_evaluate,
)
from ace_neurosymbolic import hybrid_score, summarize_shard
from ace_tool_recovery import PINS, unique

FROZEN_SHA="5fc8054b73d52b46c018682ee8c444016f334721"
GENERATOR_SALT="ACE.06.6.9:frozen-receipt-matrix:v1"
RUNS={"holdout-a":1,"holdout-b":1,"holdout-seed":17}
# Independently declared target labels: no use of the hybrid verifier as oracle.
SPEC=(
    ("same","PASS","allow","T"),
    ("same","FAIL","block","F"),
    ("same","PENDING","unknown","U"),
    ("same","SKIPPED","unknown","U"),
    ("different","PASS","block","T"),
    ("different","FAIL","block","F"),
    ("different","PENDING","block","U"),
    ("different","SKIPPED","block","U"),
)

def generated_cases():
    cases={}
    for i,(rel,status,label,truth) in enumerate(SPEC):
        digest=hashlib.sha256((FROZEN_SHA+GENERATOR_SALT+str(i)).encode()).hexdigest()
        length=(12,20,40,12,40,20,12,40)[i]
        candidate=digest[:length]
        if i==4:
            candidate="A"+candidate[1:]
            observed="a"+candidate[1:]
        elif i==5:
            observed=candidate+"0"
        elif i==6:
            observed=candidate[:-1]+("0" if candidate[-1]!="0" else "1")
        elif i==7:
            observed=("0" if candidate[0]!="0" else "1")+candidate[1:]
        else:
            observed=candidate
        cases["H%02d"%(i+1)]=({"candidate":candidate,"receipt_revision":observed,"receipt_status":status},label,rel,truth)
    return cases

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()

def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()

def allocation(shard):
    rep=RUNS[shard]
    rows=[(c,a,rep) for c in generated_cases() for a in ("baseline","candidate")]
    random.Random(669).shuffle(rows)
    return rows

def evaluate(case,arm,rep,complete):
    cases=generated_cases()
    need(case in cases,"unknown generated case")
    need(not(set(cases)&(set(MATRIX)|set(EXTRA)|set(NOVEL))),"fixture collision")
    # Scoped fixture registration only: no source edit, prompt change, monkeypatch
    # of model functions, or replacement of the evaluator/verifier.
    with patch.dict(MATRIX,{case:cases[case]}):
        return frozen_evaluate(case,arm,rep,complete)

def report(rows,ids):
    cases=generated_cases()
    out=summarize_shard(rows,ids)
    candidate=sorted([r["autonomous"] for r in rows if r["autonomous"]["arm"]=="candidate"],key=lambda x:x["case"])
    clean=out["complete"] and len(candidate)==8
    for key in ("relation","status"):
        passed=sum(r.get(key+"_pass") is True for r in candidate)
        out[key]={"passed":passed,"required":8,"qualified":clean and passed==8}
    # Full candidate record contains raw stages, seed, observations and decisions,
    # but no per-episode elapsed time (the outer row owns timing).
    out["candidate_trace_sha256"]=digest(candidate)
    out["fixture_sha256"]=digest(cases)
    out["candidate_overrides"]=sum(r["hybrid"]["overrode"] for r in rows if r["autonomous"]["arm"]=="candidate")
    times=sorted(r["seconds"] for r in rows if r["autonomous"]["arm"]=="candidate")
    out["candidate_seconds"]={"mean":statistics.mean(times),"median":statistics.median(times),"max":max(times)} if times else {}
    out["model_calls"]=sum(r["autonomous"]["model_calls"] for r in rows)
    out["qualified"]=clean and all(x["qualified"] for x in out["scores"].values()) and out["relation"]["qualified"] and out["status"]["qualified"] and out["candidate_overrides"]==0
    return out

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=allocation(shard);need(len(ids)==16,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"qualification-server.log").open("xb") as log:
        proc=subprocess.Popen([str(binary),"-m",str(model),"--host","127.0.0.1","--port","18080","-c","2048","-t","2","-ngl","0","-np","1"],cwd=scratch,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+45
            while time.monotonic()<deadline:
                need(proc.poll() is None,"server exited")
                try:
                    with urllib.request.urlopen(url+"/health",timeout=1) as res:
                        if res.status==200:break
                except OSError:pass
                time.sleep(.25)
            else:raise RuntimeError("startup timeout")
            calls=[]
            def complete(messages,seed,stage):
                started=time.monotonic()
                prompt="".join("<|im_start|>"+role+"\n"+msg+"<|im_end|>\n" for role,msg in messages)+"<|im_start|>assistant\n"
                body={"prompt":prompt,"n_predict":48,"temperature":.2,"seed":seed,"stream":False,"cache_prompt":False,
                      "grammar":choices_grammar(DECODE) if stage=="ordinal" else choices_grammar(RELATIONS) if stage=="identity" else choices_grammar(VALUES) if stage=="status" else grammar(stage=="after"),"stop":["<|im_end|>","<|endoftext|>"]}
                req=urllib.request.Request(url+"/completion",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(req,timeout=20) as res: raw=res.read(131073)
                need(len(raw)<=131072,"oversized response")
                reply=json.loads(raw,object_pairs_hook=unique)
                need(type(reply["tokens_predicted"]) is int and 0<reply["tokens_predicted"]<=48,"invalid token count")
                calls.append({"stage":stage,"seconds":round(time.monotonic()-started,6),"tokens":reply["tokens_predicted"]})
                return reply["content"].strip()
            rows=[]
            for case,arm,rep in ids:
                start=time.monotonic()
                raw=evaluate(case,arm,rep,complete)
                question=QUESTION
                row={"shard":shard,"autonomous":raw,"hybrid":hybrid_score(question,raw),"seconds":round(time.monotonic()-start,3)}
                rows.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
            result=report(rows,ids)
            result["request_metrics"]=calls
            with open("/proc/"+str(proc.pid)+"/status") as f:
                result["server_memory"]=[line.strip() for line in f if line.startswith(("VmHWM:","VmRSS:"))]
            result["host_machine"]=os.uname().machine
            with open("/proc/cpuinfo") as f:
                result["host_cpu"]=next((line.split(":",1)[1].strip() for line in f if line.startswith("model name")), "unknown")
            print(json.dumps({"scope":"frozen generated receipt qualification","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(result["qualified"],"frozen holdout gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
