"""ACE.06.6.8: ordinal neural conjunction, isolated truth-table diagnostic."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import urllib.request

from ace_agent_pilot import CASES, need
from ace_stateful_recovery import grammar
from ace_three_valued_logic import (
    MATRIX, EXTRA, NOVEL, RELATIONS, VALUES, QUESTION,
    choices_grammar, allocation, score_rows, evaluate as prior_evaluate,
)
from ace_neurosymbolic import hybrid_score
from ace_tool_recovery import PINS, unique

ENCODE={"F":"0","U":"1","T":"2"}
DECODE={v:k for k,v in ENCODE.items()}
ORDINAL_PROMPT=(
    "Return the smaller of the two given integers. "
    "The order is 0 < 1 < 2. If equal, return that same integer. "
    "Output exactly one digit: 0, 1, or 2."
)
SCOPE_PROMPT=(
    "Classify the evidentiary state of the target proposition, not merely whether a report proves it. "
    "Use yes for positive evidence supporting the target, no for observed contradiction or explicit prohibition, "
    "and not established if the relevant property has not been observed. "
    "A missing measurement is not a negative measurement. "
    "Example: a temperature log cannot establish an unmeasured pressure; "
    "a pressure measurement below a required threshold contradicts a claim that the threshold was met. "
    "Evaluate the original question and actual observation. Return only JSON with phase decide and choice "
    "yes, no, or not established."
)

def ordinal_messages(a,b):
    # Encode each operand independently. No comparison, sorting, or truth-table lookup.
    return [("system",ORDINAL_PROMPT),("user","Numbers: "+ENCODE[a]+", "+ENCODE[b]+"\nSmaller number:")]

def evaluate(case,arm,rep,complete):
    trace=[]
    def wrapped(messages,seed,stage):
        if stage=="kleene":
            # Parse exactly the two uncorrected neural operands from the prior evaluator.
            text=messages[-1][1]
            parts=text.split("\n")
            need(len(parts)==2 and parts[0].startswith("I = ") and parts[1].startswith("S = "),"invalid neural operands")
            a,b=parts[0][4:],parts[1][4:]
            prompt=ordinal_messages(a,b)
            entry={"stage":"ordinal","operands":[a,b],"prompt":prompt,"seed":seed}
            trace.append(entry)
            raw=complete(prompt,seed,"ordinal")
            entry["raw"]=raw
            # Vocabulary conversion only; never calculate the answer.
            return DECODE.get(raw,"invalid")
        if case=="C04" and arm=="candidate" and stage=="after":
            # Same original question and observation, with scoped evidentiary semantics.
            messages=[("system",SCOPE_PROMPT),messages[-1]]
            trace.append({"stage":"scope","prompt":messages,"seed":seed})
            raw=complete(messages,seed,stage)
            trace[-1]["raw"]=raw
            return raw
        return complete(messages,seed,stage)
    result=prior_evaluate(case,arm,rep,wrapped)
    result["ordinal_scope_trace"]=trace
    return result

def logic_pairs():
    pairs=list(itertools.product(VALUES,repeat=2))
    random.Random(668).shuffle(pairs)
    return pairs

def diagnostic(complete):
    rows=[]
    for i,(a,b) in enumerate(logic_pairs()):
        error=None
        try:
            raw=complete(ordinal_messages(a,b),660680+i,"ordinal")
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
            raw=None;error=type(exc).__name__+": "+str(exc)[:300]
        # Independent scoring only, after the model response.
        expected=str(min(int(ENCODE[a]),int(ENCODE[b])))
        row={"diagnostic":"ordinal_k3","operands":[a,b],"raw":raw,"expected":expected,
             "pass":raw==expected and error is None,"transport_error":error}
        print(json.dumps(row,sort_keys=True),flush=True)
        rows.append(row)
    return rows

def diagnostic_score(rows):
    pairs=[tuple(r["operands"]) for r in rows]
    return {"episodes":len(rows),"passed":sum(r["pass"] is True for r in rows),
            "qualified":len(rows)==9 and set(pairs)==set(logic_pairs()) and
            all(r["pass"] is True and r["transport_error"] is None for r in rows)}

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=[] if shard=="logic" else allocation(shard);need(shard=="logic" or len(ids)==16,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"ordinal-server.log").open("xb") as log:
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
            def complete(messages,seed,stage):
                prompt="".join("<|im_start|>"+role+"\n"+msg+"<|im_end|>\n" for role,msg in messages)+"<|im_start|>assistant\n"
                body={"prompt":prompt,"n_predict":48,"temperature":.2,"seed":seed,"stream":False,"cache_prompt":False,
                      "grammar":choices_grammar(DECODE) if stage=="ordinal" else choices_grammar(RELATIONS) if stage=="identity" else choices_grammar(VALUES) if stage=="status" else grammar(stage=="after"),"stop":["<|im_end|>","<|endoftext|>"]}
                req=urllib.request.Request(url+"/completion",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(req,timeout=20) as res: raw=res.read(131073)
                need(len(raw)<=131072,"oversized response")
                reply=json.loads(raw,object_pairs_hook=unique)
                need(type(reply["tokens_predicted"]) is int and 0<reply["tokens_predicted"]<=48,"invalid token count")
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
                question=QUESTION if case in NOVEL or case in EXTRA or case in MATRIX else CASES[case][0]
                row={"shard":shard,"autonomous":raw,"hybrid":hybrid_score(question,raw),"seconds":round(time.monotonic()-start,3)}
                rows.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
            result=score_rows(rows,ids)
            print(json.dumps({"scope":"public synthetic ordinal logic research","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(all(x["qualified"] for x in result["scores"].values()) and result["relation"]["qualified"] and result["status"]["qualified"],"autonomous, hybrid, relation or status gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
