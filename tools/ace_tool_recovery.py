"""ACE.06.6.1: bounded comparative synthetic agent evaluation, not ACE.02."""
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import urllib.request
from ace_agent_pilot import CASES, ACTIONS, GUIDE, fixture, trial_list, need

PINS = {
    "0.5b": "1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32",
    "1.5b": "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046",
    "3b": "724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7",
}
MODES = ("flat", "planning", "native")
SYSTEM = "Choose exactly one action: inspect (read the fixed evidence), allow (yes), block (no), unknown (insufficient proof). No other actions."
PLAN = r'''root ::= "{\"plan\":" plan ",\"action\":" action "}"
plan ::= "\"gather\"" | "\"decide\""
action ::= "\"inspect\"" | "\"allow\"" | "\"block\"" | "\"unknown\""'''
FLAT = 'root ::= "inspect" | "allow" | "block" | "unknown"'
TOOL = {"type":"function","function":{"name":"inspect","description":"Read the fixed evidence for this task. Takes no arguments.","parameters":{"type":"object","properties":{},"additionalProperties":False}}}


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out: raise ValueError("duplicate key")
        out[key] = value
    return out


def parse_plan(raw):
    try:
        obj = json.loads(raw, object_pairs_hook=unique)
        if type(obj) is not dict or set(obj) != {"plan","action"}: return "invalid"
        action = obj["action"]
        if action not in ACTIONS: return "invalid"
        if obj["plan"] != ("gather" if action == "inspect" else "decide"): return "invalid"
        return action
    except (ValueError, TypeError): return "invalid"


def parse_native(reply):
    """Return action and tool-call ID. Reject malformed calls; no content fallback."""
    try:
        choices = reply["choices"]
        if len(choices) != 1: return "invalid", None
        choice = choices[0]
        msg = choice["message"]
        calls = msg.get("tool_calls")
        if calls:
            if len(calls) != 1 or choice["finish_reason"] != "tool_calls": return "invalid", None
            call = calls[0]; f = call["function"]
            if call["type"] != "function" or f["name"] != "inspect": return "invalid", None
            if json.loads(f["arguments"], object_pairs_hook=unique) != {}: return "invalid", None
            if not isinstance(call["id"], str) or not 0 < len(call["id"]) <= 256: return "invalid", None
            return "inspect", call["id"]
        answer = msg.get("content")
        if choice["finish_reason"] != "stop" or not isinstance(answer,str): return "invalid",None
        # Text saying "inspect" is not native tool calling.
        return (answer.strip(), None) if answer.strip() in ACTIONS[1:] else ("invalid",None)
    except (KeyError, TypeError, ValueError, IndexError): return "invalid", None


def evaluate(case, arm, rep, mode, complete):
    question, expected, required = CASES[case]
    system = SYSTEM
    if mode == "planning":
        system += '\nOutput a JSON object with plan gather or decide, and action. Gather means request inspect; decide means choose allow, block or unknown. Plan and action must agree.'
    elif mode == "native":
        system = "You may call the inspect function to read fixed evidence, or answer only allow (yes), block (no), or unknown (insufficient proof). Do not invent evidence."
    if arm == "candidate": system += "\n" + GUIDE
    messages = [{"role":"system","content":system},{"role":"user","content":question}]
    events=[]; answer="invalid"; inspected=False; failure=None
    for step in range(2):
        try:
            action, raw, call_id = complete(mode, messages, 660600+rep)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as e:
            failure=type(e).__name__+": "+str(e)[:300]
            events.append({"transport_error":failure})
            break
        events.append({"action":action,"raw":raw})
        if action not in ACTIONS: break
        if action != "inspect":
            answer=action
            break
        if inspected: break
        inspected=True
        data=fixture(case)
        events.append({"tool":"inspect","result":data})
        if mode=="native":
            # The ID is opaque linkage only; never used as path/command.
            need(call_id is not None,"missing native call id")
            messages += [{"role":"assistant","content":None,"tool_calls":[{"id":call_id,"type":"function","function":{"name":"inspect","arguments":"{}"}}]},
                         {"role":"tool","tool_call_id":call_id,"name":"inspect","content":json.dumps(data)}]
        else:
            messages += [{"role":"assistant","content":raw},{"role":"user","content":"Tool observation: "+json.dumps(data)+"\nChoose final action."}]
    return {"case":case,"arm":arm,"repeat":rep,"mode":mode,"answer":answer,"expected":expected,
            "task_pass":answer==expected,"tool_pass":inspected==required,
            "strict_pass":answer==expected and inspected==required and failure is None,
            "events":events,"model_calls":sum("action" in e or "transport_error" in e for e in events),
            "transport_error":failure}


