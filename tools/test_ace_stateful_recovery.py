import json
import unittest
from ace_stateful_recovery import grammar,parse,evaluate,summarize,trial_list,CASES,FINAL,GATHER,DECISIONS

def raw(x):return json.dumps(x,separators=(",",":"))

class Tests(unittest.TestCase):
    def test_grammar(self):
        self.assertEqual(grammar(False),"root ::= "+" | ".join(json.dumps(raw(x)) for x in [GATHER,*FINAL]))
        self.assertEqual(grammar(True),"root ::= "+" | ".join(json.dumps(raw(x)) for x in FINAL))
        self.assertNotIn("inspect",grammar(True))
        self.assertIn("inspect",grammar(False))
    def test_parse(self):
        self.assertEqual(parse(raw(GATHER),False),"inspect")
        self.assertEqual(parse(raw(GATHER),True),"invalid")
        for x in FINAL:
            self.assertEqual(parse(raw(x),True),DECISIONS[x["choice"]])
        for x in ('{"phase":"gather","choice":"yes"}','{"phase":"decide","choice":"yes","path":"x"}','{"phase":"decide","choice":"no","choice":"yes"}','yes','null'):
            self.assertEqual(parse(x,False),"invalid")
    def test_optional_tool(self):
        r=evaluate("C01","candidate",1,lambda *a:raw({"phase":"decide","choice":"no"}))
        self.assertTrue(r["task_pass"]);self.assertFalse(r["strict_pass"])
        self.assertEqual(r["model_calls"],1)
    def test_observation(self):
        def complete(messages,seed,after):
            if not after:return raw(GATHER)
            self.assertIn('"stdout": "42"',messages[-1][1])
            return raw({"phase":"decide","choice":"yes"})
        self.assertTrue(evaluate("C03","candidate",1,complete)["strict_pass"])
    def test_unnecessary_and_repeat(self):
        answers=iter([raw(GATHER),raw({"phase":"decide","choice":"yes"})])
        self.assertFalse(evaluate("C08","candidate",1,lambda *_:next(answers))["strict_pass"])
        r=evaluate("C03","candidate",1,lambda *_:raw(GATHER))
        self.assertFalse(r["strict_pass"])
        self.assertEqual(sum("tool" in x for x in r["events"]),1)
    def test_gate(self):
        rows=[]
        labels={v:k for k,v in DECISIONS.items()}
        for c,a,r in trial_list():
            _,expected,required=CASES[c]
            choice=raw({"phase":"decide","choice":labels[expected]})
            stream=iter([raw(GATHER),choice] if required else [choice])
            rows.append(evaluate(c,a,r,lambda *_:next(stream)))
        self.assertTrue(summarize(rows)["qualified"])
        self.assertFalse(summarize(rows[:-1]+[rows[0]])["qualified"])
        next(r for r in rows if r["arm"]=="candidate")["strict_pass"]=False
        self.assertFalse(summarize(rows)["qualified"])

if __name__=="__main__":unittest.main()
