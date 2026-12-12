import unittest
from ace_adversarial_generalization import fixture,allocation,evaluate_case,expected_root,SPECS,SEEDS
from ace_hierarchical_reduction import blocks

def mock_for(i, corrupt_leaf=None, corrupt_node=None):
    a,b,missing=fixture(i); pairs=blocks(a,b); j=0;k=0
    def complete(messages,seed,stage):
        nonlocal j,k
        if stage=="identity":
            x,y=pairs[j]
            answer="not established" if j in missing else "same" if x==y else "different"
            if j==corrupt_leaf:answer="same" if answer!="same" else "different"
            j+=1
            return answer
        digits=messages[-1][1].splitlines()[0].removeprefix("Numbers: ").split(", ")
        answer=str(min(map(int,digits)))
        if k==corrupt_node:answer="2" if answer!="2" else "0"
        k+=1
        return answer
    return complete

class Tests(unittest.TestCase):
    def test_budget(self):
        self.assertEqual(sum(2*len(blocks(*fixture(i)[:2]))-1 for i in range(6))*3,576)
        self.assertEqual(SEEDS["a"],SEEDS["b"])
        self.assertNotEqual(SEEDS["a"],SEEDS["c"])
    def test_fixture_coverage(self):
        for i,(n,m,changes,missing) in enumerate(SPECS):
            a,b,u=fixture(i)
            self.assertEqual((len(a),len(b),u),(n,m,missing))
            self.assertEqual(tuple(k for k,(x,y) in enumerate(zip(a,b)) if x!=y),changes)
    def test_all_mock_wiring(self):
        for run in SEEDS:
            for i in range(6):
                index,seed=allocation(run+"-"+str(i))
                r=evaluate_case(index,seed,mock_for(i))
                self.assertTrue(r["qualified"])
                self.assertEqual(r["audit"]["required"],len(r["chunks"])-1)
    def test_wrong_leaf_even_correct_root(self):
        r=evaluate_case(1,SEEDS["a"],mock_for(1,corrupt_leaf=0))
        self.assertEqual(r["root"],"different")
        self.assertFalse(r["qualified"])
    def test_wrong_node_even_correct_root(self):
        r=evaluate_case(1,SEEDS["a"],mock_for(1,corrupt_node=0))
        self.assertEqual(r["root"],"different")
        self.assertFalse(r["qualified"])
    def test_unknown_semantics(self):
        self.assertEqual(expected_root(["same","not established"]),"not established")
        self.assertEqual(expected_root(["different","not established"]),"different")
        self.assertEqual(evaluate_case(3,SEEDS["a"],mock_for(3))["root"],"not established")
        self.assertEqual(evaluate_case(4,SEEDS["a"],mock_for(4))["root"],"different")
    def test_transport_failure(self):
        def fail(*args):raise TimeoutError("injected")
        with self.assertRaises(TimeoutError):evaluate_case(0,SEEDS["a"],fail)
    def test_invalid_shard(self):
        with self.assertRaises(Exception):allocation("x-0")

if __name__=="__main__":unittest.main()
