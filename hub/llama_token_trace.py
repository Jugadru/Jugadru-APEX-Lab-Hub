"""Bounded runtime-declared sampler trace; no independent token or build certification."""
import hashlib
import re
from . import gateway as g, orchestrator as o

MARKER=b"APEX_SAMPLE_TRACE_V1"
SCOPE="runtime-declared sampler selection IDs including EOG; not independently verified"
MAX_TOKENS=256
MAX_VOCAB=2**31-1

def result(status,**extra):
    return {"schema":1,"status":status,"scope":SCOPE,"independently_verified":False,**extra}

def parse(raw):
    lines=[line for line in raw.splitlines() if MARKER in line]
    if not lines:return result("NOT_RUN")
    if len(lines)!=1 or len(lines[0])>4096:return result("INCONCLUSIVE")
    line=lines[0]
    if not re.fullmatch(rb"APEX_SAMPLE_TRACE_V1 [1-9][0-9]{0,9} [1-9][0-9]{0,2}( [0-9]{1,10}:[01])+",line):
        return result("INCONCLUSIVE")
    fields=line.split(b" ");vocab,count=map(int,fields[1:3])
    if not 1<=vocab<=MAX_VOCAB or not 1<=count<=MAX_TOKENS or len(fields)!=3+count:
        return result("INCONCLUSIVE")
    pairs=[tuple(map(int,x.split(b":"))) for x in fields[3:]]
    if any(not 0<=i<vocab for i,_ in pairs) or any(eog for _,eog in pairs[:-1]):
        return result("INCONCLUSIVE")
    ids=[i for i,_ in pairs];eog=bool(pairs[-1][1])
    canonical=encode_line(vocab,ids,eog)
    if line!=canonical:return result("INCONCLUSIVE")
    return result("OBSERVED",vocab_size=vocab,sampled_ids=ids,sampled_count=count,
                  final_eog=eog,non_eog_sampled_count=count-int(eog),
                  trace_sha256=hashlib.sha256(line).hexdigest())

def encode_line(vocab,ids,eog):
    return (f"APEX_SAMPLE_TRACE_V1 {vocab} {len(ids)} "+
            " ".join(f"{i}:{int(eog and k==len(ids)-1)}" for k,i in enumerate(ids))).encode("ascii")

def validate(value):
    o.require(isinstance(value,dict) and type(value.get("schema")) is int and value["schema"]==1,
              "Invalid sampler trace schema")
    status=value.get("status")
    if status in ("NOT_RUN","INCONCLUSIVE"):
        o.require(value==result(status) and value["independently_verified"] is False,"Invalid absent trace")
        return
    o.require(status=="OBSERVED" and type(value.get("vocab_size")) is int
              and 1<=value["vocab_size"]<=MAX_VOCAB and isinstance(value.get("sampled_ids"),list)
              and 1<=len(value["sampled_ids"])<=MAX_TOKENS
              and all(type(i) is int and 0<=i<value["vocab_size"] for i in value["sampled_ids"])
              and type(value.get("final_eog")) is bool
              and type(value.get("sampled_count")) is int and type(value.get("non_eog_sampled_count")) is int
              and value.get("independently_verified") is False,"Invalid sampler trace")
    expected=parse(encode_line(value["vocab_size"],value["sampled_ids"],value["final_eog"]))
    o.require(expected==value,"Sampler trace digest or count mismatch")
