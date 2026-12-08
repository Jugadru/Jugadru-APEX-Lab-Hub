# ACE.06 — Controlled Runtime Probe 0.1.0 candidate

Base Hub b68deda9ddc2bb12f11dc303f49c35c0501d08d1. Additive local Linux diagnostics, not a replacement for the original Runtime Guard, Hub Scheduler, Orchestrator, resource admission, or Engineering Lab scientific registry. No arbitrary code or commands from JSON, network, paid calls, external host, or auto replay. Public synthetic-only evidence. No private project files copied.

## Audit
Runtime Guard 1.0 (SHA-256 42289ce90a7c43030889109e8fdbddf7eb879bb827bc16de5e66669563aa7940) checks storage, subprocess, pinned archives, and split/join; cannot repair pre-interpreter transport failures. Scheduler already uses resource limits, one attempt, SQLite and explicit interrupted recovery. Orchestrator has process groups and checkpoints but no general streaming output cap. Engineering Lab at b4e2aa8ef50ee37fb7d7e97f9722e1dfbe6f0aa4 explicitly delegates execution to Hub. Do not replace their gates. No changes to existing files or cross-repository writes.

## Scope
Trusted local operator selects an existing private output root outside checkouts and one of seven fixed modes. Fresh 0700 case, stripped child environment, isolated Python flags, own session, 128 MiB virtual address space per process, CPU 1/2s soft/hard, 64 KiB file-size limit per file, no core dumps, parent wall 1..4s and worker alarm 6s. Worker uses only fixed synthetic probes, not user-supplied scripts. Observe leader with waitid WNOWAIT, attempt group kill before leader reap, bounded wait. Descendant heartbeat fixture stops after timeout. Does not prove all descendants died, cannot contain escaped sessions or malicious code, no aggregate CPU/RSS/disk or network isolation. Process launch and filesystem calls not hard time-bounded. Logs stay in local case; no actual secrets used. Output file limits are not total directory quota. No generic native execution yet.

Two exclusive checksummed JSON checkpoints (start and result), atomic same-filesystem link, fsync file and directory; cooperating recovery protected by flock. No overwrite/replay; abandoned start-only cases become INCONCLUSIVE, not PASS. Recovery does not prove orphan death; wait for fixed worker bounds and investigate before further work. Trusted filesystem only; checksum not signature; no claim of power-loss or hostile filesystem robustness. No second queue. No automatic recovery after crash; operator requests it.

Commands (reviewed Linux checkout, existing output directory outside checkout):
    python3 -B -m hub.features.runtime_probe --trusted-local probe /tmp/approved-output ok
    python3 -B -m hub.features.runtime_probe --trusted-local probe /tmp/approved-output output
    python3 -B -m hub.features.runtime_probe --trusted-local recover /tmp/approved-output/runtime-CASE
    python3 -B -m unittest discover -s tests -p test_feature_runtime_probe.py -v

Expected failures (exit, wall, output, memory, cpu, descendant) return FAIL / exit 1; a passing test asserts the intended classification, not worker success. Recovery exit 1 INCONCLUSIVE. Invalid invocation exit 2.

## Actual local evidence 2026-12-08
Python 3.13.5. Original generic and apex guard exit 0, storage/subprocess PASS; both original archive pins PASS. Direct terminal ClientError; alternative Python verified. cgroup memory.max=4294967296, cpu.max=400000 100000; memory.events oom=0 and oom_kill=0 at observation. Native Blender/Godot execution NOT_RUN this increment. Original split fixture 3 parts, exact bytes, overwrite rejection, truncated part rejection PASS (4 controls).
New suite 13/13 PASS (4.271 seconds). Real subprocess failures classified, including CPU signal, memory allocation rejection, output limit, wall timeout, descendant heartbeat cessation; real abrupt exit after start checkpoint and before worker launch recovered without replay. Active lock, immutable terminal, invalid request, tampered checkpoint, CLI opt-in and actual result/log digest checked. Tested source blobs b6be359bc728599b17f88034853caa5799a291f5 and 6248316fc367fc1cdb60e5bf19d23aaab71b5ac7.
Full Hub suite and hosted CI NOT_RUN; no native engine execution or cgroup delegation certification. Earlier ACE.01–05 candidates and limitations remain open. No merge or promotion. Draft with skip-ci marker to avoid unknown artifact quota; normal unskipped CI and review required. Revert/close draft to roll back; keep local evidence.

## References
- https://docs.python.org/3/library/subprocess.html
- https://docs.python.org/3/library/resource.html
- https://docs.kernel.org/admin-guide/cgroup-v2.html
- https://www.sqlite.org/atomiccommit.html
- https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html

## Corrective candidate — supervisor death

Original candidate failed a real SIGKILL-supervisor regression: heartbeat grew from 13 to 23 bytes after parent death. Linux PR_SET_PDEATHSIG now signals the fixed worker, which kills its own dedicated process group; verify expected parent PID after registration to close launch race. The same regression and all prior tests passed locally (14/14, Python 3.13.5, 9.968 s). Recovery remains INCONCLUSIVE without replay. No claim of aggregate isolation or arbitrary escaped-child cleanup. Full Hub CI still NOT_RUN; no cost authorization or merge. Revert this corrective commit to roll back.
