"""Private operator-declared engineering notes; never verified scientific evidence."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import uuid
from . import ai_collaboration as c, knowledge as k, gateway as g, orchestrator as o
from .registry import Registry, encode, ident, now

SCHEMA=1
MAX_ENTRIES=2048
MAX_CONTEXT=16384
KINDS=frozenset(("decision","lesson","solution","failure"))
FIELDS={"schema","collaboration_id","source_sha256","kind","department","title","body","tags","supersedes"}

def annotation(req):
    o.require(isinstance(req,dict) and set(req)==FIELDS and type(req["schema"]) is int
              and req["schema"]==SCHEMA,"Invalid AI memory schema")
    ident(req["collaboration_id"]);k.sha(req["source_sha256"])
    o.require(type(req["kind"]) is str and req["kind"] in KINDS,"Invalid memory kind")
    g.department(req["department"])
    title=g.text(req["title"],120);body=g.text(req["body"],3000)
    o.require(all(ord(x)>=32 or x in "\n\t" for x in title+body),"Control character denied")
    tags=req["tags"]
    o.require(isinstance(tags,list) and len(tags)<=12 and all(type(t) is str and k.TAG.fullmatch(t) for t in tags)
              and len(set(tags))==len(tags),"Invalid memory tags")
    if req["supersedes"] is not None:ident(req["supersedes"])
    return {**req,"title":title,"body":body,"tags":sorted(tags)}

def provenance(root,sid):
    # Existing collaboration validator owns the source policy; this is not a new QA gate.
    h=c.Collaboration(root)
    with h.store.lock(sid):
        v=h.get(sid);p=v["plan"]
        o.require(v["state"] in ("REVIEWED","REJECTED") and v["approval"]["sha256"]==v["plan_sha256"]
                  and set(v["contributions"])==set(c.ORDER),"Completed QA decision required")
        bundle=g.sha_json(v["contributions"]);qa=v["qa"]
        o.require(v["bundle_sha256"]==qa["bundle_sha256"]==bundle and
                  qa["decision"]==("accept" if v["state"]=="REVIEWED" else "reject") and
                  qa["semantic_certification"] is False and qa["execution_authorized"] is False
                  and v["execution_authorized"] is False and v["promotion_authorized"] is False,
                  "QA bundle or authority mismatch")
        h._check(v)
        reports={}
        for role,item in v["contributions"].items():
            r=item["report"]
            o.require(r["integrity"]=="PASS" and r["disposition"]=="REVIEW_REQUIRED" and
                      r["semantic_validation"]=="NOT_RUN" and r["execution_authorized"] is False,
                      "Contribution is not eligible for declared memory")
            reports[role]={"report_sha256":k.sha(r["report_sha256"]),"response_sha256":k.sha(r["response_sha256"])}
        o.require(o.SHA.fullmatch(p["base"]),"Invalid base")
        return {"collaboration_id":sid,"source_sha256":g.sha_json(v),"plan_sha256":v["plan_sha256"],
                "bundle_sha256":bundle,"base":p["base"],"evidence_sha256":k.sha(p["evidence_sha256"]),
                "qa_state":v["state"],"reports":reports,"semantic_validation":"NOT_RUN",
                "source_evidence_reverification":"NOT_RUN","candidate_execution":"NOT_RUN_AT_REVIEW"}

class Memory:
    def __init__(self,root):
        self.store=Registry(root)
        with self.store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS ai_memory (id TEXT PRIMARY KEY,snapshot TEXT NOT NULL,annotation_sha256 TEXT NOT NULL UNIQUE,supersedes TEXT UNIQUE REFERENCES ai_memory(id))")
    def _get(self,db,sid):
        r=db.execute("SELECT snapshot,annotation_sha256,supersedes FROM ai_memory WHERE id=?",(ident(sid),)).fetchone()
        o.require(r is not None,"Unknown AI memory")
        v=json.loads(r["snapshot"])
        o.require(v["id"]==sid and v["state"]=="DECLARED" and v["digest"]==g.sha_json({k:x for k,x in v.items() if k!="digest"})
                  and g.sha_json(v["annotation"])==r["annotation_sha256"] and
                  v["annotation"]["supersedes"]==r["supersedes"],"Memory integrity mismatch")
        return v
    def get(self,sid):
        with self.store.connect() as db:return self._get(db,sid)
    def source(self,sid):
        return provenance(self.store.root,sid)
    def remember(self,req):
        a=annotation(req);p=self.source(a["collaboration_id"])
        o.require(a["source_sha256"]==p["source_sha256"],"Exact source approval required")
        o.require(p["qa_state"]=="REVIEWED" or a["kind"] in ("lesson","failure"),
                  "Rejected bundle may only supply lessons or failure notes")
        digest=g.sha_json(a)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            previous=db.execute("SELECT id FROM ai_memory WHERE annotation_sha256=?",(digest,)).fetchone()
            if previous:
                v=self._get(db,previous["id"])
                o.require(v["provenance"]==p,"Source differs from preserved note")
                return v
            o.require(db.execute("SELECT COUNT(*) FROM ai_memory").fetchone()[0]<MAX_ENTRIES,"AI memory capacity reached")
            parent=a["supersedes"]
            if parent:
                old=self._get(db,parent)
                o.require(old["annotation"]["kind"]==a["kind"] and old["annotation"]["department"]==a["department"],
                          "Incompatible supersession")
                o.require(db.execute("SELECT 1 FROM ai_memory WHERE supersedes=?",(parent,)).fetchone() is None,
                          "Note already superseded")
            v={"schema":SCHEMA,"id":uuid.uuid4().hex,"created":now(),"state":"DECLARED","annotation":a,
               "provenance":p,"authority":"operator-declared AI-derived note; not independently verified evidence",
               "execution_authorized":False,"promotion_authorized":False,"automatic_transfer_authorized":False}
            v["digest"]=g.sha_json(v)
            db.execute("INSERT INTO ai_memory VALUES (?,?,?,?)",(v["id"],encode(v),digest,parent))
            return v
    def search(self,query="",department=None,kind=None,tag=None,base=None,limit=20,include_superseded=False):
        o.require(type(query) is str and len(query)<=120 and type(limit) is int and 1<=limit<=100,"Invalid search bounds")
        if department is not None:g.department(department)
        if kind is not None:o.require(kind in KINDS,"Invalid memory kind")
        if tag is not None:o.require(type(tag) is str and k.TAG.fullmatch(tag),"Invalid tag")
        if base is not None:o.require(type(base) is str and o.SHA.fullmatch(base),"Invalid revision")
        with self.store.connect() as db:
            superseded={x[0] for x in db.execute("SELECT supersedes FROM ai_memory WHERE supersedes IS NOT NULL")}
            out=[]
            for r in db.execute("SELECT id FROM ai_memory ORDER BY rowid DESC LIMIT ?",(MAX_ENTRIES,)):
                v=self._get(db,r["id"]);a=v["annotation"]
                if not include_superseded and v["id"] in superseded:continue
                if department is not None and a["department"]!=department:continue
                if kind is not None and a["kind"]!=kind:continue
                if tag is not None and tag not in a["tags"]:continue
                if base is not None and v["provenance"]["base"]!=base:continue
                if query.casefold() not in (a["title"]+" "+a["body"]+" "+" ".join(a["tags"])).casefold():continue
                out.append(v)
                if len(out)==limit:break
            return out
    def audit(self,sid):
        v=self.get(sid)
        try:
            same=self.source(v["annotation"]["collaboration_id"])==v["provenance"]
        except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):same=False
        return {"id":sid,"digest":v["digest"],"status":"PASS" if same else "FAIL",
                "scope":"Exact current collaboration provenance comparison; not semantic validation",
                "historical_note_changed":False}
    def context(self,ids):
        o.require(isinstance(ids,list) and 1<=len(ids)<=4 and all(type(x) is str for x in ids)
                  and len(set(ids))==len(ids),"Select 1..4 distinct notes")
        notes=[]
        for sid in ids:
            with self.store.connect() as db:
                v=self._get(db,sid)
                o.require(db.execute("SELECT 1 FROM ai_memory WHERE supersedes=?",(sid,)).fetchone() is None,
                          "Superseded note cannot be selected")
            o.require(self.audit(sid)["status"]=="PASS","Stale source cannot be selected")
            a=v["annotation"]
            notes.append({"id":sid,"digest":v["digest"],"kind":a["kind"],"department":a["department"],
                          "title":a["title"],"body":a["body"],"tags":a["tags"],
                          "base":v["provenance"]["base"],"qa_state":v["provenance"]["qa_state"],
                          "bundle_sha256":v["provenance"]["bundle_sha256"],"state":"DECLARED"})
        r={"schema":SCHEMA,"notes":notes,"authority":"local review only; untrusted operator-declared text",
           "semantic_validation":"NOT_RUN","automatic_transfer_authorized":False,"execution_authorized":False,
           "promotion_authorized":False}
        o.require(len(encode(r).encode())<=MAX_CONTEXT,"Context budget exceeded")
        return {**r,"context_sha256":g.sha_json(r)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",type=Path,required=True)
    sub=p.add_subparsers(dest="mode",required=True)
    for n in ("source","show","audit"):sub.add_parser(n).add_argument("id")
    sub.add_parser("remember").add_argument("manifest",type=Path)
    q=sub.add_parser("search");q.add_argument("--query",default="");q.add_argument("--department")
    q.add_argument("--kind",choices=sorted(KINDS));q.add_argument("--tag");q.add_argument("--base")
    q.add_argument("--limit",type=int,default=20);q.add_argument("--include-superseded",action="store_true")
    sub.add_parser("context").add_argument("--id",action="append",required=True)
    a=p.parse_args()
    try:
        h=Memory(a.registry)
        if a.mode=="remember":out=h.remember(g.read_request(a.manifest))
        elif a.mode=="search":out=h.search(a.query,a.department,a.kind,a.tag,a.base,a.limit,a.include_superseded)
        elif a.mode=="context":out=h.context(a.id)
        else:out=getattr(h,"get" if a.mode=="show" else a.mode)(a.id)
        print(json.dumps(out,indent=2,ensure_ascii=True))
        return 1 if a.mode=="audit" and out["status"]!="PASS" else 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,sqlite3.Error):
        print("APEX_AI_MEMORY_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
