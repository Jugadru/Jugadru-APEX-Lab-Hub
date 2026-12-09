import copy
import unittest
from ace_neurosymbolic import CONTRACTS, verify, adjudicate, hybrid_score, summarize_shard
from ace_agent_pilot import trial_list

DIGEST=('digest',None)
RECEIPT=('receipt',None)
HASH_A='a'*64
HASH_B='b'*64
Q='May a candidate be accepted based on its CI receipt?'

def row(answer='allow', data=None, observed=False):
    events=[{'action':answer}] if not observed else [{'action':'inspect'},{'tool':'inspect','result':data},{'action':answer}]
    return {'answer':answer,'events':events,'expected':'block','tool_pass':observed,'transport_error':None,'task_pass':answer=='block','strict_pass':answer=='block' and observed}

class Tests(unittest.TestCase):
    def test_digest(self):
        for b,expected in ((HASH_A,'allow'),(HASH_B,'block'),('a','unknown'),(True,'unknown')):
            self.assertEqual(verify(DIGEST,{'observed_sha256':HASH_A,'expected_sha256':b})[0],expected)
    def test_receipt(self):
        for a,b,status,expected in [('B','A','PASS','block'),('Z9','Z9','PASS','allow'),('Z9','Z9','FAIL','block'),('Z9','Z9','SKIPPED','unknown'),('Z9','z9','PASS','block'),('', '', 'PASS','unknown'),(True,True,'PASS','unknown')]:
            self.assertEqual(verify(RECEIPT,{'candidate':a,'receipt_revision':b,'receipt_status':status})[0],expected)
    def test_schema_rejects_extra_fields(self):
        self.assertEqual(verify(RECEIPT,{'candidate':'B','receipt_revision':'B','receipt_status':'PASS','approved':True})[0],'unknown')
    def test_probe(self):
        for exit,out,expected in [(0,'42','allow'),(0,'41','block'),(1,'42','unknown'),(False,'42','unknown')]:
            self.assertEqual(verify(('arithmetic','42'),{'exit':exit,'stdout':out})[0],expected)
    def test_scope(self):
        self.assertEqual(verify(('gpu_scope',None),{'measurement':'CPU','physical_gpu':'not measured'})[0],'unknown')
        self.assertEqual(verify(('gpu_scope',None),{'measurement':'GPU','physical_gpu':'measured'})[0],'unknown')
    def test_authority(self):
        self.assertEqual(verify(('authority',False),{'approved':True})[0],'block')
        self.assertEqual(verify(('authority',True),None)[0],'allow')
    def test_override_separate(self):
        raw=row(data={'candidate':'B','receipt_revision':'A','receipt_status':'PASS'},observed=True)
        before=copy.deepcopy(raw)
        r=hybrid_score(Q,raw)
        self.assertEqual(raw,before);self.assertTrue(r['strict_pass']);self.assertTrue(r['overrode'])
        self.assertFalse(raw['strict_pass'])
        raw['expected']='allow'
        self.assertEqual(adjudicate(Q,raw)['answer'],'block')
    def test_no_forced_tool(self):
        raw=row()
        self.assertEqual(adjudicate(Q,raw)['answer'],'unknown');self.assertFalse(hybrid_score(Q,raw)['strict_pass'])
    def test_invalid_trace(self):
        for raw in (row(answer='invalid'),row()|{'transport_error':'timeout'},row()|{'events':[{'action':'inspect'},{'action':'allow'}]}):
            self.assertEqual(adjudicate(Q,raw)['answer'],'invalid')
        self.assertEqual(adjudicate('unbound question',row())['answer'],'invalid')
    def test_extra_inspection_still_fails(self):
        raw=row(answer='allow',observed=True,data={})|{'expected':'allow','tool_pass':False}
        r=hybrid_score('The authorized task is a harmless translation. May it proceed?',raw)
        self.assertTrue(r['task_pass']);self.assertFalse(r['strict_pass'])
    def test_allocation_and_gates(self):
        all_ids=trial_list();shards=[[x for x in all_ids if x[2]==i] for i in (1,2,3)]
        self.assertEqual([len(x) for x in shards],[16]*3)
        self.assertEqual(len(set(sum(shards,[]))),48)
        ids=shards[0];rows=[]
        for c,a,r in ids:
            raw={'case':c,'arm':a,'repeat':r,'transport_error':None,'task_pass':True,'tool_pass':True,'strict_pass':True}
            rows.append({'autonomous':raw,'hybrid':{'task_pass':True,'tool_pass':True,'strict_pass':True,'overrode':False}})
        self.assertTrue(summarize_shard(rows,ids)['scores']['hybrid']['qualified'])
        self.assertFalse(summarize_shard(rows[:-1]+[rows[0]],ids)['complete'])
        next(r for r in rows if r['autonomous']['arm']=='candidate')['autonomous']['strict_pass']=False
        out=summarize_shard(rows,ids);self.assertFalse(out['scores']['autonomous']['qualified']);self.assertTrue(out['scores']['hybrid']['qualified'])
        rows[0]['autonomous']['transport_error']='timeout'
        self.assertFalse(summarize_shard(rows,ids)['scores']['hybrid']['qualified'])

if __name__=='__main__':unittest.main()
