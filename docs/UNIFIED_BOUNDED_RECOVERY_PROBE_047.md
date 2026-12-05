# Bounded unified recovery probe (047)

Source: exact approved game head 38785ffcade8a81d685309fd0f8ab0cff437136a, PR #219, FAST run 46977372810.
Hub source: 6e9b8115e2f2be738affe575ed28adf1cf10affd; original full-race harness preserved. This is an
unexecuted operator-reviewed probe, not a new workflow or an autonomous runner.

Use only an isolated clean checkout of the exact game head and a reviewed
Godot 4.7.2 binary whose SHA-256 matches the original official trace.
Verify the game commit and source cleanliness externally. Copy
benchmarks/unified_bounded_probe_047.gd into a fresh temporary script path.
Verify import and --check-only before runtime. Use distinct fresh XDG data,
config and cache directories for every process. Set
APEX_RECOVERY_PROBE_MODE=headless or render, APEX_RECOVERY_PROBE_VARIANT=control
or segmented, APEX_RECOVERY_PROBE_TICKS=640 or 3000, and the explicit
APEX_RECOVERY_PROBE_APPROVED=1 only for an authorized invocation.
For render use original Forward+ Vulkan, X11 and 1920x1080 configuration.
The script cannot run a complete race and refuses an existing output.
Begin with 640 headless, then 640 render only after separate idle confirmation;
continue to 3000 only after the short prefix passes. For paired performance
compare control and segmented in the same display mode on the same idle
hardware, with repeated balanced ordering before claiming a gain. Geometry
is canonical in both, so this isolates segmentation, not original geometry
or PR #215's improvement. All outputs remain private. Do not upload raw
physical reports to public GitHub.

Review: python3 -m hub.unified_bounded_review_047 BASELINE.zip CONTROL.json
SEGMENTED.json. It verifies exact baseline ZIP and canonical trace digests,
prefix hashes, checkpoint representation, archive identity, timing and
handoff counters. Different tick counts make the paired wall-time comparison
inconclusive. Runtime/source identity is an external gate, memory is sampled,
GPU adapter metadata is not independent physical VRAM verification. No
automatic promotion or release. The script and reviewer have not been run.

Pre-execution review: restore the original 95% minimum frame-interval coverage, monotonically ordered ticks and Forward+ validation. Record tick-zero draws explicitly (no completed sporting tick yet), require every later draw to have a handoff check, and retain PID/start ticks/uptime for external correlation. The reviewer records input file SHA-256, sampled memory endpoints and gaps; it does not authenticate process metadata or physical VRAM. No runtime test was executed for these changes.

## Explicit warm-render diagnostic (schema 2)

The original cold schema-1 measurement and 95% coverage gate remain unchanged.
For an explicitly authorized separate diagnostic, set APEX_RECOVERY_PROBE_WARM_RENDER=1 in graphical mode only. Before enabling the unchanged race scheduler, require three consecutive world draws with tick zero, and retain the setup and warmup duration, first/last warmup draw, first/last race draw and total elapsed from preparation to race end. A 30-second warmup bound and initial sporting/command hashes are mandatory. The same 95% gate applies to the race window, which must have exact draw-clock closure. Schema 1 and 2 cannot be compared as a pair. A warm result cannot establish cold-start performance or erase the previous failed coverage. Repeat balanced order before performance acceptance; physical GPU verification remains separate. No new workflow. Native and Python acceptance NOT_RUN for this increment. Rollback: unset the warm flag and use the original schema-1 probe at c6ae71aa0c6d5c6e98f673c036aa8dfbd3adba6b.

## Paused populated-grid preparation experiment

Set APEX_RECOVERY_PROBE_GRID_PREPARE=1 only with explicit warm render. Unlike the previous warmup, the normal main-scene process is enabled while the race remains paused at tick zero. Require 24 live models, 24 marker caches and 24 completed targets, matching presentation session/revision and three consecutive qualifying world draws before starting. Record initial model count, time until ready, intervals and total setup/warmup; verify original sporting/command hashes before start. No manual sporting step, geometry change or 95% coverage reduction. Cold evidence remains failed; this is a separate diagnostic of readiness, not a cold-start speedup. Schema-2 pairs must use the same preparation policy; instrumented startup reports are rejected by acceptance reviewer. Native tests NOT_RUN; stop after a single control if coverage or memory is inadequate, no blind retry. Rollback by unsetting grid flag or using 28a38649b4322dd8b0a79d9ae1fe0cc9da4a071c.

## Replay attribution (separate experimental script)

