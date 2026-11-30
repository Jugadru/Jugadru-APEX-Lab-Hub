# APEX hardware benchmark suite — 3.2.0–3.2.5

Base b68deda9ddc2bb12f11dc303f49c35c0501d08d1. Owner requested combined delivery of six bounded capabilities at version 3.2.5. Reuse existing Godot benchmark, resource-control and local AI approval contracts; no domain repository changes, paid APIs, downloads, personal runner or persistent service. Linux private registry; Python standard library plus existing GNU time and explicitly bound runtimes.

## On the operator's own Linux PC

Run from the clean reviewed Hub checkout. Keep registry outside checkout. Inspect code and hashes before running. No automatic runtime install.

```sh
STATE="$HOME/.local/state/apex-hardware"
python3 -m hub.hardware_benchmark --registry "$STATE" baseline
python3 -m hub.hardware_benchmark --registry "$STATE" cpu
GODOT=/absolute/path/to/godot
BLENDER=/absolute/path/to/blender
GODOT_SHA=$(sha256sum "$GODOT" | cut -d' ' -f1)
BLENDER_SHA=$(sha256sum "$BLENDER" | cut -d' ' -f1)
python3 -m hub.hardware_benchmark --registry "$STATE" godot --runtime "$GODOT" --runtime-sha256 "$GODOT_SHA" --trusted-runtime --mode headless
python3 -m hub.hardware_benchmark --registry "$STATE" gpu --runtime "$GODOT" --runtime-sha256 "$GODOT_SHA" --trusted-runtime --samples 600
python3 -m hub.hardware_benchmark --registry "$STATE" blender --runtime "$BLENDER" --runtime-sha256 "$BLENDER_SHA" --trusted-runtime
python3 -m hub.hardware_benchmark --registry "$STATE" verify REPORT_ID
```

A self-computed digest binds bytes, not publisher authenticity. GPU command requires active desktop display and compatible NVIDIA driver; it uses 1080p isolated Godot render, matched device telemetry and positive utilization. Software/headless cannot yield a physical GPU PASS. Whole-device telemetry cannot establish per-process utilization, renderer-to-PCI identity or ownership; the physical stage stays INCONCLUSIVE without process-attributed evidence. GTX 1650 string match is reference label only. GPU absent or unavailable must not be reported as tested. Baseline observation collects no hostname, serial, paths or full environment. CPU benchmark is PBKDF2, 4 jobs x 100000 iterations, 3 repeated samples with one/two workers, known-answer test and identical result digest. It is not a universal CPU score. CPU affinity is not a quota guarantee. The CPU worker now runs in a killable subprocess with a hard wall deadline.

Blender 5.3 required, original 16 spheres and plane, 128x128, 8 samples, Cycles CPU with 2 requested threads, separate setup/render timing and GNU time process metrics. PNG RGB8 chunk CRCs, complete bounded pixel stream, scanline filters and exact fixture triangle count (15362) checked; bytes hashed. No visual quality certification. GPU Cycles and production scene benchmarks are separate. Godot 4.7.2 existing 24-object fixture, frame p95/p99 and RSS; headless FPS absent; software not physical. Existing benchmark IDs may be projected using --benchmark-id from same registry; current baseline at review is not original benchmark baseline.

For local AI, use the existing Advisory local-propose/approve process in the same registry. Exact reviewed case and trusted bound llama-completion/GGUF are required:
```sh
python3 -m hub.hardware_benchmark --registry "$STATE" ai --case-id CASE_ID --plan-sha256 PLAN_HASH --runtime /absolute/path/to/llama-completion --model /absolute/path/to/model.gguf --trusted-runtime
# Or review an already recorded local case without another inference:
python3 -m hub.hardware_benchmark --registry "$STATE" ai --case-id CASE_ID
```
Existing resource gate and one-shot approval apply. Completion elapsed and output bytes measured; optional bounded llama.cpp stderr eval timing parsed and labeled runtime-reported eval runs/s, not independent token count. Missing timing remains null. No synthetic throughput presented as real GGUF. Model identity and offload remain unverified. Do not benchmark private context or share raw registry.

