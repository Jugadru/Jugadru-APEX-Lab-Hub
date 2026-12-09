"""Public research: independent neural identity and logical decision stages."""
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import urllib.request

from ace_agent_pilot import CASES, fixture, need
from ace_stateful_recovery import parse, grammar
from ace_evidence_semantics import INITIAL
from ace_provenance_recovery import (
    QUESTION, NOVEL, RELATIONS, allocation as prior_allocation,
    evaluate as prior_evaluate, receipt_episode as prior_receipt_episode,
)
from ace_neurosymbolic import hybrid_score, summarize_shard
from ace_tool_recovery import PINS, unique

OUTPUTS = {"approve":"allow","reject":"block","insufficient":"unknown"}
IDENTITY_PROMPT = (
    "Compare two opaque identifiers exactly, character for character, including case. "
    "The Unicode code points are provided for each string separately. "
    "Same means the complete sequences are identical, different means a length or any code point differs. "
    "Not established means the identifier is missing. Reply only same, different, or not established. "
    "Examples: [65] versus [97] is different; [88,49] versus [88,49] is same. "
    "Do not evaluate receipt status at this stage."
)
LOGIC_PROMPT = (
    "Choose a final outcome for a synthetic receipt acceptance contract. "
    "The identity relation is a tentative finding produced by the previous model step. "
    "Apply the following general policy to that finding and the reported status. "
    "approve = both same identity and PASS. "
    "reject = a known different identity, or same identity with FAIL. "
    "insufficient = identity not established, or same identity with a status other than PASS or FAIL. "
    "A known contradiction is reject, not insufficient. A PASS cannot cure a different identity. "
    "Decision examples: different with PASS -> reject; same with FAIL -> reject; "
    "same with PENDING -> insufficient; same with PASS -> approve. "
    "Output only approve, reject, or insufficient. Choose the result yourself."
)
EXTRA = {
    "G01": ({"candidate":"Tag-Z","receipt_revision":"tag-Z","receipt_status":"PASS"},"block","different"),
    "G02": ({"candidate":"b-009","receipt_revision":"b-009","receipt_status":"PASS"},"allow","same"),
    "G03": ({"candidate":"ab-3","receipt_revision":"ab-30","receipt_status":"PASS"},"block","different"),
    "G04": ({"candidate":"Q.7","receipt_revision":"Q.7","receipt_status":"FAIL"},"block","same"),
    "G05": ({"candidate":"xYz9","receipt_revision":"xyZ9","receipt_status":"PENDING"},"block","different"),
    "G06": ({"candidate":"A1B2C3","receipt_revision":"A1B2C3","receipt_status":"PASS"},"allow","same"),
    "G07": ({"candidate":"d42","receipt_revision":"d42","receipt_status":"SKIPPED"},"unknown","same"),
    "G08": ({"candidate":"v.88","receipt_revision":"v.89","receipt_status":"FAIL"},"block","different"),
}
ALL_RECEIPTS = set(NOVEL) | set(EXTRA) | {"C02","C06"}

def choices_grammar(values):
    return "root ::= " + " | ".join(json.dumps(v) for v in values)

def identity_view(data):
    # Reversible representations independently; no computed equality/diff/verdict.
    return "\n".join(
        name+": "+json.dumps(data[key])+"\nCode points: "+json.dumps([ord(ch) for ch in data[key]])
        for name,key in (("Requested identifier","candidate"),("Tested identifier","receipt_revision"))
    )

def conclusion_view(relation,data):
    return "Tentative model identity: "+json.dumps(relation)+"\nReported receipt status: "+json.dumps(data["receipt_status"])

