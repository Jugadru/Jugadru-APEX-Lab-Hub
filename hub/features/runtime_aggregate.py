"""Opt-in fixed Runtime probes inside a pre-provisioned systemd cgroup.
No service creation, arbitrary command execution, or fallback to unbounded runs.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time

from . import runtime_probe as runtime

UNIT = "/system.slice/apex-ace063-runtime.service"
LIMITS = {"memory.max": str(160 * 1048576), "memory.swap.max": "0",
          "pids.max": "16", "memory.oom.group": "0", "cgroup.type": "domain"}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def validate(row):
    require(row["unit"] == UNIT, "dedicated runtime unit required")
    require(row["uid"] != 0 and row["euid"] != 0 and row["cap_eff"] == 0
            and row["no_new_privs"] == "1", "unprivileged supervisor required")
    require(row["limits"] == LIMITS, "aggregate limits mismatch")
    quota, period = row["cpu"]
    require(quota == period and period > 0, "CPU quota mismatch")
    require(row["network"] == ["lo"], "private network required")
    require(not row["migration_writable"] and not row["child_groups"], "cgroup delegation forbidden")
    require(row["members"] == [row["pid"]], "unexpected cgroup members")
    return row


def context():
    lines = Path("/proc/self/cgroup").read_text().splitlines()
    require(lines == ["0::" + UNIT], "dedicated runtime unit required")
    cg = Path("/sys/fs/cgroup") / UNIT.lstrip("/")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    # Reaping grandchildren after a killed process group may take a moment.
    deadline = time.monotonic() + 0.5
    while True:
        members = sorted(map(int, (cg / "cgroup.procs").read_text().split()))
        if members == [os.getpid()] or time.monotonic() >= deadline:
            break
        time.sleep(0.02)
    return validate({"unit": UNIT, "pid": os.getpid(), "uid": os.getuid(),
        "euid": os.geteuid(), "cap_eff": int(status["CapEff"].strip(), 16),
        "no_new_privs": status["NoNewPrivs"].strip(),
        "limits": {key: (cg / key).read_text().strip() for key in LIMITS},
        "cpu": list(map(int, (cg / "cpu.max").read_text().split())),
        "network": sorted(os.listdir("/sys/class/net")),
        "migration_writable": any(os.access(p, os.W_OK) for p in
            (cg, cg / "cgroup.procs", cg.parent / "cgroup.procs", cg / "cpu.max", cg / "memory.max")),
        "child_groups": any(p.is_dir() for p in cg.iterdir()), "members": members})


def run(root, mode, wall=2):
    # Keep the original API's strict validation and never fall back.
    if mode not in runtime.MODES or type(wall) is not int or not 1 <= wall <= 4:
        raise ValueError("invalid fixed probe")
    before = context()
    root = Path(root).resolve(strict=True)
    row = runtime.run(root, mode, wall)
    after = context()
    require(before == after, "cgroup context changed")
    require(re.fullmatch(r"runtime-[0-9a-f]{32}", row["case"]) is not None, "invalid case")
    case = root / row["case"]
    require(row == json.loads((case / "result.json").read_text()), "result changed")
    require(row == runtime.seal({k: v for k, v in row.items() if k != "sha256"}), "invalid result seal")
    start = runtime.read_start(case)
    require(start["sha256"] == row["start_sha256"] and start["mode"] == mode
            and start["wall_seconds"] == wall, "start mismatch")
    require(start["source_sha256"] == runtime.digest(Path(runtime.__file__).read_bytes()), "source changed")
    require(row["state"] in ("PASS", "FAIL") and row["aggregate_isolation_verified"] is False
            and row["leader_reaped"] is True and row["group_kill_attempted"] is True, "incomplete runtime evidence")
    with (case / "worker.log").open("rb") as f:
        log = f.read(runtime.CAP + 1)
    require(len(log) == row["log_bytes"] <= runtime.CAP and runtime.digest(log) == row["log_sha256"], "log mismatch")
    receipt = {"schema": 1, "case": row["case"], "mode": mode, "state": row["state"],
        "reason": row["reason"], "runtime_sha256": row["sha256"], "start_sha256": start["sha256"],
        "log_sha256": row["log_sha256"], "context": before, "limits_observed_before_after": True,
        "pressure_enforcement_tested_here": False, "arbitrary_code_sandbox": False,
        "execution_authorized": False, "merge_authorized": False}
    runtime.publish(case / "aggregate.json", receipt)
    return runtime.seal(receipt)


def suite(root):
    expected = (("ok", 2, "OK"), ("exit", 2, "NONZERO_OR_UNEXPECTED"),
        ("wall", 1, "WALL_TIMEOUT"), ("output", 2, "OUTPUT_LIMIT"),
        ("memory", 2, "MEMORY_ERROR"), ("cpu", 4, "CPU_LIMIT"),
        ("descendant", 1, "WALL_TIMEOUT"))
    for mode, wall, reason in expected:
        row = run(root, mode, wall)
        require(row["reason"] == reason and row["state"] == ("PASS" if mode == "ok" else "FAIL"), "unexpected probe result")
        print(json.dumps(row, sort_keys=True), flush=True)
    print("ACE_AGGREGATE_RUNTIME_SUITE_PASS", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trusted-local", action="store_true", required=True)
    p.add_argument("root", type=Path)
    a = p.parse_args()
    try:
        suite(a.root)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        print("ACE_AGGREGATE_RUNTIME_BLOCKED", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
