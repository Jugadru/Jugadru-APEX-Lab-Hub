# ACE.03 — Codex exec receipt adapter 0.1.0 candidate

Base b68deda9ddc2bb12f11dc303f49c35c0501d08d1. Additive offline transport reader for the existing Codex Development Bridge; not a model launcher, model connection, provider activation, execution sandbox, or billing controller. No dependencies, credentials, network, private source, new workflows, or automatic code application. Keep the manual JSON route unchanged.

## Architecture choice

- CLI exec JSONL: smallest initial transport contract; official event stream and final response, suitable for a single bounded exchange.
- TypeScript SDK: structured thread/turn APIs and streaming; requires a compatible Node/SDK/runtime installation and separately authorized host. Defer.
- App Server: richer sessions, notifications, approvals; greater protocol/lifecycle surface. Defer.
- Managed API: separate billing/authorization; disabled.
- Skills: host-local discovery and evaluations, separate from the no-tool development packet channel. No live evaluations in this increment.

References (consulted 2026-12-08): https://learn.chatgpt.com/docs/non-interactive-mode ; https://learn.chatgpt.com/docs/cli/reference ; https://github.com/openai/codex/tree/main/sdk/typescript ; https://github.com/openai/codex/tree/main/codex-rs/app-server ; https://learn.chatgpt.com/docs/build-skills ; https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan ; https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits .

## Operator-mediated use

Use the existing reviewed Bridge prepare/approve/export workflow. A separately authorized host may produce a private trace using codex exec JSONL, with an exact approved packet, reviewed host configuration, no commands, no file changes, no external tools or API-key fallback; confirm plan allowance and spending policy independently first. Read-only sandbox and explicit no-approval settings alone do not prove no tool use or no billing. The Hub never invokes Codex, logs in, reads credentials, requests quota reset, or transfers the packet. Do not export private material; keep trace files private and do not publish them in CI. No live host version pinned or tested yet.

Inspect:
    python3 -m hub.codex_exec_receipt inspect TRACE.jsonl --host-exit 0

Inspect the actual raw trace locally and verify declared exit independently. After explicit review and existing one-shot packet release, use:
    python3 -m hub.codex_exec_receipt intake TRACE.jsonl --host-exit 0 --registry PATH --case ID --plan-sha256 HASH --reviewed-trace-sha256 TRACE_HASH

Only Bridge.intake validates the response against the approved case, plan, development snapshot, expected file blobs and Builder rules. The new reader rejects unknown event/item types, errors, incomplete or multiple turns, duplicate completed items, unbound updates, more than one completed agent message, nonzero host exit, duplicate keys, nonfinite floats, and non-object final JSON. Limits: 2 MB trace, 1 MB line, 4096 events, 800000 UTF-8 response bytes; Linux regular-file/no final symlink check. Strict policy intentionally rejects legitimate richer traces (including intermediate messages and tools) in this no-action route; do not weaken policy to accept unknown protocols. The event schema subset is not a comprehensive Codex protocol implementation.

Inspect returns TRACE_ACCEPTED, not PASS on model correctness. Hashes prove only consistency of reviewed bytes, not completeness, authenticity, identity, cost, or lack of actual tool use. The exit code is operator-declared. Local trusted file and registry assumptions remain. Intake returns a Builder proposal via existing Bridge, never applies edits; explicit Builder approval still required. No persistent new receipt ledger or external provenance attestation. Existing manual import remains available; no automatic fallback/retry. Rollback remove additive adapter/tests/docs; existing cases unchanged.

## Evidence

Python 3.13.5, original Runtime Guard generic profile PASS (storage, subprocess exit 0 / 42, disk); local container 4 GiB cgroup, 4 CPU quota. Conventional terminal blocked, alternate Python worked. Codex absent from PATH; native Godot/Blender not re-run here. No model calls.
14 local adapter unit tests PASS in 0.087 s; includes real inspect CLI subprocess, malformed/failed/tool traces, digest binding using a spy at the Bridge boundary, symlink and resource checks. Tested Git blobs: adapter b0572b87095059be898bffa19409cae3ab6f2d44; tests 3d35e156c2a59440e6db3ebd840066a887e2a3ed.
Comparative synthetic corpus 12 traces (2 valid, 10 invalid): naive last-message-only JSON extraction 3/12 correct, 9 false accepts; strict adapter 12/12 correct, zero false accepts. Corpus authored for this policy, not real model traces or a general security benchmark. Actual Bridge integration, full Hub suite and hosted CI NOT_RUN at authoring; add integration test in this candidate pending full CI. Model A/B and operational readiness NOT_RUN. Previous ACE.01, ACE.02 and ACE.06 gates remain open. No new repository, costs, private runner or merge. Draft CI intentionally skipped because existing workflow uploads artifacts and account storage quota is unverified; run normal CI after quota confirmation.

## Corrective JSONL framing
Original exact source reproduced invalid delimiter acceptance (four subcases) and valid Unicode-string rejection (two errors). Split only on LF; preserve CRLF whitespace and optional final LF. Three directed regression tests now PASS locally (Python 3.13.5); original 14-test suite and full integration remain NOT_RUN on this corrective revision. No actual Codex run or hosted CI claim. No merge.
