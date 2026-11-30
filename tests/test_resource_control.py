import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hub import resource_control as r, ai_gateway as a, local_ai as l, knowledge as k, gateway as g

def snapshot(ram=8*1024**3,threads=4,gpu=None):
    return {"at":"fixture","cpu":{"status":"OBSERVED","affinity_threads":threads},"ram":{"status":"OBSERVED","effective_available_bytes":ram},
            "gpu":gpu or {"status":"NOT_RUN","devices":[]}}
def binding(profile="cpu"):
    return {"profile":profile,"threads":2,"model":{"bytes":1024}}
def counts(n=0,active=0):return {"claims_last_24h":n,"active_local_cases":active}

class ResourceTests(unittest.TestCase):
    def test_admission_and_receipt(self):
        v=r.admit(binding(),snapshot(),counts())
        self.assertEqual(v["status"],"PASS")
        self.assertEqual(v["receipt_sha256"],g.sha_json({k:x for k,x in v.items() if k!="receipt_sha256"}))
        self.assertEqual(v["policy"]["hub_paid_api_budget"],0)
        self.assertFalse(v["policy"]["external_host_cost_enforced"])
    def test_ram_cpu_and_unknown(self):
        v=r.admit(binding(),snapshot(ram=1024,threads=1),counts())
        self.assertEqual(set(v["reasons"]),{"CPU_CAPACITY_UNAVAILABLE","RAM_HEADROOM_UNAVAILABLE"})
        s=snapshot();s["ram"]={"status":"INCONCLUSIVE"}
        self.assertEqual(r.admit(binding(),s,counts())["status"],"BLOCKED")
    def test_hybrid_requires_observed_single_gpu(self):
        self.assertEqual(r.admit(binding("hybrid"),snapshot(),counts())["status"],"BLOCKED")
        dev={"total_mib":4096,"free_mib":2048,"utilization_percent":0}
        self.assertEqual(r.admit(binding("hybrid"),snapshot(gpu={"status":"OBSERVED","devices":[dev]}),counts())["status"],"PASS")
        self.assertEqual(r.admit(binding("hybrid"),snapshot(gpu={"status":"OBSERVED","devices":[dev,dev]}),counts())["status"],"BLOCKED")
    def test_rolling_limit_active_and_paid_route(self):
        v=r.admit(binding(),snapshot(),counts(8,1))
        self.assertEqual(set(v["reasons"]),{"ACTIVE_LOCAL_CASE","ROLLING_CLAIM_LIMIT"})
        with patch.object(r,"policy",return_value={**r.policy(),"paid_and_remote_provider_routes_disabled":False}):
            self.assertIn("PAID_OR_REMOTE_ROUTE_ENABLED",r.admit(binding(),snapshot(),counts())["reasons"])
    def test_meminfo_parser(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"meminfo";p.write_text("MemTotal: 1000 kB\nMemAvailable: 500 kB\n")
            self.assertEqual(r.meminfo(p)["MemAvailable"],512000)
            p.write_text("MemTotal: 1000 kB\n")
            with self.assertRaises(ValueError):r.meminfo(p)
    def test_verified_visible_caps_in_admission(self):
        from hub import resource_diagnostics as d
        values={name:None for name in d.FILES}
        values.update({"memory.max":2*r.MIB,"memory.current":r.MIB,
                       "cpu.max":{"quota_usec":50000,"period_usec":100000}})
        diagnostic={"status":"OBSERVED","configuration_changed":False,"affinity_threads":4,
                    "scheduler_policy":0,"groups":[{"values":values}],"report_sha256":"a"*64}
        with patch.object(d,"observe",side_effect=lambda:{**diagnostic,"visible_limits":d.visible_limits(diagnostic)}), \
             patch.object(r,"meminfo",return_value={"MemTotal":8*1024**3,"MemAvailable":4*1024**3}), \
             patch.object(r,"gpu_probe",return_value={"status":"NOT_RUN","devices":[]}):
            snap=r.probe()
            self.assertEqual(snap["ram"]["effective_available_bytes"],r.MIB)
            self.assertEqual(snap["cgroup_v2_limits"]["cpu"]["visible_quota_cores"],.5)
            self.assertEqual(r.admit(binding(),snap,counts())["status"],"BLOCKED")
            values["memory.current"]=None
            snap=r.probe()
            self.assertEqual(snap["ram"]["status"],"INCONCLUSIVE")
            self.assertIsNone(snap["ram"]["effective_available_bytes"])
            self.assertIn("RAM_HEADROOM_UNAVAILABLE",r.admit(binding(),snap,counts())["reasons"])
            values["memory.max"]=None
            snap=r.probe()
            self.assertEqual(snap["ram"]["cgroup_v2_observation"],"PARTIAL")
            self.assertIsNone(snap["ram"]["cgroup_v2_available_bytes"])
            self.assertEqual(snap["cgroup_v2_limits"]["enforcement"],"NOT_VERIFIED")

    def test_gateway_gate_and_actual_claim_history(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);h=a.Advisory(root/"state");mem=k.Knowledge(root/"memory")
            with mem.store.connect() as db:
                e=mem._insert(db,{"state":"VERIFIED","evidence":{"kind":"department","source_id":"a"*32,
                    "departments":["software"],"content":{"outcome":"PASS","revisions":{"hub":"b"*40}}}})
            exe=root/"llama-completion";exe.write_text("#!/usr/bin/python3\nprint('Synthetic fixture.')\n");exe.chmod(0o700)
            model=root/"fixture.gguf";model.write_bytes(b"GGUFsynthetic")
            req={"schema":1,"department":"software","provider":"local_ai","goal":"review_evidence","evidence_ids":[e["id"]]}
            p=h.propose(req,mem.store.root,l.bind(exe,model,"cpu"));sid=p["id"];sha=p["plan_sha256"];h.approve(sid,sha)
            with patch.object(r,"probe",return_value=snapshot(ram=0)):
                with self.assertRaises(ValueError):h.run_local(sid,sha,exe,model)
            self.assertEqual(h.get(sid)["releases"],0)
            with h.store.lock(r.LOCK_ID):
                with self.assertRaises(ValueError):h.run_local(sid,sha,exe,model)
            with patch.object(r,"probe",return_value=snapshot()):
                v=h.run_local(sid,sha,exe,model)
                self.assertEqual(v["state"],"RECORDED")
                self.assertEqual(v["resource_admission"]["status"],"PASS")
                before=h.store.db.read_bytes();view=r.status(h.store.root)
                self.assertEqual(view["usage"],counts(1,0))
                self.assertEqual(view["recent_local_cases"][0]["admission_sha256"],v["resource_admission"]["receipt_sha256"])
                self.assertEqual(h.store.db.read_bytes(),before)
    def test_history_counts_failed_claims_and_window(self):
        from datetime import datetime,timezone,timedelta
        with tempfile.TemporaryDirectory() as t:
            h=a.Advisory(Path(t)/"state")
            at=datetime(2026,11,28,tzinfo=timezone.utc)
            with h.store.connect() as db:
                db.execute("INSERT INTO advisory_cases VALUES ('a','LOCAL_FAILED','{}')")
                for i,hours in enumerate((1,23,25)):
                    db.execute("INSERT INTO advisory_events VALUES (?,?,?,?,?)",("a",i+1,(at-timedelta(hours=hours)).isoformat(),"local_claim","{}"))
                self.assertEqual(r.usage(db,at),counts(2,0))
