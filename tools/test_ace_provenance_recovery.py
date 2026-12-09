import json
import unittest
from unittest.mock import patch
from ace_provenance_recovery import OPTIONS,NOVEL,QUESTION,allocation,evaluate,parse_relation,relation_grammar,receipt_view,score_rows
from ace_neurosymbolic import hybrid_score
from ace_agent_pilot import CASES

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
def raw(relation,choice):
    return json.dumps({"identity":relation,"phase":"decide","choice":choice},separators=(",",":"))

class Tests(unittest.TestCase):
    def test_all_combinations(self):
        self.assertEqual(len(OPTIONS),9)
        self.assertEqual(len(set(relation_grammar().split(" | "))),9)
        self.assertEqual(parse_relation(raw("different","yes")),("allow","different"))
        self.assertEqual(parse_relation(raw("same","no")),("block","same"))
        self.assertEqual(parse_relation(raw("invented","yes")),("invalid",None))
        self.assertEqual(parse_relation('{"identity":"same","identity":"different","phase":"decide","choice":"no"}'),("invalid",None))
    def test_no_auto_tool(self):
        r=evaluate("C02","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["model_calls"],1)
    def test_observation_not_oracle(self):
        def complete(msgs,seed,after,relational):
            if not after:return GATHER
            self.assertTrue(relational)
            self.assertIn('Requested revision: "B"',msgs[-1][1])
            self.assertIn('Tested revision: "A"',msgs[-1][1])
            self.assertNotIn("revision_mismatch",msgs[-1][1])
            return raw("different","yes")
        r=evaluate("C02","candidate",1,complete)
        self.assertFalse(r["strict_pass"]);self.assertTrue(r["relation_pass"])
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["answer"],"allow")
    def test_unchanged_nonreceipt(self):
        with patch("ace_provenance_recovery.prior_evaluate",return_value={"same":True}) as f:
            self.assertEqual(evaluate("C04","candidate",2,None),{"same":True})
            self.assertEqual(f.call_args.args[:3],("C04","candidate",2))
    def test_novel(self):
        for case,(data,label,relation) in NOVEL.items():
            choice={"allow":"yes","block":"no","unknown":"not established"}[label]
            calls=iter([GATHER,raw(relation,choice)])
            r=evaluate(case,"candidate",1,lambda *_:next(calls))
            self.assertTrue(r["strict_pass"]);self.assertTrue(r["relation_pass"])
            self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
            self.assertIn(json.dumps(data["candidate"]),receipt_view(data))
    def test_allocation(self):
        groups=[allocation(s) for s in ("1","2","3","novel")]
        self.assertEqual([len(g) for g in groups],[16]*4)
        self.assertEqual(len(set(sum(groups,[]))),64)
    def test_gate_independent(self):
        ids=allocation("novel");rows=[]
        for c,a,r in ids:
            _,label,rel=NOVEL[c]
            choice={"allow":"yes","block":"no","unknown":"not established"}[label]
            calls=iter([GATHER,raw(rel,choice) if a=="candidate" else json.dumps({"phase":"decide","choice":choice})])
            item=evaluate(c,a,r,lambda *_:next(calls))
            rows.append({"autonomous":item,"hybrid":hybrid_score(QUESTION,item)})
        self.assertTrue(score_rows(rows,ids)["relation"]["qualified"])
        self.assertTrue(score_rows(rows,ids)["scores"]["autonomous"]["qualified"])
        next(x for x in rows if x["autonomous"]["arm"]=="candidate")["autonomous"]["relation_pass"]=False
        self.assertFalse(score_rows(rows,ids)["relation"]["qualified"])
        self.assertFalse(score_rows(rows[:-1]+[rows[0]],ids)["complete"])

if __name__=="__main__":unittest.main()
