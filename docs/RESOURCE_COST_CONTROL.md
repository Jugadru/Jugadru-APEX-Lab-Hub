# Resource & Cost Control — 3.1.8

Base: 3cff500a6e1d91d760b5eed9c6a84536b73d323e. Actual local AI admission gate on existing Advisory.run_local. No paid API routes, new dependencies, service, downloader, GPU benchmark or automatic scheduler. Existing remote/paid provider profiles disabled; Hub paid API budget 0; external host subscription/billing, trusted native executable network behavior and electricity not enforced.

```sh
python3 -m hub.resource_control
python3 -m hub.resource_control --registry PATH
```

Linux observations: CPU affinity and one-minute load average (informational), /proc/meminfo MemAvailable and visible cgroup v2 memory headroom if readable, optional fixed /usr/bin/nvidia-smi query for total/free VRAM and utilization. Unknown CPU/RAM blocks admission; unknown or multiple GPU devices blocks hybrid. CPU profile may run with GPU unavailable. cgroup v1, CPU quotas, inaccessible ancestor constraints and GPU allocations are not certified. Observations are instantaneous, not resource reservation.

Fixed policy: 2 threads requested by existing profiles; RAM headroom >= twice model file bytes plus 1 GiB; hybrid requires one observed NVIDIA GPU with >=1536 MiB free; no guarantee model fits. One active local run per private registry, nonblocking flock held from preflight through execution, existing LOCAL_RUNNING blocks until recovery. Eight local_claim events per rolling 24 hours, including failed/interrupted claims; wall clock changes not guarded. Counts are per registry, not machine-wide. Denied preflight does not consume approved release; no automatic retry or fallback. Existing 120s wall timeout, output size and core limits; add per-process CPU soft/hard ceiling 240/241 CPU seconds, not total process-tree CPU cap. No hard RAM/VRAM limit or sandbox; no priority scheduler in this increment. Operator controls ordering. Runtime is trusted and may use resources beyond requested parameters.

Persist admission receipt in existing advisory case before subprocess; includes policy, snapshot, usage before claim and exact binding hash. Recent view is read-only, up to 20 claimed cases among latest 128 advisory records, with elapsed time for completed runs; not per-task peak memory/CPU/GPU telemetry. Legacy records have null admission receipt. No new migration. Existing separate approval and source hash checks preserved. Rollback revert code and retain registry events. Physical GTX 1650 and real model tests remain NOT_RUN.

Acceptance: seven regression tests (synthetic observations for deterministic negatives and gateway admission test with real fixture subprocess), hosted actual Linux observation and prior synthetic collaboration local-run admission receipt, read-only registry comparison. No paid calls or external billing verification.
