"""Public synthetic stress of frozen PR57 identity and ordinal reduction; no private inputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
from ace_agent_pilot import need
from ace_stateful_recovery import grammar
from ace_ordinal_logic import RELATIONS, VALUES, DECODE, choices_grammar
from ace_tool_recovery import PINS, unique
from ace_hierarchical_reduction import blocks, chunk_messages, neural_reduce, audit_tree
from ace_independent_qualification import digest

BASE="8fdd34c0892c17b003dd22da37b904391499ba3e"
SPECS=((128,128,(),()),(128,128,(0,15,63,127),()),
       (65,60,(),()),(33,33,(),(2,8)),(17,17,(0,16),(2,)),
       (13,13,(12,),()))
SEEDS={"a":661401,"b":661401,"c":661417}
UNKNOWN_PROMPT="Compare the two complete sequences of decimal character codes. If either sequence is unavailable, return not established. Otherwise return same or different. Return only same, different, or not established."

def fixture(i):
    need(type(i) is int and 0<=i<len(SPECS),"invalid case")
    n,m,changes,missing=SPECS[i]
    material=hashlib.sha512((BASE+":adversarial-v1:"+str(i)).encode()).hexdigest()
    a=material[:n]
    b=list(material[:m])
    for p in changes:
        b[p]="Z" if b[p]!="Z" else "Y"
    return a,"".join(b),missing

def expected_root(leaves):
    if "different" in leaves:return "different"
    if "not established" in leaves:return "not established"
    return "same"

def evaluate_case(i,seed,complete):
    a,b,missing=fixture(i)
    pairs=blocks(a,b)
    trace=[]; leaves=[]; chunks=[]
    for index,(x,y) in enumerate(pairs):
        if index in missing:
            prompt=[("system",UNKNOWN_PROMPT),("user","Left: "+json.dumps([ord(c) for c in x])+"\nRight: unavailable")]
        else:
            prompt=chunk_messages(x,y)
        raw=complete(prompt,seed,"identity")
        chunks.append({"index":index,"prompt":prompt,"raw":raw,"seed":seed})
        need(raw in RELATIONS,"invalid raw leaf")
        leaves.append(raw)
    root=neural_reduce(leaves,seed,complete,trace)
    # Ground truth only after all requests. Missing is explicit, not an empty sequence.
    expected=["not established" if k in missing else "same" if x==y else "different" for k,(x,y) in enumerate(pairs)]
    audit=audit_tree(leaves,trace)
    calls=len(chunks)+len(trace)
    qualified=(leaves==expected and root==expected_root(expected) and audit["qualified"]
               and audit.get("root")==root and calls==2*len(pairs)-1)
    return {"case":i,"seed":seed,"fixture_sha256":digest([a,b,missing]),
            "chunks":chunks,"expected":expected,"root":root,"expected_root":expected_root(expected),
            "trace":trace,"audit":audit,"model_calls":calls,"qualified":qualified}

def allocation(shard):
    run,index=shard.split("-")
    need(run in SEEDS and index in tuple(str(i) for i in range(len(SPECS))),"invalid shard")
    return int(index),SEEDS[run]

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    index,seed=allocation(shard)
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"adversarial-server.log").open("xb") as log:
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
                      "grammar":choices_grammar(DECODE) if stage in ("ordinal","reduction") else choices_grammar(RELATIONS) if stage=="identity" else choices_grammar(VALUES) if stage=="status" else grammar(stage=="after"),"stop":["<|im_end|>","<|endoftext|>"]}
                req=urllib.request.Request(url+"/completion",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(req,timeout=20) as res: raw=res.read(131073)
                need(len(raw)<=131072,"oversized response")
                reply=json.loads(raw,object_pairs_hook=unique)
                need(type(reply["tokens_predicted"]) is int and 0<reply["tokens_predicted"]<=48,"invalid token count")
                calls.append({"stage":stage,"seconds":round(time.monotonic()-started,6),"tokens":reply["tokens_predicted"]})
                return reply["content"].strip()
            result=evaluate_case(index,seed,complete)
            need(len(calls)==result["model_calls"] and len(calls)<=63,"call budget exceeded")
            print(json.dumps({"scope":"public synthetic adversarial identity","shard":shard,"result":result,"trace_sha256":digest(result),"request_metrics":calls,"promotion_authorized":False},sort_keys=True),flush=True)
            need(result["qualified"],"adversarial neural gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
