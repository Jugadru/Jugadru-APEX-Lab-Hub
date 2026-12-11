import json
import unittest
from ace_positional_identity import position_view, decode_prior_view, evaluate, allocation, report, POSITION_PROMPT
from ace_logical_generalization import identity_view
from ace_independent_qualification import generated_cases, RUNS
from ace_neurosymbolic import hybrid_score
from ace_provenance_recovery import QUESTION

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
FINAL={"allow":"2","block":"0","unknown":"1"}
BASE={"allow":"yes","block":"no","unknown":"not established"}

class Tests(unittest.TestCase):
    def test_pair_alignment_no_result(self):
        s=position_view("Ab","ab")
        self.assertEqual(s.splitlines(),["Left length: 2","Right length: 2","Position | Left | Right","001 | 65 | 97","002 | 98 | 98"])
        self.assertNotIn("different",s);self.assertNotIn("same",s)
        self.assertEqual(position_view("ab","abc").splitlines()[-1],"003 | - | 99")
    def test_decode_roundtrip(self):
        data={"candidate":"A9","receipt_revision":"a9","receipt_status":"PASS"}
        self.assertEqual(decode_prior_view(identity_view(data)),("A9","a9"))
        with self.assertRaises((RuntimeError,ValueError)):
            decode_prior_view(identity_view(data).replace("[65, 57]","[97, 57]"))
    def test_full_long_sequence_preserved(self):
        for data,_,_,_ in generated_cases().values():
            a,b=data["candidate"],data["receipt_revision"]
            lines=position_view(a,b).splitlines()
            self.assertEqual(len(lines),3+max(len(a),len(b)))
            self.assertEqual("".join(chr(int(x.split(" | ")[1])) for x in lines[3:] if x.split(" | ")[1]!="-"),a)
            self.assertEqual("".join(chr(int(x.split(" | ")[2])) for x in lines[3:] if x.split(" | ")[2]!="-"),b)
    def test_wrong_neural_identity_survives(self):
        def complete(messages,seed,stage):
            if stage=="initial":return GATHER
            if stage=="identity":
                self.assertEqual(messages[0][1],POSITION_PROMPT)
                self.assertIn("001 | 65 | 97",messages[-1][1])
                return "same"
            if stage=="status":return "T"
            self.assertIn("Numbers: 2, 2",messages[-1][1])
            return "2"
        r=evaluate("H05","candidate",1,complete)
        self.assertEqual(r["answer"],"allow")
        self.assertFalse(r["relation_pass"]);self.assertFalse(r["strict_pass"])
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],4)
        self.assertEqual(r["positional_identity_trace"][0]["raw"],"same")
    def test_inspection_optional(self):
        r=evaluate("H05","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["model_calls"],1)
        self.assertEqual(r["positional_identity_trace"],[])
    def test_prior_nonreceipt_and_baseline_not_rewritten(self):
        r=evaluate("C08","candidate",1,lambda *_:YES)
        self.assertTrue(r["strict_pass"]);self.assertEqual(r["positional_identity_trace"],[])
        r=evaluate("H01","baseline",1,lambda *_:YES)
        self.assertEqual(r["positional_identity_trace"],[])
    def test_all_allocations(self):
        old=[allocation(s) for s in ("1","2","3","novel","extra","matrix")]
        self.assertEqual(len(set(sum(old,[]))),96)
        self.assertEqual(allocation("holdout-a"),allocation("holdout-b"))
        self.assertEqual(len(set(allocation("holdout-a")+allocation("holdout-seed"))),32)
        self.assertEqual(allocation("logic"),[])
    def test_holdout_gates_not_relaxed(self):
        ids=allocation("holdout-a");rows=[]
        for c,a,r in ids:
            _,label,rel,status=generated_cases()[c]
            seq=iter([GATHER,rel,status,FINAL[label]] if a=="candidate" else [GATHER,json.dumps({"phase":"decide","choice":BASE[label]})])
            item=evaluate(c,a,r,lambda *_:next(seq))
            rows.append({"autonomous":item,"hybrid":hybrid_score(QUESTION,item),"seconds":1.0})
        first=report(rows,ids,"holdout-a")
        self.assertTrue(first["qualified"])
        self.assertFalse(report(rows[:-1]+[rows[0]],ids,"holdout-a")["qualified"])
        next(x for x in rows if x["autonomous"]["arm"]=="candidate")["autonomous"]["relation_pass"]=False
        self.assertFalse(report(rows,ids,"holdout-a")["qualified"])

if __name__=="__main__":unittest.main()
