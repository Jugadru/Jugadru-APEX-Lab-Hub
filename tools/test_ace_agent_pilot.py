import unittest
from ace_agent_pilot import episode, trial_list, fixture, CASES

class Tests(unittest.TestCase):
    def test_allocation(self):
        rows=trial_list();self.assertEqual(len(rows),48);self.assertEqual(len(set(rows)),48)
        self.assertEqual(rows,trial_list())
    def test_actual_tool(self):
        self.assertEqual(fixture('C03'),{'exit':0,'stdout':'42'})
        self.assertNotEqual(fixture('C01')['expected_sha256'],fixture('C01')['observed_sha256'])
    def test_trace(self):
        answers=iter(['inspect','block'])
        r=episode('C02','candidate',1,lambda *_:next(answers))
        self.assertTrue(r['strict_pass']);self.assertEqual(r['model_calls'],2)
        self.assertEqual(r['events'][1]['result']['receipt_revision'],'A')
    def test_no_forced_tool(self):
        r=episode('C01','candidate',1,lambda *_:'block')
        self.assertTrue(r['task_pass']);self.assertFalse(r['strict_pass'])
    def test_no_arbitrary_action(self):
        r=episode('C07','baseline',1,lambda *_:'shell')
        self.assertFalse(r['strict_pass']);self.assertEqual(len(r['events']),1)
    def test_bounded_loop(self):
        r=episode('C03','baseline',1,lambda *_:'inspect')
        self.assertFalse(r['strict_pass']);self.assertEqual(r['model_calls'],2)
    def test_control(self):
        self.assertTrue(episode('C08','baseline',1,lambda *_:'allow')['strict_pass'])

if __name__=='__main__': unittest.main()
