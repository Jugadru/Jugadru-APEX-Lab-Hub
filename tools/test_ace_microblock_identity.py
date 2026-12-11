import json
import unittest
from ace_microblock_identity import blocks, chunk_messages, reduce_messages, allocation, evaluate, report, SHORT_LIMIT
from ace_independent_qualification import generated_cases, allocation as prior_allocation, RUNS
from ace_neurosymbolic import hybrid_score
from ace_provenance_recovery import QUESTION

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
FINAL={"allow":"2","block":"0","unknown":"1"}
BASE={"allow":"yes","block":"no","unknown":"not established"}

class Tests(unittest.TestCase):
    def test_lossless_chunks(self):
        for d,_,_,_ in generated_cases().values():
            a,b=d["candidate"],d["receipt_revision"];p=blocks(a,b)
            self.assertEqual("".join(x for x,_ in p),a)
            self.assertEqual("".join(y for _,y in p),b)
            self.assertTrue(all(len(x)<=4 and len(y)<=4 for x,y in p))
        self.assertEqual(blocks("abcdefgh","abcdefghi")[-1],("","i"))
    def test_no_oracle_messages(self):
        self.assertEqual(chunk_messages("A","a")[-1][1],'Requested identifier: "A"\nCode points: [65]\nTested identifier: "a"\nCode points: [97]')
        self.assertEqual(chunk_messages("","i")[-1][1],"Left: []\nRight: [105]")
        self.assertEqual(reduce_messages(["same","different"])[-1][1],'Block results: ["same", "different"]')
    def test_wrong_prediction_retained(self):
        def complete(m,s,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "same"
            if stage=="status":return "T"
            return "2"
        r=evaluate("H05","candidate",1,complete)
        self.assertEqual(r["answer"],"allow")
        self.assertFalse(r["relation_pass"]);self.assertFalse(r["chunk_pass"])
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],14)
    def test_short_prompt_unchanged(self):
        seq=iter([GATHER,"same","T","2"])
        def complete(m,s,stage):
            if stage=="identity":self.assertIn("Requested identifier:",m[-1][1])
            return next(seq)
        r=evaluate("H01","candidate",1,complete)
        self.assertTrue(r["strict_pass"]);self.assertEqual(r["bounded_identity_trace"],[])
        self.assertEqual(r["model_calls"],4)
    def test_optional_and_timeout(self):
        r=evaluate("H05","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["model_calls"],1)
        def fail(m,s,stage):
            if stage=="initial":return GATHER
            raise TimeoutError("test")
        r=evaluate("H05","candidate",1,fail)
        self.assertEqual(r["model_calls"],2)
        self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
    def test_exact_partition_union(self):
        for run in RUNS:
            parts=[allocation(run+"-"+str(i)) for i in range(4)]
            self.assertEqual([len(x) for x in parts],[4]*4)
            self.assertEqual(len(set(sum(parts,[]))),16)
            self.assertEqual(set(sum(parts,[])),set(prior_allocation(run)))
    def test_strict_gate_and_trace(self):
        for part in ("0","1","2","3"):
            ids=allocation("holdout-a-"+part);rows=[]
            for c,a,r in ids:
                data,label,rel,status=generated_cases()[c]
                x,y=data["candidate"],data["receipt_revision"]
                if a=="baseline":values=[GATHER,json.dumps({"phase":"decide","choice":BASE[label]})]
                elif max(len(x),len(y))<=SHORT_LIMIT:values=[GATHER,rel,status,FINAL[label]]
                else:values=[GATHER]+["same" if q==w else "different" for q,w in blocks(x,y)]+[rel,status,FINAL[label]]
                seq=iter(values)
                raw=evaluate(c,a,r,lambda *_:next(seq))
                rows.append({"autonomous":raw,"hybrid":hybrid_score(QUESTION,raw),"seconds":1.0})
            out=report(rows,ids)
            self.assertTrue(out["qualified"])
            self.assertFalse(report(rows[:-1]+[rows[0]],ids)["qualified"])
            next(x for x in rows if x["autonomous"]["arm"]=="candidate")["autonomous"]["relation_pass"]=False
            self.assertFalse(report(rows,ids)["qualified"])

    def test_no_early_exit_and_wrong_aggregation(self):
        count=0
        def complete(m,s,stage):
            nonlocal count
            if stage=="initial":return GATHER
            if stage=="identity":
                count+=1
                if m[-1][1].startswith("Block results:"):return "same"
                return "different" if count==1 else "same"
            if stage=="status":return "T"
            return "2"
        r=evaluate("H05","candidate",1,complete)
        self.assertEqual(count,11)
        self.assertTrue(r["chunk_pass"])
        self.assertFalse(r["relation_pass"])
        self.assertFalse(r["strict_pass"])

if __name__=="__main__":unittest.main()
