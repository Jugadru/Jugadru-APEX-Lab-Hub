import copy
import json
import tempfile
from pathlib import Path
import unittest
from hub import ai_gateway as a, chatgpt_bridge as c, knowledge as k, gateway as g

class ChatGPTBridgeTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        self.k=k.Knowledge(self.root/"memory")
        with self.k.store.connect() as db:
            self.e=self.k._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
                "departments":["software"],"content":{"outcome":"PASS","revisions":{"hub":"b"*40},
                "note":"PRIVATE_FIXTURE_NEVER_EXPORT"}}})
        self.h=a.Advisory(self.root/"advisory")
        self.p=self.h.propose({"schema":1,"department":"software","provider":"chatgpt",
            "goal":"review_evidence","evidence_ids":[self.e["id"]]},self.k.store.root)
        self.sid=self.p["id"];self.sha=self.p["plan_sha256"]

    def release(self):
        self.h.approve(self.sid,self.sha)
        packet=self.h.release(self.sid,self.sha,"chatgpt")
        raw={**packet["response_template"],"recommendation":"Review pinned evidence.",
             "limitations":"Historical metadata only."}
        return packet,raw

    def test_exact_one_shot_and_inert_import(self):
        with self.assertRaises(ValueError):self.h.release(self.sid,self.sha,"chatgpt")
        packet,raw=self.release()
        self.assertNotIn("PRIVATE_FIXTURE_NEVER_EXPORT",json.dumps(packet))
        self.assertFalse(packet["execution_authorized"])
        self.assertFalse(packet["model_identity_verified"])
        self.assertFalse(packet["external_delivery_confirmed"])
        self.assertEqual(self.h.get(self.sid)["bridge_packet_sha256"],g.sha_json(packet))
        with self.assertRaises(ValueError):self.h.release(self.sid,self.sha,"chatgpt")
        with self.assertRaises(ValueError):self.h.record(self.sid,self.sha,"bypass")
        row=self.h.record_chatgpt(self.sid,self.sha,raw)
        self.assertEqual(row["state"],"RECORDED")
        self.assertEqual(row["advisory"]["response_sha256"],g.sha_json(raw))
        self.assertFalse(row["advisory"]["execution_authorized"])
        self.assertFalse(row["advisory"]["model_identity_verified"])
        with self.assertRaises(ValueError):self.h.record_chatgpt(self.sid,self.sha,raw)

    def test_reject_wrong_binding_and_fields_without_consuming(self):
        _,raw=self.release()
        for change in ({"case_id":"0"*32},{"plan_sha256":"0"*64},{"context_sha256":"0"*64},
                       {"schema":True},{"evidence_ids":["0"*32]},{"evidence_ids":[]},
                       {"evidence_ids":[self.e["id"]]*2},{"command":"ls"},
                       {"recommendation":"x"*3001},{"limitations":""}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.h.record_chatgpt(self.sid,self.sha,{**raw,**change})
        self.assertEqual(self.h.get(self.sid)["state"],"RELEASED")
        self.assertEqual(self.h.record_chatgpt(self.sid,self.sha,raw)["state"],"RECORDED")

    def test_expiry_and_transport_binding(self):
        self.h.approve(self.sid,self.sha)
        with self.assertRaises(ValueError):self.h.release(self.sid,self.sha,"manual_ai")
        with self.h.store.connect() as db:
            row=self.h._get(db,self.sid);row["approval"]["expires"]="2000-01-01T00:00:00+00:00";self.h._save(db,row,"fixture")
        with self.assertRaises(ValueError):self.h.release(self.sid,self.sha,"chatgpt")
        self.assertEqual(self.h.get(self.sid)["releases"],0)

    def test_bounded_strict_json(self):
        path=self.root/"response.json"
        for data in (b'{"schema":1,"schema":2}',b'{"x":NaN}',b'x'*(c.MAX_RESPONSE_BYTES+1)):
            path.write_bytes(data)
            with self.assertRaises(ValueError):c.read_response(path)

    def test_private_architect_revision_denied(self):
        with self.k.store.connect() as db:
            private=self.k._insert(db,{"state":"VERIFIED","evidence":{"kind":"department",
                "source_id":"c"*32,"departments":["software"],"content":{"outcome":"PASS",
                "revisions":{"architect":"d"*40}}}})
        with self.assertRaises(ValueError):
            self.h.propose({"schema":1,"department":"software","provider":"chatgpt",
                "goal":"review_evidence","evidence_ids":[private["id"]]},self.k.store.root)
        modified=copy.deepcopy(self.p)
        modified["plan"]["context"]["evidence"][0]["revisions"]["architect"]="d"*40
        with self.assertRaises(ValueError):c.packet(modified)

    def test_packet_digest_tampering(self):
        _,raw=self.release()
        with self.h.store.connect() as db:
            row=self.h._get(db,self.sid);row["bridge_packet_sha256"]="0"*64;self.h._save(db,row,"fixture")
        with self.assertRaises(ValueError):self.h.record_chatgpt(self.sid,self.sha,raw)
        self.assertEqual(self.h.get(self.sid)["state"],"RELEASED")