`benchmarks/replay_attribution_047.gd` derives from the bounded probe at 23207ff4f94414af381aadb44955f2b3efa670c0, requires explicit approved headless segmented 3000, and writes a distinct diagnostic-only kind/output `user://apex_replay_attribution_047.json`. It retains the ordinary sporting and archive checks, times per-anchor decode and codec restore separately, counts repeated chunk references/raw bytes and compares complete legacy vs synchronous borrowed hot-cache packing on the same restored tick using balanced order and exact packed/raw digest equality. No game changes, no new cache, no acceptance claims, no full race. Native execution NOT_RUN. Existing bounded auditor is unchanged and is not used to certify this diagnostic; compare hashes against pinned baseline separately. Rollback: use original bounded script. Do not publish local reports.

## Integrated hot-seek comparison — PR #220

Separate `benchmarks/hot_seek_integrated_047.gd` uses the exact game head d82cb03b2307e40c096708e0cd796f8f56363b54, one headless segmented recording at exactly 3000 ticks, and two fresh playback controllers on the same archive. Default-off vs explicit opt-in; alternating per-target order. Eleven targets include new cache packs, permanent checkpoints, backwards reuse and a subsequent forward tick. Timed seek excludes verification. Requires sporting hash, full-state, policy, audit and exact serialized cache equality after each operation, unchanged archive digest and existing cache budgets. New report kind/output; diagnostic only, not physical performance acceptance. Check against original pinned baseline separately. Native execution NOT_RUN. No full race, no new workflow, no changes to existing probes or gates. Rollback by using previous probe or leaving the viewer flag false.

## Integrated export comparison — PR #221

Separate `benchmarks/export_decode_integrated_047.gd` targets b4bad78f1fff003e6c5de67ae7703041b14c51eb. Requires one approved headless segmented exact 3000-tick recording, six production export_data calls in AB BA AB order, byte equality and archive digest checked outside timed region. Separate untimed codec pass counts hits, misses, payload budget and checks zero-budget fallback. Recorder sporting/checkpoint identity verified afterwards. No timing of disk I/O, no physical RSS acceptance after the race clock. Output is diagnostic-only and not accepted by the bounded reviewer. Native execution NOT_RUN. No new game changes, no full race or promotion. Rollback: disable experimental_export_decode_reuse or use previous probe.

## Seek anchor attribution — diagnostic only

`benchmarks/seek_anchor_attribution_047.gd` uses the exact PR #221 head b4bad78f1fff003e6c5de67ae7703041b14c51eb. One approved headless segmented 3000-tick recording captures the normally evicted 300 and 900 anchors as detached serialized diagnostic payloads (aggregate <=12 MiB). Normal recording/retention stays unchanged. Fresh isolated viewers per pair; target 599 and 1199 each twice in opposite order, plus 121 and 2999 controls. Extra permanent-style anchors are inserted only in the diagnostic viewer and removed before export; full state, sporting hashes, policy and restored archive digest must match. Audit reset origin may change and is recorded explicitly: no audit equivalence or production acceptance claimed. No new game code, no production sidecar, no full race. Native NOT_RUN; rollback by using prior benchmark. Do not publish local reports.

## Audit-preserving seek prefix integrated — PR #222

`benchmarks/audit_seek_prefix_integrated_047.gd` targets exact 17b927fce7c694c8e9d6c5d0c6c9cae9a94295e0. One approved headless segmented 3000-tick recording; two persistent viewers, identical permanent anchors and normal hot cache. Sequence 3000,599,450,121,1199,1050,1199 tests permanent restore, two builds, two actual prefix hits, short seek and ordinary hot reuse; opposite pair order for the two origins. Requires exact full state, audit snapshot, policy and ordinary hot cache bytes per operation, expected hits/origins, digest and payload bounds, exact archive bytes and unchanged recorder, reset on source reload. Timings exclude validation; includes first traversal build cost. No auxiliary permanent anchor injection, no game changes, no acceptance of physical resource budget or cold seek gain. Native NOT_RUN; no full race, merge or release. Keep previous diagnostics; rollback by leaving flag false.
## Frame spike attribution — 446 / 502

New `benchmarks/frame_spike_attribution_047.gd` uses game 17b927fce7c694c8e9d6c5d0c6c9cae9a94295e0, exact same stock Monza fixture, warmed populated grid and segmented storage, bounded 640 ticks (existing maximum overrun 15). Explicit APEX_FRAME_SPIKE_PROFILE=0/1. Two independent processes, profiler off/on; profiler only activated after a post-draw at/after tick 400 and disabled after crossing 530. Per-draw interval rows contain raw inclusive CPU scopes and counters from existing Perf, process_frame / pre_draw signal timestamps, tick span, at most 512 rows / 32 events per interval. Signal timings and unaccounted wall time do not establish GPU execution time; scopes overlap, never sum them. No production game changes, no seeks, no full race or physical acceptance. Preserve official sporting prefix, presentation guard and all frame intervals. Compare exact matched configuration and coverage; if spikes move or do not reproduce report INCONCLUSIVE. Native NOT_RUN. No private reports published. Rollback by previous bounded probe.
