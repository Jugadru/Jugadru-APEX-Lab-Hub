# ACE.06.2 — External capability validation candidate

Experimental public-only validation branch derived from b99d6326a1b0446b180c31842498e7e4b90ec1d2 (PR #40). Existing workflows and candidate source are unchanged. This branch is not a release or a merge request into main.

- Local preflight: Python 3.13.5 and subprocess PASS. Codex and official MCP SDK absent. DNS for GitHub/PyPI/npm failed; cgroup mount read-only. Probe syntax parsed; aggregate pressure refused outside the named dedicated service. No external gate passed locally.
- Official MCP wheel 1.29.1 SHA-256 b6310eeb59153300c4ab8b9aec4c52f4819a2d6a8e429eb43d908bed7c783648 (PyPI). Binary wheels only for dependencies; transitive versions recorded by pip freeze, not hash-locked; no deployment claim.
- Official Codex release rust-v0.169.0 Linux musl archive SHA-256 9af4d751fce183faedea629437d5252dbf458eeb04130cf4f97be844621ea985 (GitHub release metadata). Actual app-server tool discovery only, no login, turn or model call. No claim of Codex executing tools.
- Standard hosted public runner only; no private checkout, credentials, personal runner, persistent daemon or artifact upload. Three fixed probes run as the non-root runner user in temporary systemd units with private network and resource limits; the aggregate fixture requires exact limits and unit identity before pressure. Bounded 160 MiB cgroup, 1 CPU, 16 tasks; expected local cgroup OOM, no host OOM claim. No modification of existing CI.
- Real model A/B and full execution authorization remain NOT_RUN. Hosted enforcement is not installation of aggregate containment into production Hub or ChatGPT sandbox. No merge authorization.
- Sources: https://pypi.org/project/mcp/1.29.1/ ; https://github.com/openai/codex/releases/tag/rust-v0.169.0 ; https://github.com/openai/codex/blob/rust-v0.169.0/codex-rs/app-server/README.md ; https://www.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html .
