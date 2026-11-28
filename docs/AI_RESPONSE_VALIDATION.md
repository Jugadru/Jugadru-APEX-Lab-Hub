# AI Response Validation — 3.1.5

Base: 45a72416f34b0cb728f30d9661a0a7a3dcd961ae. Read-only deterministic reviewer of recorded Advisory responses and imported Codex proposals. No model, API, network, execution, promotion or automatic knowledge adoption. Existing bridge schemas and lifecycle unchanged. This is a review tool, not a mandatory gate for legacy flows, and not a semantic truth detector.

```sh
python3 -m hub.ai_validation --registry PATH advisory CASE_ID --claims claims.json
python3 -m hub.ai_validation --registry PATH codex CASE_ID
```

Checks approved release and stored plan/response hashes; ChatGPT packet and structured response contract; local runtime binding metadata (raw process output not retained, not rehashed); Codex original development snapshot from history, reconstructed response, Builder plan, file scope, expected blob metadata and syntax. Does not execute candidate code, recheck actual Git blobs or rerun tests. Manual/MCP text digest only. Registry uses read-only transaction and query_only; no writes or new registry creation.

Optional operator-supplied claim manifest (not automatically extracted from response):
```json
{"schema":1,"claims":[{"id":"claim1","kind":"historical_outcome","memory_id":"00000000000000000000000000000000","value":"PASS"}]}
```
Historical revision claim adds target and exact Git SHA value. MATCH means equality with selected historical metadata (and cited ID for ChatGPT), not independent source verification. CONTRADICTED means mismatch; UNSUPPORTED means missing or uncited reference or a new_test claim. new_test and interpretation use statement text; interpretation always REVIEW_REQUIRED. No free-text hallucination detection, claim completeness check or scientific validation. Report binds exact source snapshot, response and manifest hashes; no claim text echoed. Unsupported/contradicted claims yield BLOCKED; otherwise REVIEW_REQUIRED, even if all explicit claims match or no claims provided. Exit 0 means review produced, not semantic approval; 1 blocked claims; 2 invalid integrity/schema. Trusted local registry hashes detect inconsistency, not coordinated malicious edits. Operator must inspect original response, external sources and real test receipts separately. Rollback revert code; no migration.

Acceptance: six new regression tests and real CLI review of synthetic ChatGPT/Codex exchanges from prior hosted smoke steps, including unsupported claim and unchanged registry bytes. Live model accuracy NOT_RUN.
