"""Real bounded Linux probes, including expected worker failures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from hub.features import runtime_probe as m

ROOT = Path(__file__).resolve().parents[1]

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_mode(self, mode, expected, wall=2):
        row=m.run(self.root,mode,wall)
        case=self.root/row["case"]
        self.assertEqual(row["reason"],expected)
        self.assertEqual(row["state"],"PASS" if expected=="OK" else "FAIL")
        self.assertTrue(row["leader_reaped"])
        self.assertTrue(row["group_kill_attempted"])
        self.assertLessEqual(row["log_bytes"],m.CAP)
        self.assertEqual(row["log_sha256"],m.digest((case/"worker.log").read_bytes()))
        self.assertEqual(row,json.loads((case/"result.json").read_text()))
        self.assertEqual(row["start_sha256"],m.read_start(case)["sha256"])
        return case,row

    def test_ok(self):
        self.run_mode("ok","OK")

    def test_nonzero(self):
        _,row=self.run_mode("exit","NONZERO_OR_UNEXPECTED")
        self.assertEqual(row["exit"],17)

    def test_wall(self):
        self.run_mode("wall","WALL_TIMEOUT",1)

    def test_output(self):
        self.run_mode("output","OUTPUT_LIMIT")

    def test_memory(self):
        self.run_mode("memory","MEMORY_ERROR")

    def test_cpu(self):
        self.run_mode("cpu","CPU_LIMIT",4)

    def test_descendant(self):
        case,_=self.run_mode("descendant","WALL_TIMEOUT",1)
        p=case/"heartbeat"
        before=p.stat().st_size
        self.assertGreater(before,0)
        time.sleep(.2)
        self.assertEqual(p.stat().st_size,before)

    def test_supervisor_death_with_descendant(self):
        cmd = [sys.executable, "-S", "-B", "-m", "hub.features.runtime_probe",
               "--trusted-local", "probe", str(self.root), "descendant", "--wall", "4"]
        parent = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                paths = list(self.root.glob("runtime-*/heartbeat"))
                if paths and paths[0].stat().st_size >= 3:
                    break
                time.sleep(.02)
            else:
                self.fail("descendant never became active")
            heartbeat = paths[0]
            parent.kill()
            parent.wait(timeout=2)
            time.sleep(.3)
            before = heartbeat.stat().st_size
            time.sleep(.3)
            self.assertEqual(heartbeat.stat().st_size, before,
                             "descendant continued after supervisor death")
            self.assertEqual(m.recover(heartbeat.parent)["state"], "INCONCLUSIVE")
        finally:
            if parent.poll() is None:
                parent.kill()
                parent.wait(timeout=2)
            # Fixed original fixture has its own bounded alarm; no unrelated process killed.
            time.sleep(5.1)

    def test_invalid(self):
        for mode,wall in (("shell",2),("ok",True),("ok",5)):
            with self.assertRaises(ValueError):
                m.run(self.root,mode,wall)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_terminal_immutable(self):
        case,row=self.run_mode("ok","OK")
        with self.assertRaises(ValueError):
            m.recover(case)
        self.assertEqual(row,json.loads((case/"result.json").read_text()))

    def test_active_lock(self):
        case=self.root/"runtime-active"
        case.mkdir()
        with m.locked(case):
            m.start(case,"ok",2)
            with self.assertRaises(BlockingIOError):
                m.recover(case)
        self.assertEqual(m.recover(case)["state"],"INCONCLUSIVE")

    def test_abrupt_checkpoint_recovery(self):
        case=self.root/"runtime-abrupt"
        case.mkdir()
        script="from hub.features import runtime_probe as m; from pathlib import Path; import os,sys; p=Path(sys.argv[1]); c=m.locked(p); c.__enter__(); m.start(p,'ok',2); os._exit(91)"
        p=subprocess.run([sys.executable,"-S","-c",script,str(case)],cwd=ROOT,timeout=5)
        self.assertEqual(p.returncode,91)
        row=m.recover(case)
        self.assertEqual(row["reason"],"INTERRUPTED_NO_REPLAY")
        self.assertFalse(row["orphan_death_verified"])
        self.assertFalse((case/"worker.log").exists())

    def test_corrupt_checkpoint(self):
        case=self.root/"runtime-corrupt"
        case.mkdir()
        m.start(case,"ok",2)
        p=case/"start.json"
        row=json.loads(p.read_text());row["mode"]="exit";p.write_text(json.dumps(row))
        with self.assertRaises(ValueError):
            m.recover(case)

    def test_cli_opt_in(self):
        cmd=[sys.executable,"-S","-m","hub.features.runtime_probe"]
        p=subprocess.run(cmd+["probe",str(self.root),"ok"],cwd=ROOT,capture_output=True,timeout=5)
        self.assertEqual(p.returncode,2)
        p=subprocess.run(cmd+["--trusted-local","probe",str(self.root),"ok"],cwd=ROOT,capture_output=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)["state"],"PASS")

if __name__=="__main__":
    unittest.main()
