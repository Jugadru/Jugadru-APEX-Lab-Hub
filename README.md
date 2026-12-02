# APEX Lab Hub — 3.2.5

Autonomous Development Orchestrator for the APEX Motorsport simulation ecosystem.

Independent control plane. Migrates APEX-Simulation PR #183 (head a63d62224cbdbfb71f1993e51ca11bdba8cda5db); the existing game #141 bridge remains a domain-local command interface, not a competing Hub. No game code or private Architect source copied.

## Run (Linux, Python 3.10+, Git)
```sh
python3 -m hub.orchestrator capabilities
python3 -m hub.orchestrator plan contracts/session.example.json
python3 -m hub.orchestrator run contracts/session.example.json --trusted-checkouts \
  --checkout hub /path/to/hub <hub-sha> \
  --checkout game /path/to/game <game-sha> \
  --checkout hyper /path/to/hyper <hyper-sha> \
  --output /tmp/apex-hub-new-session
python3 -m unittest discover -s tests -v
```
Replace paths/SHAs with reviewed, clean clones; output directory must not exist and must be outside all checkouts. The CLI does not clone, fetch or infer trust. Run reviewed code only in an isolated authorized environment. Discovery lists available capabilities, not successful results.

For durable local sessions, add `--registry ~/.local/state/apex-hub`; use `python3 -m hub.registry --registry ~/.local/state/apex-hub list` to query them. See [persistent registry](docs/PERSISTENT_REGISTRY.md) for recovery and privacy limits.

See [operating rules](AGENTS.md), [architecture and migration](docs/ARCHITECTURE.md), [roadmap](ROADMAP.md), [changelog](CHANGELOG.md). JSON schema 2 adds target to each task. Existing game FAST is unchanged. No remote dispatch, permanent services or auto-merge.

Hosted smoke uses `contracts/session.ci.json` (Hub + public game); Hyper is not run by this hosted CI. The local full example remains available for authorized checkouts.

Foundation integration: [read-only discovery contract](docs/FOUNDATION_INTEGRATION.md); reviewed authorized checkouts only.

Development lifecycle: [operator-led exact-SHA CI and review workflow](docs/DEVELOPMENT_WORKFLOW.md).

Experiment scheduler: [bounded local queue](docs/EXPERIMENT_SCHEDULER.md).

Graphics: [Asset Factory orchestration](docs/GRAPHICS_WORKFLOW.md).

Research: [Foundation and Engineering orchestration](docs/RESEARCH_ORCHESTRATOR.md).

Agent gateway: [department policy and controlled delegation](docs/AGENT_GATEWAY.md).

Infrastructure: [health snapshots and diagnostic policy](docs/INFRASTRUCTURE_HEALTH.md).

Dashboard: [private offline command center](docs/DEVELOPMENT_DASHBOARD.md).

Engineering missions: [bounded operator-approved sessions](docs/ENGINEERING_SESSIONS.md).

Department intelligence: [reviewed planning and evidence feedback](docs/DEPARTMENT_INTELLIGENCE.md).

Engineering memory: [private evidence-linked knowledge](docs/ENGINEERING_KNOWLEDGE.md).

Authorized AI/MCP: [one-shot local advisory context](docs/AUTHORIZED_AI_MCP.md).

[Public source and private data policy](docs/PUBLIC_SOURCE_POLICY.md).

Local candidate construction: [automated code development](docs/AUTOMATED_CODE_DEVELOPMENT.md).

[Advanced Asset Factory geometry integration](docs/ADVANCED_ASSET_FACTORY.md).

[GPU and performance benchmark lab](docs/PERFORMANCE_BENCHMARK_LAB.md).

[Engineering and Racecraft integration](docs/ENGINEERING_RACECRAFT.md).

[Multi-role collaboration](docs/MULTI_AGENT_COLLABORATION.md).

[Mission Control Center](docs/MISSION_CONTROL_CENTER.md).

[Supervised development environment 3.0](docs/AUTONOMOUS_DEVELOPMENT_ENVIRONMENT.md).

[Final system audit and original handoff continuity](docs/FINAL_SYSTEM_AUDIT.md).

[External AI provider interface (offline, fail-closed)](docs/EXTERNAL_AI_PROVIDER_INTERFACE.md).

[ChatGPT Context Bridge — manual JSON exchange](docs/CHATGPT_CONTEXT_BRIDGE.md).

[Codex Development Bridge — supervised manual candidate intake](docs/CODEX_DEVELOPMENT_BRIDGE.md).

[Local AI Integration — explicit offline llama-completion adapter](docs/LOCAL_AI_INTEGRATION.md).

[AI Task Delegation — supervised deterministic routing](docs/AI_TASK_DELEGATION.md).

[AI Response Validation — read-only integrity and explicit claim checks](docs/AI_RESPONSE_VALIDATION.md).

[Cross-Agent Collaboration — linked supervised contribution review](docs/CROSS_AGENT_COLLABORATION.md).

[AI Engineering Memory — operator-declared lessons with reviewed provenance](docs/AI_ENGINEERING_MEMORY.md).

[Resource & Cost Control — local AI admission and resource receipts](docs/RESOURCE_COST_CONTROL.md).

[External AI Integration Audit — read-only linked lifecycle evidence](docs/EXTERNAL_AI_INTEGRATION_AUDIT.md).

[Hardware benchmark suite 3.2.0–3.2.5 — local execution and evidence](docs/HARDWARE_BENCHMARK_SUITE.md).