All stage reports have private IDs/digests; verify rechecks Blender artifact hashes or existing Godot/AI source receipts, baseline/CPU digest only (not rerun). Trusted registry, not cryptographic attestation. Shared resource lock with local AI within same registry for suite workloads, existing Godot lock remains; not machine-wide isolation. No hard aggregate physical RAM/VRAM limits; CPU worker and optional native processes have separate virtual address-space bounds. Failed preflight/execution exits 2, no automatic retry or fallback; underlying existing cases retain their own failure records. Successful but inconclusive physical measurement exits 1. No promotion authority. Rollback revert code and retain additive hardware_reports and hardware_attempts tables.

Hosted CI: actual Linux baseline/CPU and existing actual Godot headless/software; Blender only if reviewed 5.3 available, otherwise NOT_RUN; physical GPU NOT_RUN, software substitution rejected; local AI measurement contract on prior synthetic runtime, real inference NOT_RUN. Original ten regression tests plus candidate corrective regressions. Independent stages and reports; CI success is not six physical benchmarks completed. No new paid or credential-bearing services.

### Candidate integrity repair (unreleased)

Schema-2 receipts bind source revision/cleanliness and script hashes. Failed acceptance checks are `FAIL`; blocked attempts are retained with sanitized reason codes. Legacy receipts remain readable; new Blender evidence is revalidated. Registry failure or abrupt death can still prevent terminal receipts. No native run is implied.

### Candidate hardware observation repair (unreleased)

Visible cgroup v2 CPU quota, affinity topology, selected instruction flags, CPU frequency/cache, DRM PCI vendor/device discovery and optional NVIDIA temperature, power and clock counters are recorded. Missing counters remain null. Exact normalized adapter name and unique PCI candidate distinguish duplicate GPU names; this is not a renderer-to-PCI proof. The physical GPU stage remains INCONCLUSIVE until process-attributed evidence exists, even if whole-device observation is PASS. No automatic GPU workload or offload certification.

### Candidate CPU worker repair (unreleased)

Default CPU profile retains the original four PBKDF2 jobs, three measured repetitions and one/two workers. Worker pools are warmed, MAD and parallel efficiency recorded. A fixed subprocess enforces a 120-second wall deadline (240 for extended) and a 512 MiB virtual address-space ceiling; this is not a whole-machine limit. `cpu --extended` adds synthetic affine geometry, lossless compression and memory-copy kernels, 16 jobs, five samples and up to eight affinity-eligible threads. This does not replace domain benchmarks, measure RAM bandwidth independently or imply efficient GIL-bound parallelism. Extended mode is opt-in.

### Candidate native asset benchmark binding (unreleased)

`godot` and `gpu` now accept `--asset /canonical/original.glb --factory /reviewed/factory --trusted-factory` alongside the existing runtime binding. The Factory validator and pinned reviewed revision remain mandatory; the default geometry budget is unchanged (8000), with explicit operator-set `--asset-budget` within the existing validator limit. Imported benchmark IDs cannot be mixed with new assets. This only exposes the existing native asset path; no original vehicles or complete races have been measured here.

### Candidate inference observation repair (unreleased)

The existing one-shot approved runtime now records optional runtime-declared prompt timing and layer offload plus observed runtime-PID RSS and first observed stdout timestamp. Missing values remain null. This is not independent tokenization, true TTFT, physical GPU proof, a process-tree memory ceiling, or an actual GGUF run. Legacy cases omit new keys and retain their old evidence projection.

### Candidate resource and recovery repair (unreleased)

Native Blender/Godot stage accepts optional `--address-space-mib` (512–65536), using OS `prlimit` before the runtime. It limits each process virtual address space, not aggregate physical RAM or VRAM, and can block graphics drivers that map large address spaces. No silent fallback; omit the option for original behavior. Native comparisons reject unequal requested address-space limits. Each admitted suite attempt is journaled before work; `attempts` lists recent attempts, `recover ID` marks interrupted attempts BLOCKED without rerun after acquiring their lock. Storage failure can still prevent persistence. Existing per-registry locks remain; no machine-wide enforcement or personal runner is installed.

