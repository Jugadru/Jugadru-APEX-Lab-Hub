"""ACE.06.6.13: hierarchical neural reduction of long opaque identifiers."""
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
import urllib.request

from ace_agent_pilot import need
from ace_stateful_recovery import grammar
from ace_ordinal_logic import RELATIONS, VALUES, DECODE, QUESTION, choices_grammar, ordinal_messages
from ace_independent_qualification import (
    RUNS, allocation as prior_allocation, evaluate as prior_evaluate,
    generated_cases, digest,
)
from ace_positional_identity import decode_prior_view
from ace_logical_generalization import IDENTITY_PROMPT, identity_view
from ace_neurosymbolic import hybrid_score
from ace_tool_recovery import PINS, unique

WIDTH=4
SHORT_LIMIT=12
CHUNK_PROMPT=(
    "Compare these two complete short sequences of decimal character codes. "
    "Return same if both lists have identical length and entries in order, "
    "different if any entry or length differs. Empty list [] means zero characters, not missing evidence. "
    "Use not established only for unavailable data. Return only same, different, or not established."
)
REDUCE_PROMPT=(
    "Combine the independent comparison results for all contiguous blocks of two identifiers. "
    "Return different if ANY block says different. Return same if ALL blocks say same. "
    "Otherwise return not established. Return only same, different, or not established."
)

def blocks(a,b):
    need(type(a) is str and type(b) is str and 1<=len(a)<=128 and 1<=len(b)<=128,"invalid identifier")
    return [(a[i:i+WIDTH],b[i:i+WIDTH]) for i in range(0,max(len(a),len(b)),WIDTH)]

def chunk_messages(a,b):
    # Both nonempty: reuse the frozen short-identifier representation.
    # Empty tail: use the explicit empty-list semantics from PR55.
    if a and b:
        return [("system",IDENTITY_PROMPT),("user",identity_view({"candidate":a,"receipt_revision":b}))]
    return [("system",CHUNK_PROMPT),("user","Left: "+json.dumps([ord(x) for x in a])+"\nRight: "+json.dumps([ord(x) for x in b]))]

def reduce_messages(predictions):
    return [("system",REDUCE_PROMPT),("user","Block results: "+json.dumps(predictions))]

REL_TO_TRUTH={"same":"T","different":"F","not established":"U"}
TRUTH_TO_REL={v:k for k,v in REL_TO_TRUTH.items()}
REL_TO_DIGIT={"same":"2","different":"0","not established":"1"}

