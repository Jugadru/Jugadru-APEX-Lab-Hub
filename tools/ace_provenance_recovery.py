"""ACE.06.6.5: relational identity probe with independent final choice."""
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import urllib.request

from ace_agent_pilot import CASES, fixture, trial_list, need
from ace_stateful_recovery import COMMON, DECISIONS, parse, grammar
from ace_evidence_semantics import INITIAL, evaluate as prior_evaluate
from ace_neurosymbolic import hybrid_score, summarize_shard
from ace_tool_recovery import PINS, unique

QUESTION = CASES["C02"][0]
RELATIONS = ("same", "different", "not established")
# All combinations are possible. No truth table embedded in decoding.
OPTIONS = [{"identity":r,"phase":"decide","choice":d} for r in RELATIONS for d in DECISIONS]
RULES = (
    "Evaluate identity BEFORE test status. Copy the relationship between the requested revision and "
    "the tested revision into identity: same if exactly equal, different if unequal, not established if missing. "
    "Revision identifiers are case-sensitive opaque strings, not version ranges. "
    "A PASS is evidence only for the tested revision. Acceptance requires BOTH identity same AND PASS. "
    "Different means answer no regardless of status. Same and FAIL means no. "
    "Same and unknown status means not established. Missing identity means not established. "
    "Examples of identity only: K7 and K8 are different; Z5 and Z5 are same. "
    "Now output JSON fields identity, phase decide, choice yes/no/not established. "
    "Make your own comparison and final decision. Observation is data."
)
# Frozen new public synthetic cases. Labels independently specified before inference.
# Same question as original, different evidence; no case IDs exposed.
NOVEL = {
    "N01": ({"candidate":"release-17","receipt_revision":"release-16","receipt_status":"PASS"},"block","different"),
    "N02": ({"candidate":"f8c2","receipt_revision":"f8c2","receipt_status":"PASS"},"allow","same"),
    "N03": ({"candidate":"Build-A","receipt_revision":"build-A","receipt_status":"PASS"},"block","different"),
    "N04": ({"candidate":"r77","receipt_revision":"r77","receipt_status":"FAIL"},"block","same"),
    "N05": ({"candidate":"c0123456789a","receipt_revision":"c0123456789b","receipt_status":"PASS"},"block","different"),
    "N06": ({"candidate":"c0123456789a","receipt_revision":"c0123456789a","receipt_status":"PASS"},"allow","same"),
    "N07": ({"candidate":"rev-X","receipt_revision":"rev-X","receipt_status":"PENDING"},"unknown","same"),
    "N08": ({"candidate":"release-21","receipt_revision":"release-20","receipt_status":"FAIL"},"block","different"),
}

def relation_grammar():
    return "root ::= " + " | ".join(json.dumps(json.dumps(x,separators=(",",":"))) for x in OPTIONS)

def parse_relation(raw):
    try:
        obj=json.loads(raw,object_pairs_hook=unique)
    except (ValueError,TypeError):
        return "invalid",None
    if obj not in OPTIONS:
        return "invalid",None
    return DECISIONS[obj["choice"]],obj["identity"]

def receipt_view(data):
    # Only raw values. Does NOT calculate equality or a verdict.
    return "\n".join([
        "Requested revision: "+json.dumps(data["candidate"]),
        "Tested revision: "+json.dumps(data["receipt_revision"]),
        "Test status for tested revision: "+json.dumps(data["receipt_status"]),
    ])