### Candidate baseline completion (unreleased)

Recognized CPU thermal sensors are observed if available; no inference of throttling. `baseline --storage` optionally writes, fsyncs, reads and hashes an at-most-8 MiB temporary file on the private registry volume, requiring 64 MiB free headroom. It does not access raw devices, clear OS caches or certify disk throughput. Additional component script hashes bind new attempts to their actual dependencies. The GPU CLI explicitly accepts only render mode for a new physical attempt.

### Candidate physical display repair (unreleased)

The physical render command requests fullscreen rather than a decorated window, which can be clamped by X11 desktop work-area constraints. Exact actual 1920x1080 viewport, adapter and nonzero draw calls remain mandatory. Headless and software paths are unchanged. If the desktop cannot provide the required resolution, execution remains blocked. Fullscreen may temporarily cover the desktop. No display mode switch via xrandr, GPU process attribution claim, or fallback. The source change requires fresh exact-SHA CI and operator native rerun; prior evidence remains historical.

### Candidate process GPU observation (unreleased)

Physical render only: sample NVIDIA pmon with two timed cycles; use the second cycle only, with an exact graphics PID and positive SM utilization. Resolve the trusted Godot executable as GNU time's direct Linux child and match its PID/start ticks before and after collection; require a single NVIDIA index/PCI mapping before and after, matching the unique whole-device candidate. Store only selected process samples, not other applications' names/PIDs. Verify the derived process summary from hashed telemetry. Missing/unsupported counters, ambiguous devices, exited runtime or no positive SM remain INCONCLUSIVE. One valid positive sample establishes sampled activity, not sustained utilization, GPU execution time, independent hardware attestation or aggregate VRAM isolation. The monitoring process adds overhead; old and new telemetry policies cannot be compared as equivalent. Original diagnostic logs stay private. Hosted synthetic tests exercise parser and gates, not real GPU utilization. Native exact-SHA rerun required.

### Candidate timestamp header compatibility (unreleased)

Accept both `#Time` and `# Time` header spellings by stripping the comment marker before tokenization. Case and leading whitespace are normalized; required column names, two distinct timed cycles, exact PID/index, positive SM and unique PCI gates remain unchanged. Synthetic regression covers both spellings, repeated headers, missing counters, wrong PID/device, invalid metric and malformed header. No native result is implied; exact-SHA CI and operator rerun are required.

### Opt-in structured advisory candidate (unreleased)

The schema-2 local binding selects a supervised historical-outcome controller (`local-propose --structured`), one evidence record only. Schema-1 bindings, multiple-evidence legacy behavior and historical receipts remain unchanged. Controller actions and rationales are deterministic recommendations, never executable permissions. The model explains the selected action using single-turn conversation and a JSON schema; mismatched fields, duplicate keys, extra fields, missing explanation and unsafe authorization are rejected. Free-form explanation still requires human semantic review. A successful response receipt is recomputed on read. No native inference, autonomous reasoning approval or deployment authorization is implied by synthetic tests. Rollback: revert candidate code; retain existing registry and schema-2 cases for compatible readers; do not reinterpret schema-2 records as schema-1.

### Structured advisory explanation scope correction (unreleased)

The historical-outcome controller and schema-2 receipt format remain unchanged. New prompts distinguish the recorded source revision (the object of applicable checks) from historical evidence (a record of prior work). Each of the five outcomes has explicit explanation scope. The prompt forbids invented compatibility, rollback or production claims. The model still produces its own explanation; structural success does not certify free-form semantics. Regression tests verify prompt construction and unchanged receipt interpretation, including a structurally valid but semantically wrong explanation. Native model quality remains REVIEW_REQUIRED until an actual reviewed run with the revised prompt. Existing native reports remain historical evidence at their original SHA; no promotion or resource-isolation claim is implied. Rollback: revert this prompt-only change; existing registry data remains compatible.

### Candidate read-only cgroup diagnosis (unreleased)

