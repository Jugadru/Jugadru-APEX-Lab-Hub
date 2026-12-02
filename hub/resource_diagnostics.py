"""Read-only cgroup v2 diagnostics; configuration/observations, not enforcement proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import time

LIMIT = 1024 * 1024
FILES = ("cpu.max", "cpu.max.burst", "cpu.weight", "cpu.stat", "cpu.stat.local",
         "memory.max", "memory.current", "memory.swap.max", "memory.swap.current",
         "memory.events", "pids.max", "pids.current", "pids.events",
         "cgroup.controllers", "cgroup.subtree_control", "cgroup.type")
COUNTERS = {"cpu.stat": {"usage_usec", "user_usec", "system_usec", "nr_periods",
                         "nr_throttled", "throttled_usec", "nr_bursts", "burst_usec"},
            "cpu.stat.local": {"throttled_usec"},
            "memory.events": {"low", "high", "max", "oom", "oom_kill", "oom_group_kill"},
            "pids.events": {"max"}}
SCALARS = set(FILES) - set(COUNTERS) - {"cpu.max", "cgroup.controllers",
                                         "cgroup.subtree_control", "cgroup.type"}

def read(path):
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("observation too large")
    return raw.decode("ascii").strip()

def unescape(value):
    return re.sub(r"\\(040|011|012|134)", lambda m: chr(int(m[1], 8)), value)

def absolute(value):
    p = PurePosixPath(value)
    if not p.is_absolute() or ".." in p.parts or p.anchor != "/":
        raise ValueError("invalid cgroup path")
    return p

def locate(membership, mountinfo, pid):
    """Resolve only a unique process-verified unified mount, never assume mountpoint."""
    entries = [x.split(":", 2)[2] for x in membership.splitlines() if x.startswith("0::")]
    if len(entries) != 1:
        raise ValueError("unified membership unavailable")
    member = absolute(entries[0])
    candidates = {}
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        if not sep or right.split()[:1] != ["cgroup2"]:
            continue
        fields = left.split()
        if len(fields) < 6:
            raise ValueError("invalid mountinfo")
        root, mount = (absolute(unescape(fields[i])) for i in (3, 4))
        if not member.is_relative_to(root):
            continue
        group = Path(mount) / member.relative_to(root)
        base = Path(mount)
        try:
            if not group.resolve().is_relative_to(base.resolve()):
                continue
            if str(pid) not in read(group / "cgroup.procs").split():
                continue
            key = (group.resolve(), base.resolve())
            candidates[key] = (group, base, root == PurePosixPath("/"))
        except (OSError, ValueError):
            continue
    if len(candidates) != 1:
        raise ValueError("cgroup mount not uniquely process-verified")
    return next(iter(candidates.values()))

def parse(name, value):
    if name in COUNTERS:
        result = {}
        for line in value.splitlines():
            key, number = line.split()
            if key in COUNTERS[name]:
                if key in result or not number.isdigit():
                    raise ValueError("invalid counter")
                result[key] = int(number)
        return result or None
    if name == "cpu.max":
        quota, period = value.split()
        if not period.isdigit() or int(period) <= 0:
            raise ValueError("invalid period")
        if quota != "max" and (not quota.isdigit() or int(quota) <= 0):
            raise ValueError("invalid quota")
        return {"quota_usec": None if quota == "max" else int(quota), "period_usec": int(period)}
    if name in SCALARS:
        if value == "max" and name in {"memory.max", "memory.swap.max", "pids.max"}:
            return "max"
        if not value.isdigit():
            raise ValueError("invalid scalar")
        return int(value)
    if name == "cgroup.type":
        if value not in {"domain", "domain threaded", "domain invalid", "threaded"}:
            raise ValueError("invalid type")
        return value
    return sorted(set(value.split()) & {"cpu", "cpuset", "memory", "pids", "io", "hugetlb", "rdma", "misc"})

def snapshot(group, base):
    rows = []
    for depth, path in enumerate((group, *group.parents)):
        if not path.is_relative_to(base):
            break
        counters = {}
        for name in FILES:
            try:
                counters[name] = parse(name, read(path / name))
            except (OSError, ValueError):
                counters[name] = None
        rows.append({"depth": depth, "values": counters})
    return rows

def deltas(before, after):
    if len(before) != len(after):
        return None
    result = []
    for a, b in zip(before, after):
        if a["depth"] != b["depth"]:
            return None
        changes = {}
        for name in COUNTERS:
            old, new = a["values"][name], b["values"][name]
            if old is None or new is None or set(old) != set(new):
                changes[name] = None
                continue
            delta = {key: new[key] - old[key] for key in old}
            changes[name] = delta if all(x >= 0 for x in delta.values()) else None
        result.append({"depth": a["depth"], "counter_deltas": changes})
    return result

def visible_limits(report):
    """Combine visible ancestor caps; absent/partial counters never prove unlimited resources."""
    rows = report.get("groups", [])
    stable = (report.get("status") in ("OBSERVED", "INCONCLUSIVE") and bool(rows)
              and report.get("configuration_changed") is False)
    result = {"scope": "visible current-process cgroup only; not reservation or enforcement",
              "membership_observed": stable, "enforcement": "NOT_VERIFIED"}
    for key, limit, current in (("memory", "memory.max", "memory.current"),
                                ("swap", "memory.swap.max", "memory.swap.current"),
                                ("tasks", "pids.max", "pids.current")):
        caps, room = [], []
        missing = False
        finite_unreadable = False
        for row in rows if stable else []:
            values = row["values"]
            cap, used = values[limit], values[current]
            if type(cap) is int and cap >= 0:
                caps.append(cap)
                if type(used) is int and used >= 0:
                    room.append(max(0, cap - used))
                else:
                    finite_unreadable = True
            elif cap != "max":
                missing = True
        state = ("INCONCLUSIVE" if not stable or finite_unreadable else
                 "PARTIAL" if missing else "OBSERVED")
        result[key] = {"status": state, "visible_cap": min(caps) if caps else None,
                       "visible_headroom": min(room) if room else None,
                       "finite_cap_without_usage": finite_unreadable}
    quotas = [row["values"]["cpu.max"] for row in rows] if stable else []
    cores = [q["quota_usec"] / q["period_usec"] for q in quotas
             if q is not None and q["quota_usec"] is not None]
    affinity = report.get("affinity_threads") if stable else None
    quota = min(cores) if cores else None
    result["cpu"] = {"status": ("INCONCLUSIVE" if not quotas or all(q is None for q in quotas)
                                 else "PARTIAL" if any(q is None for q in quotas) else "OBSERVED"),
                     "visible_quota_cores": quota, "affinity_threads": affinity,
                     "observed_upper_bound_cores": min(affinity, quota) if affinity is not None and quota is not None else affinity,
                     "scheduler_policy": report.get("scheduler_policy") if stable else None}
    return result

def observe(seconds=0, proc=Path("/proc/self")):
    if type(seconds) is not int or not 0 <= seconds <= 10:
        raise ValueError("observation seconds must be 0..10")
    report = {"schema": 1, "status": "BLOCKED", "enforcement": "NOT_VERIFIED",
              "scope": "read-only current-process visible cgroup; no workload, writes, or exclusive reservation",
              "sample_seconds_requested": seconds, "groups": [], "counter_deltas": None}
    try:
        membership = read(proc / "cgroup")
        group, base, root_mount = locate(membership, read(proc / "mountinfo"), os.getpid())
        identity = (group.stat().st_dev, group.stat().st_ino)
        report["mount_root_is_slash"] = root_mount
        report["affinity_threads"] = len(os.sched_getaffinity(0))
        report["scheduler_policy"] = os.sched_getscheduler(0)
        before = snapshot(group, base)
        start = time.monotonic()
        if seconds:
            time.sleep(seconds)
        after = snapshot(group, base)
        if (membership != read(proc / "cgroup") or
                (group.stat().st_dev, group.stat().st_ino) != identity or
                str(os.getpid()) not in read(group / "cgroup.procs").split()):
            raise ValueError("membership changed")
        report["groups"] = after
        report["sample_seconds_elapsed"] = time.monotonic() - start
        report["counter_deltas"] = deltas(before, after) if seconds else None
        quota = [row["values"]["cpu.max"] for row in after]
        caps = [v["quota_usec"] / v["period_usec"] for v in quota
                if v is not None and v["quota_usec"] is not None]
        report["visible_quota_cores"] = min(caps) if caps else None
        report["configuration_changed"] = any(
            a["values"][k] != b["values"][k] for a, b in zip(before, after)
            for k in ("cpu.max", "memory.max", "memory.swap.max", "pids.max"))
        report["status"] = "INCONCLUSIVE" if not any(v is not None for v in quota) else "OBSERVED"
        report["reason"] = "VISIBLE_CONFIGURATION_ONLY"
    except (OSError, ValueError, AttributeError):
        report["reason"] = "MEMBERSHIP_OR_COUNTER_ACCESS_UNAVAILABLE"
    report["visible_limits"] = visible_limits(report)
    report["report_sha256"] = hashlib.sha256(
        json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, choices=range(11), default=0)
    report = observe(parser.parse_args().seconds)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 2 if report["status"] == "BLOCKED" else 1 if report["status"] == "INCONCLUSIVE" else 0

if __name__ == "__main__":
    raise SystemExit(main())
