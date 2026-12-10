import json
import unittest
from ace_independent_qualification import generated_cases, SPEC, allocation, evaluate, report, digest, RUNS
from ace_ordinal_logic import MATRIX, EXTRA, NOVEL, QUESTION
from ace_neurosymbolic import hybrid_score

GATHER='{"phase":"gather","choice":"inspect"}'
FINAL={"allow":"2","block":"0","unknown":"1"}
BASE={"allow":"yes","block":"no","unknown":"not established"}

class Tests(unittest.TestCase):
    def test_frozen_generator(self):
        c=generated_cases()
        self.assertEqual(c,generated_cases())
        self.assertEqual(len(c),8)
        self.assertFalse(set(c)&(set(MATRIX)|set(EXTRA)|set(NOVEL)))
        self.assertEqual(len({(x[0]["candidate"],x[0]["receipt_revision"]) for x in c.values()}),8)
    def test_oracle_and_factorial(self):
        for data,label,rel,truth in generated_cases().values():
            self.assertEqual(data["candidate"]==data["receipt_revision"],rel=="same")
            self.assertEqual(hybrid_score(QUESTION,{"answer":label,"expected":label,"tool_pass":True,"transport_error":None,"events":[{"action":"inspect"},{"tool":"inspect","result":data},{"action":label}]})["answer"],label)
        self.assertEqual({(x[2],x[0]["receipt_status"]) for x in generated_cases().values()},{(r,s) for r,s,_,_ in SPEC})
    def test_same_seed_and_changed_seed(self):
        a,b,c=[allocation(s) for s in RUNS]
        self.assertEqual(a,b)
        self.assertEqual([(x,y) for x,y,_ in a],[(x,y) for x,y,_ in c])
        self.assertEqual({r for _,_,r in c},{17})
    def test_wrong_prediction_preserved(self):
        before=dict(MATRIX)
        seq=iter([GATHER,"different","U","1"])
        r=evaluate("H07","candidate",1,lambda *_:next(seq))
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["answer"],"unknown")
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(before,MATRIX)
    def test_optional_tool(self):
        r=evaluate("H01","candidate",1,lambda *_:'{"phase":"decide","choice":"yes"}')
        self.assertFalse(r["strict_pass"])
        self.assertEqual(r["model_calls"],1)
    def test_replay_digest_and_strict_gate(self):
        ids=allocation("holdout-a");rows=[]
        for c,a,r in ids:
            _,label,rel,status=generated_cases()[c]
            seq=iter([GATHER,rel,status,FINAL[label]] if a=="candidate" else [GATHER,json.dumps({"phase":"decide","choice":BASE[label]})])
            item=evaluate(c,a,r,lambda *_:next(seq))
            rows.append({"autonomous":item,"hybrid":hybrid_score(QUESTION,item),"seconds":1.0})
        first=report(rows,ids);self.assertTrue(first["qualified"])
        for row in rows:row["seconds"]=2.0
        self.assertEqual(first["candidate_trace_sha256"],report(rows,ids)["candidate_trace_sha256"])
        self.assertFalse(report(rows[:-1]+[rows[0]],ids)["qualified"])
        next(x for x in rows if x["autonomous"]["arm"]=="candidate")["autonomous"]["status_pass"]=False
        self.assertFalse(report(rows,ids)["qualified"])
    def test_hash_not_timing(self):
        self.assertEqual(digest({"a":1,"b":2}),digest({"b":2,"a":1}))
        self.assertNotEqual(digest({"a":1}),digest({"a":2}))

if __name__=="__main__":unittest.main()
