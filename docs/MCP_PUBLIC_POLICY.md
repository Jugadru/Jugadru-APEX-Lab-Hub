# ACE.05 — MCP public policy sidecar 0.1.0 candidate

Base b68deda9ddc2bb12f11dc303f49c35c0501d08d1. One additive read-only capability: query the integrated Foundation adapter policy through a bounded public-only MCP stdio server. No private registry, no source transfer, no tokens, no remote connection, no model execution, no command execution. The original approved-context server and its transactional release gate are untouched and separate. The new transport is a separate restricted implementation, not a replacement or full MCP implementation.

## Audit and architecture

Original hub/mcp_server.py blob 5d0a345f6f0849ec57a727b7a38b4c28035993cf implements legacy 2025-06-18 initialization, ping, tool list and single no-argument approved release. Existing Advisory gate owns expiry, digest, one-shot release and department selection; do not replicate or bypass it. Protected core unchanged. Original Foundation adapter blob bbf2f06fc1ab14f54affe6f2cb6a1aeac80aebfb supports 0.1.0 and 0.2.1 and maps foundation.validate. The new tools read VERSIONS and ADAPTERS keys directly, never method strings. Version membership and mapping ID existence are independent facts, not ADAPTER_MATCH, verification of a registry, or approval. For example 0.8.0 is unsupported by this adapter, even if the ID is mapped. No repin.

ACE.03 and ACE.04 remain unmerged candidates; no runtime dependency or automatic tool registration. Their eventual reviewed integration can use separately scoped tools, after exact policy and evidence verification. Do not expose shell, filesystem, Git writes, Codex calls or private context through this sidecar. AKA and CDC retain their responsibilities.

## Protocol and usage

Linux Python 3.10+ standard library (tested 3.13.5). From a reviewed checkout:
    python3 -S -B -m hub.features.mcp_public_policy --public-metadata-only

Launch only as an explicitly authorized local stdio subprocess; no background daemon, no account configuration installed. Example host config is a plan, not an executed integration: command absolute reviewed Python, args -S -B -m hub.features.mcp_public_policy --public-metadata-only, cwd exact reviewed Hub checkout, no added secrets; allow only the two advertised tools. The opt-in flag is an operator declaration, not authentication. Use minimal environment and host-level isolation.

Tools: apex_public_capabilities (no arguments); apex_foundation_compatibility (version and capability strings only). Both return bounded structuredContent plus equivalent text and closed input/output schemas. Annotations are hints, not authorization. No paging, sampling, roots, resources, prompts, network transport or modern protocol support claimed. Negotiates 2025-06-18 only; client must accept the offered revision. No full conformance claim. Explicit lifecycle, duplicate IDs and keys rejected, nonfinite floats rejected, closed request fields, bounded UTF-8 line 16384 bytes, 32 incoming messages, 60-second Linux alarm. No arbitrary method routing. Error payloads do not reflect rejected arguments. Request IDs echoed per JSON-RPC. No OS sandbox: filesystem/network access by a compromised process or host is outside this module's guarantees. No timeout-duration measurement in this increment.

## Tests and evidence

Local Python 3.13.5, Linux. Reconstructed exact existing Foundation module; verified its Git blob before execution. Tests executed in disposable minimal checkout with new files plus that actual module, not full Hub. Standard library test command:
    python3 -S -B -m unittest discover -s tests -p test_feature_mcp_public_policy.py -v

12/12 PASS in 0.416s; real subprocesses, including interactive flush handshake; capability discovery, actual version/mapping, denied sensitive tools, invalid arguments, duplicate ID/JSON keys, overflow, framing/message limits, canary file and environment, required opt-in, legacy negotiation. Exact locally tested blobs: source 843ab4c2a345e613810e51644b0484e2c3c5d7cd; tests 878d745c9385e1e9cf6f8d7054328ad4c4482533. Independent local JSON Schema 2020-12 check using already-installed jsonschema 4.26.0: four schemas valid, eight input cases agree with runtime, three valid output cases validated. This optional check was executed separately, not part of the 12 tests, not a production dependency.

Official SDK not installed; no installation or API calls. SDK/Codex/ChatGPT host conformance NOT_RUN. No OS isolation certification, full Hub suite, original approved-context runtime regression or Foundation 0.8.0 live integration in this increment. No CI dispatch; draft [skip ci] because artifact quota not verified. Full normal CI and review remain required; no merge. ACE.01/02/03/04/06 remain open or partial. Rollback close draft or revert additive files.

## Research
- https://modelcontextprotocol.io/specification/2025-06-18/basic/transports
- https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle
- https://modelcontextprotocol.io/specification/2025-06-18/server/tools
- https://modelcontextprotocol.io/specification/2026-07-28 (stateless revision, separate future migration)
- https://github.com/modelcontextprotocol/python-sdk and https://ts.sdk.modelcontextprotocol.io/
- https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt (custom MCP on Business and Enterprise/Edu web; Plus direct custom access not assumed)
- https://developers.openai.com/learn/docs-mcp (Codex host supports MCP; no connection demonstrated)

## Corrective initialized notification
The pinned 2025-06-18 schema permits notification _meta: https://modelcontextprotocol.io/specification/2025-06-18/schema . Original exact server failed one real stdio regression when initialized carried valid metadata. Accept only absent/empty params or object-valued _meta, discard metadata, keep the existing restricted profile and reject extra keys or malformed params. Four directed subprocess tests PASS after the correction (0.454 s, Python 3.13.5); local harness used an import-only Foundation stub because these tests do not invoke Foundation. Full original suite, actual Foundation integration on this SHA, official SDK/Codex and hosted CI remain NOT_RUN. No private data, merge or execution authority.
