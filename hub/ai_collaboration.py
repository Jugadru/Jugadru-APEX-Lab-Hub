"""Supervised review of linked provider contributions; no agent invocation or execution."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import uuid
from . import ai_delegation as delegation, ai_validation as validation
from . import ai_gateway as advisory, codex_bridge as codex, gateway as g, orchestrator as o
from .registry import Registry, encode, ident, now

ORDER=("chatgpt","codex","local_ai")
MAX_ACTIVE=16
SCHEMA=1

def linked(root,req):
    o.require(isinstance(req,dict) and set(req)=={"schema","delegations"}
              and type(req["schema"]) is int and req["schema"]==SCHEMA,"Invalid collaboration manifest")
    ids=req["delegations"]
    o.require(isinstance(ids,dict) and set(ids)==set(ORDER),"Three distinct provider roles required")
    for sid in ids.values():ident(sid)
    o.require(len(set(ids.values()))==3,"Duplicate delegation")
    router=delegation.Delegation(root)
    links={};contexts={};base=None
    for role in ORDER:
        v=router.get(ids[role]);p=v["plan"]
        o.require(v["state"]=="HANDED_OFF" and v["attempts"]==1 and
                  v["approval"]["sha256"]==v["plan_sha256"] and p["route"]["provider"]==role,
                  "Exact approved role handoff required")
        h=v["handoff"];down=p["downstream"]
        o.require(h["state_at_handoff"]=="PROPOSED" and h["separate_approval_required"] is True
                  and h["execution_authorized"] is False,"Unexpected handoff authority")
        if role=="codex":
            o.require(h["module"]=="codex_bridge","Wrong development route")
            q=codex.Bridge(root).get(h["id"])
            o.require(q["plan"]==down["plan"] and q["plan"]["target"]=="hub","Development binding mismatch")
            base=q["plan"]["base"];kind="codex"
        else:
            o.require(h["module"]=="ai_gateway","Wrong advisory route")
            q=advisory.Advisory(root).get(h["id"]);ctx=q["plan"]["context"]
            o.require(ctx==down["context"] and ctx["provider"]==role and
                      q["plan"].get("local_runtime")==down["runtime"],"Advisory binding mismatch")
            o.require(ctx["goal"] in (("review_plan","suggest_next_steps") if role=="chatgpt" else ("review_evidence",)),
                      "Wrong collaboration goal")
            o.require(all("architect" not in e["revisions"] for e in ctx["evidence"]),"Private reference denied")
            contexts[role]={e["memory_id"]:e for e in ctx["evidence"]};kind="advisory"
        o.require(q["plan_sha256"]==h["plan_sha256"],"Downstream plan changed")
        links[role]={"delegation_id":v["id"],"delegation_sha256":g.sha_json(v),"case_id":q["id"],
                     "plan_sha256":q["plan_sha256"],"kind":kind}
    o.require(len({x["case_id"] for x in links.values()})==3,"Duplicate downstream case")
    o.require(contexts["chatgpt"]==contexts["local_ai"] and bool(contexts["chatgpt"]),
              "Both advisers must use identical historical evidence metadata")
    revisions=[e["revisions"]["hub"] for e in contexts["chatgpt"].values() if "hub" in e["revisions"]]
    o.require(bool(revisions) and all(x==base for x in revisions),"Common exact Hub revision required")
    return {"schema":SCHEMA,"request":req,"links":links,"order":list(ORDER),"base":base,
            "evidence_sha256":g.sha_json(contexts["chatgpt"]),"execution_authorized":False,
            "external_transfer_authorized":False,"promotion_authorized":False,"memory_adoption_authorized":False}

def contribution(root,link,manifest):
    o.require(isinstance(manifest,dict),"Explicit operator claim manifest required")
    r=validation.review(root,link["kind"],link["case_id"],manifest)
    o.require(r["plan_sha256"]==link["plan_sha256"] and r["integrity"]=="PASS" and
              r["execution_authorized"] is False and r["promotion_authorized"] is False,"Invalid contribution report")
    if link["kind"]=="codex":
        o.require(r["builder_state"]=="PROPOSED","Only unexecuted Codex proposal permitted")
    return r

class Collaboration:
    def __init__(self,root):
        self.store=Registry(root)
        with self.store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS ai_collaborations (id TEXT PRIMARY KEY,state TEXT NOT NULL,snapshot TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS ai_collaboration_events (id TEXT NOT NULL REFERENCES ai_collaborations(id),seq INTEGER NOT NULL,action TEXT NOT NULL,at TEXT NOT NULL,snapshot TEXT NOT NULL,PRIMARY KEY(id,seq))")
            db.execute("CREATE TABLE IF NOT EXISTS ai_collaboration_members (delegation_id TEXT PRIMARY KEY,collaboration_id TEXT NOT NULL REFERENCES ai_collaborations(id))")
    def get(self,sid):
        with self.store.connect() as db:
            r=db.execute("SELECT state,snapshot FROM ai_collaborations WHERE id=?",(ident(sid),)).fetchone()
        o.require(r is not None,"Unknown collaboration")
        v=json.loads(r["snapshot"])
        o.require(v["id"]==sid and v["state"]==r["state"] and v["plan_sha256"]==g.sha_json(v["plan"]),
                  "Collaboration integrity mismatch")
        return v
    def _save(self,v,action,new=False):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE");raw=encode(v)
            if new:
                o.require(db.execute("SELECT COUNT(*) FROM ai_collaborations WHERE state IN ('PROPOSED','COLLECTING','QA_REQUIRED')").fetchone()[0]<MAX_ACTIVE,"Collaboration queue full")
                db.execute("INSERT INTO ai_collaborations VALUES (?,?,?)",(v["id"],v["state"],raw))
                for x in v["plan"]["links"].values():
                    o.require(db.execute("SELECT 1 FROM ai_collaboration_members WHERE delegation_id=?",(x["delegation_id"],)).fetchone() is None,"Delegation already consumed")
                    db.execute("INSERT INTO ai_collaboration_members VALUES (?,?)",(x["delegation_id"],v["id"]))
            else:db.execute("UPDATE ai_collaborations SET state=?,snapshot=? WHERE id=?",(v["state"],raw,v["id"]))
            seq=db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM ai_collaboration_events WHERE id=?",(v["id"],)).fetchone()[0]
            db.execute("INSERT INTO ai_collaboration_events VALUES (?,?,?,?,?)",(v["id"],seq,action,now(),raw))
    def propose(self,req):
        p=linked(self.store.root,req)
        v={"id":uuid.uuid4().hex,"state":"PROPOSED","plan":p,"plan_sha256":g.sha_json(p),
           "contributions":{},"execution_authorized":False,"promotion_authorized":False}
        self._save(v,"propose",True);return v
    def _current(self,v):
        o.require(linked(self.store.root,v["plan"]["request"])==v["plan"],"Collaboration links changed")
    def approve(self,sid,expected):
        with self.store.lock(sid):
            v=self.get(sid)
            o.require(v["state"]=="PROPOSED" and expected==v["plan_sha256"],"Exact collaboration approval required")
            self._current(v);v.update(state="COLLECTING",approval={"sha256":expected,"at":now()})
            self._save(v,"approve");return v
    def _check(self,v):
        self._current(v)
        for role,item in v["contributions"].items():
            o.require(contribution(self.store.root,v["plan"]["links"][role],item["manifest"])==item["report"],
                      "Previously collected contribution changed")
    def collect(self,sid,expected,role,manifest):
        with self.store.lock(sid):
            v=self.get(sid);items=v["contributions"]
            o.require(v["state"]=="COLLECTING" and expected==v["plan_sha256"]==v["approval"]["sha256"]
                      and len(items)<len(ORDER) and role==ORDER[len(items)],"Out-of-order or unauthorized contribution")
            self._check(v)
            r=contribution(self.store.root,v["plan"]["links"][role],manifest)
            items[role]={"manifest":manifest,"report":r}
            if r["disposition"]=="BLOCKED":v["state"]="BLOCKED"
            elif len(items)==len(ORDER):
                v.update(state="QA_REQUIRED",bundle_sha256=g.sha_json(items))
            self._save(v,"collect_"+role);return v
    def finalize(self,sid,expected,bundle,decision,note):
        with self.store.lock(sid):
            v=self.get(sid)
            o.require(v["state"]=="QA_REQUIRED" and expected==v["plan_sha256"]==v["approval"]["sha256"]
                      and bundle==v["bundle_sha256"]==g.sha_json(v["contributions"])
                      and decision in ("accept","reject"),"Exact QA bundle decision required")
            self._check(v)
            o.require(all(x["report"]["disposition"]=="REVIEW_REQUIRED" for x in v["contributions"].values()),
                      "Blocked contribution")
            v.update(state="REVIEWED" if decision=="accept" else "REJECTED",
                     qa={"decision":decision,"note":g.text(note),"bundle_sha256":bundle,"at":now(),
                         "identity":"operator declaration; not authenticated independent reviewer",
                         "semantic_certification":False,"execution_authorized":False})
            self._save(v,"qa");return v
    def cancel(self,sid):
        with self.store.lock(sid):
            v=self.get(sid);o.require(v["state"] in ("PROPOSED","COLLECTING","QA_REQUIRED"),"Terminal collaboration")
            v.update(state="CANCELLED");self._save(v,"cancel");return v

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",type=Path,required=True)
    s=p.add_subparsers(dest="mode",required=True)
    s.add_parser("propose").add_argument("manifest",type=Path)
    for n in ("show","approve","collect","finalize","cancel"):
        q=s.add_parser(n);q.add_argument("id")
        if n in ("approve","collect","finalize"):q.add_argument("--plan-sha256",required=True)
        if n=="collect":q.add_argument("--role",choices=ORDER,required=True);q.add_argument("--claims",type=Path,required=True)
        if n=="finalize":
            q.add_argument("--bundle-sha256",required=True);q.add_argument("--decision",choices=("accept","reject"),required=True);q.add_argument("--note",required=True)
    a=p.parse_args()
    try:
        h=Collaboration(a.registry)
        if a.mode=="propose":out=h.propose(g.read_request(a.manifest))
        elif a.mode=="approve":out=h.approve(a.id,a.plan_sha256)
        elif a.mode=="collect":out=h.collect(a.id,a.plan_sha256,a.role,g.read_request(a.claims))
        elif a.mode=="finalize":out=h.finalize(a.id,a.plan_sha256,a.bundle_sha256,a.decision,a.note)
        else:out=getattr(h,"get" if a.mode=="show" else a.mode)(a.id)
        print(json.dumps(out,indent=2,ensure_ascii=True))
        return 1 if out["state"] in ("BLOCKED","REJECTED") else 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):
        print("APEX_AI_COLLABORATION_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
