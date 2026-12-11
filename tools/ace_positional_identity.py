"""ACE.06.6.10: position-aligned neural identity, no equality oracle."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
from itertools import zip_longest

from ace_agent_pilot import CASES, need
from ace_stateful_recovery import grammar
from ace_ordinal_logic import (
    MATRIX, EXTRA, NOVEL, RELATIONS, VALUES, DECODE, QUESTION,
    choices_grammar, allocation as historical_allocation,
    score_rows as historical_score, evaluate as historical_evaluate,
    diagnostic, diagnostic_score,
)
from ace_independent_qualification import (
    RUNS, allocation as generated_allocation, evaluate as generated_evaluate,
    report as generated_report, generated_cases,
)
from ace_neurosymbolic import hybrid_score
from ace_tool_recovery import PINS, unique

POSITION_PROMPT=(
    "Determine whether two case-sensitive identifiers are exactly equal. "
    "Each row shows one position and the decimal Unicode code point for each identifier. "
    "A dash means no character in that position. Lengths are provided separately. "
    "Compare the left and right numbers within each row, not letters or words. "
    "If lengths differ, answer different. If any row has unequal numbers, answer different. "
    "Answer same only if the lengths and every corresponding number are equal. "
    "Use not established only if a required identifier is missing. "
    "Return only same, different, or not established."
)

def position_view(left,right):
    if type(left) is not str or type(right) is not str or not (1<=len(left)<=128 and 1<=len(right)<=128):
        raise ValueError("invalid identifier inputs")
    # Transform inputs independently. zip_longest aligns positions, but does
    # not compare, sort, mark mismatches, or calculate a verdict.
    a=[str(ord(x)) for x in left]
    b=[str(ord(x)) for x in right]
    return "\n".join(
        ["Left length: "+str(len(a)),"Right length: "+str(len(b)),
         "Position | Left | Right"]+
        [f"{i:03d} | {x} | {y}" for i,(x,y) in enumerate(zip_longest(a,b,fillvalue="-"),1)]
    )

def decode_prior_view(text):
    # Decode the exact original renderer, and verify it round-trips. The input
    # comes from the trusted local evaluator, not from a model or external JSON.
    lines=text.splitlines()
    need(len(lines)==4,"unexpected identity view")
    names=("Requested identifier: ","Tested identifier: ")
    values=[]
    for j,name in enumerate(names):
        s,n=lines[j*2:j*2+2]
        need(s.startswith(name) and n.startswith("Code points: "),"unexpected identity fields")
        value=json.loads(s[len(name):])
        points=json.loads(n[len("Code points: "):])
        need(type(value) is str and type(points) is list and points==[ord(ch) for ch in value],"invalid representation")
        values.append(value)
    return tuple(values)

def evaluate(case,arm,rep,complete):
    trace=[]
    def wrapped(messages,seed,stage):
        if stage=="identity":
            a,b=decode_prior_view(messages[-1][1])
            prompt=[("system",POSITION_PROMPT),("user",position_view(a,b))]
            entry={"stage":"positional_identity","seed":seed,"prompt":prompt}
            trace.append(entry)
            raw=complete(prompt,seed,stage)
            entry["raw"]=raw
            return raw
        return complete(messages,seed,stage)
    source=generated_evaluate if case in generated_cases() else historical_evaluate
    result=source(case,arm,rep,wrapped)
    result["positional_identity_trace"]=trace
    return result

def allocation(shard):
    if shard in RUNS:
        return generated_allocation(shard)
    if shard=="logic":
        return []
    return historical_allocation(shard)

def report(rows,ids,shard):
    if shard in RUNS:
        return generated_report(rows,ids)
    result=historical_score(rows,ids)
    result["candidate_overrides"]=sum(r["hybrid"]["overrode"] for r in rows if r["autonomous"]["arm"]=="candidate")
    result["qualified"]=all(x["qualified"] for x in result["scores"].values()) and result["relation"]["qualified"] and result["status"]["qualified"] and result["candidate_overrides"]==0
    return result

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=allocation(shard);need(shard=="logic" or len(ids)==16,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"positional-server.log").open("xb") as log:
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
            if shard=="logic":
                result=diagnostic_score(diagnostic(complete))
                print(json.dumps({"scope":"isolated ordinal diagnostic",**result,"promotion_authorized":False},sort_keys=True),flush=True)
                need(result["qualified"],"ordinal diagnostic gate failed")
                return
            rows=[]
            for case,arm,rep in ids:
                start=time.monotonic()
                raw=evaluate(case,arm,rep,complete)
                question=QUESTION if case in NOVEL or case in EXTRA or case in MATRIX or case in generated_cases() else CASES[case][0]
                row={"shard":shard,"autonomous":raw,"hybrid":hybrid_score(question,raw),"seconds":round(time.monotonic()-start,3)}
                rows.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
            result=report(rows,ids,shard)
            result["request_metrics"]=calls
            with open("/proc/"+str(proc.pid)+"/status") as f:
                result["server_memory"]=[line.strip() for line in f if line.startswith(("VmHWM:","VmRSS:"))]
            result["host_machine"]=os.uname().machine
            with open("/proc/cpuinfo") as f:
                result["host_cpu"]=next((line.split(":",1)[1].strip() for line in f if line.startswith("model name")), "unknown")
            print(json.dumps({"scope":"positional identity qualification","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(result["qualified"],"positional qualification gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