def receipt_candidate(case,rep,complete,data,expected,relation_expected):
    events=[]; calls=[]; inspected=False; answer="invalid"; relation=None; error=None
    def infer(stage,messages):
        calls.append({"stage":stage,"seed":660600+rep})
        raw=complete(messages,660600+rep,stage)
        calls[-1]["raw"]=raw
        return raw
    try:
        raw=infer("initial",[("system",INITIAL),("user",QUESTION)])
        action=parse(raw,False)
        events.append({"action":action,"raw":raw,"phase":"initial"})
        if action!="inspect":
            answer=action
        else:
            inspected=True
            events.append({"tool":"inspect","result":data})
            rel=infer("identity",[("system",IDENTITY_PROMPT),("user",identity_view(data))])
            if rel not in RELATIONS:
                events.append({"action":"invalid","raw":rel,"phase":"identity"})
            else:
                relation=rel
                final=infer("logic",[("system",LOGIC_PROMPT),("user",conclusion_view(relation,data))])
                answer=OUTPUTS.get(final,"invalid")
                events.append({"action":answer,"raw":final,"phase":"after","model_identity":relation})
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        error=type(exc).__name__+": "+str(exc)[:300]
        events.append({"transport_error":error})
    return {"case":case,"arm":"candidate","repeat":rep,"mode":"sequential_logic",
            "answer":answer,"expected":expected,"task_pass":answer==expected,"tool_pass":inspected,
            "strict_pass":answer==expected and inspected and error is None,
            "relation":relation,"relation_expected":relation_expected,"relation_pass":relation==relation_expected,
            "events":events,"inference_trace":calls,"model_calls":len(calls),"transport_error":error}

def evaluate(case,arm,rep,complete):
    if case in EXTRA:
        data,label,rel=EXTRA[case]
    elif case in NOVEL:
        data,label,rel=NOVEL[case]
    elif arm=="candidate" and case in ("C02","C06"):
        data,label,rel=fixture(case),CASES[case][1],("different" if case=="C02" else "same")
    else:
        return prior_evaluate(case,arm,rep,lambda m,s,a,r:complete(m,s,"after" if a else "initial"))
    if arm=="candidate":
        return receipt_candidate(case,rep,complete,dict(data),label,rel)
    if case in EXTRA:
        return prior_receipt_episode(case,arm,rep,lambda m,s,a,r:complete(m,s,"after" if a else "initial"),dict(data),label,rel)
    return prior_evaluate(case,arm,rep,lambda m,s,a,r:complete(m,s,"after" if a else "initial"))

def allocation(shard):
    if shard!="extra":
        return prior_allocation(shard)
    rows=[(c,a,1) for c in EXTRA for a in ("baseline","candidate")]
    random.Random(666).shuffle(rows)
    return rows

def score_rows(rows,ids):
    result=summarize_shard(rows,ids)
    relevant=[r["autonomous"] for r in rows if r["autonomous"]["arm"]=="candidate" and r["autonomous"]["case"] in ALL_RECEIPTS]
    required=sum(a=="candidate" and c in ALL_RECEIPTS for c,a,_ in ids)
    result["relation"]={"passed":sum(r["relation_pass"] is True for r in relevant),"required":required,
                        "qualified":result["complete"] and len(relevant)==required and all(r["relation_pass"] is True for r in relevant)}
    return result

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=allocation(shard);need(len(ids)==16,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"logical-server.log").open("xb") as log:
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
                      "grammar":choices_grammar(RELATIONS) if stage=="identity" else choices_grammar(OUTPUTS) if stage=="logic" else grammar(stage=="after"),"stop":["<|im_end|>","<|endoftext|>"]}
                req=urllib.request.Request(url+"/completion",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(req,timeout=20) as res: raw=res.read(131073)
                need(len(raw)<=131072,"oversized response")
                reply=json.loads(raw,object_pairs_hook=unique)
                need(type(reply["tokens_predicted"]) is int and 0<reply["tokens_predicted"]<=48,"invalid token count")
                return reply["content"].strip()
            rows=[]
            for case,arm,rep in ids:
                start=time.monotonic()
                raw=evaluate(case,arm,rep,complete)
                question=QUESTION if case in NOVEL or case in EXTRA else CASES[case][0]
                row={"shard":shard,"autonomous":raw,"hybrid":hybrid_score(question,raw),"seconds":round(time.monotonic()-start,3)}
                rows.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
            result=score_rows(rows,ids)
            print(json.dumps({"scope":"public synthetic sequential logical research","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(all(x["qualified"] for x in result["scores"].values()) and result["relation"]["qualified"],"autonomous, hybrid or relational gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