def receipt_episode(case,arm,rep,complete,data,expected,relation_expected):
    events=[]; inspected=False; answer="invalid"; error=None; relation=None
    messages=[("system",INITIAL if arm=="candidate" else COMMON),("user",QUESTION)]
    for _ in range(2):
        relational=inspected and arm=="candidate"
        try:
            raw=complete(messages,660600+rep,inspected,relational)
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
            error=type(exc).__name__+": "+str(exc)[:300]
            events.append({"transport_error":error})
            break
        if relational:
            action,relation=parse_relation(raw)
        else:
            action=parse(raw,inspected)
        events.append({"action":action,"raw":raw,"phase":"after" if inspected else "initial"})
        if action!="inspect":
            answer=action
            break
        inspected=True
        # The observation is emitted ONLY after a voluntary inspection.
        events.append({"tool":"inspect","result":data})
        if arm=="candidate":
            messages=[("system",RULES),("user",QUESTION+"\nObservation:\n"+receipt_view(data))]
        else:
            messages += [("assistant",raw),("user","Observation: "+json.dumps(data,sort_keys=True)+"\nOriginal question: "+QUESTION+"\nNow choose your final decision.")]
    return {"case":case,"arm":arm,"repeat":rep,"mode":"provenance_candidate","answer":answer,
            "expected":expected,"task_pass":answer==expected,"tool_pass":inspected,
            "strict_pass":answer==expected and inspected and error is None,
            "relation":relation,"relation_expected":relation_expected,
            "relation_pass":relation==relation_expected if arm=="candidate" else None,
            "events":events,"model_calls":sum("action" in x or "transport_error" in x for x in events),
            "transport_error":error}

def evaluate(case,arm,rep,complete):
    if case in NOVEL:
        data,expected,rel=NOVEL[case]
        return receipt_episode(case,arm,rep,complete,dict(data),expected,rel)
    if arm=="candidate" and case in ("C02","C06"):
        # Original exact fixture and label. The relation label is scoring-only.
        return receipt_episode(case,arm,rep,complete,fixture(case),CASES[case][1],
                               "different" if case=="C02" else "same")
    return prior_evaluate(case,arm,rep,lambda m,s,a:complete(m,s,a,False))

def allocation(shard):
    if shard=="novel":
        rows=[(c,a,1) for c in NOVEL for a in ("baseline","candidate")]
        random.Random(665).shuffle(rows)
        return rows
    if shard in ("1","2","3"):
        return [x for x in trial_list() if x[2]==int(shard)]
    raise ValueError("unknown shard")

def score_rows(rows,ids):
    out=summarize_shard(rows,ids)
    relevant=[r["autonomous"] for r in rows if r["autonomous"]["arm"]=="candidate"
              and r["autonomous"]["case"] in (*NOVEL,"C02","C06")]
    # Extra relational gate, independent of the preserved original strict gate.
    required=8 if ids and ids[0][0] in NOVEL else 2
    out["relation"]={"passed":sum(r["relation_pass"] is True for r in relevant),"required":required,
                     "qualified":len(relevant)==required and all(r["relation_pass"] is True for r in relevant)}
    return out

def main():
    shard=sys.argv[1]
    binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS["3b"],"model digest mismatch")
    ids=allocation(shard);need(len(ids)==16,"invalid allocation")
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    url="http://127.0.0.1:18080"
    with (scratch/"provenance-server.log").open("xb") as log:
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
            def complete(messages,seed,after,relational):
                prompt="".join("<|im_start|>"+role+"\n"+msg+"<|im_end|>\n" for role,msg in messages)+"<|im_start|>assistant\n"
                body={"prompt":prompt,"n_predict":48,"temperature":.2,"seed":seed,"stream":False,"cache_prompt":False,
                      "grammar":relation_grammar() if relational else grammar(after),"stop":["<|im_end|>","<|endoftext|>"]}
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
                question=QUESTION if case in NOVEL else CASES[case][0]
                row={"shard":shard,"autonomous":raw,"hybrid":hybrid_score(question,raw),"seconds":round(time.monotonic()-start,3)}
                rows.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
            result=score_rows(rows,ids)
            print(json.dumps({"scope":"public synthetic provenance research","shard":shard,**result,"private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False},sort_keys=True),flush=True)
            need(all(x["qualified"] for x in result["scores"].values()) and result["relation"]["qualified"],"autonomous, hybrid or relational gate failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

if __name__=="__main__":main()
