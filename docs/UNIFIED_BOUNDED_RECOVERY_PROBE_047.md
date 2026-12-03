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
