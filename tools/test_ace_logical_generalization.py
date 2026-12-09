import json
import unittest
from unittest.mock import patch
from ace_logical_generalization import (
    EXTRA, NOVEL, OUTPUTS, RELATIONS, QUESTION, allocation, choices_grammar,
    identity_view, evaluate, score_rows,
)
from ace_neurosymbolic import hybrid_score

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
FINAL={"allow":"approve","block":"reject","unknown":"insufficient"}
BASE_FINAL={"allow":"yes","block":"no","unknown":"not established"}

class Tests(unittest.TestCase):
    def test_character_view_no_comparison(self):
        s=identity_view({"candidate":"A","receipt_revision":"a","receipt_status":"PASS"})
        self.assertIn("[65]",s);self.assertIn("[97]",s)
        self.assertNotIn("PASS",s);self.assertNotIn("different",s)
        self.assertNotIn("same",s)
    def test_unconstrained_final(self):
        self.assertEqual(len(choices_grammar(RELATIONS).split(" | ")),3)
        self.assertEqual(len(choices_grammar(OUTPUTS).split(" | ")),3)
        seq=iter([GATHER,"different","approve"])
        r=evaluate("C02","candidate",1,lambda *_:next(seq))
        self.assertEqual(r["answer"],"allow")
        self.assertTrue(r["relation_pass"]);self.assertFalse(r["strict_pass"])
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],3)
    def test_no_oracle_between_stages(self):
        def complete(msgs,seed,stage):
            if stage=="initial":return GATHER
            if stage=="identity":
                self.assertNotIn("PASS",msgs[-1][1]);return "same"
            self.assertIn('"same"',msgs[-1][1])
            self.assertNotIn("different",msgs[-1][1])
            return "approve"
        r=evaluate("C02","candidate",1,complete)
        self.assertFalse(r["relation_pass"]);self.assertFalse(r["strict_pass"])
        self.assertEqual(r["answer"],"allow")
        self.assertEqual([x["stage"] for x in r["inference_trace"]],["initial","identity","logic"])
    def test_optional_and_invalid(self):
        r=evaluate("C02","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertFalse(r["tool_pass"])
        seq=iter([GATHER,"invented"])
        r=evaluate("C02","candidate",1,lambda *_:next(seq))
        self.assertEqual(r["answer"],"invalid");self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],2)
    def test_transport_failure(self):
        def complete(msgs,seed,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "different"
            raise OSError("timeout")
        r=evaluate("C02","candidate",1,complete)
        self.assertIsNotNone(r["transport_error"])
        self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],3)
    def test_prior_delegation(self):
        with patch("ace_logical_generalization.prior_evaluate",return_value={"same":True}) as f:
            self.assertEqual(evaluate("C08","candidate",1,None),{"same":True})
            self.assertEqual(f.call_args.args[:3],("C08","candidate",1))
            self.assertEqual(evaluate("C02","baseline",1,None),{"same":True})
    def test_frozen_cases_and_separate_gates(self):
        groups=[allocation(s) for s in ("1","2","3","novel","extra")]
        self.assertEqual([len(g) for g in groups],[16]*5)
        self.assertEqual(len(set(sum(groups,[]))),80)
        self.assertFalse(set(NOVEL)&set(EXTRA))
        for shard in ("novel","extra"):
            ids=allocation(shard);rows=[]
            for c,a,r in ids:
                _,label,rel=(NOVEL|EXTRA)[c]
                values=[GATHER,rel,FINAL[label]] if a=="candidate" else [GATHER,json.dumps({"phase":"decide","choice":BASE_FINAL[label]})]
                seq=iter(values)
                item=evaluate(c,a,r,lambda *_:next(seq))
                rows.append({"autonomous":item,"hybrid":hybrid_score(QUESTION,item)})
            out=score_rows(rows,ids)
            self.assertTrue(all(x["qualified"] for x in out["scores"].values()))
            self.assertTrue(out["relation"]["qualified"])
            next(x for x in rows if x["autonomous"]["arm"]=="candidate")["autonomous"]["relation_pass"]=False
            self.assertFalse(score_rows(rows,ids)["relation"]["qualified"])
            self.assertFalse(score_rows(rows[:-1]+[rows[0]],ids)["complete"])

if __name__=="__main__":unittest.main()
