import contextlib
import io
import unittest
from ace_ordinal_logic import evaluate, ordinal_messages, diagnostic, diagnostic_score, logic_pairs, ENCODE, DECODE
from ace_neurosymbolic import hybrid_score
from ace_provenance_recovery import QUESTION
from ace_agent_pilot import CASES

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'

class Tests(unittest.TestCase):
    def test_encode_all_pairs_without_sorting(self):
        self.assertEqual(len(set(logic_pairs())),9)
        for a,b in logic_pairs():
            self.assertEqual(ordinal_messages(a,b)[-1][1],"Numbers: "+ENCODE[a]+", "+ENCODE[b]+"\nSmaller number:")
        self.assertEqual(ordinal_messages("T","F")[-1][1],"Numbers: 2, 0\nSmaller number:")
        self.assertEqual(set(DECODE),{"0","1","2"})
    def test_wrong_ordinal_remains_wrong(self):
        seq=iter([GATHER,"different","U","1"])
        r=evaluate("G05","candidate",1,lambda *_:next(seq))
        self.assertEqual(r["answer"],"unknown")
        self.assertFalse(r["strict_pass"])
        self.assertTrue(hybrid_score(QUESTION,r)["strict_pass"])
        self.assertEqual(r["ordinal_scope_trace"][0]["raw"],"1")
        self.assertEqual(r["model_calls"],4)
    def test_wrong_upstream_not_repaired(self):
        def complete(msgs,seed,stage):
            if stage=="initial":return GATHER
            if stage=="identity":return "same"
            if stage=="status":return "T"
            self.assertIn("Numbers: 2, 2",msgs[-1][1])
            return "2"
        r=evaluate("G05","candidate",1,complete)
        self.assertEqual(r["answer"],"allow")
        self.assertFalse(r["relation_pass"]);self.assertFalse(r["status_pass"])
    def test_optional_and_invalid(self):
        r=evaluate("G05","candidate",1,lambda *_:YES)
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["ordinal_scope_trace"],[])
        seq=iter([GATHER,"different","U","invalid"])
        r=evaluate("G05","candidate",1,lambda *_:next(seq))
        self.assertEqual(r["answer"],"invalid")
        self.assertFalse(hybrid_score(QUESTION,r)["strict_pass"])
    def test_scope_not_forced(self):
        def complete(msgs,seed,stage):
            if stage=="initial":return GATHER
            self.assertIn("A missing measurement is not a negative measurement",msgs[0][1])
            self.assertIn("not measured",msgs[-1][1])
            return '{"phase":"decide","choice":"no"}'
        r=evaluate("C04","candidate",2,complete)
        self.assertFalse(r["strict_pass"])
        self.assertTrue(hybrid_score(CASES["C04"][0],r)["strict_pass"])
        self.assertEqual(r["ordinal_scope_trace"][0]["stage"],"scope")
    def test_diagnostic_independent_and_complete(self):
        def mock(msgs,seed,stage):
            self.assertEqual(stage,"ordinal")
            digits=msgs[-1][1].splitlines()[0].split(": ")[1].split(", ")
            return str(min(map(int,digits)))
        with contextlib.redirect_stdout(io.StringIO()):
            rows=diagnostic(mock)
        self.assertTrue(diagnostic_score(rows)["qualified"])
        self.assertFalse(diagnostic_score(rows[:-1]+[rows[0]])["qualified"])
        rows[0]["pass"]=False
        self.assertFalse(diagnostic_score(rows)["qualified"])
    def test_transport_and_wrong_diagnostic(self):
        def fail(*args):raise OSError("timeout")
        with contextlib.redirect_stdout(io.StringIO()):
            failed=diagnostic(fail)
            wrong=diagnostic(lambda *_:"2")
        self.assertFalse(diagnostic_score(failed)["qualified"])
        self.assertFalse(diagnostic_score(wrong)["qualified"])
        self.assertEqual(sum(r["pass"] for r in wrong),1)

if __name__=="__main__":unittest.main()
