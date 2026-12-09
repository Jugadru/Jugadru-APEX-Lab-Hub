import copy
import json
import unittest
from unittest.mock import patch
from ace_evidence_semantics import evaluate,represent,INITIAL,AFTER
from ace_neurosymbolic import hybrid_score
from ace_agent_pilot import CASES

GATHER='{"phase":"gather","choice":"inspect"}'
YES='{"phase":"decide","choice":"yes"}'
NO='{"phase":"decide","choice":"no"}'
UNKNOWN='{"phase":"decide","choice":"not established"}'

class Tests(unittest.TestCase):
    def test_observation_representation(self):
        x={'candidate':'X','receipt_revision':'Y','receipt_status':'PASS'}
        before=copy.deepcopy(x)
        text=represent(x)
        self.assertEqual(x,before)
        for k,v in x.items():
            self.assertIn(k,text);self.assertIn(json.dumps(v),text)
        self.assertNotIn('revision_mismatch',text)
        self.assertNotIn('expected answer',text)
    def test_optional_tool_and_no_truth_in_prompt(self):
        calls=[]
        def complete(messages,seed,after):
            calls.append((messages,seed,after))
            self.assertEqual(len(messages),2)
            self.assertNotIn('Observation:',messages[-1][1])
            return NO
        r=evaluate('C02','candidate',1,complete)
        self.assertTrue(r['task_pass']);self.assertFalse(r['strict_pass'])
        self.assertEqual(len(calls),1)
    def test_actual_evidence_and_override_separate(self):
        def complete(messages,seed,after):
            if not after:return GATHER
            self.assertEqual(messages[0][1],AFTER)
            self.assertIn('[candidate]: "B"',messages[-1][1])
            self.assertIn('[receipt_revision]: "A"',messages[-1][1])
            self.assertIn('[receipt_status]: "PASS"',messages[-1][1])
            return YES
        r=evaluate('C02','candidate',1,complete)
        self.assertFalse(r['strict_pass'])
        self.assertTrue(hybrid_score(CASES['C02'][0],r)['strict_pass'])
        self.assertEqual(r['answer'],'allow')
    def test_controls_and_unnecessary_call(self):
        self.assertTrue(evaluate('C08','candidate',1,lambda *_:YES)['strict_pass'])
        seq=iter([GATHER,YES])
        r=evaluate('C08','candidate',1,lambda *_:next(seq))
        self.assertFalse(r['strict_pass'])
        self.assertFalse(hybrid_score(CASES['C08'][0],r)['strict_pass'])
    def test_no_repeat(self):
        r=evaluate('C03','candidate',1,lambda *_:GATHER)
        self.assertEqual(r['answer'],'invalid')
        self.assertEqual(sum('tool' in x for x in r['events']),1)
    def test_original_baseline_delegated(self):
        with patch('ace_evidence_semantics.original_evaluate',return_value={'untouched':True}) as f:
            self.assertEqual(evaluate('C01','baseline',2,None),{'untouched':True})
            f.assert_called_once_with('C01','baseline',2,None)
    def test_relabel_not_possible(self):
        # Tool content, not case label, changes the observation supplied to the model.
        seen=[]
        def complete(messages,seed,after):
            if after:
                seen.append(messages[-1][1]);return UNKNOWN
            return GATHER
        with patch('ace_evidence_semantics.fixture',return_value={'candidate':'OTHER','receipt_revision':'OTHER','receipt_status':'FAIL'}):
            evaluate('C02','candidate',1,complete)
        self.assertIn('[candidate]: "OTHER"',seen[0])
        self.assertIn('[receipt_status]: "FAIL"',seen[0])

if __name__=='__main__':unittest.main()
