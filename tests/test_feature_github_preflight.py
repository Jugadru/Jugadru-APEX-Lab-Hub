"""Local real Git fixtures and synthetic API controls; no network."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import sys
from hub.features import github_preflight as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init","-q","-b","main")
        self.git("config","user.name","ACE fixture")
        self.git("config","user.email","fixture@example.invalid")
        self.git("config","core.hooksPath","/dev/null")
        (self.root/"AGENTS.md").write_text("rules")
        (self.root/"a.txt").write_text("base")
        self.git("add","."); self.git("commit","-qm","base")
        self.base = self.git("rev-parse","HEAD")
        self.branch = "feature/ace-fixture"
        self.git("switch","-qc",self.branch)
        (self.root/"a.txt").write_text("new")
        self.git("commit","-qam","head")
        self.head = self.git("rev-parse","HEAD")
        self.calls = []
        self.pr = {"number":7,"state":"open","draft":True,"merged":False,
                   "base":{"repo":{"full_name":m.REPO},"ref":"main","sha":self.base},
                   "head":{"repo":{"full_name":m.REPO},"ref":self.branch,"sha":self.head}}

    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.root),*args],
                                       timeout=5,stderr=subprocess.PIPE).decode().strip()

    def reader(self,path):
        self.calls.append(path)
        if path.startswith("/git/ref/heads/"):
            b = path.removeprefix("/git/ref/heads/")
            return {"ref":"refs/heads/"+b,"object":{"type":"commit","sha":self.git("rev-parse","refs/heads/"+b)}}
        if path.startswith("/git/commits/"):
            c = path.split("/")[-1]
            return {"sha":c,"tree":{"sha":self.git("rev-parse",c+"^{tree}")}}
        if path.startswith("/git/trees/"):
            tree = path.split("/")[-1].split("?")[0]
            raw = self.git("ls-tree","-r","-t","-z",tree)
            rows = []
            for entry in raw.split("\x00"):
                if not entry: continue
                meta,p = entry.split("\t",1)
                mode,kind,sha = meta.split()
                rows.append({"path":p,"mode":mode,"type":kind,"sha":sha})
            return {"sha":tree,"truncated":False,"tree":rows}
        if path.startswith("/compare/"):
            return {"base_commit":{"sha":self.base},"merge_base_commit":{"sha":self.git("merge-base",self.base,self.head)},"status":"ahead"}
        if path == "/pulls/7":
            return copy.deepcopy(self.pr)
        raise AssertionError(path)

    def observe(self, reader=None, paths=None, pr=7):
        return m.observe(reader or self.reader,self.base,self.head,self.branch,
                         ["a.txt"] if paths is None else paths,pr)

    def test_exact_real_git(self):
        r = self.observe()
        self.assertEqual(r["changed"],["a.txt"])
        self.assertFalse(r["publication_authorized"])
        self.assertFalse(r["atomic_remote_snapshot"])
        self.assertEqual(r["sha256"],m.digest({k:v for k,v in r.items() if k!="sha256"}))
        self.assertEqual(r,self.observe())

    def test_without_pr(self):
        self.assertIsNone(self.observe(pr=None)["pr"])

    def test_stale_head(self):
        self.git("update-ref","refs/heads/"+self.branch,self.base,self.head)
        with self.assertRaisesRegex(ValueError,"stale refs"):
            self.observe()

    def test_race(self):
        def reader(path):
            result = self.reader(path)
            if path == "/pulls/7" and self.calls.count(path)==1:
                self.git("update-ref","refs/heads/"+self.branch,self.base,self.head)
            return result
        with self.assertRaisesRegex(ValueError,"refs moved"):
            self.observe(reader)

    def test_atomic_local_lease(self):
        self.git("update-ref","refs/heads/"+self.branch,self.base,self.head)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("update-ref","refs/heads/"+self.branch,self.head,self.head)
        self.assertEqual(self.git("rev-parse","refs/heads/"+self.branch),self.base)

    def test_scope(self):
        with self.assertRaisesRegex(ValueError,"path set"):
            self.observe(paths=["wrong.txt"])

    def test_fork(self):
        self.pr["head"]["repo"]["full_name"]="other/repo"
        with self.assertRaisesRegex(ValueError,"PR identity"):
            self.observe()

    def test_pr_changed(self):
        def reader(path):
            result=self.reader(path)
            if path=="/pulls/7" and self.calls.count(path)==2:
                result["draft"]=False
            return result
        with self.assertRaisesRegex(ValueError,"open draft"):
            self.observe(reader)

    def test_truncated(self):
        def reader(path):
            result=self.reader(path)
            if path.startswith("/git/trees/"): result["truncated"]=True
            return result
        with self.assertRaisesRegex(ValueError,"incomplete tree"):
            self.observe(reader)

    def test_wrong_commit(self):
        def reader(path):
            result=self.reader(path)
            if path.startswith("/git/commits/"): result["sha"]="a"*40
            return result
        with self.assertRaisesRegex(ValueError,"commit identity"):
            self.observe(reader)

    def test_wrong_ancestry(self):
        def reader(path):
            result=self.reader(path)
            if path.startswith("/compare/"): result["status"]="diverged"
            return result
        with self.assertRaisesRegex(ValueError,"ancestor"):
            self.observe(reader)

    def test_special_entry(self):
        def reader(path):
            result=self.reader(path)
            if path.startswith("/git/trees/"):
                for e in result["tree"]:
                    if e["path"]=="a.txt": e["mode"]="120000"
            return result
        with self.assertRaisesRegex(ValueError,"special entry"):
            self.observe(reader)

    def test_bad_branch(self):
        with self.assertRaisesRegex(ValueError,"feature branch"):
            m.observe(self.reader,self.base,self.head,"main",["a.txt"])
        self.assertEqual(self.calls,[])

    def test_existing_gate_delegation(self):
        seen = []
        def receipt(*args, **kw):
            seen.append((args,kw))
            return {"outcome":"INCONCLUSIVE"}
        import hub
        with patch.object(hub,"ci_receipt",SimpleNamespace(receipt=receipt),create=True):
            self.assertEqual(m.inspect_ci(self.reader,42,self.head,self.branch)["outcome"],"INCONCLUSIVE")
        self.assertEqual(seen,[((42,self.head,self.branch),{"reader":self.reader})])

    def test_reviewed_draft_delegation(self):
        draft = {"base":"main","base_sha":self.base,"head":self.branch,"head_sha":self.head,
                 "draft":True,"merge_authorized":False,"review_state":"REVIEW"}
        candidate = {"sha":self.head,"branch":self.branch,"changed":["a.txt"]}
        with patch.dict(sys.modules,{"hub.development":SimpleNamespace(scope=lambda p:p)}):
            self.assertEqual(m.observe_reviewed_draft(draft,candidate,self.reader,7)["status"],"OBSERVED")
            with self.assertRaisesRegex(ValueError,"candidate/draft"):
                m.observe_reviewed_draft(draft,dict(candidate,sha=self.base),self.reader,7)

    def test_short_sha(self):
        with self.assertRaisesRegex(ValueError,"exact"):
            m.observe(self.reader,self.base[:7],self.head,self.branch,["a.txt"])

if __name__ == "__main__":
    unittest.main()