New hypothesis: the observed quota may belong to a different cgroup/mount or scheduler policy, or bandwidth enforcement may be absent despite configuration. `python3 -m hub.resource_diagnostics --seconds 5` resolves the unified membership against mountinfo and checks the current PID in cgroup.procs; reports visible ancestor limits and CPU throttling, memory/swap/task counters, scheduler and affinity separately. Run inside the exact already-approved target group, not from an unrelated shell; this command does not create a group or generate load. A zero delta during idle observation proves nothing. A finite cpu.max alone is not enforcement; OBSERVED is diagnostic only. Hidden ancestors, migration, unsupported or missing counters and unrelated group activity limit interpretation. No raw paths, PIDs or device IDs are printed. Reports remain local; no automatic upload. Existing benchmark receipts and admission contracts remain unchanged. Rollback by revert. Physical verification still required.

### Candidate prompt input provenance (unreleased)

New local inference receipts observe the actual UTF-8 prompt file SHA-256 and byte size, context digest and local adapter file SHA-256; verify prompt and adapter files remain unchanged across execution. The recorded adapter hash can be compared with the reviewed revision's file. This is not attestation of the in-memory code, chat template, raw sampled IDs or semantic correctness. Historical receipts remain readable without new fields; readers validate new metadata shape and context binding without reconstructing an older prompt with newer code. Keep fresh and historical results separate. Rollback by revert; no schema migration. Native inference and semantic review remain required.

### Candidate shared visible resource bounds (unreleased)

Admission now reuses the process-verified cgroup mount/ancestor diagnostic instead of assuming /sys/fs/cgroup. Report per-resource visible cap and remaining headroom for RAM, swap and tasks (minimum across observed finite ancestors), plus CPU quota cores separately from inherited affinity and scheduler. A known finite RAM cap without readable usage blocks admission rather than falling back to host memory. Missing/unreadable group limits are explicitly partial or inconclusive; the legacy host-only admission estimate is retained when no finite bound is known, never interpreted as proof of unlimited memory or isolation. CPU quota is an observed upper bound, not exclusive cores or a throughput guarantee. No new group, limit writes, synthetic pressure, kernel changes or GPU allocation. Existing claims/approval policy and historical receipts preserved. Diagnostics are point-in-time and may omit hidden ancestors; physical enforcement and VRAM isolation remain NOT_VERIFIED. Rollback by revert.

### Candidate bounded CPU enforcement experiment (unreleased)

The kernel's fair-scheduler bandwidth controller exposes quota/period and throttling counters; see https://docs.kernel.org/scheduler/sched-bwc.html and https://docs.kernel.org/admin-guide/cgroup-v2.html. New standalone `python3 -m hub.cpu_enforcement_probe --quota-usec 12500 --period-usec 50000` is NOT_RUN by default. Explicit `--execute` is only for the already approved exclusive leaf cgroup on an idle operator machine; the example is not a request to retry systemd CPUQuota. Verify exact intended group and quota first. No creation/migration/configuration of groups, root access or persistent service. Preflight requires a single process/thread, no child groups, fair scheduler, finite quota 0.1–0.5 CPU, period 10–100 ms and zero burst. Short CPU-only loop with requested three-second wall window and two-second CPU guard; time checks are cooperative, not an external hard deadline. If quota fails and CPU guard trips early, preserve INCONCLUSIVE, not PASS. Evaluate group usage against own process CPU time, period and throttle deltas with conservative boundary tolerance; membership and configuration rechecked afterward. PASS is limited to observed short leaf bandwidth behavior, not parent-wide attribution, RAM/swap/task/VRAM enforcement, exclusive cores or production readiness. Counters and membership are sampled, not continuous attestation. No memory pressure or task exhaustion. Tests exercise synthetic controls only; operator execution not performed. No new acceptance waiver. Rollback by revert.

### Candidate full Monza UI harness (unreleased)