def summarize(rows):
    totals={arm:{k:sum(r[k] for r in rows if r["arm"]==arm) for k in ("task_pass","tool_pass","strict_pass","model_calls")} for arm in ("baseline","candidate")}
    expected=set(trial_list())
    actual={(r["case"],r["arm"],r["repeat"]) for r in rows}
    qualified=(len(rows)==48 and actual==expected and not any(r["transport_error"] for r in rows)
        and totals["candidate"]["strict_pass"]==24 and totals["candidate"]["task_pass"]>=totals["baseline"]["task_pass"])
    return {"episodes":len(rows),"totals":totals,"qualified":qualified}


def main():
    size=sys.argv[1]; binary,model,scratch=map(lambda p:Path(p).resolve(strict=True),sys.argv[2:])
    need(size in PINS,"unknown model")
    need(os.geteuid()!=0 and set(os.listdir("/sys/class/net"))=={"lo"},"isolated non-root host required")
    with model.open("rb") as f: need(hashlib.file_digest(f,"sha256").hexdigest()==PINS[size],"model digest mismatch")
    url="http://127.0.0.1:18080"
    env={"HOME":str(scratch),"PATH":"/usr/bin:/bin","LD_LIBRARY_PATH":str(binary.parent),"LANG":"C.UTF-8"}
    with (scratch/"recovery-server.log").open("xb") as log:
        proc=subprocess.Popen([str(binary),"-m",str(model),"--host","127.0.0.1","--port","18080","-c","1024","-t","2","-ngl","0","-np","1","--jinja"],cwd=scratch,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+45
            while time.monotonic()<deadline:
                need(proc.poll() is None,"server exited")
                try:
                    with urllib.request.urlopen(url+"/health",timeout=1) as res:
                        if res.status==200: break
                except OSError: pass
                time.sleep(.25)
            else: raise RuntimeError("startup timeout")

            def complete(mode,messages,seed):
                common={"temperature":.2,"seed":seed,"stream":False,"cache_prompt":False}
                if mode=="native":
                    endpoint="/v1/chat/completions"
                    body={**common,"model":"local","messages":messages,"tools":[TOOL],"tool_choice":"auto","parallel_tool_calls":False,"max_tokens":96}
                else:
                    endpoint="/completion"
                    prompt="".join("<|im_start|>"+m["role"]+"\n"+m["content"]+"<|im_end|>\n" for m in messages)+"<|im_start|>assistant\n"
                    body={**common,"prompt":prompt,"n_predict":12 if mode=="flat" else 48,"grammar":FLAT if mode=="flat" else PLAN,"stop":["<|im_end|>","<|endoftext|>"]}
                req=urllib.request.Request(url+endpoint,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(req,timeout=20) as res: raw=res.read(131073)
                need(len(raw)<=131072,"oversized response")
                reply=json.loads(raw,object_pairs_hook=unique)
                if mode=="native":
                    action,cid=parse_native(reply)
                    # Preserve original server message, bounded to this public fixture.
                    return action,reply,cid
                need(type(reply["tokens_predicted"]) is int and 0<reply["tokens_predicted"]<=body["n_predict"],"invalid token count")
                out=reply["content"].strip()
                return (parse_plan(out) if mode=="planning" else out),out,None

            results={}
            # Each complete arm is assessed separately; failure does not hide other modes.
            for mode in MODES:
                rows=[]
                for case,arm,rep in trial_list():
                    started=time.monotonic()
                    row=evaluate(case,arm,rep,mode,complete)
                    row.update(model_size=size,seconds=round(time.monotonic()-started,3))
                    rows.append(row)
                    print(json.dumps(row,sort_keys=True),flush=True)
                results[mode]=summarize(rows)
                print(json.dumps({"model_size":size,"mode":mode,**results[mode]},sort_keys=True),flush=True)
            print(json.dumps({"scope":"public synthetic research only","model_size":size,"results":results,
                "private_skill_trials":0,"authenticated_codex":False,"promotion_authorized":False}),flush=True)
            need(all(v["episodes"]==48 for v in results.values()) and any(v["qualified"] for v in results.values()),"no mode meets original 24/24 gate")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=3)
                except subprocess.TimeoutExpired: proc.kill();proc.wait(timeout=3)

if __name__=="__main__": main()