def neural_reduce(predictions,seed,invoke,trace):
    """Ordered balanced tree. All pair results are uncorrected model outputs."""
    need(1<=len(predictions)<=32 and all(x in RELATIONS for x in predictions),"invalid leaves")
    level=0
    current=list(predictions)
    while len(current)>1:
        next_level=[]
        for i in range(0,len(current)-1,2):
            a,b=current[i:i+2]
            prompt=ordinal_messages(REL_TO_TRUTH[a],REL_TO_TRUTH[b])
            entry={"stage":"reduce_pair","level":level,"index":i//2,"operands":[a,b],"prompt":prompt,"seed":seed}
            trace.append(entry)
            raw=invoke(prompt,seed,"reduction")
            entry["raw"]=raw
            if raw not in DECODE:
                return "invalid"
            next_level.append(TRUTH_TO_REL[DECODE[raw]])
        if len(current)%2:
            # Carry one unpaired value unchanged, no decision or comparison.
            next_level.append(current[-1])
        current=next_level
        level+=1
    return current[0]

def audit_tree(leaves,trace):
    """Post-inference independent oracle; never used to choose model outputs."""
    if not leaves or any(v not in RELATIONS for v in leaves):
        return {"passed":0,"required":max(0,len(leaves)-1),"complete":False,"qualified":False}
    current=list(leaves)
    required=len(leaves)-1
    passed=0;cursor=0;level=0
    nodes=[t for t in trace if t["stage"]=="reduce_pair"]
    while len(current)>1:
        nxt=[]
        for i in range(0,len(current)-1,2):
            if cursor>=len(nodes):
                return {"passed":passed,"required":required,"complete":False,"qualified":False}
            a,b=current[i:i+2]
            node=nodes[cursor];cursor+=1
            if node.get("level")!=level or node.get("index")!=i//2 or node.get("operands")!=[a,b] or node.get("prompt")!=ordinal_messages(REL_TO_TRUTH[a],REL_TO_TRUTH[b]):
                return {"passed":passed,"required":required,"complete":False,"qualified":False}
            raw=node.get("raw")
            if raw not in DECODE:
                return {"passed":passed,"required":required,"complete":False,"qualified":False}
            passed+=raw==str(min(int(REL_TO_DIGIT[a]),int(REL_TO_DIGIT[b])))
            nxt.append(TRUTH_TO_REL[DECODE[raw]])
        if len(current)%2:nxt.append(current[-1])
        current=nxt;level+=1
    complete=cursor==len(nodes)==required
    return {"passed":passed,"required":required,"complete":complete,"qualified":complete and passed==required,"root":current[0]}

def allocation(shard):
    run,part=shard.rsplit("-",1)
    need(run in RUNS and part in ("0","1","2","3"),"invalid partition")
    names=sorted(generated_cases())
    selected=set(names[int(part)*2:int(part)*2+2])
    return [x for x in prior_allocation(run) if x[0] in selected]

def evaluate(case,arm,rep,complete):
    trace=[];count=0
    def invoke(messages,seed,stage):
        nonlocal count
        count+=1
        return complete(messages,seed,stage)
    def wrapped(messages,seed,stage):
        if stage!="identity":
            return invoke(messages,seed,stage)
        a,b=decode_prior_view(messages[-1][1])
        if max(len(a),len(b))<=SHORT_LIMIT:
            return invoke(messages,seed,stage)
        # Fixed contiguous segmentation; do not compare or prioritize blocks.
        predictions=[]
        for i,(x,y) in enumerate(blocks(a,b)):
            prompt=chunk_messages(x,y)
            entry={"stage":"chunk","index":i,"prompt":prompt,"seed":seed}
            trace.append(entry)
            raw=invoke(prompt,seed,"identity")
            entry["raw"]=raw
            if raw not in RELATIONS:
                return "invalid"
            predictions.append(raw)
        return neural_reduce(predictions,seed,invoke,trace)
    result=prior_evaluate(case,arm,rep,wrapped)
    result["model_calls"]=count
    result["bounded_identity_trace"]=trace
    # Independent reference comparisons only AFTER all neural inference.
    data=generated_cases()[case][0]
    if arm=="candidate" and max(len(data["candidate"]),len(data["receipt_revision"]))>SHORT_LIMIT:
        pairs=blocks(data["candidate"],data["receipt_revision"])
        raw_chunks=[x for x in trace if x["stage"]=="chunk"]
        expected=["same" if a==b else "different" for a,b in pairs]
        result["chunk_expected"]=expected
        result["chunk_pass"]=len(raw_chunks)==len(expected) and all(x.get("raw")==v for x,v in zip(raw_chunks,expected))
        leaves=[x.get("raw") for x in raw_chunks]
        audit=audit_tree(leaves,trace)
        audit["required"]=len(expected)-1
        audit["qualified"]=audit["qualified"] and len(leaves)==len(expected) and audit.get("root")==result["relation"] and result["transport_error"] is None
        result["tree_audit"]=audit
        result["tree_pass"]=audit["qualified"]
    else:
        result["chunk_pass"]=None
        result["tree_pass"]=None
    return result

def report(rows,ids):
    actual=[(r["autonomous"]["case"],r["autonomous"]["arm"],r["autonomous"]["repeat"]) for r in rows]
    complete=len(ids)==4 and len(actual)==4 and len(set(actual))==4 and set(actual)==set(ids)
    clean=complete and all(r["autonomous"]["transport_error"] is None for r in rows)
    candidates=sorted([r["autonomous"] for r in rows if r["autonomous"]["arm"]=="candidate"],key=lambda r:r["case"])
    expected_long=sum(max(len(generated_cases()[c][0]["candidate"]),len(generated_cases()[c][0]["receipt_revision"]))>SHORT_LIMIT for c,a,_ in ids if a=="candidate")
    out={"episodes":len(rows),"complete":complete,"transport_clean":clean,"scores":{}}
    for mode in ("autonomous","hybrid"):
        totals={a:{k:sum(r[mode][k] for r in rows if r["autonomous"]["arm"]==a) for k in ("task_pass","tool_pass","strict_pass")} for a in ("baseline","candidate")}
        out["scores"][mode]={"totals":totals,"qualified":clean and totals["candidate"]["strict_pass"]==2 and totals["candidate"]["task_pass"]>=totals["baseline"]["task_pass"]}
    for metric,required in (("relation",2),("status",2),("chunk",expected_long),("tree",expected_long)):
        n=sum(r.get(metric+"_pass") is True for r in candidates)
        out[metric]={"passed":n,"required":required,"qualified":clean and len(candidates)==2 and n==required}
    audits=[r["tree_audit"] for r in candidates if "tree_audit" in r]
    expected_nodes=sum(len(blocks(generated_cases()[c][0]["candidate"],generated_cases()[c][0]["receipt_revision"]))-1 for c,a,_ in ids if a=="candidate" and max(len(generated_cases()[c][0]["candidate"]),len(generated_cases()[c][0]["receipt_revision"]))>SHORT_LIMIT)
    passed_nodes=sum(x["passed"] for x in audits)
    out["nodes"]={"passed":passed_nodes,"required":expected_nodes,"qualified":clean and len(audits)==expected_long and passed_nodes==expected_nodes and all(x["qualified"] for x in audits)}
    out["candidate_overrides"]=sum(r["hybrid"]["overrode"] for r in rows if r["autonomous"]["arm"]=="candidate")
    out["candidate_trace_sha256"]=digest(candidates)
    out["fixture_sha256"]=digest(generated_cases())
    out["model_calls"]=sum(r["autonomous"]["model_calls"] for r in rows)
    times=[r["seconds"] for r in rows if r["autonomous"]["arm"]=="candidate"]
    out["candidate_seconds"]={"mean":statistics.mean(times),"median":statistics.median(times),"max":max(times)} if times else {}
    out["qualified"]=clean and all(x["qualified"] for x in out["scores"].values()) and all(out[k]["qualified"] for k in ("relation","status","chunk","tree","nodes")) and out["candidate_overrides"]==0
    return out

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=allocation(shard);need(len(ids)==4,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"hierarchical-reduction-server.log").open("xb") as log:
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
            print(json.dumps({"scope":"hierarchical neural qualification","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(result["qualified"],"hierarchical neural gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
