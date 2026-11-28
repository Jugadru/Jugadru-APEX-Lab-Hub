"""Deterministic operator-approved routing; only unapproved downstream proposals."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid
from . import ai_gateway as a, ai_provider as p, codex_bridge as c, local_ai as l
from . import development as d, gateway as g, orchestrator as o
from .registry import Registry, encode, ident, now

SCHEMA=1
TTL=900
MAX_ACTIVE=16
PROVIDERS=frozenset(("chatgpt","local_ai","codex"))

def readiness(available):
    o.require(isinstance(available,list) and len(available)<=3 and
              all(type(x) is str and x in PROVIDERS for x in available) and
              len(set(available))==len(available),"Invalid operator readiness declaration")
    return sorted(available)

def route(req,available):
    o.require(isinstance(req,dict) and type(req.get("schema")) is int and req["schema"]==SCHEMA,
              "Invalid task schema")
    kind=req.get("kind")
    if kind=="advisory":
        o.require(set(req)=={"schema","kind","department","goal","evidence_ids"},"Invalid advisory task fields")
        department=g.department(req["department"])
        goal=req["goal"]
        o.require(type(goal) is str and goal in p.GOALS,"Invalid advisory goal")
        ids=req["evidence_ids"]
        o.require(isinstance(ids,list) and 1<=len(ids)<=4 and all(type(x) is str for x in ids)
                  and len(set(ids))==len(ids),"Select 1..4 unique evidence IDs")
        for x in ids:ident(x)
        preference=("local_ai","chatgpt") if goal=="review_evidence" and department in ("quality","performance","research") else ("chatgpt","local_ai")
        eligible=[x for x in preference if x in available]
        for x in eligible:p.resolve(x,goal)
    elif kind=="development":
        o.require(set(req)=={"schema","kind","development_id"},"Invalid development task fields")
        ident(req["development_id"])
        preference=("codex",)
        eligible=["codex"] if "codex" in available and p.catalog()["development_bridge"]["available"] else []
    else:raise ValueError("Unknown task kind")
    o.require(bool(eligible),"No declared eligible provider")
    return {"provider":eligible[0],"preference":list(preference),"eligible":eligible,
            "selection_basis":"fixed task policy and operator declaration; no measured model ranking"}

def plan(req,available,root,source=None,checkout=None,runtime=None):
    available=readiness(available)
    r=route(req,available);provider=r["provider"]
    if req["kind"]=="advisory":
        o.require(source is not None and checkout is None,"Bind only a memory source")
        request={"schema":1,"department":req["department"],"provider":provider,
                 "goal":req["goal"],"evidence_ids":req["evidence_ids"]}
        context=a.build(request,a.ReadOnlyMemory(source))
        if provider=="local_ai":
            l.check_context(context);l.check_binding(runtime)
        else:o.require(runtime is None,"Runtime only for selected local AI")
        downstream={"request":request,"context":context,"runtime":runtime}
    else:
        o.require(checkout is not None and source is None and runtime is None,"Bind only Hub checkout")
        dev=d.Development(root)
        with dev.store.lock(req["development_id"]):
            downstream={"plan":c.snapshot(dev.get(req["development_id"]),checkout,Path(root))}
    return {"schema":SCHEMA,"request":req,"declared_available":available,"route":r,
            "downstream":downstream,"max_handoffs":1,"ttl_seconds":TTL,
            "execution_authorized":False,"external_transfer_authorized":False,
            "merge_authorized":False,"automatic_fallback":False}

class Delegation:
    def __init__(self,root):
        self.store=Registry(root)
        with self.store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS ai_delegations (id TEXT PRIMARY KEY,state TEXT NOT NULL,snapshot TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS ai_delegation_events (id TEXT NOT NULL REFERENCES ai_delegations(id),seq INTEGER NOT NULL,action TEXT NOT NULL,at TEXT NOT NULL,snapshot TEXT NOT NULL,PRIMARY KEY(id,seq))")
    def get(self,sid):
        with self.store.connect() as db:
            r=db.execute("SELECT state,snapshot FROM ai_delegations WHERE id=?",(ident(sid),)).fetchone()
        o.require(r is not None,"Unknown delegation")
        v=json.loads(r["snapshot"])
        o.require(v["id"]==sid and v["state"]==r["state"] and v["plan_sha256"]==g.sha_json(v["plan"]),"Delegation integrity mismatch")
        return v
    def _save(self,v,action,new=False):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            raw=encode(v)
            if new:
                o.require(db.execute("SELECT COUNT(*) FROM ai_delegations WHERE state IN ('PROPOSED','APPROVED','HANDING_OFF')").fetchone()[0]<MAX_ACTIVE,"Delegation queue full")
                db.execute("INSERT INTO ai_delegations VALUES (?,?,?)",(v["id"],v["state"],raw))
            else:db.execute("UPDATE ai_delegations SET state=?,snapshot=? WHERE id=?",(v["state"],raw,v["id"]))
            seq=db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM ai_delegation_events WHERE id=?",(v["id"],)).fetchone()[0]
            db.execute("INSERT INTO ai_delegation_events VALUES (?,?,?,?,?)",(v["id"],seq,action,now(),raw))
    def propose(self,req,available,source=None,checkout=None,runtime=None):
        v=plan(req,available,self.store.root,source,checkout,runtime)
        row={"id":uuid.uuid4().hex,"state":"PROPOSED","plan":v,"plan_sha256":g.sha_json(v),
             "attempts":0,"execution_authorized":False}
        self._save(row,"propose",True);return row
    def approve(self,sid,expected):
        with self.store.lock(sid):
            v=self.get(sid)
            o.require(v["state"]=="PROPOSED" and expected==v["plan_sha256"],"Exact routing approval required")
            v.update(state="APPROVED",approval={"sha256":expected,"expires":(datetime.now(timezone.utc)+timedelta(seconds=TTL)).isoformat()})
            self._save(v,"approve");return v
    def handoff(self,sid,expected,source=None,checkout=None):
        with self.store.lock(sid):
            v=self.get(sid);f=v["plan"];down=f["downstream"]
            o.require(v["state"]=="APPROVED" and v["attempts"]==0 and
                      expected==v["plan_sha256"]==v["approval"]["sha256"],"Exact approved route required")
            o.require(datetime.now(timezone.utc)<datetime.fromisoformat(v["approval"]["expires"]),"Approval expired")
            # Revalidate current policy and inputs; never reroute or invoke a model.
            runtime=down.get("runtime")
            o.require(plan(f["request"],f["declared_available"],self.store.root,source,checkout,runtime)==f,
                      "Delegation inputs or policy changed")
            o.require(datetime.now(timezone.utc)<datetime.fromisoformat(v["approval"]["expires"]),"Approval expired")
            v.update(state="HANDING_OFF",attempts=1);self._save(v,"claim")
            try:
                if f["route"]["provider"]=="codex":
                    q=c.Bridge(self.store.root).prepare(f["request"]["development_id"],checkout,expected_plan=down["plan"])
                    module="codex_bridge"
                else:
                    q=a.Advisory(self.store.root).propose(down["request"],source,runtime,expected_context=down["context"])
                    module="ai_gateway"
                o.require(q["state"]=="PROPOSED" and q["releases"]==0,"Unexpected downstream authority")
                v.update(state="HANDED_OFF",handoff={"module":module,"id":q["id"],"plan_sha256":q["plan_sha256"],
                    "state_at_handoff":"PROPOSED","execution_authorized":False,"separate_approval_required":True})
                self._save(v,"handoff")
            except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error,subprocess.SubprocessError) as exc:
                v.update(state="BLOCKED",reason=type(exc).__name__);self._save(v,"blocked")
            return v
    def cancel(self,sid):
        with self.store.lock(sid):
            v=self.get(sid);o.require(v["state"] in ("PROPOSED","APPROVED"),"Cannot cancel claimed handoff")
            v.update(state="CANCELLED");self._save(v,"cancel");return v
    def recover(self,sid):
        with self.store.lock(sid):
            v=self.get(sid);o.require(v["state"]=="HANDING_OFF","Only interrupted handoff may be recovered")
            v.update(state="BLOCKED",reason="Inspect downstream proposals; no replay")
            self._save(v,"recover");return v

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--registry",type=Path,required=True)
    sub=parser.add_subparsers(dest="mode",required=True)
    q=sub.add_parser("propose");q.add_argument("manifest",type=Path);q.add_argument("--available",action="append",choices=sorted(PROVIDERS),required=True)
    q.add_argument("--source",type=Path);q.add_argument("--checkout",type=Path)
    q.add_argument("--runtime",type=Path);q.add_argument("--model",type=Path);q.add_argument("--profile",choices=sorted(l.PROFILES))
    for n in ("show","approve","handoff","cancel","recover"):
        q=sub.add_parser(n);q.add_argument("id")
        if n in ("approve","handoff"):q.add_argument("--plan-sha256",required=True)
        if n=="handoff":q.add_argument("--source",type=Path);q.add_argument("--checkout",type=Path)
    args=parser.parse_args()
    try:
        h=Delegation(args.registry)
        if args.mode=="propose":
            parts=(args.runtime,args.model,args.profile)
            o.require(all(parts) or not any(parts),"Complete local runtime binding required")
            runtime=l.bind(*parts) if all(parts) else None
            out=h.propose(g.read_request(args.manifest),args.available,args.source,args.checkout,runtime)
        elif args.mode=="approve":out=h.approve(args.id,args.plan_sha256)
        elif args.mode=="handoff":out=h.handoff(args.id,args.plan_sha256,args.source,args.checkout)
        else:out=getattr(h,"get" if args.mode=="show" else args.mode)(args.id)
        print(json.dumps(out,indent=2,ensure_ascii=True))
        return 1 if out.get("state")=="BLOCKED" else 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error,subprocess.SubprocessError):
        print("APEX_AI_DELEGATION_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
