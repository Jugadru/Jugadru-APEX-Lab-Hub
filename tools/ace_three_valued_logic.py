"""ACE.06.6.7: independent neural status and K3 conjunction stages."""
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
from ace_provenance_recovery import QUESTION, NOVEL, RELATIONS, receipt_episode as prior_receipt_episode
from ace_logical_generalization import EXTRA, IDENTITY_PROMPT, identity_view, choices_grammar
from ace_logical_generalization import allocation as prior_allocation, evaluate as prior_evaluate
from ace_neurosymbolic import hybrid_score, summarize_shard
from ace_tool_recovery import PINS, unique

VALUES = ("T", "F", "U")
IDENTITY_VALUES = {"same":"T", "different":"F", "not established":"U"}
OUTCOMES = {"T":"allow", "F":"block", "U":"unknown"}
STATUS_PROMPT = (
    "Classify only the execution evidence in a synthetic test receipt. "
    "Use T when the status is PASS (completed successfully). "
    "Use F when the status is FAIL (completed unsuccessfully). "
    "Use U when there is no completed outcome, including PENDING, SKIPPED or other unresolved status. "
    "SKIPPED means not executed, not failed. PENDING means no completed result, not failed. "
    "Return only T, F, or U. Do not consider identity or acceptance."
)
AND_PROMPT = (
    "Compute the strong Kleene conjunction of two supplied truth values I and S. "
    "T means true, F means false, U means unknown. "
    "The full truth table is: T AND T = T; T AND F = F; T AND U = U; "
    "F AND T = F; F AND F = F; F AND U = F; "
    "U AND T = U; U AND F = F; U AND U = U. "
    "False dominates unknown in AND. Unknown is not false. "
    "Find the appropriate row for the two given symbols. Return only T, F or U."
)
# Balanced 2 x 4 factorial receipt set, with new identifiers, frozen before inference.
MATRIX = {
    "K01": ({"candidate":"qa-91","receipt_revision":"qa-91","receipt_status":"PASS"},"allow","same","T"),
    "K02": ({"candidate":"Lb.27","receipt_revision":"Lb.27","receipt_status":"FAIL"},"block","same","F"),
    "K03": ({"candidate":"h8-N","receipt_revision":"h8-N","receipt_status":"PENDING"},"unknown","same","U"),
    "K04": ({"candidate":"p002","receipt_revision":"p002","receipt_status":"SKIPPED"},"unknown","same","U"),
    "K05": ({"candidate":"T6a","receipt_revision":"T6A","receipt_status":"PASS"},"block","different","T"),
    "K06": ({"candidate":"rc-9","receipt_revision":"rc-90","receipt_status":"FAIL"},"block","different","F"),
    "K07": ({"candidate":"v.105","receipt_revision":"v.104","receipt_status":"PENDING"},"block","different","U"),
    "K08": ({"candidate":"x2q","receipt_revision":"x2p","receipt_status":"SKIPPED"},"block","different","U"),
}
ALL_RECEIPTS = set(NOVEL) | set(EXTRA) | set(MATRIX) | {"C02","C06"}

def reference_and(a,b):
    """Independent mathematical test oracle. Never called in inference."""
    rank={"F":0,"U":1,"T":2}
    return ("F","U","T")[min(rank[a],rank[b])]

def reference_status(status):
    """Scoring only, not used in prompts or to correct a model response."""
    return {"PASS":"T","FAIL":"F"}.get(status,"U")

def and_view(relation,status_prediction):
    # Encode the uncorrected neural relation, and preserve the uncorrected status output.
    # No truth table lookup, answer calculation, or gold label here.
    return "I = "+IDENTITY_VALUES[relation]+"\nS = "+status_prediction

def receipt_candidate(case,rep,complete,data,expected,relation_expected):
    events=[];calls=[];inspected=False;answer="invalid";relation=None;status_prediction=None;error=None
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
                status=infer("status",[("system",STATUS_PROMPT),("user","Reported status: "+json.dumps(data["receipt_status"]))])
                if status not in VALUES:
                    events.append({"action":"invalid","raw":status,"phase":"status"})
                else:
                    status_prediction=status
                    final=infer("kleene",[("system",AND_PROMPT),("user",and_view(relation,status_prediction))])
                    answer=OUTCOMES.get(final,"invalid")
                    events.append({"action":answer,"raw":final,"phase":"after","model_identity":relation,"model_status":status_prediction})
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        error=type(exc).__name__+": "+str(exc)[:300]
        events.append({"transport_error":error})
    # Gold status enters only AFTER inference is complete.
    gold_status=reference_status(data["receipt_status"])
    return {"case":case,"arm":"candidate","repeat":rep,"mode":"neural_kleene",
            "answer":answer,"expected":expected,"task_pass":answer==expected,"tool_pass":inspected,
            "strict_pass":answer==expected and inspected and error is None,
            "relation":relation,"relation_expected":relation_expected,"relation_pass":relation==relation_expected,
            "status_prediction":status_prediction,"status_expected":gold_status,"status_pass":status_prediction==gold_status,
            "events":events,"inference_trace":calls,"model_calls":len(calls),"transport_error":error}

def evaluate(case,arm,rep,complete):
    if case in MATRIX:
        data,label,rel,_=MATRIX[case]
    elif case in EXTRA:
        data,label,rel=EXTRA[case]
    elif case in NOVEL:
        data,label,rel=NOVEL[case]
    elif arm=="candidate" and case in ("C02","C06"):
        data,label,rel=fixture(case),CASES[case][1],("different" if case=="C02" else "same")
    else:
        return prior_evaluate(case,arm,rep,complete)
    if arm=="candidate":
        return receipt_candidate(case,rep,complete,dict(data),label,rel)
    if case in MATRIX:
        return prior_receipt_episode(case,arm,rep,lambda m,s,a,r:complete(m,s,"after" if a else "initial"),dict(data),label,rel)
    return prior_evaluate(case,arm,rep,complete)

def allocation(shard):
    if shard!="matrix":
        return prior_allocation(shard)
    rows=[(c,a,1) for c in MATRIX for a in ("baseline","candidate")]
    random.Random(667).shuffle(rows)
    return rows

def score_rows(rows,ids):
    result=summarize_shard(rows,ids)
    relevant=[r["autonomous"] for r in rows if r["autonomous"]["arm"]=="candidate" and r["autonomous"]["case"] in ALL_RECEIPTS]
    required=sum(a=="candidate" and c in ALL_RECEIPTS for c,a,_ in ids)
    for metric in ("relation","status"):
        key=metric+"_pass"
        result[metric]={"passed":sum(r[key] is True for r in relevant),"required":required,
                        "qualified":result["complete"] and len(relevant)==required and all(r[key] is True for r in relevant)}
    return result

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=allocation(shard);need(len(ids)==16,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"kleene-server.log").open("xb") as log:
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
                      "grammar":choices_grammar(RELATIONS) if stage=="identity" else choices_grammar(VALUES) if stage in ("status","kleene") else grammar(stage=="after"),"stop":["<|im_end|>","<|endoftext|>"]}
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
                question=QUESTION if case in NOVEL or case in EXTRA or case in MATRIX else CASES[case][0]
                row={"shard":shard,"autonomous":raw,"hybrid":hybrid_score(question,raw),"seconds":round(time.monotonic()-start,3)}
                rows.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
            result=score_rows(rows,ids)
            print(json.dumps({"scope":"public synthetic neural Kleene research","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(all(x["qualified"] for x in result["scores"].values()) and result["relation"]["qualified"] and result["status"]["qualified"],"autonomous, hybrid, relation or status gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
