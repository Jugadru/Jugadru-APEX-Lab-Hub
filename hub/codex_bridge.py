"""Operator-mediated Codex task exchange; never invokes a model or executes edits."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid
from . import code_builder as b, development as d, gateway as g, orchestrator as o
from .registry import Registry, encode, ident, now

SCHEMA=1
TTL=900
MAX_ACTIVE=16
MAX_RESPONSE_BYTES=800000

def snapshot(row,checkout,home):
    o.require(row["target"]=="hub" and row["state"]=="PLANNED" and not row["candidates"],
              "Initial reviewed Hub development plan required")
    paths=d.scope(row["scope"])
    o.require(1<=len(paths)<=b.MAX_FILES and all(b.FILE.fullmatch(p) for p in paths),
              "Scope exceeds Builder policy")
    parent=row["base"]
    root,_=o.checked_targets([("hub",checkout,parent)])["hub"]
    o.require(not home.is_relative_to(root) and not root.is_relative_to(home),"Separate registry required")
    files=[{"path":p,"expected_blob":b.file_blob(root,home,parent,p)} for p in paths]
    o.require(all(not f["path"].startswith("tests/") or f["expected_blob"] is None for f in files),
              "Existing test changes denied")
    return {"schema":SCHEMA,"provider":"codex","target":"hub","development_id":row["id"],
            "development_sha256":g.sha_json(row),"base":parent,"objective":row["objective"],
            "reviewed_plan":row["plan"],"files":files,
            "limits":{"max_files":b.MAX_FILES,"max_file_bytes":b.MAX_BYTES,"max_total_bytes":b.MAX_TOTAL},
            "execution_authorized":False,"remote_write_authorized":False,"merge_authorized":False}

def packet(case):
    plan=case["plan"]
    return {"schema":SCHEMA,"mode":"operator_mediated","task":plan,
            "instructions":"Use only the reviewed public Hub revision and allowed files. Return the filled response_template JSON with full UTF-8 text edits; no shell commands, workflow changes, or actions. Do not claim tests ran. Operator reviews code separately.",
            "response_template":{"schema":SCHEMA,"case_id":case["id"],"plan_sha256":case["plan_sha256"],
                "development_sha256":plan["development_sha256"],"edits":[]},
            "model_identity_verified":False,"external_delivery_confirmed":False}

def validate(case,raw,row):
    expected=packet(case)["response_template"]
    o.require(isinstance(raw,dict) and set(raw)==set(expected) and type(raw["schema"]) is int
              and raw["schema"]==SCHEMA and all(raw[k]==expected[k] for k in
              ("case_id","plan_sha256","development_sha256")),"Response binding mismatch")
    o.require(g.sha_json(row)==case["plan"]["development_sha256"],"Development plan changed")
    req={"schema":1,"development_id":row["id"],"edits":raw["edits"]}
    plan=b.manifest(req,row)
    allowed={f["path"]:f["expected_blob"] for f in case["plan"]["files"]}
    o.require(all(e["path"] in allowed and e["expected_blob"]==allowed[e["path"]] for e in plan["edits"]),
              "Expected blob differs from exported task")
    o.require(len(encode(raw).encode())<=MAX_RESPONSE_BYTES,"Response too large")
    return req

def read_response(path):
    with Path(path).open("rb") as f:raw=f.read(MAX_RESPONSE_BYTES+1)
    o.require(len(raw)<=MAX_RESPONSE_BYTES,"Response too large")
    return json.loads(raw,object_pairs_hook=o.unique_object,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))

class Bridge:
    def __init__(self,root):
        self.store=Registry(root)
        self.dev=d.Development(self.store.root)
        self.builder=b.Builder(self.store.root)
        with self.store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS codex_cases (id TEXT PRIMARY KEY,state TEXT NOT NULL,snapshot TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS codex_events (id TEXT NOT NULL REFERENCES codex_cases(id),seq INTEGER NOT NULL,action TEXT NOT NULL,at TEXT NOT NULL,snapshot TEXT NOT NULL,PRIMARY KEY(id,seq))")
    def get(self,sid):
        with self.store.connect() as db:
            r=db.execute("SELECT state,snapshot FROM codex_cases WHERE id=?",(ident(sid),)).fetchone()
        o.require(r is not None,"Unknown Codex case")
        v=json.loads(r["snapshot"])
        o.require(v["id"]==sid and v["state"]==r["state"] and v["plan_sha256"]==g.sha_json(v["plan"]),"Case integrity mismatch")
        return v
    def _save(self,v,action,new=False):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            payload=encode(v)
            if new:
                o.require(db.execute("SELECT COUNT(*) FROM codex_cases WHERE state IN ('PROPOSED','APPROVED','RELEASED','IMPORTING')").fetchone()[0]<MAX_ACTIVE,"Codex queue full")
                db.execute("INSERT INTO codex_cases VALUES (?,?,?)",(v["id"],v["state"],payload))
            else:db.execute("UPDATE codex_cases SET state=?,snapshot=? WHERE id=?",(v["state"],payload,v["id"]))
            seq=db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM codex_events WHERE id=?",(v["id"],)).fetchone()[0]
            db.execute("INSERT INTO codex_events VALUES (?,?,?,?,?)",(v["id"],seq,action,now(),payload))
    def prepare(self,development_id,checkout,expected_plan=None):
        with self.store.lock(development_id):
            row=self.dev.get(development_id)
            plan=snapshot(row,checkout,self.store.root)
            if expected_plan is not None:
                o.require(plan==expected_plan,"Delegated development plan changed")
            v={"id":uuid.uuid4().hex,"state":"PROPOSED","plan":plan,"plan_sha256":g.sha_json(plan),
               "releases":0,"execution_authorized":False,"merge_authorized":False}
            self._save(v,"prepare",True)
            return v
    def _current(self,v):
        row=self.dev.get(v["plan"]["development_id"])
        o.require(g.sha_json(row)==v["plan"]["development_sha256"],"Development plan changed")
        return row
    def approve(self,sid,expected):
        with self.store.lock(sid):
            v=self.get(sid)
            with self.store.lock(v["plan"]["development_id"]):
                self._current(v)
                o.require(v["state"]=="PROPOSED" and expected==v["plan_sha256"],"Exact export approval required")
                v.update(state="APPROVED",approval={"sha256":expected,"expires":(datetime.now(timezone.utc)+timedelta(seconds=TTL)).isoformat()})
                self._save(v,"approve");return v
    def release(self,sid,expected):
        with self.store.lock(sid):
            v=self.get(sid)
            with self.store.lock(v["plan"]["development_id"]):
                self._current(v)
                o.require(v["state"]=="APPROVED" and v["releases"]==0 and expected==v["plan_sha256"]==v["approval"]["sha256"],
                          "Exact one-shot approval required")
                o.require(datetime.now(timezone.utc)<datetime.fromisoformat(v["approval"]["expires"]),"Approval expired")
                payload=packet(v)
                v.update(state="RELEASED",releases=1,packet_sha256=g.sha_json(payload))
                self._save(v,"release");return payload
    def intake(self,sid,expected,raw):
        with self.store.lock(sid):
            v=self.get(sid)
            with self.store.lock(v["plan"]["development_id"]):
                row=self._current(v)
                o.require(v["state"]=="RELEASED" and v["releases"]==1 and expected==v["plan_sha256"]
                    and v["packet_sha256"]==g.sha_json(packet(v)),"Exact released packet required")
                req=validate(v,raw,row)
                v.update(state="IMPORTING",response_sha256=g.sha_json(raw))
                self._save(v,"import_claim")
                try:
                    q=self.builder.propose(req)
                    o.require(q["state"]=="PROPOSED" and q["plan"]["development_sha256"]==v["plan"]["development_sha256"],
                              "Unexpected Builder proposal")
                    v.update(state="IMPORTED",builder_id=q["id"],builder_plan_sha256=q["plan_sha256"],
                             model_identity_verified=False,execution_authorized=False)
                    self._save(v,"import")
                except (ValueError,OSError,KeyError,TypeError,sqlite3.Error) as exc:
                    v.update(state="BLOCKED",reason=type(exc).__name__)
                    self._save(v,"blocked")
                return v
    def cancel(self,sid):
        with self.store.lock(sid):
            v=self.get(sid)
            o.require(v["state"] in ("PROPOSED","APPROVED","RELEASED"),"Cannot cancel claimed or terminal case")
            v.update(state="CANCELLED");self._save(v,"cancel");return v
    def recover(self,sid):
        with self.store.lock(sid):
            v=self.get(sid)
            o.require(v["state"]=="IMPORTING","Only interrupted import can be recovered")
            v.update(state="BLOCKED",reason="Inspect existing Builder proposals; no replay")
            self._save(v,"recover");return v

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry",type=Path,required=True)
    sub=p.add_subparsers(dest="mode",required=True)
    q=sub.add_parser("prepare");q.add_argument("id");q.add_argument("--checkout",type=Path,required=True)
    for n in ("show","approve","export","import","cancel","recover"):
        q=sub.add_parser(n);q.add_argument("id")
        if n in ("approve","export","import"):q.add_argument("--plan-sha256",required=True)
        if n=="import":q.add_argument("response",type=Path)
    a=p.parse_args()
    try:
        h=Bridge(a.registry)
        if a.mode=="prepare":out=h.prepare(a.id,a.checkout)
        elif a.mode=="approve":out=h.approve(a.id,a.plan_sha256)
        elif a.mode=="export":out=h.release(a.id,a.plan_sha256)
        elif a.mode=="import":out=h.intake(a.id,a.plan_sha256,read_response(a.response))
        else:out=getattr(h,"get" if a.mode=="show" else a.mode)(a.id)
        print(json.dumps(out,indent=2,ensure_ascii=True))
        return 1 if out.get("state")=="BLOCKED" else 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error,subprocess.SubprocessError):
        print("APEX_CODEX_BRIDGE_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