External harness `benchmarks/full_race_monza.gd` is designed for exact game commit `9869ca56399803bf062a5b19940d9968091e7535`, not the existing isolated scene or historical headless timing. Review and copy only into a disposable clean checkout (e.g. tests/apex_hub_full_race.gd), keep all tracked scripts and UIDs unchanged. Native import/parse and smoke must pass before full run. Operator must confirm idle machine, fresh private XDG data/config/cache for each run (never real user saves), exact binary and game SHA, no input during run, and external wall deadline/cleanup. Set APEX_FULL_RACE_APPROVED=1 and APEX_FULL_RACE_MODE=headless or render; run Godot 4.7.2 with --path disposable_checkout --script res://tests/apex_hub_full_race.gd, headless with --headless, render with --rendering-method forward_plus --fullscreen --resolution 1920x1080. Do not launch automatically or reuse user directory. Output user://apex_full_race_monza.json must not exist. Both modes use the actual main scene, fresh stock Ferrari UI fixture, Monza 53 laps, seed 660, identical two tick-3 pit commands, requested 32x and forced 3D presentation (headless has no physical rendering). This is a new paired workload, not equivalent to the two historical long_race_benchmark_0663 headless runs. Actual main scheduler remains untouched. Record full sporting hash sequence, post-draw intervals and draw counts, adapter/viewport and separate final state hash. `python3 -m hub.full_race_review HEADLESS_JSON RENDER_JSON` checks fixture, each tick hash, interval coverage and computes nearest-rank P95/P99, mean and observed frame-loop FPS. No claim of displayed FPS or GPU time. Receipt comparison is not proof of source provenance, physical GPU, process RAM/VRAM, visual synchronization, zero native errors, or performance threshold acceptance. Those require independent operator telemetry and criteria; no existing gate waived. Native harness parse, execution and full-race acceptance NOT_RUN; three synthetic parser/comparison tests only. Rollback by revert and discard disposable checkout. Keep all raw receipts private.

### Candidate full Monza telemetry schema 2 (unreleased)

The external harness adds bounded approximately 1 Hz Linux self-process RSS/HWM and Godot-reported video memory observations, including start/end samples; missing values remain explicit. Records PID, process start ticks and boot uptime bounds for a future independent observer. On post-draw signals, samples the actual completed sporting target dictionary, matching car IDs, stage/lane/finish/progress and submitted 3D presentation revision; separately counts nonzero visible world-subviewport draws. This checks the presentation handoff, not exact rendered poses, GPU presentation times or collision-free animation. Frame instrumentation changes measurement policy, so do not compare schema 1 and 2 as equivalent. Legacy schema 1 receipts remain readable, telemetry NOT_RUN. Offline review reports OBSERVED/INCONCLUSIVE/FAIL separately from sporting trace equivalence. RAM is one PID, HWM covers its lifetime, engine video allocation is not physical VRAM, and physical GPU/process attribution remains unverified. All monitoring overhead is part of the measured frame intervals. No new game repository writes or release; rollback by revert. Native API smoke in separate minimal headless Godot 4.7.2 project confirmed API calls and Linux proc stat reading, not the full harness import or race. Physical GPU unavailable and direct Git checkout DNS failed in local container.

### Candidate pinned native integration gate (unreleased)

Existing Hub workflow gains a bounded parallel hosted job for the exact public game revision 9869ca56399803bf062a5b19940d9968091e7535, without changing the prior cross-repo smoke or game repo. It imports Godot 4.7.2, parses the same external harness and invokes explicit headless smoke mode using isolated XDG paths. Smoke stops at the first observed frame after at least eight ticks, checks the real fixture (24 cars, 53 planned laps), two consumed pit commands, complete short hash sequence, presentation handoff and Linux process RSS/HWM. No full-race JSON is produced; positive smoke marker is distinct from full-distance and GPU evidence. Exact game SHA, unchanged tracked tree and error logs checked; strict timeouts, no automatic retries. Hosted test does not access personal hardware or private evidence. Native local Godot version and JSON integer serialization confirmed; direct Git clone remains DNS-blocked. Full headless/render pair, physical attribution and acceptance thresholds still pending. Rollback by revert.
