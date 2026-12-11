import itertools
import json
import unittest
from ace_hierarchical_reduction import (
    neural_reduce, audit_tree, evaluate, report, allocation, blocks,
    chunk_messages, REL_TO_DIGIT, RELATIONS, SHORT_LIMIT,
)
from ace_microblock_identity import chunk_messages as old_chunk, allocation as old_allocation
from ace_independent_qualification import generated_cases, RUNS
from ace_neurosymbolic import hybrid_score
from ace_provenance_recovery import QUESTION

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
FINAL={"allow":"2","block":"0","unknown":"1"}
BASE={"allow":"yes","block":"no","unknown":"not established"}
D2R={v:k for k,v in REL_TO_DIGIT.items()}

def mock_min(m,s,stage):
    assert stage=="reduction"
    a,b=m[-1][1].splitlines()[0].removeprefix("Numbers: ").split(", ")
    return str(min(int(a),int(b)))

class Tests(unittest.TestCase):
    def test_all_small_trees(self):
        # 1092 exhaustive arrays: simulated callbacks test wiring, not model intelligence.
        for n in range(1,7):
            for leaves in itertools.product(RELATIONS,repeat=n):
                t=[]
                ans=neural_reduce(leaves,660601,mock_min,t)
                expected=D2R[str(min(int(REL_TO_DIGIT[x]) for x in leaves))]
                self.assertEqual(ans,expected)
                self.assertEqual(len(t),n-1)
                self.assertTrue(audit_tree(list(leaves),t)["qualified"])
    def test_odd_carry_and_maximum(self):
        for n in (5,6,10,31,32):
            for idx in range(n):
                leaves=["same"]*n;leaves[idx]="different";t=[]
                self.assertEqual(neural_reduce(leaves,660617,mock_min,t),"different")
                self.assertEqual(len(t),n-1)
                self.assertTrue(audit_tree(leaves,t)["qualified"])
    def test_wrong_node_is_not_repaired(self):
        trace=[]
        def wrong(m,s,stage):return "2"
        self.assertEqual(neural_reduce(["different"]+["same"]*9,1,wrong,trace),"same")
        self.assertEqual(len(trace),9)
        self.assertFalse(audit_tree(["different"]+["same"]*9,trace)["qualified"])
    def test_wrong_node_even_correct_root(self):
        trace=[];i=0
        def wrong(m,s,stage):
            nonlocal i
            i+=1
            return "0" if i==2 else mock_min(m,s,stage)
        self.assertEqual(neural_reduce(["different","same","same","same"],1,wrong,trace),"different")
        self.assertFalse(audit_tree(["different","same","same","same"],trace)["qualified"])
    def test_trace_tamper_and_invalid(self):
        t=[];neural_reduce(["same","different","same"],1,mock_min,t)
        self.assertFalse(audit_tree(["same","different","same"],t[:-1])["qualified"])
        self.assertFalse(audit_tree(["same","different","same"],t+[t[0]])["qualified"])
        t[0]["operands"]=["same","same"]
        self.assertFalse(audit_tree(["same","different","same"],t)["qualified"])
        t=[];self.assertEqual(neural_reduce(["same","same"],1,lambda *_:"invalid",t),"invalid")
        self.assertFalse(audit_tree(["same","same"],t)["qualified"])
    def test_microblocks_and_partitions_frozen(self):
        for d,_,_,_ in generated_cases().values():
            for a,b in blocks(d["candidate"],d["receipt_revision"]):
                self.assertEqual(chunk_messages(a,b),old_chunk(a,b))
        for run in RUNS:
            for i in range(4):
                shard=run+"-"+str(i)
                self.assertEqual(allocation(shard),old_allocation(shard))
    def test_no_forced_inspection_or_timeout_recovery(self):
        r=evaluate("H05","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["model_calls"],1)
        def fail(m,s,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "same"
            raise TimeoutError("test")
        r=evaluate("H05","candidate",1,fail)
        self.assertIsNotNone(r["transport_error"]);self.assertFalse(r["tree_pass"])
        self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],12)
    def test_wrong_final_preserved_and_node_gate(self):
        def complete(m,s,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "same"
            if stage=="reduction":return mock_min(m,s,stage)
            if stage=="status":return "T"
            return "2"
        r=evaluate("H05","candidate",1,complete)
        self.assertEqual(r["answer"],"allow")
        self.assertFalse(r["chunk_pass"]);self.assertTrue(r["tree_pass"])
        self.assertFalse(r["strict_pass"])
        self.assertEqual(r["model_calls"],22)
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
    def test_full_report(self):
        for i in range(4):
            ids=allocation("holdout-a-"+str(i));rows=[]
            for c,a,r in ids:
                d,label,rel,status=generated_cases()[c]
                x,y=d["candidate"],d["receipt_revision"]
                values=iter([GATHER]+([json.dumps({"phase":"decide","choice":BASE[label]})] if a=="baseline" else ([rel] if max(len(x),len(y))<=SHORT_LIMIT else ["same" if q==w else "different" for q,w in blocks(x,y)])+[status,FINAL[label]]))
                def complete(m,s,stage):
                    return mock_min(m,s,stage) if stage=="reduction" else next(values)
                raw=evaluate(c,a,r,complete)
                rows.append({"autonomous":raw,"hybrid":hybrid_score(QUESTION,raw),"seconds":1.0})
            out=report(rows,ids);self.assertTrue(out["qualified"])
            self.assertFalse(report(rows[:-1]+[rows[0]],ids)["qualified"])
            long=next(x["autonomous"] for x in rows if x["autonomous"].get("tree_pass") is True)
            long["tree_audit"]["passed"]-=1
            self.assertFalse(report(rows,ids)["qualified"])

if __name__=="__main__":unittest.main()
