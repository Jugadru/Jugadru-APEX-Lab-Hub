# AI Task Delegation — 3.1.4

Base: 8b7166abfbe312bfd585a9a2ad136cb29e554964. Deterministic single-task routing, not a model-based dispatcher. Readiness is explicitly declared by the operator; it is not discovered or authenticated. No live model calls, external transmission, code execution, paid API, service installation or automatic fallback.

Advisory tasks use a fixed department/goal preference: quality, performance and research evidence review prefer local_ai; other advisory goals prefer chatgpt. Only declared eligible providers participate in initial selection. Development tasks use codex only and require an initial reviewed Hub development case. No arbitrary commands, paths, providers, cost escalation, multi-repository edits or private Architect evidence. For local_ai, a complete runtime/model binding is required if selected; missing binding blocks instead of silently rerouting. Existing bridges own provider validation and all later approval gates. Policy is a heuristic, not a measured quality ranking.

```sh
python3 -m hub.ai_delegation --registry PATH propose contracts/ai_delegation.example.json --available chatgpt --source MEMORY
python3 -m hub.ai_delegation --registry PATH approve ID --plan-sha256 HASH
python3 -m hub.ai_delegation --registry PATH handoff ID --plan-sha256 HASH --source MEMORY
```

Replace example IDs with verified records. Local route also takes --runtime, --model and --profile at proposal; handoff preserves the bound hashes, with runtime checked again by the existing local run. Development request: {"schema":1,"kind":"development","development_id":"<reviewed ID>"}; use --available codex --checkout HUB at proposal and --checkout HUB at handoff. No runtime or memory argument in development mode.

Approval binds exact route, readiness declaration, context or development snapshot, and expires in 15 minutes. Revalidation before claim; compare again inside downstream proposal constructor. Handoff consumes one attempt and creates only PROPOSED state with zero releases. Existing bridge approval is mandatory before any export or runtime; Builder approval still required before code execution. Recover interrupted handoff to BLOCKED after inspecting possible orphan unapproved proposals; no retry. Local private registry is trusted, not a security sandbox. Cancel only before claim. No dashboard or automatic orchestration of multiple tasks in this increment. Rollback: revert code, preserve additive private records and downstream history.

Acceptance: seven regression tests, hosted actual CLI handoff to Advisory and Codex using public/synthetic data, no live inference. Exact candidate and previous integrated CI required before promotion.
