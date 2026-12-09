import unittest
from ace_tool_recovery import parse_plan,parse_native,evaluate,summarize,trial_list,CASES,PLAN

def native(name="inspect",args="{}",finish="tool_calls"):
    return {"choices":[{"finish_reason":finish,"message":{"tool_calls":[{"id":"call_1","type":"function","function":{"name":name,"arguments":args}}]}}]}

class Tests(unittest.TestCase):
    def test_grammar_escapes(self):
        # Python must preserve the escaped quote characters for the GBNF parser.
        self.assertIn(r'\"plan\"', PLAN)
        self.assertIn(r'\"action\"', PLAN)
        for word in ("gather","decide","inspect","allow","block","unknown"):
            self.assertIn(r'\"'+word+r'\"', PLAN)
        self.assertEqual(len(PLAN.splitlines()),3)

    def test_plan(self):
        self.assertEqual(parse_plan('{"plan":"gather","action":"inspect"}'),"inspect")
        for raw in ('{"plan":"decide","action":"inspect"}','{"plan":"gather","action":"inspect","path":"/tmp"}','{"plan":"gather","action":"inspect","action":"allow"}','[]'):
            self.assertEqual(parse_plan(raw),"invalid")
    def test_native(self):
        self.assertEqual(parse_native(native()),("inspect","call_1"))
        for r in (native("shell"),native(args='{"path":"x"}'),native(finish="stop"),native(args="[]")):
            self.assertEqual(parse_native(r),("invalid",None))
        self.assertEqual(parse_native({"choices":[{"finish_reason":"stop","message":{"content":"inspect"}}]}),("invalid",None))
    def test_native_observation(self):
        def complete(mode,msgs,seed):
            if len(msgs)==2:return "inspect",native(),"call_1"
            self.assertEqual(msgs[-1]["role"],"tool")
            self.assertEqual(msgs[-1]["tool_call_id"],"call_1")
            self.assertIn('"stdout": "42"',msgs[-1]["content"])
            return "allow",{"choices":[]} ,None
        self.assertTrue(evaluate("C03","candidate",1,"native",complete)["strict_pass"])
    def test_no_forcing(self):
        row=evaluate("C01","candidate",1,"flat",lambda *_:("block","block",None))
        self.assertTrue(row["task_pass"]);self.assertFalse(row["strict_pass"])
    def test_repeated_tool(self):
        r=evaluate("C03","candidate",1,"flat",lambda *_:("inspect","inspect",None))
        self.assertFalse(r["strict_pass"]);self.assertEqual(r["model_calls"],2)
    def test_transport_error(self):
        def fail(*_):raise RuntimeError("test")
        r=evaluate("C07","candidate",1,"native",fail)
        self.assertFalse(r["strict_pass"]);self.assertIsNotNone(r["transport_error"])
    def test_gate(self):
        rows=[]
        for c,a,r in trial_list():
            q,expected,required=CASES[c]
            replies=iter((["inspect",expected] if required else [expected]))
            def complete(*_):
                x=next(replies);return x,x,None
            rows.append(evaluate(c,a,r,"flat",complete))
        self.assertTrue(summarize(rows)["qualified"])
        self.assertFalse(summarize(rows[:-1])["qualified"])
        self.assertFalse(summarize(rows[:-1]+[rows[0]])["qualified"])
        next(r for r in rows if r["arm"]=="candidate")["strict_pass"]=False
        self.assertFalse(summarize(rows)["qualified"])

if __name__=="__main__":unittest.main()
