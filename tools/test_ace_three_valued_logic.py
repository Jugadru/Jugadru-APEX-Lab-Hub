import json
import unittest
from unittest.mock import patch
from ace_three_valued_logic import (
    MATRIX, NOVEL, EXTRA, VALUES, OUTCOMES, IDENTITY_VALUES, QUESTION,
    reference_and, reference_status, and_view, allocation, evaluate, score_rows, choices_grammar,
)
from ace_neurosymbolic import hybrid_score, verify

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
FINAL={"allow":"T","block":"F","unknown":"U"}
BASE_FINAL={"allow":"yes","block":"no","unknown":"not established"}

class Tests(unittest.TestCase):
    def test_k3_all_nine(self):
        table={("T","T"):"T",("T","F"):"F",("T","U"):"U",
               ("F","T"):"F",("F","F"):"F",("F","U"):"F",
               ("U","T"):"U",("U","F"):"F",("U","U"):"U"}
        for (a,b),expected in table.items():
            self.assertEqual(reference_and(a,b),expected)
            self.assertEqual(reference_and(a,b),reference_and(b,a))
    def test_factorial_matrix_and_prior_labels(self):
        self.assertEqual({(rel,d["receipt_status"]) for d,_,rel,_ in MATRIX.values()},
                         {(r,s) for r in ("same","different") for s in ("PASS","FAIL","PENDING","SKIPPED")})
        for d,label,rel,status in MATRIX.values():
            self.assertEqual(reference_status(d["receipt_status"]),status)
            self.assertEqual(OUTCOMES[reference_and(IDENTITY_VALUES[rel],status)],label)
            self.assertEqual(verify(("receipt",None),d)[0],label)
        for d,label,rel in (NOVEL|EXTRA).values():
            self.assertEqual(OUTCOMES[reference_and(IDENTITY_VALUES[rel],reference_status(d["receipt_status"]))],label)
    def test_original_failures_not_relabelled(self):
        self.assertEqual(EXTRA["G05"][1],"block")
        self.assertEqual(EXTRA["G07"][1],"unknown")
        self.assertEqual(reference_status("SKIPPED"),"U")
        self.assertEqual(reference_and("F","U"),"F")
        self.assertEqual(reference_and("T","U"),"U")
    def test_no_forced_answer_or_truth_lookup(self):
        self.assertEqual(len(choices_grammar(VALUES).split(" | ")),3)
        # A wrong neural status and final answer must survive to scoring.
        def complete(msgs,seed,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "different"
            if stage=="status":
                self.assertEqual(msgs[-1][1],'Reported status: "PENDING"')
                return "T"
            self.assertEqual(msgs[-1][1],"I = F\nS = T")
            return "T"
        r=evaluate("G05","candidate",1,complete)
        self.assertEqual(r["answer"],"allow");self.assertFalse(r["status_pass"])
        self.assertFalse(r["strict_pass"]);self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],4)
    def test_wrong_identity_propagates(self):
        seq=iter([GATHER,"same","U","U"])
        r=evaluate("G05","candidate",1,lambda *_:next(seq))
        self.assertFalse(r["relation_pass"]);self.assertTrue(r["status_pass"])
        self.assertFalse(r["strict_pass"])
        self.assertEqual(and_view("same","U"),"I = T\nS = U")
    def test_no_auto_inspection(self):
        r=evaluate("G05","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertFalse(r["tool_pass"])
        self.assertEqual(r["model_calls"],1)
    def test_invalid_status_and_transport(self):
        seq=iter([GATHER,"same","invalid"])
        r=evaluate("G07","candidate",1,lambda *_:next(seq))
        self.assertEqual(r["answer"],"invalid")
        self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
        def fail(msgs,seed,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "same"
            if stage=="status":return "U"
            raise OSError("timeout")
        r=evaluate("G07","candidate",1,fail)
        self.assertIsNotNone(r["transport_error"]);self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["model_calls"],4)
    def test_prior_delegation(self):
        with patch("ace_three_valued_logic.prior_evaluate",return_value={"unchanged":True}) as f:
            self.assertEqual(evaluate("C08","candidate",1,None),{"unchanged":True})
            f.assert_called_once_with("C08","candidate",1,None)
    def test_allocation_and_independent_gates(self):
        groups=[allocation(s) for s in ("1","2","3","novel","extra","matrix")]
        self.assertEqual([len(g) for g in groups],[16]*6)
        self.assertEqual(len(set(sum(groups,[]))),96)
        ids=groups[-1];rows=[]
        for c,a,r in ids:
            _,label,rel,status=MATRIX[c]
            values=[GATHER,rel,status,FINAL[label]] if a=="candidate" else [GATHER,json.dumps({"phase":"decide","choice":BASE_FINAL[label]})]
            seq=iter(values)
            item=evaluate(c,a,r,lambda *_:next(seq))
            rows.append({"autonomous":item,"hybrid":hybrid_score(QUESTION,item)})
        out=score_rows(rows,ids)
        self.assertTrue(all(x["qualified"] for x in out["scores"].values()))
        self.assertTrue(out["relation"]["qualified"]);self.assertTrue(out["status"]["qualified"])
        next(x for x in rows if x["autonomous"]["arm"]=="candidate")["autonomous"]["status_pass"]=False
        self.assertFalse(score_rows(rows,ids)["status"]["qualified"])
        self.assertFalse(score_rows(rows[:-1]+[rows[0]],ids)["complete"])

if __name__=="__main__":unittest.main()
